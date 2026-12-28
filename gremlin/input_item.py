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

from __future__ import annotations

import collections
import html
import json
import logging
import os
import time
import traceback
import uuid
import weakref
from abc import ABCMeta, abstractmethod
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

import lxml.etree
from lxml import etree
from psygnal import Signal
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import Shiboken

import dinput
import gremlin
import gremlin.base_buttons
import gremlin.base_profile
import gremlin.config
import gremlin.error
import gremlin.event_handler
import gremlin.hints
import gremlin.plugin_manager
import gremlin.shared_state
import gremlin.singleton_decorator
import gremlin.types
import gremlin.ui.axis_calibration
import gremlin.ui.ui_common
import gremlin.util
import gremlin.worker
from dinput import DeviceSummary
from gremlin import device_profiles
from gremlin.base_buttons import *
from gremlin.base_classes import (
    AbstractCallbackModel,
    AbstractInputItem,
    BaseProfileData,
    _get_input_item,
    _is_curve_tag,
)
from gremlin.clipboard import Clipboard, EncoderType, ObjectEncoder
from gremlin.input_types import InputType
from gremlin.module_conditions import available_module_conditions, get_module_condition
from gremlin.plugin_manager import ActionPlugins, ContainerPlugins
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.types import ActivationRule, ContainerViewTypes, DeviceType, EventSourceType, Interactions, SendType
from gremlin.ui import virtual_button
from gremlin.ui.ui_common import (
    ActionLabel,
    AutohideContainer,
    AutohideContainerIdWidget,
    AutoHideIconTextWidget,
    Buttons,
    Color,
    ConfirmBox,
    DeviceWidgetTracker,
    Icons,
    InputListenerWidget,
    MessageBox,
    QAxisRepeaterProgressbar,
    QBorderWidget,
    QBoxFrame,
    QButtonStateWidget,
    QCollapsible,
    QDataCheckbox,
    QDataComboBox,
    QDataLabel,
    QDataLineEdit,
    QDataPushButton,
    QDataTab,
    QEmptyContainerWidget,
    QEmptyWidget,
    QFloatLineEdit,
    QHatSelectorComboBox,
    QHorizontalLine,
    QIconCheckbox,
    QIconLabel,
    QIconPushButton,
    QInfoBox,
    QInteractWidget,
    QIntLineEdit,
    QModeSelector,
    QRememberDialog,
    QScrollableWidget,
    QSideBarContainer,
    QSplitTabWidget,
    QStepTile,
    QUsedPushButton,
    QWarningWidget,
    StateTracker,
    TitleBarButton,
    VJoySelector,
    clear_layout,
    get_text_width,
    getGridContainer,
    getHContainer,
    getVContainer,
    synchronize_grids,
)
from gremlin.ui.ui_common import (
    load_icon as ui_load_icon,
)
from gremlin.util import (
    _trace,
    get_guid,
    load_icon,
    load_pixmap,
    read_bool,
    read_guid,
    safe_format,
    safe_read,
    write_guid,
)
from gremlin.worker import WorkManager, with_wait_cursor

syslog = logging.getLogger("system")


CallbackData = collections.namedtuple("ContainerCallback", ["callback", "event"])


class InputIdentifier(QtCore.QObject):
    """Represents the identifier of a single input item."""

    def __init__(
        self,
        input_type,
        device_guid,
        input_id,
        device_type,
        input_name,
        is_axis=False,
        is_button=False,
        input_item: InputItem = None,
    ):
        """Creates a new instance.

        :param input_type: the type of input
        :param input_id: the identifier of the input
        :param device_type: the type of device this input belongs to
        :param input_name: the name to display
        :param is_axis: true if the input is an axis behavior
        :param is_button: true if the input is a button behavior
        """
        super().__init__()
        self._input_type = input_type
        self._device_guid = device_guid
        self._input_id = input_id
        self._device_type = device_type
        self._input_guid = get_guid()  # unique internal GUID for this entry
        self._input_name = input_name
        self._is_axis = is_axis
        self._input_item = input_item

    @property
    def input_item(self):
        return self._input_item

    @property
    def device_guid(self):
        return self._device_guid

    @property
    def device_type(self):
        return self._device_type

    @property
    def input_type(self):
        return self._input_type

    @property
    def input_id(self):
        return self._input_id

    @input_id.setter
    def input_id(self, value):
        if self._input_id != value:
            if self._input_id_callback is not None:
                raise ValueError("cannot set input id in callback mode")
            self._input_id = value
            self.fieldChanged.emit("input_id", self)

    @property
    def input_name(self) -> str:
        """gets the current input name"""
        return self._input_name

    @input_name.setter
    def input_name(self, value: str):
        self._input_name = value

    @property
    def guid(self):
        return self._input_guid

    @property
    def is_axis(self) -> bool:
        """true if this item is setup as an axis input (linear)"""
        if self._input_id and hasattr(self._input_id, "is_axis"):
            return self._input_id.is_axis
        return self._is_axis

    @property
    def is_button(self) -> bool:
        """true if this item is setup as an button input (momentary)"""
        return not self.is_axis

    @property
    def is_valid(self) -> bool:
        if hasattr(self._input_id, "is_valid"):
            return self._input_id.is_valid
        return True

    @property
    def is_status(self) -> bool:
        if hasattr(self._input_id, "is_status"):
            return self._input_id.is_status
        return True

    @property
    def is_hat(self) -> bool:
        """true if the item is a hat"""
        return self._input_type == InputType.JoystickHat

    def getInputItem(self):
        """gets the input item for this identifier"""
        profile = gremlin.shared_state.current_profile
        if self._device_type == DeviceType.State:
            mode = gremlin.shared_state.master_mode
            device_guid = gremlin.shared_state.state_tab_guid
        else:
            mode = gremlin.shared_state.edit_mode
            device_guid = self._device_guid

        if (
            device_guid in profile.devices
            and mode in profile.devices[device_guid].modes
            and self._input_type in profile.devices[device_guid].modes[mode].config
        ):
            input_items = profile.devices[device_guid].modes[mode].config[self._input_type]
            if self._input_id in input_items:
                input_item = input_items[self._input_id]
                return input_item

        return None  # not found


def getInputIdKey(input_id):
    """gets an input id key from a given input id"""
    if input_id is not None and hasattr(input_id, "message_key"):
        return input_id.message_key if input_id.message_key is not None else input_id.guid
    return input_id


class AbstractView(QtWidgets.QWidget):
    """
    base view for widget list type objects that show one or more content items.
    hooks the model when the model changes to trigger redraw updates as needed.

    """

    # Signal emitted when a entry is selected
    item_selected = QtCore.Signal(int, bool)  # index of the item being selected and selection flag (model index, selection flag)
    item_edit = QtCore.Signal(object, int, object)  # item edit button (widget, index, model index, model data object)
    item_edit_curve = QtCore.Signal(object, int, object)  # item curve edit button (widget, model index, model data object)
    item_delete_curve = QtCore.Signal(object, int, object)  # item delete button (widget, model index, model data object)
    item_closed = QtCore.Signal(object, int, object)  # item closed button (widget, model index,  model data object)

    def __init__(
        self,
        model: AbstractCallbackModel = None,
        callback: Callable | None = None,
        parent=None,
    ):
        """Creates a new view instance.
        :param model: the model to visualize
        :param callback: an optional callback called when the model changes - this is used by the container to trigger updates when the model changes subject to begin/end model change calls - more can be added with addCallback()
        :param interaction_callback: an optional callback called when the view is interacted with (such as an action moving up or down)
        :param parent: the parent of this view widget
        """
        super().__init__(parent)
        self._id = gremlin.util.get_uuid()
        assert isinstance(model, AbstractCallbackModel), "invalid model"
        self._model = model
        self._model.addCallback(self._handle_model_changed)  # hook changes to the model when the model changes

        self._redraw_suspended_stack = 0  # non 0 = redraw is suspended
        self._redraw_pending = True  # true if a redraw is pending while redraw is disabled - set to True initially to indicate a redraw is needed
        self._redraw_force = False  # true if a redraw should be forced at next redraw
        self._has_changes = False  # true if model has changes
        self._hash_key = None  # cache for the hash key

        self._container = None
        if __debug__ and callback is not None and not callable(callback):
            raise TypeError("Callback must be callable")
        self._model_change_callbacks: list[Callable] = []
        if callback is not None:
            self._model_change_callbacks.append(callback)

        self._model_call_stack = 0  # stack to manage when the model change event is fired
        self._model_callback_cleaned = False

    def _cleanup_ui(self):
        """Unregister model callbacks before this view's Qt objects are destroyed."""
        if self._model_callback_cleaned:
            return

        self._model_callback_cleaned = True
        model = self._model
        if model is not None:
            model.removeCallback(self._handle_model_changed)
        self._model_change_callbacks.clear()
        widget_map = getattr(self, "_widget_map", None)
        if isinstance(widget_map, dict):
            widget_map.clear()
        gremlin.util.clear_widget_references(self)
        self._model = None

    def addSelectionChangeCallback(self, callback: Callable):
        """adds a callback to be called when the model changes - this is used by the container
        :param callback: the callback to add
        """
        if __debug__ and callback is not None and not callable(callback):
            raise TypeError("Callback must be callable")
        if callback not in self._model_change_callbacks:
            self._model_change_callbacks.append(callback)

    def removeSelectionChangeCallback(self, callback: Callable):
        """removes a callback from the list of callbacks to be called when the model changes - this is used by the container
        :param callback: the callback to remove
        """
        if callback in self._model_change_callbacks:
            self._model_change_callbacks.remove(callback)

    def refreshModel(self, force=False):
        """forces a refresh of the view by refreshing a model if it changed"""
        self._model.refresh(force)  # triggers an update if the model was changed

    def pushSuspended(self):
        """disable redraw on model change"""
        self._redraw_suspended_stack += 1

    def popSuspended(self, reset=False, emit=True):
        """enable redraw on model change"""
        if reset:
            self._redraw_suspended_stack = 0
        if self._redraw_suspended_stack > 0:
            self._redraw_suspended_stack -= 1
        if self._redraw_suspended_stack == 0 and self._redraw_pending:
            self._has_changes = False  # indicate any changes are handled
            self._redraw_pending = False
            self.redraw()

    def onItemChanged(self, model, index: int, new_item, old_item, operation):
        pass  # override in derived classes

    def _handle_model_changed(self, data=None, force=False):
        """Handles changes in the model."""
        if self._model_callback_cleaned:
            return

        if not gremlin.util.is_ui_thread():
            # Model callbacks can be fired from worker threads; always marshal
            # widget-related processing back to the UI thread.
            gremlin.util.InvokeUiMethod(self._handle_model_changed, data, force)
            return

        # syslog.info("model change detected")
        if not Shiboken.isValid(self):
            # widget was destroyed - self unhook
            self._model_change_callbacks.clear()
            model = self._model
            if model is not None:
                model.removeCallback(self._handle_model_changed)
            self._model_callback_cleaned = True
            self._has_changes = False
            return

        if self._model is None:
            return

        if self._has_changes:
            # we already know we have changes
            return

        if self._redraw_suspended_stack > 0:
            # redraw call is suspended - place it in pending status
            self._redraw_pending = True
            return

        # notify the callbacks if any
        for callback in tuple(self._model_change_callbacks):
            if self._model_callback_cleaned or not Shiboken.isValid(self):
                return
            callback()
            if self._model_callback_cleaned or not Shiboken.isValid(self):
                return

        if gremlin.shared_state.is_redraw_suspended():
            # no redraw allowed currently
            self._redraw_pending = True
            return

        hash_key = self._get_hash_key()
        self._has_changes = hash_key != self._hash_key

        if (force or self._has_changes) and not self._redraw_pending:
            self._has_changes = False
            self._hash_key = hash_key
            self.redraw()  # trigger a redraw pending

    def _get_hash_key(self, filter=AbstractCallbackModel.DEFAULT_FILTER):
        """key used to detect when a redraw is needed - override to include view state"""
        return self._model.hashKey(filter)

    def beginModelChange(self):
        """call this before making a change to the model to prevent multiple change events from firing"""
        self._model_call_stack += 1

    def endModelChange(self, reset: bool = False):
        """call this after making a change to the model to trigger the change event if needed"""
        if reset:
            self._model_call_stack = 0

        if self._model_call_stack > 0:
            self._model_call_stack -= 1

        if self._model_call_stack == 0 and self._model_changed:
            self._handle_model_changed()

    @property
    def id(self):
        return self._id

    @property
    def model(self):
        return self._model

    @model.setter
    def model(self, model: AbstractCallbackModel):
        if model != self._model:
            self.setModel(model)

    def setModel(self, model: AbstractCallbackModel):
        """Sets the model to display with this view.

        :param model the model to visualize
        """
        if self._model_callback_cleaned or not Shiboken.isValid(self):
            return
        if self._model is model:
            return

        assert isinstance(model, AbstractCallbackModel) if model is not None else True, "invalid model"
        old_model = self._model
        if old_model is not None:
            old_model.removeCallback(self._handle_model_changed)
        self._model = model
        self._hash_key = None  # reset last model hash
        if model is not None:
            model.addCallback(self._handle_model_changed)

    def changeModelCallback(self, change_callback: Callable):
        """Changes the model callback to the provided callable."""
        if self._model is not None:
            old_callback = getattr(self, "_handle_model_changed", None)
            if old_callback is not None:
                self._model.removeCallback(old_callback)
            if change_callback is not None:
                self._model.addCallback(change_callback)

    def clearModelCallback(self):
        """Clears the model callback."""
        if self._model is not None:
            old_callback = getattr(self, "_handle_model_changed", None)
            if old_callback is not None:
                self._model.removeCallback(old_callback)

    def modelChanged(self) -> bool:
        """true if the unrerlying model has changed - used in the context of begin/end to detect model changes if a redraw was suspended"""
        return self._has_changes

    def resetModelChanged(self):
        """Resets the model changed status."""
        self.model.resetChanges()
        self._has_changes = False

    def _select_item_ui(self, index):
        """Selects the item at the provided index

        :param index the index of the item to select
        """
        assert False, "select method not implemented in view subclass"

    def redraw(self, force: bool = False):
        """Redraws the view."""
        assert False, "Redraw method not implemented in view subclass"

    def __hash__(self):
        return hash(self._id)


class AbstractPaginatedView(AbstractView):
    """AbstractView with optional pagination - only the items of the current page should be rendered.

    Subclasses render the slice given by pageRange(). A page size of 0 disables pagination.
    """

    page_changed = QtCore.Signal(int, int)  # (page index, page count)
    PAGE_SIZE_PRESETS = (0, 8, 16, 32, 64)
    PAGE_SIZE_SETTING = "device_page_size"

    def __init__(
        self,
        model: AbstractCallbackModel = None,
        callback: Callable | None = None,
        page_size: int | None = None,
        parent=None,
    ):
        """
        :param page_size: number of items per page, 0 disables pagination
        """
        super().__init__(model=model, callback=callback, parent=parent)
        config = gremlin.config.Configuration()
        if page_size is not None:
            self._page_size = max(0, page_size)
            setattr(config, self.PAGE_SIZE_SETTING, self._page_size)
        else:
            self._page_size = getattr(config, self.PAGE_SIZE_SETTING)
        self._page_index = 0

    def _item_count(self) -> int:
        """number of visible (filtered) items in the model"""
        model = self._model
        if model is None:
            return 0
        return model.count()

    def unfilteredCount(self) -> int:
        return self._model.unfilteredCount() if self._model is not None else 0

    def _get_hash_key(self, filter=AbstractCallbackModel.DEFAULT_FILTER):
        self._clamp_page()
        return (super()._get_hash_key(filter), self._page_size, self._page_index)

    def _clamp_page(self):
        self._page_index = max(0, min(self._page_index, self.page_count - 1))

    @property
    def paginated(self) -> bool:
        return self._page_size > 0

    @property
    def page_size(self) -> int:
        return self._page_size

    @property
    def page_index(self) -> int:
        return self._page_index

    @property
    def page_count(self) -> int:
        if not self._page_size:
            return 1
        return max(1, -(-self._item_count() // self._page_size))

    def setPageSize(self, size: int):
        """sets the number of items per page, 0 disables pagination"""
        size = max(0, size)
        if size == self._page_size:
            return
        self._page_size = size
        self._page_index = 0
        self._hash_key = None
        self.redraw(force=True)
        self.page_changed.emit(self._page_index, self.page_count)
        config = gremlin.config.Configuration()
        setattr(config, self.PAGE_SIZE_SETTING, self._page_size)

    def setPage(self, index: int):
        """shows the page at the given 0 based index (clamped to the valid range)"""
        index = max(0, min(index, self.page_count - 1))
        if index == self._page_index:
            return
        self._page_index = index
        self._hash_key = None
        self.redraw(force=True)
        self.page_changed.emit(index, self.page_count)

    def nextPage(self):
        self.setPage(self._page_index + 1)

    def previousPage(self):
        self.setPage(self._page_index - 1)

    def pageOfIndex(self, index: int) -> int:
        """page containing the given model index"""
        return index // self._page_size if self._page_size else 0

    def showIndex(self, index: int):
        """switches to the page containing the given model index"""
        self.setPage(self.pageOfIndex(index))

    def pageRange(self) -> tuple[int, int]:
        """(start, end) model indices on the current page, end exclusive"""
        count = self._item_count()
        if not self._page_size:
            return (0, count)
        self._clamp_page()
        start = self._page_index * self._page_size
        return (start, min(start + self._page_size, count))


class PaginationWidget(QtWidgets.QWidget):
    """Previous/next controls with a "Page x / y" label for a PaginatedAbstractView.

    Navigation is hidden when the view has a single page or pagination is disabled.
    """

    def __init__(self, view: AbstractPaginatedView, parent=None):
        super().__init__(parent)
        assert isinstance(view, AbstractPaginatedView), "invalid view"
        self._view = view

        width = 28

        self._first_button = QIconPushButton(icon=Icons.arrowFirst(), callback=lambda: self._view.setPage(0))
        self._prev_button = QIconPushButton(icon=Icons.arrowPrevious(), callback=self._view.previousPage)
        self._next_button = QIconPushButton(icon=Icons.arrowNext(), callback=self._view.nextPage)
        self._last_button = QIconPushButton(icon=Icons.arrowLast(), callback=lambda: self._view.setPage(self._view.page_count - 1))

        self._current_size_widget = QtWidgets.QLabel("")

        self._label = QtWidgets.QLabel()
        self._label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        for button, tooltip in (
            (self._first_button, "First page"),
            (self._prev_button, "Previous page"),
            (self._next_button, "Next page"),
            (self._last_button, "Last page"),
        ):
            button.setFixedWidth(width)
            button.setToolTip(tooltip)

        self.page_size_widgets = [
            QUsedPushButton(
                str(size) if size else "Off",
                data=size,
                callback=self._handle_page_size_changed,
                tooltip=f"Paginate over {size} items"
                if size
                else "Turns pagination off (this could significantly impact UI performance and memory utilization for high count inputs)",
                interactive=False,
                size=32,
                font_size=8,
            )
            for size in view.PAGE_SIZE_PRESETS
        ]

        controls = list(self.page_size_widgets)
        self._sort_button = None
        if hasattr(view.model, "friendly_sort"):
            self._sort_button = QUsedPushButton(
                "A-Z",
                callback=self._toggle_sort,
                interactive=False,
                size=32,
                font_size=8,
                used_color=Color().blueColor(),
            )
            controls.extend(["||", self._sort_button])
        self._page_size_widget = getHContainer(controls, widget_only=True)

        pagination_widgets = [
            "||",
            self._first_button,
            self._prev_button,
            self._label,
            self._next_button,
            self._last_button,
            "||",
        ]

        self._paginator_widget = getHContainer(pagination_widgets, widget_only=True)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(getHContainer([self._page_size_widget, "||", self._paginator_widget], widget_only=True))

        view.page_changed.connect(self._handle_page_changed)
        view.model.addCallback(self._handle_model_changed)  # page count changes when items are added or removed

        self.refresh()

    def _update_page_size_widgets(self):
        for widget in self.page_size_widgets:
            if isinstance(widget, QUsedPushButton):
                widget.setUsed(widget.data == self._view.page_size)

    def _toggle_sort(self, widget):
        self.setFriendlySort(not self._view.model.friendly_sort)

    def setFriendlySort(self, enabled, *, force=False):
        view = self._view
        model = view.model
        if not force and model.friendly_sort == enabled:
            return
        selected = view.getSelectedItem()
        model.friendly_sort = enabled
        model.applySort(emit=False, filter=view.filter)
        if selected is not None:
            view.setRedrawSelectedIndex(model.indexOf(selected, filter=view.filter))
        model.trigger()
        self.refresh()

    def _handle_page_size_changed(self, widget):
        if Shiboken.isValid(self._view):
            self._view.setPageSize(widget.data)

    def _cleanup_ui(self):
        # unhook signals from the view
        if Shiboken.isValid(self._view):
            self._view.page_changed.disconnect(self._handle_page_changed)
            self._view.model.removeCallback(self._handle_model_changed)

    def _handle_page_changed(self, page_index: int, page_count: int):
        self.refresh()

    def _handle_model_changed(self, data=None, force=False):
        if Shiboken.isValid(self):
            gremlin.util.InvokeUiMethod(self.refresh)

    def refresh(self):
        """updates the label and button states from the view"""
        if not Shiboken.isValid(self) or not Shiboken.isValid(self._view):
            return
        view = self._view
        view._clamp_page()
        index = view.page_index
        count = view.page_count
        self._label.setText(f"{index + 1} / {count}")
        filtered_count = view._item_count()
        unfiltered_count = view.unfilteredCount()

        total_stub = f"Total items {filtered_count}" if filtered_count == unfiltered_count else f"Total items {filtered_count} (unfiltered: {unfiltered_count})"
        self._label.setToolTip(f"Page {index + 1} of {count}, {total_stub}")

        self._first_button.setEnabled(index > 0)
        self._prev_button.setEnabled(index > 0)
        self._next_button.setEnabled(index < count - 1)
        self._last_button.setEnabled(index < count - 1)

        visible = view.paginated and count > 1
        size_visible = count > 0
        self._page_size_widget.setVisible(size_visible)
        page_size = view.page_size
        self._current_size_widget.setText(f"({page_size})")
        self._current_size_widget.setToolTip(f"Current page size ({page_size}) {total_stub}")
        self._paginator_widget.setVisible(visible)

        if self._sort_button is not None:
            friendly = view.model.friendly_sort
            self._sort_button.setUsed(friendly)
            self._sort_button.setToolTip(
                "Sorted by friendly name (A-Z). Click for normal order." if friendly else "Normal order. Click to sort by friendly name (A-Z)."
            )
        # mark selected page size
        self._update_page_size_widgets()

    def setView(self, view: AbstractPaginatedView):
        """sets the view to manage"""
        assert isinstance(view, AbstractPaginatedView), "invalid view"
        if view != self._view:
            self._view = view
            self.refresh()


class InputJumpWidget(QtWidgets.QWidget):
    """Searchable list of every input in the view's model - picking one jumps to its page and selects it."""

    def __init__(self, view: AbstractPaginatedView, parent=None):
        super().__init__(parent)
        assert isinstance(view, AbstractPaginatedView), "invalid view"
        self._view = None
        self._signature = None

        self._combo = QtWidgets.QComboBox()
        self._combo.setEditable(True)
        self._combo.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        self._combo.lineEdit().setPlaceholderText("Jump to input...")
        self._combo.setToolTip("Type to search all inputs, pick one to jump to its page and select it")
        completer = self._combo.completer()
        completer.setFilterMode(QtCore.Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        self._combo.activated.connect(self._handle_activated)

        layout = QtWidgets.QHBoxLayout(self)
        layout.addWidget(self._combo)

        self.setView(view)

    def setView(self, view: AbstractPaginatedView):
        """sets the view to manage"""
        assert isinstance(view, AbstractPaginatedView), "invalid view"
        if view is self._view:
            return
        self._unhook()
        self._view = view
        view.model.addCallback(self._handle_model_changed)  # inputs can be added or removed
        self._signature = None
        self.refresh()

    def _unhook(self):
        view = self._view
        if view is not None and Shiboken.isValid(view) and view.model is not None:
            view.model.removeCallback(self._handle_model_changed)

    def _cleanup_ui(self):
        self._unhook()
        self._view = None

    def _handle_model_changed(self, data=None, force=False):
        if Shiboken.isValid(self):
            gremlin.util.InvokeUiMethod(self.refresh)

    def refresh(self):
        """reloads the list from the model"""
        view = self._view
        if not Shiboken.isValid(self) or view is None or not Shiboken.isValid(view) or view.model is None:
            return

        entries = []
        for index, input_item in view.model.getFilteredMap():
            name = input_item.short_display_name
            description = input_item.description
            entries.append((index, f"{name} - {description}" if description else name))

        if entries == self._signature:
            return
        self._signature = entries

        with QtCore.QSignalBlocker(self._combo):
            self._combo.clear()
            for index, text in entries:
                self._combo.addItem(text, index)
            self._combo.setCurrentIndex(-1)
            self._combo.clearEditText()

    def _handle_activated(self, position: int):
        index = self._combo.itemData(position)
        view = self._view
        if index is None or view is None or not Shiboken.isValid(view):
            return
        view.selectItemAt(index, user_selected=True)  # switches to the page holding the input
        with QtCore.QSignalBlocker(self._combo):
            self._combo.setCurrentIndex(-1)
            self._combo.clearEditText()


class InputItem(gremlin.base_classes.AbstractInputItem):
    """Represents a single input item such as a button or axis, containers and parameters/options associated with that input mapping"""

    lockedChanged = Signal(object)  # (input_item) fires when the lock state changes - passes the input item as the parameter
    tooltipChanged = QtCore.Signal()  # fires when the tooltip changes
    fieldChanged = QtCore.Signal(str, object)  # fires when a field changes (field text, self)

    def __init__(
        self,
        mode_node: str | gremlin.base_profile.ProfileModeNode,  # profile mode object (required)
        input_type: InputType,  # must be provided
        input_id=None,
        custom_name_handler: Callable | None = None,
        custom_mode_name_handler: Callable | None = None,
        custom_input_id_handler: Callable | None = None,
        override_input_type=None,
        device_guid: dinput.GUID | uuid.UUID | str = None,
        device_type: DeviceType = None,
        description: str | None = None,
        description_readonly: bool | None = None,
        mapping_description: str | None = None,
        custom_description_handler: Callable[[InputItem], str] | None = None,
        tooltip: str | None = None,
        data: object = None,
        extra_data: dict | None = None,
        editor_only: bool = False,
    ):
        """Creates a new InputItem instance.
        :param mode_node: profile mode node
        :param input_type : input type of the input item (do not use this if the input item has a callback to get that value)
        :param input_id : input id of the input item
        :param custom_name_handler: handler() returns a string, whenever the input name is needed
        :param custom_mode_name_handler: handler() returns a string, optional, to override the default mode for special inputs that use special modes
        :param custom_input_id_handler: handler() returns the input id, optional, to override the default input id handling
        :param description: optional description text
        :param description_readonly: optional flag to indicate if the description of the input can be user edited
        :param custom_description_handler: handler() returns the description text, optional, to override the default description handling
        :param tooltip: optional tooltip text
        :param data: optional arbitrary data associated with the input item
        :param extra_data: optional dictionary for additional data

        """
        import gremlin.base_profile
        import gremlin.joystick_handling
        import gremlin.shared_state

        assert isinstance(mode_node, (str, gremlin.base_profile.ProfileModeNode)), "Parent parameter must be a string or mode object, cannot be NULL"

        self._initialized = False
        self.editor_only = editor_only

        if not device_guid:
            # grab the device from the mode object
            device_guid = mode_node.parent.device_guid
            if not device_guid:
                raise ValueError("device_guid could not be derived from the mode object and must be provided")

        self._custom_input_id_handler = custom_input_id_handler  # custom handler for input id
        if self._custom_input_id_handler is not None and input_id is not None:
            raise ValueError("input_id should not be provided when a custom input id handler is set")

        if isinstance(mode_node, str):
            # convert to a mode object
            profile = gremlin.shared_state.current_profile
            assert device_guid is not None, "device_guid must be provided if mode provided as a name"
            mode_node = profile.getModeNode(device_guid, mode_node)
            assert mode_node is not None, "mode_node could not be resolved from the provided name"

        assert device_guid is not None, "invalid device guid provided"
        assert input_type is not None, "input type must be provided"

        device = gremlin.joystick_handling.getDevice(device_guid)
        if not device:
            raise ValueError(f"Device with GUID [{device_guid}] could not be found in system device list")

        super().__init__(mode_node, device_guid=device_guid, input_type=input_type)

        self.parent = mode_node  # mode object
        self.extra_data = extra_data if extra_data else {}

        self._input_item_generating_xml = False  # xml nesting level
        self._override_input_type = override_input_type  # override input type for some types that are different
        self._mapping_description = mapping_description  # mapping description for this input

        self.setInputId(input_id)

        if isinstance(mode_node, str):
            # convert to a mode object
            profile = gremlin.shared_state.current_profile
            assert device_guid is not None, "device_guid must be provided if mode provided as a name"
            mode_node = profile.getModeNode(device_guid, mode_node)

        self._data = data

        self._name = None  # device name
        self._input_name = None  # input name of the hardware (axis name if an axis)
        if custom_name_handler is not None:
            assert callable(custom_name_handler), "Name handler must be callable "
        self._input_name_handler = custom_name_handler  # custom handler
        self.always_execute = False
        self._description = ""
        self._description_readonly = False  # true if description is read/only (cannot be changed)
        if custom_mode_name_handler is not None:
            assert callable(custom_mode_name_handler), "Mode name handler must be callable "
        self._profile_mode_callback = custom_mode_name_handler  # special callback to use to get the profile mode for this item (if special)
        self._containers = ContainerModel(self, content_callback=self._handle_content_changed)  # holds the containers for this input
        self._template_model = None

        if custom_description_handler is not None:
            assert callable(custom_description_handler), "Description handler must be callable "
        self._custom_description_handler = custom_description_handler  # custom handler for description text

        self._selected = False  # true if the item is selected
        self._is_action = False  # true if the object is a sub-item for a sub-action (GateHandler for example)

        self._is_axis = False  # true if the item is an axis input
        self._is_button = False  # true if the item is a button input
        self._calibration = None  # calibration data if the item is an input axis
        self._curve_data = None  # true if the item has its input curved
        self._locked = False  # true if the input is locked (cannot make mapping changes)

        self.mapping_widget_id = None  # ID of the mapping widget for this input

        self._input_widget = None  # reference to the input widget for this input
        self._mapping_widget = None  # reference to the mapping widget for this input

        self._tooltip = tooltip
        if description is not None:
            self._description = description
        if description_readonly is not None:
            self._description_readonly = description_readonly

        # self._profile_mode = None
        self._enabled = True  # enabled flag

        self._message_key = None  # message key for this input (device_guid, input_type, input_id)

        self._custom_sort_callback = None
        self._valid_container_names_cache = None

        self._latched_input_ids = set()  # set of input ids that are latched for this input item

        if not self.editor_only:
            el = gremlin.event_handler.EventListener()
            el.profile_before_start.connect(self._profile_before_start)
            el.profile_start.connect(self._profile_start)
            el.reload_axis_state.connect(self._handle_axis_state_request)

        self._initialized = True

    def notifyContentChanged(self, extra_data: dict | None = None, force: bool = False, operation: str | None = None):
        """notifies that the content has changed"""
        self._handle_content_changed(extra_data=extra_data, force=force, operation=operation)

    def _handle_content_changed(self, extra_data: dict | None = None, force: bool = False, operation: str | None = None):
        """called when the containers or container contents change"""
        if self._initialized and not self.editor_only and not gremlin.shared_state.profile_loading:
            gremlin.event_handler.EventListener().profile_mappings_changed.emit()
        if self._input_widget:
            self._input_widget.updateActionIcons(force=True)

    def registerLatchedInput(self, input_id):
        """registers an additional latched input for this input item - this is called on profile start when the excution tree is being built"""
        if hasattr(input_id, "key"):
            input_id = input_id.key
        elif hasattr(input_id, "identifier"):
            input_id = input_id.identifier
        # if hasattr(input_id, "getKeys"):
        #     for key in input_id.getKeys():
        #         self._latched_input_ids.add(key)
        # else:
        self._latched_input_ids.add(input_id)

    def getLatchedInputIds(self):
        """returns the set of latched input ids for this input item"""
        return self._latched_input_ids

    def resetLatchedInputs(self):
        """resets latched inputs"""
        self._latched_input_ids.clear()
        self.registerLatchedInput(self.input_id)  # always register the main input id as latched

    @property
    def input_item(self):
        """returns self as the input item for older API compatibility"""
        return self

    @property
    def input_id(self) -> int:
        """returns the input id for this input item"""
        if self._custom_input_id_handler is not None:
            return self._custom_input_id_handler()

        return self._input_id

    @input_id.setter
    def input_id(self, value: int):
        """sets the input id for this input item"""
        if self._custom_input_id_handler is not None:
            raise AttributeError("Cannot set input_id when a custom input id handler is set")
        self._input_id = value

    def getCurrentMode(self) -> str:
        """gets the current profile mode for this input item"""
        return gremlin.shared_state.current_mode if self._profile_mode_callback is None else self._profile_mode_callback()

    def setInputWidget(self, widget: InputItemWidget):
        self._input_widget = widget

    def getInputWidget(self) -> InputItemWidget:
        return self._input_widget

    def setMappingWidget(self, widget: InputItemMappingWidget):
        self._mapping_widget = widget

    def getMappingWidget(self) -> InputItemMappingWidget:
        return self._mapping_widget

    def setTooltip(self, tooltip: str):
        if tooltip != self._tooltip:
            self._tooltip = tooltip
            self.tooltipChanged.emit()

    @property
    def tooltip(self) -> str:
        """tooltip"""
        return self._tooltip

    def setContainers(self, containers: containerModel):
        """sets the container model for this input item"""
        self._containers = containers

    def setSortCallback(self, callback: Callable):
        """sets an optional callback to get the sort key for this item"""
        assert isinstance(callback, Callable) if callback is not None else True, "invalid callback"
        self._custom_sort_callback = callback

    def setInputNameHandler(self, callback: Callable):
        """sets the input name handler (optional)"""
        if callback is not None:
            assert callable(callback), "Callback must be a callable method"
        self._input_name_handler = callback

    def setProfileModeHandler(self, callback: Callable):
        if callback is not None:
            assert callable(callback), "Callback must be a callable method"
        self._profile_mode_callback = callback

    @property
    def containerModel(self) -> ContainerModel:
        """the container data for this input"""
        return self.containers

    @property
    def is_action(self) -> bool:
        return self._is_action

    @is_action.setter
    def is_action(self, value: bool):
        self._is_action = value

    def _handle_axis_state_request(self):
        """request to reload axis state with this input item"""
        if gremlin.shared_state.profile_loading:
            return
        # Signal connections can outlive the profile that created this item.
        # Never restore an old profile's axes or curves into the current state.
        if self.parent is None or self.parent.profile is not gremlin.shared_state.current_profile:
            return
        if self._is_axis:
            astate = gremlin.event_handler.AxisState()
            astate.registerAxisInputItem(self)

    def toExtraData(self, extra_data=None) -> dict:
        """creates or adds properties of the input to create an extra data item"""
        if extra_data is None:
            extra_data = {}

        extra_data["device_guid"] = self.device_guid
        extra_data["device_type"] = self.device_type
        extra_data["input_id"] = self.input_id
        extra_data["mode"] = self.profile_mode

        return extra_data

    def setProfileModeCallback(self, callback):
        """sets an override callback to change profile mode return value for special cases"""
        self._profile_mode_callback = callback

    @property
    def profile_mode(self) -> str:
        """gets the mode object"""
        return self.parent.name

    @property
    def locked(self) -> bool:
        return self._locked

    @locked.setter
    def locked(self, value: bool):

        if self._locked != value:
            # changed in m76T102 by request - allow locking of any input regardless of mapping
            #     if value and not self.containers:
            #         return # cannot lock an input that has no mappings
            self._locked = value
            self.lockedChanged.emit(self)

    @property
    def message_key(self):
        """unique key for this input item, can be overriden in derived classes"""
        # joystick inputs only - returns id of axis or button
        # if self._input_id is not None and hasattr(self._input_id, "message_key"):
        #     return self._input_id.message_key
        if self._message_key is not None:
            return self._message_key
        return self._input_id

    def callbackKey(self):
        """callback key unique to the input type, input id"""
        return (self._device_guid, self._input_type, self.input_id)

    @property
    def sortKey(self):
        """gets the sorting key for the particular input"""
        if self._custom_sort_callback:
            return self._custom_sort_callback(self)
        else:
            match self.input_type:
                case InputType.JoystickAxis:
                    key = (1, self.input_id)
                case InputType.JoystickButton:
                    key = (2, self.input_id)
                case InputType.JoystickHat:
                    key = (3, self.input_id)
                # case InputType.OpenSoundControl:
                #     key = (4, self.input_id)
                # case InputType.ModeControl:
                #     key = (5, self.input_id)
                # case InputType.State:
                #     key = (6, self.input_id)
                # case InputType.Key:
                #     key = (7, self.input_id)
                case _:
                    key = (10, self.message_key)
        return key

    @property
    def hasActions(self) -> bool:
        """true if the input item has at least one action"""
        containers = self.containers
        if not containers:
            return False
        for container in containers:
            if getattr(container, "catalog_only", False):
                return True
            action_sets = container.action_sets
            if not action_sets:
                continue
            for action_set in action_sets:
                if action_set:
                    return True
        return False

    @property
    def hasContainers(self) -> bool:
        """true if the input item has at least one container"""
        return len(self._containers) > 0

    @property
    def hasCalibration(self):
        """for axis input devices, returns True if the device has an active calibration"""
        if not self._calibration:
            import gremlin.ui.axis_calibration

            cm = gremlin.ui.axis_calibration.CalibrationManager()
            calibration = cm.getCalibration(self._device_guid, self._input_id)
            self._calibration = calibration

        return self._calibration is not None and self._calibration.hasData

    @property
    def calibration(self):
        """for axis input devices, returns the calibration data"""
        return self._calibration

    @QtCore.Slot()
    def _refresh_icons(self):
        """called when the UI wants to refresh input icons"""

    @QtCore.Slot()
    def _profile_start(self):
        # enable the input at profile start
        self._enabled = True

    def _profile_before_start(self):
        self.resetLatchedInputs()  # reset the list of latched inputs whenever the profile starts so old latches don't persist across profile runs

    @property
    def mapping_description(self) -> str:
        return self._mapping_description

    @mapping_description.setter
    def mapping_description(self, value: str):
        if value != self._mapping_description:
            self._mapping_description = value
            self.fieldChanged.emit("mapping description", self)

    @property
    def description(self):
        if self._custom_description_handler is not None:
            return self._custom_description_handler(self)
        # see if there is a container
        if self._description is None and self.containers:
            for container in self.containers:
                if container.action_sets:
                    action_list = container.action_sets[0]
                    if action_list:
                        action = action_list[0]
                        if hasattr(action, "display_name"):
                            return action.display_name()

        return self._description

    @description.setter
    def description(self, value):
        if not self._description_readonly and value != self._description:
            self._description = value
            self.fieldChanged.emit("description", self)

    @property
    def descriptionReadOnly(self) -> bool:
        """true if description is readonly"""
        return self._description_readonly

    @descriptionReadOnly.setter
    def descriptionReadOnly(self, value: bool):
        self._description_readonly = value

    @property
    def input_name(self) -> str:
        """input name as computed based on device, type and input id"""
        if self._input_name_handler is not None:
            input_name = self._input_name_handler(self)
            if self._input_name != input_name:
                self._input_name = input_name
                self.fieldChanged.emit("input_name", self)
            return input_name
        if not self.editor_only and self._input_type in (InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat) and self.input_id:
            device = gremlin.joystick_handling.getDevice(self.device_guid)
            if self._input_type == InputType.JoystickHat and device:
                return device.get_hat_input_name(self.input_id)
            if self._input_type == InputType.JoystickButton and device and device.hat_button_position(self.input_id) is not None:
                return device.get_button_name(self.input_id)
            if device_profiles.model(device):
                if self._input_type == InputType.JoystickAxis:
                    return device.get_axis_name(self.input_id)
                return device.get_button_name(self.input_id)
        return self._input_name

    @property
    def selected(self) -> bool:
        """true if the item is selected"""
        return self._selected

    @selected.setter
    def selected(self, value: bool):
        if self._selected != value:
            self._selected = value
            self.fieldChanged.emit("selected", self)

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool):
        if value != self.enabled:
            self._enabled = value
            self.fieldChanged.emit("enabled", self)
            el = gremlin.event_handler.EventListener()
            el.input_enabled_changed.emit(self)

    @property
    def is_action(self) -> bool:
        """true if the item is action"""
        return self._is_action

    @is_action.setter
    def is_action(self, value: bool):
        self._is_action = value

    @property
    def is_axis(self) -> bool:
        """true if this item is setup as an axis input (linear)"""
        # States are boolean and can be their own input ID. Delegating would re-enter this property.
        if self._input_type == InputType.State:
            return False
        if self._input_id and hasattr(self._input_id, "is_axis"):
            return self._input_id.is_axis
        return self._is_axis or self._input_type == InputType.JoystickAxis

    @is_axis.setter
    def is_axis(self, value: bool):
        if self._is_axis != value:
            self._is_axis = value
            self.fieldChanged.emit("is_axis", self)
            self.fieldChanged.emit("is_button", self)

    @property
    def is_button(self) -> bool:
        """true if this item is setup as an axis input (momentary)"""
        return not self.is_axis

    def remove_container(self, container):

        if getattr(container, "catalog_only", False):
            container.release_children()
        if container not in self._containers:
            id = container.id
            for c in self._containers:
                if c.id == id:
                    el = gremlin.event_handler.EventListener()
                    el.container_delete.emit(self, c)
                    self._containers.remove(c)
                    break
            return

        # notify every action in the container it's being removed in case some update needs to happen
        for action_set in container.action_sets:
            for action in action_set:
                if hasattr(action, "actionDeleted"):
                    action.actionDeleted()

        el = gremlin.event_handler.EventListener()
        el.container_delete.emit(self, container)
        self._containers.remove(container)

        # tell the UI about the change
        # el.mapping_changed.emit(self)

        if not len(self._containers):
            # only fire the update is the container list is empty
            el.input_used_changed.emit(self._device_guid, self._input_type, self._input_id, False)

    def get_containers(self):
        return self._containers

    @property
    def templateModel(self):
        """Linked template entries in the mapping's container order."""
        from container_plugins.template_reference import TemplateReferenceModel

        if self._template_model is None:
            self._template_model = TemplateReferenceModel(self)
        return self._template_model

    @property
    def containers(self) -> ContainerModel:
        """containers defined for this input"""
        return self._containers

        if self._initialized:
            self._update_input()

    def setInputType(self, value: InputType):
        """Sets the input type and invalidates the container cache."""
        super().setInputType(value)
        self._valid_container_names_cache = None

    def getInputType(self):
        """gets the input type or the override input type"""
        if hasattr(self._input_id, "getOverrideInputType"):
            override_input_type = self._input_id.getOverrideInputType()
        else:
            override_input_type = self.getOverrideInputType()
        return override_input_type

    def getRawInputType(self):
        """gets the input type or the override input type"""
        return self.input_type

    def setOverrideInputType(self, input_type):
        """sets the override input type"""
        self._override_input_type = input_type
        self._valid_container_names_cache = None
        self._update_input()

    def getOverrideInputType(self):
        """gets the override input type - which defaults to the regular input type if no override is set"""
        if self._override_input_type:
            return self._override_input_type
        if self._input_type == InputType.StarCitizen:
            return InputType.JoystickButton
        return self._input_type

    @property
    def device_guid(self):
        return self._device_guid

    @property
    def identifier(self):
        return self.input_id

    @device_guid.setter
    def device_guid(self, value: dinput.GUID | uuid.UUID | str = None):
        assert value is not None, "value must be provided"
        if gremlin.util.compare_guid(self._device_guid, value):
            device = gremlin.joystick_handling.getDevice(value)
            assert device is not None, f"device not found for device GUID: [{value}]"
            self._device_guid = device.device_guid  # hardware input ID
            self._device_id = device.device_id  # hardware input ID as a string
            self._device_name = device.name
            self._device_type = device.device_type
            self._update_input()

    @property
    def device_id(self):
        return self._device_id

    @property
    def device_type(self):
        return self._device_type

    @property
    def device(self) -> DeviceSummary:
        return gremlin.joystick_handling.getDevice(self._device_guid)

    @property
    def device_name(self):
        return self._device_name

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value

    @property
    def curve_data(self) -> gremlin.curve_handler.AxisCurveData:
        """axis curve data"""
        return self._curve_data

    @curve_data.setter
    def curve_data(self, value: gremlin.curve_handler.AxisCurveData):
        """axis curve data"""
        self._curve_data = value
        self._update_input()

    @property
    def is_curve(self) -> bool:
        """true if the input is curved"""
        return self._curve_data is not None

    def hasAction(self, action_name: str) -> bool:
        """true if the specified action type is found in the containers"""
        plugins = ActionPlugins()
        action_type = plugins.get_class(action_name)
        if action_type is not None:
            container: AbstractContainer
            for container in self._containers:
                for action_set in container.action_sets:
                    action: gremlin.base_profile.AbstractAction
                    if action_set:
                        for action in action_set:
                            if isinstance(action, action_type):
                                return True
        return False

    def hasConditions(self):
        """true if the input item has conditions defined"""
        tracker = ConditionTracker()
        count = tracker.getInputItemConditionCount(self, self.profile_mode)  # gremlin.shared_state.current_mode)
        return count > 0

    def getConditions(self):
        """gets a list of conditions for this input"""
        tracker = ConditionTracker()
        return tracker.getInputItemConditions(self, self.profile_mode)  # gremlin.shared_state.current_mode)

    def get_valid_container_list(self):
        """Returns a list of valid containers for this input"""
        if self._valid_container_names_cache is not None:
            return list(self._valid_container_names_cache)

        container_list = []
        override_type = self.getOverrideInputType()
        input_type = override_type if self.is_action else self.input_type
        is_axis = override_type == InputType.JoystickAxis if self.is_action else self.is_axis
        for entry in gremlin.plugin_manager.ContainerPlugins().repository.values():
            if getattr(entry, "catalog_only", False):
                continue
            if not entry.input_types or input_type in entry.input_types or override_type in entry.input_types:
                if entry.axis_only and not is_axis:
                    continue
                container_list.append(entry.name)

        self._valid_container_names_cache = tuple(sorted(container_list))
        return list(self._valid_container_names_cache)

    def _update_input(self):
        """updates input name and registers an axis input if needed"""
        from gremlin.keyboard import key_from_code

        input_id = self.input_id
        input_type = self.input_type
        if self.editor_only:
            self._is_axis = self.getOverrideInputType() == InputType.JoystickAxis
            self._is_button = not self._is_axis
            self._input_name = "Linear template" if self._is_axis else "Momentary template"
            return
        if input_id is not None and self._device_guid is not None:
            match input_type:
                case InputType.JoystickAxis:
                    self.is_axis = True  # indicate we are an axis
                    self._is_button = False

                    # update the registration in case the input type changed
                    sdata = gremlin.event_handler.AxisState()
                    sdata.registerAxisInputItem(self)

                    info = gremlin.joystick_handling.getDevice(self._device_guid)
                    if info:
                        self._input_name = info.get_axis_name(input_id)
                    else:
                        self._input_name = f"Axis {input_id}"

                    el = gremlin.event_handler.EventListener()
                    el.update_input_icons.emit()
                case InputType.JoystickButton:
                    self.is_axis = False
                    self._input_name = f"Button {input_id}"
                    self._is_button = True
                case InputType.StarCitizen:
                    self.is_axis = False
                    device = gremlin.joystick_handling.getDevice(self._device_guid)
                    self._input_name = device.get_button_name(input_id) if device else f"Star Citizen {input_id}"
                    self._is_button = True
                case InputType.JoystickHat:
                    self.is_axis = False
                    self._input_name = f"Hat {input_id}"
                    self._is_button = True

                case InputType.Keyboard | InputType.KeyboardLatched:
                    if isinstance(input_id, gremlin.keyboard.Key):
                        self._input_name = key_from_code(input_id.scan_code, input_id.is_extended).name
                    elif isinstance(input_id, gremlin.ui.keyboard_device.KeyboardInputItem):
                        self._input_name = input_id.display_name
                    else:
                        try:
                            self._input_name = key_from_code(input_id[0], input_id[1]).name
                        except Exception as err:
                            msg = f"Unable to parse type: {type(input_id).__name__}"
                            self._input_name(msg)
                            syslog.error(f"Unable to parse: {msg}")
                            syslog.error(f"{err}\n{traceback.format_exc()}")
                case InputType.ModeControl:
                    self._input_name = f"Mode [{gremlin.shared_state.edit_mode}] {'enter' if self._input_id == 0 else 'exit'} actions"
                case InputType.OpenSoundControl:
                    self._is_axis = self.input_id.is_axis
                    self._is_button = self.input_id.is_button
                case InputType.OctaviIfr1:
                    self._is_axis = False
                    self._is_button = True

        else:
            self._input_name = f"{InputType.to_string(self._input_type).capitalize()} {input_id}"

    def from_xml(
        self, node: etree._Element, data, extra_data: dict | None = None, skip_root=False, *, defer_containers=False, input_type_name: str | None = None
    ):
        """Parses an InputItem node.

        :param node: xml element node to parse
        :param data: data object (context sensitive)
        :param extra_data: map object (context sensitive)
        :param skip_root: true if the child node should be processed only for containers (subclass dependent)
        :param defer_containers: load input metadata now and read the containers later
        :param input_type_name: input type stored separately from the element name
        """

        # assert data is not None, "InputItem must be provided"
        import gremlin.ui.keyboard_device
        import gremlin.ui.octavi_device
        import gremlin.ui.state_device

        extra_data = dict(extra_data or {})
        if extra_data and "input_type" in extra_data:
            self.setInputType(extra_data["input_type"])
        else:
            input_type_name = node.tag if input_type_name is None else input_type_name
            try:
                self.setInputType(InputType.to_enum(input_type_name))
            except Exception:
                syslog.error(f"XML: unknown input type: [{input_type_name}]")

        # ensure this is an input item
        valid = False
        parent = node.getparent()
        while parent is not None:
            if parent.tag in ("mode", "gate", "states", "voices"):
                valid = True
                break
            parent = parent.getparent()

        if not valid:
            # not a node we should process
            return

        if not skip_root:  # skip header processing if set
            # handle old description field vs new mapping description field in m77T85

            if "description" in node.attrib:
                description = html.unescape(safe_read(node, "description", str, ""))
                self._mapping_description = description
                self._description = description

            if "mapping-description" in node.attrib:
                self._mapping_description = html.unescape(safe_read(node, "mapping-description", str, ""))

            self.always_execute = read_bool(node, "always-execute", False)

            if "locked" in node.attrib:
                self._locked = safe_read(node, "locked", bool, False)
            else:
                self._locked = False

            match self.input_type:
                case InputType.JoystickAxis:
                    # Resolve the axis before attaching its curve calibration.
                    if "id" in node.attrib:
                        str_id = node.get("id")
                        if not str_id.isnumeric():
                            self.input_id = gremlin.base_classes.SpecialInputItem(str_id)
                        else:
                            self.input_id = safe_read(node, "id", int, 0)
                    elif "input_id" in node.attrib:
                        self.input_id = safe_read(node, "input_id", int, 0)
                    # check for curve data
                    for child in node:
                        if _is_curve_tag(child.tag):
                            self.curve_data = gremlin.curve_handler.AxisCurveData()
                            self.curve_data._parse_xml(child)
                            self.curve_data.calibration = gremlin.ui.axis_calibration.CalibrationManager().getCalibration(self.device_guid, self.input_id)
                            break
                    self.is_axis = True

                case InputType.JoystickButton | InputType.JoystickHat | InputType.StarCitizen:
                    if "id" in node.attrib:
                        str_id = node.get("id")
                        if not str_id.isnumeric():
                            self.input_id = 1  # gremlin.base_classes.SpecialInputItem(str_id)
                        else:
                            self.input_id = safe_read(node, "id", int, 0)
                case InputType.OctaviIfr1:
                    if "id" in node.attrib:
                        button = safe_read(node, "id", int, 0)
                        self.input_id = gremlin.ui.octavi_device.OctaviButton(button)

        if not defer_containers:
            self._load_containers_from_xml(node, extra_data)

    def _load_containers_from_xml(self, node, extra_data=None):
        """Load container mappings after their referenced inputs are available."""
        extra_data = dict(extra_data or {})
        container_plugins = ContainerPlugins()
        container_tag_map = container_plugins.tag_map
        self._containers.pushSuspend()  # stop updates
        self._containers.clear()  # remove any prior data
        container_nodes = node.xpath("./container")
        extra_data["input_item"] = self
        for child in container_nodes:
            if child.tag in ("latched", "input", "keylatched") or _is_curve_tag(child.tag):
                # ignore extra data
                continue
            if "type" not in child.attrib:
                # could be a blank container
                action_set_nodes = child.xpath("./action-set")
                if action_set_nodes:
                    # this is an error
                    syslog.error(f"XML {child.tag} is missing container 'type' attribute.  Offending line [{child.sourceline}]")
                continue
            container_type = child.get("type")

            if container_type not in container_tag_map:
                syslog.warning(f"Unknown container type used: {container_type}")
                continue
            entry = container_tag_map[container_type](self, extra_data=extra_data)
            mode_object = gremlin.base_profile.get_mode_object(node, extra_data)
            if mode_object:
                extra_data["mode_object"] = mode_object
            extra_data["input_item"] = self
            entry.from_xml(child, self, extra_data)
            # verify the entry has data
            self._containers.add(entry)

            if hasattr(entry, "action_model"):
                entry.action_model = self.containers
            container_plugins.set_container_data(self, entry)

        self._containers.popSuspend()  # allow updates
        self._containers.setContentCallback(self._handle_content_changed)
        self._handle_content_changed()

    def is_valid_for_save(self) -> bool:
        """true if the item has something to save to a profile"""
        if self.input_type in (InputType.Keyboard, InputType.KeyboardLatched):
            # if isinstance(self.input_id, Key):
            #     # has a key definition, save
            return True
        elif self.input_type in (InputType.Midi, InputType.OpenSoundControl):
            return True
        elif hasattr(self.input_id, "to_xml"):
            # has a custom input that returns an XML node
            return True

        # has no containers, no description and execute flag is True (default)
        return not (not self._containers and not self._description and not self.always_execute)

    def to_xml(self, parent_node=None):
        """Generates a XML node representing this object's data.

        :return XML node representing this object
        """

        if self._input_item_generating_xml:
            syslog.error("INPUT ITEM XML: recursion detected")
        try:
            self._input_item_generating_xml = True

            if parent_node is None:
                node = etree.Element(InputType.to_string(self.input_type))

                container_node = node  # default container node to the input node
                node.set("id", safe_format(self.input_id, int))
            else:
                node = parent_node
                container_node = node

            if self.curve_data is not None:
                curve_node = self.curve_data._generate_xml()
                node.append(curve_node)

            if self.always_execute:
                node.set("always-execute", "True")

            if self._mapping_description:
                node.set("mapping-description", html.escape(self._mapping_description))

            if self._description:
                node.set("description", html.escape(self._description))

            # lock state
            if self._locked:
                # only save if the flag is set
                node.set("locked", safe_format(self._locked, bool))

            for entry in self.containers:
                # write the containers
                child = entry.to_xml()
                if child is not None:
                    container_node.append(child)

            return node
        finally:
            self._input_item_generating_xml = False

    def get_device_type(self):
        """Returns the DeviceType of this input item.

        :return DeviceType of this entry
        """
        return self._device_type

    def get_input_type(self):
        """Returns the type of this input.

        :return Type of this input
        """
        if hasattr(self, "getOverrideInputType"):
            return self.getOverrideInputType()
        return self.input_type

    @property
    def display_name(self):
        return self.getDisplayName()

    @property
    def short_display_name(self):
        return self.getDisplayName(include_device_name=False)

    def getDisplayName(self, include_device_name: bool = True):
        """gets a display name for this input"""
        device = gremlin.joystick_handling.getDevice(self.device_guid)
        if device:
            device_name = device_profiles.device_label(device) if include_device_name else device.name
        else:
            device_name = "Unknown Device"

        match self._input_type:
            case InputType.JoystickAxis:
                device = gremlin.joystick_handling.getDevice(self.device_guid)
                if not device:
                    stub = f"(Unknown device) Axis [{self._input_id}]"
                    syslog.error(
                        f"INTERNAL ERROR: Unable to retrieve device axis name for device: {self.device_guid}  axis [{self._input_id}] - the device is not found in the current device list"
                    )
                else:
                    stub = f"{device.get_axis_name(self._input_id)}"
            case InputType.JoystickButton | InputType.StarCitizen:
                stub = device.get_button_name(self._input_id) if device else f"Button {self._input_id}"
            case InputType.JoystickHat:
                stub = device.get_hat_input_name(self._input_id) if device else f"Hat {self._input_id}"
            case InputType.Keyboard | InputType.KeyboardLatched:
                stub = f"Key {self._display_name or self.input_name or ''}".rstrip()
            case InputType.OpenSoundControl:
                stub = f"OSC {self._display_name or self.input_name or ''}".rstrip()
            case InputType.Midi:
                stub = f"Midi {self._display_name or self.input_name or ''}".rstrip()
            case InputType.ModeControl:
                stub = f"{gremlin.ui.mode_device.ModeInputModeType.to_display_name(self._input_id)}"
            case InputType.State:
                stub = f"State: {self._input_id}"
            case InputType.OctaviIfr1:
                stub = f"IFR1: {self._input_id.name}"
            case InputType.ModeControl:
                stub = f"ModeControl: {self._input_id}"
            case InputType.Voice:
                stub = "Voice: "
            case _:
                stub = f"[unknown input type: {self._input_type}]"

        if include_device_name:
            return f"{device_name}: {stub}"
        return stub

    def save_container_to_template(self, fname: str):
        """Save this input's mappings without replacing a good file on failure."""
        if not fname:
            return False
        try:
            return gremlin.plugin_manager.ContainerPlugins().save_template(fname, self.containers)
        except Exception:
            syslog.exception("Error writing template to: [%s]", fname)
            return False

    def load_container_from_template(self, fname, extra_data=None):
        """Append validated template mappings and notify model observers once."""
        if not fname:
            return []
        try:
            plugin_manager = gremlin.plugin_manager.ContainerPlugins()
            containers = plugin_manager.load_template(fname, self, extra_data)
        except Exception:
            syslog.exception("Error loading template: [%s]", fname)
            return []
        self.containers.pushSuspend()
        try:
            for container in containers:
                plugin_manager.set_container_data(self, container)
                self.containers.addContainer(container)
        finally:
            self.containers.popSuspend(emit=True)
        return containers

    def generateGuids(self):
        """generate a set of new GUIDs for mapped items"""
        for container in self.containers:
            container.generateGuids()

    @property
    def debug_name(self):
        """debug string for this item"""
        mode = self.profile_mode
        if mode == gremlin.shared_state.master_mode:
            mode = gremlin.shared_state.master_mode_name

        return f"InputItem: device: [{self.device_name}] input: [{self.display_name}] mode: [{mode}]"

    def __eq__(self, other):
        """true if the input item are the same object"""
        if other is None:
            return False
        if not isinstance(other, InputItem):
            return False
        return self.id == other.id

    def __hash__(self):
        """make hashable"""
        return super().__hash__()


class InputItemMessage(InputItem):
    """represents a message associated with an input item"""

    message_key_changed = Signal(str)  # fires when message key changes (message_key)

    def __init__(
        self,
        mode_node: str | gremlin.base_profile.ProfileModeNode,  # str or profile mode object
        input_type: InputType,  # must be provided
        input_id: str | None = None,
        custom_name_handler: Callable | None = None,
        custom_mode_name_handler: Callable | None = None,
        override_input_type: Callable | None = None,
        custom_input_id_handler: Callable | None = None,
        device_guid: dinput.GUID | uuid.UUID | str = None,
        description: str | None = None,
        description_readonly: bool | None = None,
        tooltip: str | None = None,
        on_message_key_changed: Callable | None = None,  # callback when the message key is changed (old_key, new_key)
    ):
        """Creates a new InputItem instance.
        :param mode_node: profile mode node
        :param input_type : input type of the input item
        :param input_id : input id of the input item
        :param custom_name_handler: handler() returns a string, whenever the input name is needed
        :param custom_mode_name_handler: handler() returns a string, optional, to override the default mode for special inputs that use special modes
        :param description: optional description text
        :param description_readonly: optional flag to indicate if the description of the input can be user edited
        :param tooltip: optional tooltip text

        """
        super().__init__(
            mode_node=mode_node,
            input_type=input_type,
            input_id=input_id,
            custom_name_handler=custom_name_handler,
            custom_mode_name_handler=custom_mode_name_handler,
            override_input_type=override_input_type,
            device_guid=device_guid,
            description=description,
            description_readonly=description_readonly,
            tooltip=tooltip,
            custom_input_id_handler=custom_input_id_handler,
        )

        self._message = None
        self._message_key: str = None
        self._title_name = "MIDI (not configured)"
        self._display_name = None
        self._display_tooltip = "Input configuration not set"
        self._on_message_key_changed = on_message_key_changed

        current_mode = gremlin.shared_state.current_mode
        tracker = DeviceWidgetTracker()
        tracker.registerWidget(
            self,
            self._device_guid,
            current_mode,
            self._input_type,
            self.message_key,
            self._guid,
        )

    @property
    def message(self):
        return self._message

    @message.setter
    def message(self, value):
        self._message = value
        self._update()

    @property
    def message_key(self) -> str:
        return self._message_key if self._message_key else self._guid  # get a unique key

    def setMessageKey(self, message_key: str):
        """registers a new message key for this MIDI input item"""
        if message_key and message_key != self._message_key:
            current_mode = gremlin.shared_state.current_mode
            tracker = DeviceWidgetTracker()

            if self._on_message_key_changed:
                # uregister the old
                tracker.unregisterWidget(
                    self._device_guid,
                    current_mode,
                    self._input_type,
                    self._message_key,
                    self._guid,
                )

                self._on_message_key_changed(self._message_key, message_key)

                tracker.registerWidget(
                    self,
                    self._device_guid,
                    current_mode,
                    self._input_type,
                    self._message_key,
                    self._guid,
                )

            self.message_key_changed.emit(self._message_key)

    @abstractmethod
    def _update(self):

        pass


# class InputItemLayoutItem(QtWidgets.QLayoutItem):
#     def __init__(self, size: int):
#         super().__init__()
#         self._size = size
#         self._rect = QtCore.QRect()

#     def setGeometry(self, rect: QtCore.QRect):
#         # Center a strict square box inside whatever space the layout allocates
#         self._rect = rect

#     def geometry(self) -> QtCore.QRect:
#         return self._rect

#     def sizeHint(self) -> QtCore.QSize:
#         return QtCore.QSize(self._size, self._size)

#     def minimumSize(self) -> QtCore.QSize:
#         return QtCore.QSize(10, 10)

#     def maximumSize(self) -> QtCore.QSize:
#         return QtCore.QSize(self._size, self._size)


#     def isEmpty(self) -> bool:
#         return False
class InputItemContentLayout(QtWidgets.QLayout):
    """custom layout for input item widgets"""

    def __init__(self, widgets: dict | None = None, parent=None):
        super().__init__(parent)
        self._description_widget = None
        self._repeater_widget = None
        self._action_icons_widget = None
        self._status_widget = None
        self._items = {}
        self._index_map = {}
        self._computed_height = 0
        self._parent = parent
        self._next_index = 0

        if widgets:
            self.addWidgets(widgets)

    def addWidget(self, widget, key: str | None = None):
        widget._layout_key = key
        super().addWidget(widget)

    def addItem(self, item: QtWidgets.QLayoutItem):
        key = item.widget()._layout_key if hasattr(item.widget(), "_layout_key") else None
        if key is None:
            key = str(len(self._items))
        index = self._next_index
        self._items[key] = index
        self._index_map[index] = item
        self._next_index += 1

    def addWidgets(self, widgets: dict):
        for key, item in widgets.items():
            self.addWidget(item, key)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._index_map.get(index, None)

    def takeAt(self, index):
        return self._index_map.pop(index, None)

    def setGeometry(self, rect: QtCore.QRect):
        super().setGeometry(rect)

        spacing = self.spacing()

        margin = self.contentsMargins()

        x = rect.x()
        y = rect.y()

        x += margin.left()
        y += margin.top()

        for index, item in self._index_map.items():
            key = self._items[index]
            widget = item.widget()
            hint = widget.sizeHint()
            w = hint.width()
            h = hint.height()
            if w and h:
                # item has a size
                syslog.info(f"placing item [{key}] at x: {x}, y: {y}, w: {w}, h: {h}")
                item.setGeometry(QtCore.QRect(x, y, w, h))
                y += h + spacing  # add spacing

        self._computed_height = y + margin.bottom()

        return self._computed_height

    def sizeHint(self) -> QtCore.QSize:
        """Computes the ideal bounding footprint of the layout."""
        width = 230
        height = self._computed_height
        return QtCore.QSize(width, height)

    def minimumSize(self) -> QtCore.QSize:
        """Prevents layout from crushing down to zero space."""
        return self.sizeHint()


class InputItemWidget(QBoxFrame):
    """holds the input widget (left side of the interface) for available inputs that get mapped.

    this widget is used to represent an input mapping.  There are multiple variants of this for joysticks, vjoy (as input), keyboard, OSC and MIDI.

    Some of those use custom widget rendering based on their types.

    This event can be used to display input item specific customization
    widgets. This button also shows icons of the associated actions.
    """

    # signal when button's close button is pressed
    closed = Signal(InputIdentifier)

    # signal when button's edit button is pressed
    edit = Signal(InputIdentifier)

    # signal when the edit curve button is pressed
    edit_curve = Signal(InputIdentifier)

    # signal when the clear curve button is pressed
    delete_curve = Signal(InputIdentifier)

    # signal input value changed
    input_value_changed = Signal(InputIdentifier, float)

    def __init__(
        self,
        input_item: InputItem,
        populate_ui_callback: Callable | None = None,
        populate_name_callback: Callable | None = None,
        selection_changed_callback: Callable | None = None,
        mapping_changed_callback: Callable | None = None,
        confirm_delete_callback: Callable | None = None,
        title_callback: Callable | None = None,
        description_callback: Callable | None = None,
        get_state_callback: Callable | None = None,
        delete_callback: Callable | None = None,
        config_external=False,
        model_index: int = -1,
        data=None,
        parent=None,
    ):
        """builds the widget
        :param input_item: The input item associated with this widget
        :param model_index: The index of the widget in the list view
        :param parent: Optional parent widget
        :param populate_ui_callback: Optional callback to populate the UI
        :param populate_name_callback: Optional callback to populate the name
        :param selection_changed_callback: Optional callback for selection changes
        :param mapping_changed_callback: Optional callback for mapping changes
        :param confirm_delete_callback: Optional callback for confirming deletion
        :param title_callback: Optional callback to get the title of the input item
        :param description_callback: Optional callback to get the description of the input (text)
        :param get_state_callback: Optional callback to get the current state of the input
        :param delete_callback: Optional callback for delete action
        :param config_external: True if the widget is configured externally
        :param data: Optional additional data

        """

        super().__init__(parent)

        self.parent = parent

        self._container_id_widget = None  # holds the ID widget (set later)

        self.widget_width = None  # actual width in pixels
        self.widget_height = None  # actual height in pixels
        self._interact_enabled = True  # true if can be interacted with
        self._icons_dirty = True  # true if the icons need to be updated

        self._ui_loaded = False
        self.data = data
        self._selected = False
        self._confirm_delete_callback = confirm_delete_callback
        self._delete_callback = delete_callback
        self.setContentsMargins(0, 0, 0, 0)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)

        self._debug_layout = False

        assert isinstance(input_item, InputItem), "invalid input item"

        self._input_item = None
        self._input_type = None
        self._device_guid = None
        self._input_id = None
        self._index = model_index  # index of the widget in the listview
        self.setInputItem(input_item)

        if hasattr(self._input_id, "input_mode_changed"):
            # hook identifiers that can change mode from axis to button or vice versa so the repeaters match - example OSC or MIDI
            self._input_id.input_mode_changed.connect(self._update_repeater)

        self._multi_row = populate_ui_callback is not None
        self.populate_ui = populate_ui_callback  # get custom content callback
        self.populate_name = populate_name_callback  # get name callback

        self._config_external = config_external  # true if the widget is a custom widget configured externally
        self._mapping_changed_callbacks = []
        if mapping_changed_callback:
            self._mapping_changed_callbacks.append(mapping_changed_callback)  # callback to use when a specific widget index must be updated

        self._get_state_callback = get_state_callback  # store the callback to get the current state of the input

        self._selection_change_callbacks = []
        if selection_changed_callback:
            self.addSelectionChangeCallback(selection_changed_callback)

        self._title_icons = []  # title bar icons

        self._title_callback = title_callback  # callback to get the title of the input item

        self._description_callback = description_callback  # callback to get the description of the input  (optional)

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)
        self.setObjectName("main_layout")

        # main container
        self._container_widget = QtWidgets.QWidget()
        self._container_layout = QtWidgets.QVBoxLayout(self._container_widget)
        self._container_layout.setContentsMargins(0, 0, 0, 0)
        self._container_layout.setSpacing(0)
        self._container_widget.setObjectName("container_widget")

        self.main_layout.addWidget(self._container_widget)

        # lock icon
        icon_lock = Icons.lockIcon()
        icon_unlock = Icons.unlockIcon()
        self._lock_widget = QIconCheckbox(icon_lock, icon_unlock, size=16)

        if input_item:
            input_item.lockedChanged.connect(self._handle_input_item_lock_changed)
            input_item.tooltipChanged.connect(self._handle_tooltip_changed)
        else:
            pass

        self._input_item = input_item

        if input_item:
            self._lock_widget.setChecked(input_item.locked)

        self._lock_widget.clicked.connect(self._handle_lock_changed)

        # top row
        # title bar
        self._title_bar_widget, self._title_bar_layout = getVContainer()
        self._title_container_widget, self._title_container_layout = getGridContainer()

        self._title_bar_widget.setContentsMargins(4, 0, 4, 0)  # title bar
        self._title_bar_layout.addWidget(self._title_container_widget)
        self._title_bar_widget.setObjectName("title_bar")
        self._title_bar_widget.setFixedHeight(32)

        # title bar left side

        self._title_text_widget = QIconLabel()
        self._title_text_widget.setContentsMargins(0, 0, 0, 0)

        self._title_text_widget.setObjectName("title")
        if input_item.tooltip:
            self._title_text_widget.toolTip = input_item.tooltip

        self._title_text_container_widget = getHContainer([self._lock_widget, self._title_text_widget], widget_only=True)

        # title bar right side - holds the icons
        self._title_icon_widget, self._title_icon_layout = getHContainer()

        self._title_container_layout.addWidget(self._title_text_container_widget, 0, 0)
        self._title_container_layout.addWidget(QtWidgets.QWidget(), 0, 1)
        self._title_container_layout.addWidget(self._title_icon_widget, 0, 2, alignment=QtCore.Qt.AlignmentFlag.AlignRight)
        self._title_container_layout.setColumnStretch(1, 1)

        self._container_layout.addWidget(self._title_bar_widget)

        # icon setup
        size = self._getIconSize()  # icon size
        active_color = Color().activeColor()
        normal_color = Color().normalColor()
        self._curve_icon_inactive = load_icon("mdi.chart-bell-curve", qta_color=normal_color)
        self._curve_icon_active = load_icon("mdi.chart-bell-curve", qta_color=active_color)
        self._input_icon_inactive = load_icon("fa6s.power-off", qta_color=normal_color)
        self._input_icon_active = load_icon("fa6s.power-off", qta_color=active_color)
        self._calibration_icon_active = load_icon("mdi.arrow-expand-horizontal", qta_color=active_color)
        self._calibration_icon_inactive = load_icon("mdi.arrow-expand-horizontal", qta_color=normal_color)

        # action buttons
        self._edit_button_widget = None

        # input button on/off - added only via enable_edit()
        self._input_button_widget = None

        # close widget - added only via enable_close()
        self._close_button_widget = None

        # curve toolbar
        self.is_axis = input_item.is_axis

        # calibration button
        self._calibration_button_widget = None

        # input curve button
        self._curve_button_widget = None

        # clear input curve button
        self.clear_curve_widget = None

        self._toolbar_buttons = []

        if self.is_axis:
            # curve container (axis only)
            self._curve_container_widget, self._curve_container_layout = getHContainer()
            self._title_icon_layout.addWidget(self._curve_container_widget)

            self._curve_container_layout.addStretch()

            css = Color().cssInputHeaderButton()

            self._curve_button_widget = QDataPushButton(
                icon=self._curve_icon_inactive, size=size, callback=self._curve_button_cb, tooltip="Input Curve", css=css
            )

            self._curve_container_layout.addWidget(self._curve_button_widget)
            self._toolbar_buttons.append(self._curve_button_widget)

            self._calibration_button_widget = QDataPushButton(
                icon=self._calibration_icon_active, size=size, callback=self._calibration_button_cb, tooltip="Device calibration options", css=css
            )
            self._curve_container_layout.addWidget(self._calibration_button_widget)
            self._toolbar_buttons.append(self._calibration_button_widget)

            self.clear_curve_widget = QDataPushButton(icon=load_icon("mdi.delete"), size=size, callback=self._clear_curve_cb, tooltip="Clear Curve", css=css)
            self._curve_container_layout.addWidget(self.clear_curve_widget)
            self._toolbar_buttons.append(self.clear_curve_widget)

        # mappin description row
        self._mapping_description_widget = QtWidgets.QLabel()

        # description row
        self._description_visible = True
        self._description_widget = AutoHideIconTextWidget(style="font-style: italic;", data="description")
        self._description_icon = None
        self._description_widget.setVisible(self._description_visible)

        # action icons
        self._action_icon_widget = AutohideContainer()
        self._action_icon_widget.setProperty("data", "action icons")

        # input description row
        self._input_description_widget = AutoHideIconTextWidget(data="input description")
        self._input_description_icon = None

        # custom widget row (used by some inputs to display custom UI elements like keyboard )
        self._custom_container_widget = QtWidgets.QWidget()
        self._custom_container_layout = QtWidgets.QVBoxLayout(self._custom_container_widget)
        self._custom_container_layout.setSpacing(0)
        self._custom_container_layout.setContentsMargins(0, 0, 0, 0)

        # repeater
        self.axis_repeater_widget = None  # axis repeater
        self.button_repeater_widget = None  # button repeater
        self._repeater_container_widget = AutohideContainer()
        self._repeater_container_widget.setProperty("data", "repeater")

        # comment row
        self._comment_widget = AutoHideIconTextWidget(data="comment")

        # status row
        self._status_widget = AutoHideIconTextWidget(data="status")

        # container ID row
        widget = self._create_container_id_ui()
        self._container_id_widget = AutohideContainerIdWidget(widget)

        # item content setup below the title bar
        self._content_widget = QtWidgets.QWidget()
        self._content_layout = QtWidgets.QVBoxLayout(self._content_widget)
        self._content_layout.setContentsMargins(4, 4, 4, 4)
        self._content_layout.setSpacing(0)

        items = {
            # "top": QtWidgets.QLabel("top widget"),
            # "t1": QtWidgets.QLabel("t1"),
            # "t2": QtWidgets.QLabel("t2"),
            # "t3": QtWidgets.QLabel("t3"),
            "repeater": self._repeater_container_widget,
            "action_icons": self._action_icon_widget,
            "mapping_description": self._mapping_description_widget,
            "description": self._description_widget,
            "status": self._status_widget,
            "input_description": getVContainer(
                [self._input_description_widget], widget_only=True, left_margin=4, top_margin=4, bottom_margin=4, right_margin=4
            ),
            "custom_content": self._custom_container_widget,
            "comment": self._comment_widget,
            "container_id": self._container_id_widget,
            # "bottom": QtWidgets.QLabel("bottom widget")
        }

        if gremlin.config.Configuration().show_container_id:
            for key, widget in items.items():
                w = getHContainer([key, widget], widget_only=True)
                self._content_layout.addWidget(w)
        else:
            for widget in items.values():
                self._content_layout.addWidget(widget)

        # InputItemContentLayout(widgets = items, parent = self._content_widget)

        self._container_layout.addWidget(self._content_widget)

        self._not_configured_widget = QIconLabel(Icons.yellowWarningIcon(), text="Not configured", tooltip="Not configured")
        self._content_layout.addWidget(self._not_configured_widget)
        self._not_configured_widget.setVisible(False)

        self._ui_loaded = True

        # event filter
        self.installEventFilter(self)

        # hook mapping changed event
        self._connect_events()

        # update the defaults
        input_name = input_item.input_name
        self.setTitle(input_name)
        # self.setDescription(input_item.description)

        # The full display update already initializes the repeater, style and axis icons.
        if gremlin.shared_state.is_running:
            self._update_repeater()
            self._update_selected_ui()
            if self.is_axis:
                self._update_axis_icons_ui()
        else:
            self._update_display_ui()

        self.widget_height = self.sizeHint().height()

        # debug content
        self._debug_display_name = QtWidgets.QLabel(f"Display Name: {self._input_item._display_name}")
        self._debug_display_description = QtWidgets.QLabel(f"Description: {self._input_item.description}")
        widgets = [self._debug_display_name, self._debug_display_description]
        self._debug_container = getVContainer(widgets, widget_only=True)
        self.main_layout.addWidget(self._debug_container)

        # update title
        self._update_title_ui()

        # debug UI
        self._update_debug_ui()

        # context menu
        self._context_menu = QtWidgets.QMenu(self)
        self._context_menu.addAction("Remove unused actions...", self._handle_remove_unused_actions)
        self.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        self.setMappingDescription(input_item._mapping_description)

        el = gremlin.event_handler.EventListener()
        el.action_crud.connect(self._handle_action_crud_event)

    def setMappingDescription(self, description: str):
        """sets the mapping description"""
        self._mapping_description = description
        gremlin.util.InvokeUiMethod(self._set_mapping_description_ui, description)

    def _set_mapping_description_ui(self, description: str):
        self._mapping_description_widget.setText(description)
        self._mapping_description_widget.setVisible(bool(description))

    def setDescriptionVisible(self, visible: bool):
        """sets the visibility of the description"""
        self._description_visible = visible
        gremlin.util.InvokeUiMethod(self._set_description_visible_ui, visible)

    def _set_description_visible_ui(self, visible: bool):
        self._description_widget.setVisible(visible)

    def setDebugEnabled(self, enabled: bool):
        """enables or disabled the debug information in the input widget visualizer"""
        self._debug_layout = enabled
        self._update_debug()

    def _update_debug(self):
        gremlin.util.InvokeUiMethod(self._update_debug_ui)

    def _update_debug_ui(self):
        # Implement the UI update logic for debug information here
        self._debug_display_name.setText(f"Display Name: {self._input_item._display_name if self._input_item else 'N/A'}")
        self._debug_display_description.setText(f"Description: {self._input_item.description if self._input_item else 'N/A'}")
        self._debug_container.setVisible(self._debug_layout)

    def _update_title(self):
        gremlin.util.InvokeUiMethod(self._update_title_ui)

    def _update_title_ui(self):
        """updates the widget title"""
        if self._title_callback:
            self.setTitle(self._title_callback())
        elif self._input_item:
            self.setTitle(self._input_item.getDisplayName(False))
        else:
            self.setTitle("N/A")

    @property
    def input_item(self):
        return self._input_item

    @input_item.setter
    def input_item(self, value: InputItem):
        self.setInputItem(value)

    def _handle_input_item_field_changed(self, field_name, input_item):
        """processes input item changes and updates to the widget UI elements"""
        match field_name:
            case "selected":
                # handle selection change
                self.setSelected(input_item.selected)

            case "enabled":
                # handle enabled change
                pass
            case "is_axis":
                # handle axis change
                pass
            case "is_button":
                # handle button change
                pass
            case "mapping description":
                # handle mapping description change
                self.setMappingDescription(input_item.mapping_description)

            case "description":
                # handle description change
                if self._description_callback:
                    self.setInputDescription(self._description_callback(input_item))
                else:
                    self.setInputDescription(input_item.description)
            case "input_id":
                # handle input id change
                self._update_input_id()

            case _:
                # handle other changes
                pass

    def _update_input_id(self):
        gremlin.util.InvokeUiMethod(self._update_input_id_ui)

    def _update_input_id_ui(self):
        """updates the widget when the input id changes"""
        self._update_display_name_ui()
        self._update_axis_icons_ui()
        self._update_title_ui()

    def _update_display_name(self):
        gremlin.util.InvokeUiMethod(self._update_display_name_ui)

    def _update_display_name_ui(self):
        display_text = None
        if not self._config_external or self.populate_name is not None:
            display_text = self.populate_name(self, self.input_item) if self.populate_name is not None else self.input_item.input_name
        if not display_text:
            display_text = self.input_item.display_name

        assert display_text is not None, "display text cannot be None"
        self._title_text_widget.setText(display_text)

    def _handle_action_crud_event(self, action_set: ActionSet, action: AbstractAction):
        """handles action CRUD events"""
        if self._input_item and action:
            container = action.container
            input_item = container.input_item
            if input_item == self._input_item:
                self.updateActionIcons(force=True)

    def _handle_remove_unused_actions(self):
        input_item = self._input_item
        remove_list = []
        for container in input_item.containers:
            action_set: ActionSet
            for action_set in container.action_sets:
                action: AbstractAction
                for action in action_set:
                    if not action.hasOutput():
                        remove_list.append((action_set, action))

        if remove_list:
            result = ConfirmBox(f"Remove [{len(remove_list)}] unused actions from {input_item.display_name}?")
            if result:
                input_item.containers.pushSuspend()
                for action_set, action in remove_list:
                    action_set.removeAction(action)
                input_item.containers.popSuspend()

    def _show_context_menu(self, pos):
        self._context_menu.exec(self.mapToGlobal(pos))

    def resizeEvent(self, event):
        # update the size record when the widget is resized
        super().resizeEvent(event)
        size = self.size()
        self.widget_height = size.height()

    def setInputItem(self, input_item: InputItem):
        gremlin.util.InvokeUiMethod(self._set_input_item_ui, input_item)  # ensure on UI thread

    def _set_input_item_ui(self, input_item: InputItem):
        """sets the input item for this widget"""
        assert isinstance(input_item, InputItem), "invalid input item"
        if input_item == self._input_item:
            # already set
            return
        old_input_item = self._input_item
        if old_input_item:
            old_input_item.containers.removeCallback(self.handleMappingChanged)
            old_input_item.fieldChanged.disconnect(self._handle_input_item_field_changed)

        self._input_item = input_item

        self._input_item.containers.addCallback(self.handleMappingChanged)
        self._input_item.fieldChanged.connect(self._handle_input_item_field_changed)

        self._input_id = input_item.input_id
        self._device_guid = input_item.device_guid
        self._input_type = input_item.input_type
        if input_item and input_item.tooltip:
            self.setToolTip(input_item.tooltip)

        # refresh IDs
        self._update_display_ui()

    def handleMappingChanged(self, input_item: InputItem, force: bool = False):
        """called when the input item changes"""
        assert isinstance(input_item, InputItem), "invalid input item"
        if input_item != self._input_item:
            # not ours
            return
        gremlin.util.InvokeUiMethod(self._mapping_changed_cb_ui, input_item)  # ensure on UI thread

    def setInteractable(self, interactable: bool):
        """sets whether the input item can be interacted with"""
        self._interact_enabled = interactable

    def getInteractable(self) -> bool:
        """gets whether the input item can be interacted with"""
        return self._interact_enabled and not gremlin.shared_state.is_running

    def setTooltip(self, tooltip: str):
        """sets the tooltip on the title bar for the input item"""
        self._title_text_widget.toolTip = tooltip

    def addSelectionChangeCallback(self, callback: Callable):
        """adds a callback to be called when selection flag changes passes the (widget)
        :param callback: the callback to add
        """
        if __debug__ and callback is not None and not callable(callback):
            raise TypeError("Callback must be callable")
        if callback not in self._selection_change_callbacks:
            self._selection_change_callbacks.append(callback)

    def removeSelectioChangeCallback(self, callback: Callable):
        """removes a callback from the list of callbacks to be called when the model changes - this is used by the container
        :param callback: the callback to remove
        """
        if callback in self._selection_change_callbacks:
            self._selection_change_callbacks.remove(callback)

    def _fireSelectionChangeCallbacks(self):
        """fires the selection change callbacks  callback(InputItemWidget) - the parameter is the widget that has changed state"""
        for callback in self._selection_change_callbacks:
            callback(self)

    def trigger(self):
        """triggers the widget to send the selection state again"""
        if gremlin.shared_state.is_running:
            return  # ignore at runtime
        self._fireSelectionChangeCallbacks()
        el = gremlin.event_handler.EventListener()
        el.sync_input.emit(self._input_item)

    @property
    def input_item(self) -> InputItem:
        return self._input_item

    def eventFilter(self, widget, event):
        """UI event handler - trap mouse clicks for selection"""
        if self.getInteractable() and not self._selected:
            t = event.type()
            if t == QtCore.QEvent.Type.MouseButtonPress:
                button = event.buttons()
                if button == QtCore.Qt.LeftButton:
                    self.selected = True

        return super().eventFilter(widget, event)

    def getLayout(self):
        return self._custom_container_layout

    def addWidget(self, widget):
        """adds a custom widget to the container"""
        self._custom_container_widget.layout().addWidget(widget)

    def clearWidgets(self):
        """clears the custom container layout and hides it"""
        gremlin.util.clear_layout(self._custom_container_layout)

    def _handle_input_item_lock_changed(self, input_item):
        if input_item == self._input_item:
            gremlin.util.InvokeUiMethod(self._handle_input_item_lock_changed_ui, input_item)

    def _handle_tooltip_changed(self):
        gremlin.util.InvokeUiMethod(self._handle_tooltip_changed_ui)

    def _handle_tooltip_changed_ui(self):
        if self.input_item and self.input_item.tooltip:
            self.setToolTip(self.input_item.tooltip)
        else:
            # clear
            self.setToolTip(None)

    def _handle_input_item_lock_changed_ui(self, input_item):

        if self._lock_widget and Shiboken.isValid(self._lock_widget):
            with QtCore.QSignalBlocker(self._lock_widget):
                self._lock_widget.setChecked(input_item.locked)

        # enable the delete button if not locked
        if self._close_button_widget and Shiboken.isValid(self._close_button_widget):
            self._close_button_widget.setEnabled(not input_item.locked)

    @QtCore.Slot(bool)
    def _handle_lock_changed(self, checked: bool):
        input_item = self.input_item
        input_item.locked = checked
        if input_item.locked != checked:
            # input cannot be locked/unlocked - undo the check
            with QtCore.QSignalBlocker(self._lock_widget):
                self._lock_widget.setChecked(not checked)

    def _update_title(self):
        """updates the title bar stylesheet based on the selection state"""
        css = Color().cssSelectedInputHeader() if self._selected else Color().cssUnselectedInputHeader()
        self._title_container_widget.setStyleSheet(css)

    def _update_container_id(self):
        gremlin.util.InvokeUiMethod(self._update_container_id_ui)  # on UI thread

    def _create_container_id_ui(self):
        """updates container ID display for associated containers with this input"""

        self._container_id_key = self._container_ids()
        width = get_text_width(gremlin.util.get_guid())
        grids = []

        # input id
        line_edit = QDataLineEdit()
        line_edit.setMinimumWidth(width)
        line_edit.setText(gremlin.util.idString(self.input_item.id))
        line_edit.setReadOnly(True)
        widget = getGridContainer(line_edit, "Input ID:", widget_only=True)
        grids.append(widget)

        container_count = len(self.input_item.containers)
        if container_count:
            for index, container in enumerate(self.input_item.containers):
                line_edit = QDataLineEdit()
                line_edit.setMinimumWidth(width)
                line_edit.setText(container.id)
                line_edit.setReadOnly(True)
                widget = getGridContainer(line_edit, f"[{index}] {container.name}", widget_only=True)
                grids.append(widget)
        else:
            # no container
            line_edit = QDataLineEdit()
            line_edit.setMinimumWidth(width)
            line_edit.setText("No container found")
            line_edit.setReadOnly(True)
            widget = getGridContainer(line_edit, "Mapping:", widget_only=True)
            grids.append(widget)

        synchronize_grids(grids)

        return getVContainer(grids, widget_only=True)

    def _update_container_id(self):
        """updates the container ID for this input"""
        if self._container_id_widget:
            gremlin.util.InvokeUiMethod(self._update_container_id_ui)  # on UI thread

    def _container_ids(self):
        return self.input_item.id, tuple((container.id, container.name) for container in self.input_item.containers)

    def _update_container_id_ui(self):
        """updates the container ID display for this input"""
        if self._container_id_widget and Shiboken.isValid(self._container_id_widget):
            if self._container_id_key == self._container_ids():
                return
            widget = self._create_container_id_ui()
            self._container_id_widget.setWidget(widget)

    def _connect_events(self):
        el = gremlin.event_handler.EventListener()
        self._name_model = None
        if (
            not self._config_external
            and not self._input_item.editor_only
            and self._input_item.input_type in (InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat)
        ):
            self._name_model = device_profiles.model(gremlin.joystick_handling.getDevice(self._input_item.device_guid))
            if self._name_model:
                self.enable_edit()
                self._edit_button_widget.setToolTip("Edit device and input names across profiles")
                el.device_names_changed.connect(self._names_changed)
        el.curve_deleted.connect(self._curve_changed_cb)
        el.curve_added.connect(self._curve_changed_cb)
        el.calibration_added.connect(self._calibration_changed_cb)
        el.calibration_deleted.connect(self._calibration_changed_cb)
        # el.action_changed.connect(self._action_changed_cb)
        el.mapping_changed.connect(self._mapping_changed_cb)
        el.icon_changed.connect(self._icon_changed_cb)
        el.update_input_icons.connect(self._update_axis_icons)
        el.profile_loaded.connect(self._update_axis_icons)

    def _disconnect_events(self):
        el = gremlin.event_handler.EventListener()
        if self._name_model:
            el.device_names_changed.disconnect(self._names_changed)
        el.curve_deleted.disconnect(self._curve_changed_cb)
        el.curve_added.disconnect(self._curve_changed_cb)
        el.calibration_added.disconnect(self._calibration_changed_cb)
        el.calibration_deleted.disconnect(self._calibration_changed_cb)
        # el.action_changed.disconnect(self._action_changed_cb)
        el.mapping_changed.disconnect(self._mapping_changed_cb)
        el.icon_changed.disconnect(self._icon_changed_cb)
        el.update_input_icons.disconnect(self._update_axis_icons)
        el.profile_loaded.disconnect(self._update_axis_icons)

    def _cleanup_ui(self):
        """called when widget is removed"""

        self._disconnect_events()

        if self.input_item:
            self.input_item.containers.removeCallback(self.handleMappingChanged)
            self.input_item.setInputWidget(None)  # clear reference on the input

        self._selection_change_callbacks.clear()
        self._mapping_changed_callbacks.clear()
        self._confirm_delete_callback = None
        self._delete_callback = None
        self._title_callback = None
        self._get_state_callback = None
        self.populate_ui = None
        self.populate_name = None

        if self._container_id_widget and Shiboken.isValid(self._container_id_widget):
            self._container_id_widget.setWidget(None)
        if self._repeater_container_widget and Shiboken.isValid(self._repeater_container_widget):
            self._repeater_container_widget.setWidget(None)
        gremlin.util.clear_layout(self._custom_container_layout)

        gremlin.util.clear_widget_references(self)

        gremlin.util.clear_layout(self.main_layout)

    @property
    def content_layout(self):
        """gets the the content row"""
        return self._custom_container_layout

    def _getIconSize(self) -> int:
        return 16

    def _getRowHeight(self) -> int:
        return 28

    def _setWidgetHeight(self, widget: QtWidgets.QWidget | list[QtWidgets.QWidget], h):
        """sets fixed min/max height"""

    def _update_repeater(self):
        """updates the repeaters based on the type of widget"""
        gremlin.util.assert_ui_thread()

        # use the override input type to determine button or axis repeater
        input_item = self.input_item
        input_type = input_item.getOverrideInputType()
        plugin_axis = input_item.device_type == DeviceType.Plugins and input_item.is_axis

        # map where the vents come from
        match self.input_item.input_type:
            case InputType.Midi:
                source = EventSourceType.Midi
            case InputType.OpenSoundControl:
                # The editor handles OSC selection even when its row is off-page.
                source = EventSourceType.OSC
            case _:
                source = EventSourceType.Any

        if input_item.input_type in (
            InputType.Keyboard,
            InputType.KeyboardLatched,
            InputType.ModeControl,
            InputType.State,
        ) or (plugin_axis and not getattr(input_item, "live_axis_preview", False)):
            # These inputs have no repeater.
            self._repeater_container_widget.setWidget(None)
            self.axis_repeater_widget = None
            self.button_repeater_widget = None
            return

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_ui_level(2)

        widget = None  # widget created for the repeater

        if config.show_input_axis:
            input_item = self.input_item

            if (input_item.is_axis or input_item.is_button or input_item.is_hat) or input_type in (
                InputType.JoystickAxis,
                InputType.JoystickButton,
                InputType.JoystickHat,
            ):
                hook_id = gremlin.util.normalize_guid(input_item.device_guid)
                if input_item.is_axis:
                    # axis
                    if self._get_state_callback:
                        values = self._get_state_callback()
                    else:
                        device_guid = input_item.device_guid
                        input_id = input_item.input_id
                        astate = gremlin.event_handler.AxisState()
                        values = astate.getAxisValues(device_guid, input_id)

                    if not self.axis_repeater_widget or self._repeater_container_widget.widget() is None:
                        # create the repeater
                        state_change = None if plugin_axis or source == EventSourceType.OSC else self._handle_axis_state_change_callback
                        widget = QAxisRepeaterProgressbar(
                            input_item=self._input_item,
                            values=values,
                            callback=self._get_state_callback,
                            state_change_callback=state_change,
                            description=f"axis repeater for input item: {self.input_item.display_name}",
                            source=source,
                        )

                        widget.setMaximumWidth(200)
                        self.axis_repeater_widget = widget
                        self._repeater_container_widget.setWidget(widget)

                        if verbose:
                            description = f"input repeater:  hook id: [{hook_id}] [{self.input_item.id!s}] device [{gremlin.joystick_handling.getDeviceName(input_item.device_guid)}] axis id: [{input_item.input_id}] "
                            syslog.info(f"register repeater: {description}")

                    self.axis_repeater_widget.triggerUpdate()  # force an update
                else:
                    # button

                    if not self.button_repeater_widget:  # and input_type in (InputType.JoystickButton, InputType.JoystickHat):
                        widget = QButtonStateWidget(
                            input_item=self._input_item,
                            callback=self._get_state_callback,
                            state_change_callback=None if source == EventSourceType.OSC else self._handle_button_state_change_callback,
                            description=f"ButtonRepeater for: [{self._input_item.display_name}]",
                            source=source,
                        )
                        self.button_repeater_widget = widget
                        self._repeater_container_widget.setWidget(widget)

    def _handle_button_state_change_callback(self, is_pressed: bool):
        config = gremlin.config.Configuration()
        if not is_pressed or gremlin.shared_state.is_running or gremlin.shared_state.is_highlighting_suspended():
            return
        if not self.selected and config.highlight_enabled and config.highlight_input_buttons:
            self.selected = True
            self.trigger()

    def _handle_axis_state_change_callback(self, value: float):
        config = gremlin.config.Configuration()
        if gremlin.shared_state.is_running or gremlin.shared_state.is_highlighting_suspended():
            return
        if not self.selected and config.highlight_enabled and config.highlight_input_axis:
            self.selected = True
            self.trigger()

    def _message_key_changed(self, old_message_key, new_message_key):
        state_tracker = StateTracker()

        print(f"INPUT ITEM: message change {old_message_key} to {new_message_key}")

        if old_message_key:
            state_tracker.unregisterAxisState(self._device_guid, self._input_type, old_message_key)
            state_tracker.unregisterButtonState(self._device_guid, self._input_type, old_message_key)

        if self.axis_repeater_widget:
            state_tracker.registerAxisState(self.axis_repeater_widget, self._device_guid, self._input_type, new_message_key)
        if self.button_repeater_widget:
            state_tracker.registerButtonState(self.button_repeater_widget, self._device_guid, self._input_type, new_message_key)

    @QtCore.Slot(object)
    def _update_enabled_state(self, input_item):  # : InputItem
        """updates the enabled state"""
        if self.input_item == input_item:
            # ours
            if input_item.enabled:
                self._input_button_widget.setIcon(self._input_icon_active)
            else:
                self._input_button_widget.setIcon(self._input_icon_inactive)

    def _update_axis_icons(self):
        if not self._ui_loaded or not self.is_axis:
            return
        gremlin.util.InvokeUiMethod(self._update_axis_icons_ui)

    def _update_axis_icons_ui(self):
        """update titlebar icons - UI thread"""
        gremlin.util.assert_ui_thread()
        is_curve = self._input_item.is_curve
        if self._curve_button_widget is not None and Shiboken.isValid(self._curve_button_widget):
            if is_curve:
                self._curve_button_widget.setIcon(self._curve_icon_active)
            else:
                self._curve_button_widget.setIcon(self._curve_icon_inactive)

        if self.clear_curve_widget is not None and Shiboken.isValid(self.clear_curve_widget):
            self.clear_curve_widget.setEnabled(is_curve)

        if self._calibration_button_widget is not None and Shiboken.isValid(self._calibration_button_widget):
            has_calibration = self._input_item.hasCalibration
            if has_calibration:
                self._calibration_button_widget.setIcon(self._calibration_icon_active)
            else:
                self._calibration_button_widget.setIcon(self._calibration_icon_inactive)

    def updateActionIcons(self, force=False):
        """updates the input item's action icon list"""
        gremlin.util.InvokeUiMethod(self._update_action_icons_ui, force)

    def _update_action_icons_ui(self, force: bool = False):
        # update mapping icons
        # syslog.info(f"update action icons for input item: {self.input_item.display_name}")
        self.create_action_icons(self.input_item, force=force)

    def _icon_changed_cb(self, event: gremlin.event_handler.DeviceChangeEvent):
        gremlin.util.InvokeUiMethod(self._icon_changed_cb_ui, event)

    def _icon_changed_cb_ui(self, event: gremlin.event_handler.DeviceChangeEvent):
        """updates the input item icons based on the actions it contains - UI thread"""
        if isinstance(event.source, gremlin.base_profile.AbstractAction):
            action = event.source
            if self.findAction(action):
                # update the action
                self._icons_dirty = True
                self.create_action_icons(self.input_item)
        elif isinstance(event.source, InputItem) and self.input_item == event.source:
            self._icons_dirty = True
            self.create_action_icons(self.input_item)

    @QtCore.Slot(object)
    def _action_changed_cb(self, event):
        """occurs when an action is added or changed"""
        if isinstance(event, gremlin.base_profile.AbstractAction):
            action = event
        elif isinstance(event, gremlin.event_handler.DeviceChangeEvent):
            action = event.source
        else:
            return
        if isinstance(action, gremlin.base_profile.AbstractAction) and self.findAction(action):
            # update the action
            self._icons_dirty = True
            self.create_action_icons(self.input_item)

    @QtCore.Slot(object, object, object)
    def _action_deleted_cb(self, item_dat, container, action):
        """occurs when an action is deleted"""
        if self.findAction(action) and Shiboken.isValid(self):
            # find the widget corresponding to this action
            gremlin.util.InvokeUiMethod(self.clear_action_icon, self.input_item, action)  # ensure on UI thread

    def _curve_changed_cb(self, input_item):
        """fires when a curve is added or deleted"""
        if input_item == self._input_item and Shiboken.isValid(self):
            gremlin.util.InvokeUiMethod(self._update_repeater)  # ensure on UI thread

    def _calibration_changed_cb(self, input_item: InputItem):
        """fires when a calibration is added or deleted"""
        assert isinstance(input_item, InputItem), "invalid input item"
        if input_item == self._input_item and Shiboken.isValid(self):
            gremlin.util.InvokeUiMethod(self._update_repeater)  # ensure on UI thread

    def _mapping_changed_cb(self, input_item: InputItem):
        """called when a mapping changes - sends the item being changed"""
        assert isinstance(input_item, InputItem), "invalid input item"
        if input_item == self.input_item and Shiboken.isValid(self):
            gremlin.util.InvokeUiMethod(self._mapping_changed_cb_ui, input_item)  # ensure on UI thread

    def _mapping_changed_cb_ui(self, input_item: InputItem):
        """update the widget on mapping change"""
        if input_item == self._input_item:
            self._update_container_id_ui()
            self._icons_dirty = True  # force a refresh
            self._update_action_icons_ui()
            # refresh the mapping container
            self.updateMappingContent()

    def update_curve_icon(self, enabled: bool):
        """enables or disables curve buttons"""
        if self.is_axis:
            if enabled:
                self._curve_button_widget.setIcon(self._curve_icon_active)
            else:
                self._curve_button_widget.setIcon(self._curve_icon_inactive)
            self.clear_curve_widget.setEnabled(enabled)
            if self.input_item.input_type == InputType.JoystickAxis and self.axis_repeater_widget is not None:  # will be null if input axes not displayed
                self.axis_repeater_widget.show_curved = enabled

    @QtCore.Slot(float)
    def _input_value_changed(self, value):
        """called when the input changes"""
        self.input_value_changed.emit(self, value)

    @property
    def index(self):
        """assigned index 0 based index (internal use)"""
        return self._index

    @index.setter
    def index(self, value):
        self._index = value

    @property
    def config_external(self):
        return self._config_external

    @config_external.setter
    def config_external(self, value):
        self._config_external = value

    def setTitle(self, value):
        """sets the title of the input widget"""
        self._title_text_widget.setText(value)

    def clear(self):
        # clears the display entries
        self.setTitle("")
        self.setInputDescription(None)
        self.setInputDescriptionIcon(None)
        self.setStatus("", None)
        self.setDescription(None)
        self.setComment(None, None)

    def setConfigured(self, value: bool):
        if value:
            self._not_configured_widget.setVisible(False)
        else:
            self.clear()
            self._not_configured_widget.setVisible(True)

    def setCustomContent(self, items: QtWidgets.QWidget | list[QtWidgets.QWidget]):
        """adds custom content to the input widget (vertical container)"""
        gremlin.util.assert_ui_thread()
        if self._custom_container_layout is None or not Shiboken.isValid(self._custom_container_layout):
            return
        gremlin.util.clear_layout(self._custom_container_layout)

        if items:
            widgets = items if hasattr(items, "__iter__") else [items]
            if len(widgets) == 1:
                self._custom_container_layout.addWidget(widgets[0])
            else:
                # multiple widgets
                container = getHContainer(widgets, widget_only=True)
                self._custom_container_layout.addWidget(container)

    def setInputDescription(self, description: str | None):
        gremlin.util.InvokeUiMethod(self._set_input_description_ui, description)

    def _set_input_description_ui(self, description: str | None):
        """sets the input description for an input widget (optional)"""
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(2)
        if description:
            if verbose:
                syslog.info(f"InputItemWidget: setting input description: [{description}]")
            self._input_description_widget.setText(description, self._input_description_icon)

        else:
            if verbose:
                syslog.info("InputItemWidget: clearing input description")
            self._input_description_widget.setText(None)

    def setInputDescriptionIcon(self, icon_path, use_qta=True):
        """sets (or clears) the icon for the input description line"""
        if isinstance(icon_path, QtGui.QIcon):
            self._input_description_icon = icon_path
        else:
            self._input_description_icon = load_icon(icon_path, use_qta) if icon_path else None
        self._input_description_widget.setIcon(self._input_description_icon)

    def setInputDescriptionStyle(self, style: str):
        """sets the style for the input description line"""
        self._input_description_widget.setStyleSheet(style)

    def setStatus(self, status: str, icon=None):
        """sets the status"""
        self._status_widget.setText(status, icon)

    def setDescription(self, description: str | None):
        """sets the description of the input widget"""
        self.setInputDescription(description)

    def setComment(self, value: str | None, icon=None):
        """sets the comment field of the input widget"""
        self._comment_widget.setText(value, icon)

    def setToolTip(self, tooltip):
        """sets the tooltip for the widget"""
        super().setToolTip(tooltip)

    def setJoystickButtonIcon(self):
        """Use Virtual Remap's direction icon for hat position buttons."""
        from vjoy.vjoy import Hat

        device = gremlin.joystick_handling.getDevice(self.input_item.device_guid)
        position = device.hat_button_position(self.input_item.input_id) if device else None
        if position is None:
            self.setIcon("mdi.gesture-tap-button")
        else:
            direction = gremlin.util.hat_index_to_tuple(position[1])
            self.setIcon(Hat.getEightDirectionsIconMap()[direction])

    def setIcon(self, icon_path, use_qta=True):
        """sets the widget's icon"""
        self._title_text_widget.setIcon(icon_path, use_qta)

    def update_display(self):
        gremlin.util.InvokeUiMethod(self._update_display_ui)

    def _update_display_ui(self):
        """updates the display text for the button, custom content and input enabled"""

        if gremlin.shared_state.is_running:
            return  # do not update UI at runtime

        if self._ui_loaded:
            config = gremlin.config.Configuration()
            power_visible = config.show_input_enable
            if power_visible:
                if not self._input_button_widget:
                    size = self._getIconSize()
                    self._input_button_widget = QtWidgets.QPushButton()
                    self._input_button_widget.setIcon(self._input_icon_active)
                    self._input_button_widget.setToolTip(
                        "Enables or disables this input.  If disabled, input from this specific input will be ignored.<br>The state can be changed by the control action as well."
                    )
                    self._input_button_widget.setFixedSize(size, size)
                    self._input_button_widget.clicked.connect(self._input_button_cb)
                    self._title_icon_layout.addWidget(self._input_button_widget)
            else:
                if self._input_button_widget and Shiboken.isValid(self._input_button_widget):
                    self._title_icon_layout.removeWidget(self._input_button_widget)
                    self._input_button_widget = None

            # description field
            self._set_input_description_ui(self.input_item.description)
            self._update_display_name_ui()

            self._update_axis_icons_ui()

            # update selection css
            self._update_selected_ui()

            # populate the custom content
            self.updateMappingContent()

            # update repeater for this widget
            self._update_repeater()

            self._update_container_id()

    def addUpdateCallback(self, callback: Callable):
        """adds a callback to be called when the mapping content is updated"""
        if callback not in self._mapping_changed_callbacks:
            self._mapping_changed_callbacks.append(callback)

    def removeUpdateCallback(self, callback: Callable):
        """removes a previously added update callback"""
        if callback in self._mapping_changed_callbacks:
            self._mapping_changed_callbacks.remove(callback)

    def updateMappingContent(self, operation: str = "update"):
        """indicates the mapping content has changed and should be updated"""
        if self._mapping_changed_callbacks:
            for callback in self._mapping_changed_callbacks:
                callback(self, operation)

    @property
    def selected(self) -> bool:
        """True if the item is currently selected"""
        return self._selected

    @selected.setter
    def selected(self, value: bool):
        self.setSelected(value)

    def setSelected(self, value: bool, emit=True):
        """marks the item as selected"""
        gremlin.util.InvokeUiMethod(self._set_selected_ui, value, emit)

    def _set_selected_ui(self, value: bool, emit=True):
        assert gremlin.util.is_ui_thread(), "Must be called from the UI thread"

        if not Shiboken.isValid(self):
            return
        if value != self._selected:
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
            if verbose:
                syslog.info(f"InputItemWidget: input item id [{self.input_item.id}] item: [{self.input_item.display_name}] set selected: [{value}]")
            self._selected = value
            self._update_selected_ui()  # uptate widget style

            if emit:
                # notify of selection change
                self._fireSelectionChangeCallbacks()

                # tell UI the selection changed
                ui = gremlin.shared_state.ui
                if ui:
                    ui.saveInputSelection(self.input_item.device_guid, self.input_item.input_type, self.input_item.input_id)

    def _execute_selected(self, value: bool, emit: bool):
        # ensure the widget has the correct visual selection state
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"ItemWidget: selected [{value}]")

        if emit and not gremlin.shared_state.is_running:
            # self.selected_changed.emit(self)
            self._fireSelectionChangeCallbacks()

    def ensureStyle(self):
        """updates the visual selection"""
        self._update_selected()

    def _update_selected(self):
        """updates the widget style based on selection"""
        gremlin.util.InvokeUiMethod(self._update_selected_ui)

    def _update_selected_ui(self):
        """called whenever selection changes"""
        css_button = Color().cssInputHeaderButton(self._selected)
        if self._selected:
            css = f"background-color: {Color().selectColor()};"
            if self._container_widget:
                self._container_widget.setStyleSheet(css)

            bar_color = Color().getHoverColor(Color().selectColor(), 1.05).name()
            css_bar = f"background-color: {bar_color}; border:none; padding: 0px; margin: 0px; border-radius: 0px;"

        else:
            css = f"background-color: {Color().unselectedBackgroundColor()};"
            if self._container_widget:
                self._container_widget.setStyleSheet(css)

            self._default_style()

            bar_color = Color().inputTitleUnselectedColor()
            css_bar = f"background-color: {bar_color}; border:none;"

        # update style for title bar

        if self._title_bar_widget:
            self._title_bar_widget.setStyleSheet(css_bar)

        # update the style for the buttons
        for widget in self._toolbar_buttons:
            widget.setStyleSheet(css_button)

        # update container
        self._update_container_id()
        # QtWidgets.QApplication.processEvents()  # update style changes now

    def _default_style(self):
        """sets the default style"""
        self.setStyleSheet(None)

    def enable_close(self):
        """enables the close button on the input widget (keyboard only usually)"""
        if self._close_button_widget:
            # already visible
            return
        size = self._getIconSize()
        icon = ui_load_icon("mdi.delete")
        self._close_button_widget = QtWidgets.QPushButton()
        self._close_button_widget.setIcon(icon)
        self._close_button_widget.setFixedSize(size, size)
        self._close_button_widget.clicked.connect(self._close_button_cb)
        # insert in last position
        self._title_icon_layout.addWidget(self._close_button_widget)

    def disable_close(self):
        """enables the close button on the input widget (keyboard only usually)"""
        if self._close_button_widget and Shiboken.isValid(self._close_button_widget):
            self._title_icon_layout.removeWidget(self._close_button_widget)
            self._close_button_widget = None

    def enable_repeater(self):
        # enables the repeater container
        self._repeater_enabled = True
        self._update_repeater()

    def disable_repeater(self):
        # disables the repeater container
        self._repeater_enabled = False
        self._update_repeater()

    def enable_edit(self):
        """enables the edit button on the input widget (keyboard only usually)"""

        # we avoid using setVisible() because of the QT event wiring
        if self._edit_button_widget:
            # already visible
            return
        size = self._getIconSize()
        icon = Icons.gearIcon()
        self._edit_button_widget = QtWidgets.QPushButton()
        self._edit_button_widget.setIcon(icon)
        self._edit_button_widget.setToolTip("Configure")
        self._edit_button_widget.setFixedSize(size, size)
        self._edit_button_widget.clicked.connect(self._edit_button_cb)

        # insert next to last button
        index = len(gremlin.util.get_layout_widgets(self._title_icon_layout))
        if index > 0:
            index -= 1
        self._title_icon_layout.insertWidget(index, self._edit_button_widget)

    def disable_edit(self):
        """enables the edit button on the input widget (keyboard only usually)"""
        if self._edit_button_widget and Shiboken.isValid(self._edit_button_widget):
            # remove it
            self._title_icon_layout.removeWidget(self._edit_button_widget)
            self._edit_button_widget = None

    def create_action_icons(self, input_item: InputItem, force: bool = False):
        """creates the action icons for mapped actions associated with the input item
        :param input_item: the InputItem instance for which to create action icons
        """

        if not self._icons_dirty and not force:
            return

        self._icons_dirty = False

        assert isinstance(input_item, InputItem), "invalid input item"

        if self._action_icon_widget is None or not Shiboken.isValid(self._action_icon_widget):
            # hosting widget was already torn down (e.g. its container was
            # deleted) while this icon refresh was queued on the UI thread.
            # It can be gone in two ways: None on the Python side, or the
            # underlying C++ Qt object already deleted (Shiboken invalid),
            # which raises "Internal C++ object already deleted" on setWidget.
            return

        widget, layout = getGridContainer()
        layout.addWidget(QtWidgets.QWidget(), 0, 0)
        layout.setColumnStretch(0, 1)  # right align the icons
        self._action_icon_widget.setWidget(widget)

        if input_item.containers:
            # Create the actual icons

            widgets = []

            # syslog.debug(f"creating action icons for input item: {input_item.display_name} [{input_item.id}] container model id: [{input_item.containers.id}] count: [{len(input_item.containers)}]")
            row = 0
            col = 1
            max_col = 6  # max icons per line
            size = self._getIconSize()
            button_size = size + 2

            icon = Icons.containerIcon()
            widget = QIconPushButton(
                icon=icon, icon_size=size, height=button_size, width=button_size, data=(input_item,), callback=None, tooltip="Has Containers"
            )

            widgets.append(widget)

            for container in input_item.containers:
                if getattr(container, "catalog_only", False):
                    template = container.catalog_entry()
                    icon = gremlin.util.load_icon("fa5s.link") or Icons.containerIcon()
                    label = f"Linked template: {template.name}" if template else "Missing linked template"
                    widgets.append(QIconPushButton(icon=icon, icon_size=size, height=button_size, width=button_size, tooltip=label))
                    continue
                actions = container.getActions()
                for action in actions:
                    if action is not None:
                        icon = action.icon()
                        icon = gremlin.util.load_icon(icon)
                        if not icon:
                            icon = gremlin.util.get_generic_icon()

                        if not action.hasOutput():
                            # mark the icon invalid
                            pixmap = icon.pixmap(size, size)
                            painter = QtGui.QPainter(pixmap)
                            painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
                            painter.setPen(QtGui.QPen(QtCore.Qt.red, 2))
                            painter.drawLine(0, 0, pixmap.width(), pixmap.height())
                            painter.end()
                            icon = QtGui.QIcon(pixmap)

                        tooltip = action.display_name()

                        widget = QIconPushButton(
                            icon=icon,
                            icon_size=size,
                            height=button_size,
                            width=button_size,
                            data=(input_item, action),
                            callback=self._handle_action_icon_clicked,
                            tooltip=tooltip,
                        )

                        widgets.append(widget)

            for widget in widgets:
                layout.addWidget(widget, row, col)
                col += 1
                if col > max_col:
                    col = 1
                    row += 1

        else:
            widget = QtWidgets.QLabel("\u2205", alignment=QtCore.Qt.AlignmentFlag.AlignRight)
            font = widget.font()
            font.setPixelSize(24)
            widget.setFont(font)
            widget.setToolTip("No mappings found")
            layout.addWidget(widget, 0, 1)
            # self._setWidgetHeight(self._action_container_widget, rh)

        height = int(widget.sizeHint().height() * 1.1)  # grow by 10%
        self._action_icon_widget.setFixedHeight(height)

    def _handle_action_icon_clicked(self, widget):
        """handles clicks on action icons"""
        input_item: InputItem
        action: AbstractAction
        input_item, action = widget.data

        if not self.selected:
            self.selected = True  # first select it, which updates the mapping

        mapping_widget = input_item.getMappingWidget()

        if mapping_widget is None:
            # not set yet, find it
            device_guid = input_item.device_guid
            base_widget: BaseDeviceTabWidget = gremlin.shared_state.ui.getRegisteredWidget(device_guid)
            assert base_widget is not None, f"Base widget for device {device_guid} not found"
            mapping_widget = base_widget.getInputItemMappingWidget(input_item)
            assert mapping_widget is not None, f"Mapping widget for input item {input_item.display_name} not found"
            input_item.setMappingWidget(mapping_widget)
        if mapping_widget:
            mapping_widget.ensureActionVisible(action)

    def clear_action_icon(self, input_item, action_to_remove):
        """delete an action icon"""

        if self._action_icon_widget is None or not Shiboken.isValid(self._action_icon_widget):
            return

        widget, layout = getGridContainer()
        layout.addWidget(QtWidgets.QWidget(), 0, 0)
        layout.setColumnStretch(0, 1)
        self._action_icon_widget.setWidget(widget)
        row = 0
        col = 1
        max_col = 5
        # rh = self._getRowHeight()
        if input_item.containers:
            for container in input_item.containers:
                action_sets = container.get_action_sets()
                if action_sets:
                    for actions in [a for a in action_sets if a is not None]:
                        for action in actions:
                            if action is not None and action != action_to_remove:
                                layout.addWidget(ActionLabel(action), row, col)
                                col += 1
                                if col > max_col:
                                    col = 1
                                    row += 1

                else:
                    for actions in [a for a in container.action_sets if a is not None]:
                        for action in actions:
                            if action is not None and action != action_to_remove:
                                layout.addWidget(ActionLabel(action), row, col)
                                col += 1
                                if col > max_col:
                                    col = 1
                                    row += 1

            # self._setWidgetHeight(self._action_container_widget, rh * (row + 1))
        else:
            layout.addWidget(
                QtWidgets.QLabel("\u2205", alignment=QtCore.Qt.AlignmentFlag.AlignRight),
                0,
                1,
            )
            # self._setWidgetHeight(self._action_container_widget, rh)

    def findAction(self, action):
        """true if the action is found in our containers"""
        if self.input_item and self.input_item.containers:
            for container in self.input_item.containers:
                action_sets = container.get_action_sets()
                if action_sets:
                    for action_set in action_sets:
                        if action_set and action in action_set:
                            return True
        return False

    def mousePressEvent(self, event):
        """Emits the input_item_changed event when this instance is
        clicked on by the mouse.

        :param event the mouse event
        """
        if not self.selected:
            # request the item get selected
            el = gremlin.event_handler.EventListener()
            el.select_input.emit(self._input_item.device_guid, self._input_item.input_type, self._input_item.input_id, False, False, False, None)
            # self.setSelected(True)
            # self.selected = True
            # self.selected_changed.emit(self)

    QtCore.Slot()

    def _close_button_cb(self):
        """fires the closed event when the close button has been pressed"""

        if self._confirm_delete_callback:
            if not self._confirm_delete_callback(self._input_item):
                # request failed
                return
        else:
            # prompt
            ui = gremlin.shared_state.ui
            result = ConfirmBox(prompt="Remove this input?", parent=ui)
            if not result:
                return

        # call the delete callback if it exists
        if self._delete_callback:
            self._delete_callback(self._input_item)

        # remove the tracker objects
        widget_tracker = StateTracker()
        device_guid = self._device_guid
        input_type = self._input_type
        input_id = self._input_id
        widget_tracker.unregisterAxisState(device_guid, input_type, input_id)
        widget_tracker.unregisterButtonState(device_guid, input_type, input_id)

        self.closed.emit(self)

    @QtCore.Slot(str)
    def _names_changed(self, key):
        if key == self._name_model:
            self._update_title_ui()

    def _edit_button_cb(self):
        """edit button clicked"""
        if self._name_model:
            from gremlin.ui.joystick_device import DeviceNamesDialog

            device = gremlin.joystick_handling.getDevice(self.input_item.device_guid)
            if device_profiles.model(device) == self._name_model:
                dialog = DeviceNamesDialog(device, self.input_item, self)
                dialog.exec()
                dialog.deleteLater()
            return
        self.edit.emit(self)

    QtCore.Slot()

    def _curve_button_cb(self, widget):
        self.edit_curve.emit(self)

    QtCore.Slot()

    def _input_button_cb(self):
        # toggle input state
        self.input_item.enabled = not self.input_item.enabled

    @QtCore.Slot()
    def _calibration_button_cb(self, widget):
        # open the calibration button for this input
        dialog = gremlin.ui.axis_calibration.CalibrationDialogEx(self.input_item)
        dialog.exec()
        self.input_item.calibration.copyFrom(dialog.action_data)
        self._update_axis_icons_ui()

    QtCore.Slot()

    def _clear_curve_cb(self, widget):
        self.delete_curve.emit(self)
        # el = gremlin.event_handler.EventListener()
        # el.curve_delete.emit(self.index, self._input_item)


class InputItemListModel(AbstractCallbackModel):
    """Model storing a device's input item list."""

    def __init__(
        self,
        profile: gremlin.base_profile.Profile,
        device_guid,
        mode: str,
        allowed_types: list | None = None,
        custom_load_handler: Callable[[object], bool] | None = None,
        custom_remove_handler: Callable[[object], None] | None = None,
        custom_clear_handler: Callable | None = None,
        custom_filter_handler: Callable[[object], bool] | None = None,
        custom_delete_confirm_handler: Callable | None = None,
        custom_change_handler: Callable[[object], None] | None = None,
        custom_sort_handler: Callable[[object], tuple] | None = None,
        show_master_mode: bool = False,
        show_filtered_only: bool = False,
    ):
        """Creates a new instance.

        :param device_data the profile data managed by this model
        :param mode the mode this model manages
        :param custom_load_handler: handler for custom loading of the data
        :param show_master_mode: determines if master mode items are displayed in the model
        :param show_filtered_only: determines if only filtered items are shown in the model
        """
        import gremlin.base_profile
        import gremlin.joystick_handling

        if profile is None:
            raise ValueError("Profile cannot be None")
        assert isinstance(profile, gremlin.base_profile.Profile), "Invalid profile type"
        if device_guid is None:
            raise ValueError("Device guid cannot be None")
        if mode is None:
            raise ValueError("Mode cannot be None")

        device = gremlin.joystick_handling.getDevice(device_guid)
        super().__init__(
            allowed_types=(InputItem,),
            model_description=f"InputItemListModel for mode: [{mode}] device: [{device.name if device else 'n/a'}]",
            filter_callback=custom_filter_handler,
            item_changed_callback=custom_change_handler,
        )

        self._device_guid = device_guid
        self._profile = profile
        self._device_data = profile.getDeviceNode(device_guid)

        if device and device.device_type in (DeviceType.Maestro, DeviceType.Joystick, DeviceType.SpaceMouse, DeviceType.VJoy):
            # ensure all possible inputs are pre-loaded for joysticks before filtered
            profile.ensureInputItems(device_guid)

        self._mode = mode
        self._show_master_mode = show_master_mode

        if __debug__:
            if custom_clear_handler is not None and not callable(custom_clear_handler):
                raise ValueError("custom_clear_handler must be a callable")
            if custom_load_handler is not None and not callable(custom_load_handler):
                raise ValueError("custom_update_handler must be a callable")
            if custom_remove_handler is not None and not callable(custom_remove_handler):
                raise ValueError("custom_remove_handler must be a callable")
            if custom_filter_handler is not None and not callable(custom_filter_handler):
                raise ValueError("custom_filter_handler must be a callable")
            if custom_sort_handler is not None and not callable(custom_sort_handler):
                raise ValueError("custom_sort_handler must be a callable")

        self._custom_load_handler = custom_load_handler
        self._custom_clear_handler = custom_clear_handler
        self._custom_remove_handler = custom_remove_handler
        self._custom_delete_confirm_handler = custom_delete_confirm_handler  # return true if the input can be deleted

        if custom_sort_handler:
            self.setSortCallback(custom_sort_handler)
            self._sort_enabled = True
        else:
            if device and device.device_type in (
                DeviceType.Keyboard,
                DeviceType.Midi,
                DeviceType.Osc,
                DeviceType.State,
            ):
                # enable input sorting for state, OSC, MIDI and keyboard only
                self.setSortCallback(self._handle_sort)  # also enables sort

        if device:
            self.refresh(False)

    def removeAt(self, index: int, emit=True):
        """removes the entry at the given model index"""
        input_item = self.itemAt(index)
        if self._custom_remove_handler:
            if self._custom_remove_handler(self, index, emit) is False:
                return
        else:
            super().removeAt(index, emit=emit)

        el = gremlin.event_handler.EventListener()
        el.input_deleted.emit(input_item)

    def clear(self, emit=True):
        """clears all entries from the model"""
        if self._custom_clear_handler:
            self._custom_clear_handler()
        else:
            super().clear(emit=emit)

        el = gremlin.event_handler.EventListener()
        el.all_inputs_deleted.emit(self._device_guid)

    def _handle_sort(self, items) -> list:
        """returns new indices for items ordered by sortKey (for applySort)."""
        items = list(items)
        if not items:
            return []
        # ordered[new_pos] = old_pos
        ordered = sorted(range(len(items)), key=lambda i: items[i].sortKey)
        indices = [0] * len(items)
        for new_pos, old_pos in enumerate(ordered):
            indices[old_pos] = new_pos
        return indices

    @property
    def display_name(self) -> str:
        """display name for the model"""
        device = gremlin.joystick_handling.getDevice(self._device_guid)
        return f"Input Item Model for: [{device.name}] - filtered inputs: [{len(self._filtered_index_map)}] total inputs: [{len(self._index_map)}]"

    def validate(self, input_item: AbstractInputItem):
        """validates input items as valid for the model based on options"""
        if not input_item:
            assert False, "Input item cannot be NULL"
        input_type = input_item.input_type
        if input_type not in self._allowed_input_types:
            assert False, (
                f"Invalid input item for allowed input types in model.  Got [{input_type.name} - allowed types: [{(it.name for it in self._allowed_input_types)}]"
            )
        match input_type:
            case InputType.State:
                assert isinstance(input_item, gremlin.ui.state_device.StateInputItem), "Invalid type for state input"
            case InputType.Keyboard | InputType.KeyboardLatched:
                assert isinstance(input_item, gremlin.ui.keyboard_device.KeyboardInputItem), "Invalid type for keyboard input"

    @property
    def show_filtered(self) -> bool:
        return self.isFilteredEnabled()

    @show_filtered.setter
    def show_filtered(self, value: bool):
        self.setFilteredEnabled(value)

    @property
    def mode(self):
        """Returns the mode handled by this model.

        :return the mode managed by the model
        """
        return self._mode

    @mode.setter
    def mode(self, mode):
        """Sets the mode managed by the model.

        :param mode the mode handled by the model
        """
        self._mode = mode
        self.refresh()

    def sortKey(self, input_item):
        match input_item.input_type:
            case InputType.JoystickAxis:
                key = (1, input_item.input_id)
            case InputType.JoystickButton:
                key = (2, input_item.input_id)
            case InputType.JoystickHat:
                key = (3, input_item.input_id)
            case _:
                key = (10, input_item.sortKey)
        return key

    def refresh(self, emit=True):
        """override - loads into the data model all the items for the current mode and device (subclass)"""
        import gremlin.base_profile
        import gremlin.config
        # load the items for this mode

        self.pushSuspend()
        try:
            if self._custom_load_handler:
                # use our custom handler to update the model data
                self._custom_load_handler(self)
                return

            registry = gremlin.shared_state.current_profile.registry
            device_guid = self._device_guid
            mode = self.mode

            device: dinput.DeviceSummary = gremlin.joystick_handling.getDevice(device_guid)

            # load initial inputs from the registry
            allowed_types = [
                InputType.JoystickAxis,
                InputType.JoystickButton,
                InputType.JoystickHat,
            ]

            input_items = registry.getInputItems(device_guid, mode, input_type=allowed_types)

            if input_items and device.device_type in (
                DeviceType.Joystick,
                DeviceType.SpaceMouse,
                DeviceType.VJoy,
            ):
                # sort by axes and buttons
                # for item in input_items:
                #     syslog.info(f"Input item: {item} key: {item.sortKey}")
                #     a,b = item.sortKey
                #     if b is None:
                #         pass

                input_items.sort(key=lambda x: self.sortKey(x))

            self.clear()  # rebuild the list
            if self._show_master_mode:
                master_mode = gremlin.shared_state.master_mode
                if master_mode in self._device_data.modes:
                    # older profile may not have master mode defined until saved
                    input_items = [*input_items, *registry.getInputItems(device_guid, master_mode)]
            self.setItems(input_items, emit=False)

        finally:
            self.popSuspend()

        assert len(self._index_map) == len(self._item_map), "Invalid mapping detected"

        if emit:
            self.trigger()

    def indexOfInputItem(self, input_item: InputItem):
        """gets the zero based index of the input item in the model (unfiltered)"""
        return self.indexOf(input_item)

    def indexOfUnfilteredInputItem(self, input_item: InputItem):
        """gets the index of the input item in the model (filtered)"""
        return self.unfilteredItemAt(input_item)

    def hasInputItem(self, input_item: InputItem):
        """true if the model contains the input item (unfiltered)"""
        return self.unfilteredIndexOf(input_item) != -1

    def visibleInputItem(self, input_item: InputItem):
        """true if the filtered model contains the item"""
        return self.indexOf(input_item) != -1

    def getInputItemAt(self, index: int):
        """gets the input item as the given index"""
        if index in self._index_map:
            return self._index_map[index]
        return None

    def getInputItemIndices(self, input_item: InputItem) -> tuple[int, int]:
        """gets the filterd and unfiltered indices for the input = the returned index values are -1 if the item is not found"""
        filtered_index = self.indexOf(input_item)
        unfiltered_index = self.unfilteredIndexOf(input_item)
        return (filtered_index, unfiltered_index)

    def isIndexVisible(self, index: int) -> bool:
        """true if the item as the specified index should be visible (meaning, index is valid in filtered list)"""
        return self.itemAt(index) is not None

    def action_id_to_index(self, action_id):
        """get the model index containing the action id"""

        if action_id:
            # find the row by action_id
            for index in range(self.rows()):
                input_item: InputItem = self.itemAt(index)
                for container in input_item.containers:
                    for action_list in container.action_sets:
                        for action_data in action_list:
                            if action_data.action_id == action_id:
                                return index

        # not found
        return -1

    def event_to_index(self, event):
        """Converts an event to a model index.

        :param event the event to convert
        :return index corresponding to the event's input
        """

        input_items = self._device_data.modes[self._mode]

        offset_map = {}
        offset_map[InputType.Keyboard] = 0
        offset_map[InputType.JoystickAxis] = len(input_items.config[InputType.Keyboard])
        offset_map[InputType.JoystickButton] = offset_map[InputType.JoystickAxis] + len(input_items.config[InputType.JoystickAxis])
        offset_map[InputType.JoystickHat] = offset_map[InputType.JoystickButton] + len(input_items.config[InputType.JoystickButton])
        offset_map[InputType.KeyboardLatched] = offset_map[InputType.JoystickHat] + len(input_items.config[InputType.JoystickHat])
        offset_map[InputType.OpenSoundControl] = offset_map[InputType.KeyboardLatched] + len(input_items.config[InputType.KeyboardLatched])
        offset_map[InputType.Midi] = offset_map[InputType.OpenSoundControl] + len(input_items.config[InputType.OpenSoundControl])

        if event.event_type in (
            InputType.JoystickAxis,
            InputType.JoystickButton,
            InputType.JoystickHat,
        ):
            # Generate a mapping from axis index to linear axis index
            # axis_index_to_linear_index = {}
            item: InputItem
            item_found: InputItem = None
            index: int

            for index, item in self.getFilteredMap():
                if item.input_type == event.event_type and item.input_id == event.identifier:
                    item_found = item
                    break
            if item_found:
                return index

            return 0

        else:
            return offset_map[event.event_type] + event.identifier - 1

    def __len__(self):
        return self.rows()


class InputItemListView(AbstractPaginatedView):
    """View displaying the contents of an InputItemListModel. Used in the left panel of the main UI to display inputs."""

    updated = Signal()  # fires when the data is updated

    # Conversion from input type to a display name
    type_to_string: ClassVar[dict[InputType, str]] = {
        InputType.JoystickAxis: "Axis",
        InputType.JoystickButton: "Button",
        InputType.JoystickHat: "Hat",
        InputType.Keyboard: "",
        InputType.KeyboardLatched: "(latched)",
        InputType.OpenSoundControl: "OSC",
        InputType.Midi: "Midi",
    }

    def __init__(
        self,
        parent=None,
        name="Not set",
        custom_widget_handler: Callable | None = None,
        selection_changed_handler: Callable[[InputItemWidget, InputItemWidget]] | None = None,
        mapping_changed_handler: Callable[[InputItemWidget, str]] | None = None,
        device_guid: dinput.GUID | uuid.UUID | str = None,
        blank_message: str = "No data",
        enable_filter: bool = False,
        model: InputItemListModel = None,
        filter: str = AbstractCallbackModel.DEFAULT_FILTER,
        page_size: int | None = None,  # number of items per page (automatic based on config)
    ):
        """Creates a new input item view instance

        :param parent: the parent of the widget
        :param name: name of the list
        :param custom_widget_handler: (list_view : InputItemListView, index : int, identifier : InputIdentifier, data, parent = None)
        :param selection_changed_handler: handler for widget selection changed (old_widget [none], new_widget [none])
        :param device_id: id of the device the list applies to (optional)
        :param blank_message: text to display if there are no rows in the list
        :param mapping_changed_handler: handler for when the mapping of an input item changes

        """
        super().__init__(model=model, page_size=page_size, parent=parent)

        # default visible supported input types
        self.shown_input_types = [
            InputType.JoystickAxis,
            InputType.JoystickButton,
            InputType.JoystickHat,
            InputType.Keyboard,
            InputType.KeyboardLatched,
            InputType.OpenSoundControl,
            InputType.Midi,
        ]

        if not device_guid:
            raise ValueError("device_guid is required for InputItemListView")
        assert isinstance(model, InputItemListModel), "invalid model for list view - must be an InputItemListModel base type"
        assert gremlin.util.is_ui_thread()

        self.filter = filter
        self.pushSuspended()
        self.name = name
        self._device_guid = device_guid
        self._device = gremlin.joystick_handling.getDevice(device_guid)
        self._current_index = -1  # nothing selected
        self._requested_selected_index = -1  # selection requested (if -1 will use the current index instead
        self.custom_widget_handler = custom_widget_handler
        self.mapping_changed_handler = mapping_changed_handler
        self._selection_change_callbacks = []
        self._model_hash = None  # model hash key
        self._mapping_description = None

        self._last_selected_widget: InputItemWidget = None  # holds a reference to the last widget selected in the list

        self._blank_message = blank_message
        self._enable_filter = enable_filter
        self.setMinimumWidth(200)

        # Create required UI items
        self.main_layout = QtWidgets.QVBoxLayout(self)

        if enable_filter:
            self._warning_widget = QWarningWidget(
                text="Some inputs are currently filtered",
                icon=Icons.warningIcon(Color().blueColor()),
                tooltip="One or more inputs in this list are currently filtered.  Change the filter settings to show them.",
            )
            self.main_layout.addWidget(self._warning_widget)
        else:
            self._warning_widget = None

        # use a stack to display either the inputs or no data
        self._stacked_widget = QtWidgets.QStackedWidget()
        self.main_layout.addWidget(self._stacked_widget)

        self._scroll_area = QtWidgets.QScrollArea()
        self._scroll_area.setWidgetResizable(True)
        # self._scroll_area.verticalScrollBar().valueChanged.connect(self._on_scrollbar_value_changed)

        self._scroll_widget, self._scroll_layout = getVContainer()
        self._scroll_widget.setContentsMargins(2, 2, 2, 2)

        # Configure the scroll area
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setWidget(self._scroll_widget)
        self._scroll_spacer_widget = None  # spacer widget to move items up if too few
        self._pending_scroll_widget = None

        # Add the scroll area to the main layout
        self.main_layout.addWidget(self._scroll_area)

        el = gremlin.event_handler.EventListener()
        # el.mapping_changed.connect(self._mapping_changed)
        el.sync_input.connect(self._sync_input)

        self._drawn_once = False  # true if the list has been redrawn at least once
        self._redraw_lock = False
        self._suspend_stack = 0
        self._redraw_selected_index = -1  # index of the item to select on redraw (ignored if -1)

        self._widget_map = {}  # map of input item to input widget [model index : int] -> inputitemwidget
        self._input_item_map = {}  # map of input item to input widget [input_item] -> inputitemwidget
        self.row_cache_limit = 0  # views with stable inputs may retain recently filtered rows
        self._cached_rows = {}

        widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(widget)
        border_color = Color().borderColor()
        background_color = Color().backgroundColor()
        widget.setStyleSheet(f"""
            .QWidget {{ background-color: {background_color}; border: 1px solid {border_color};
            QLabel {{ background-color: {background_color}; }}
         }}""")
        # widget.setFixedHeight(50)
        label = QtWidgets.QLabel(blank_message)
        label.setStyleSheet(f"background-color: {background_color};")
        layout.addWidget(label, alignment=QtCore.Qt.AlignTop)

        self._blank_message_widget = widget

        self._stacked_widget.addWidget(widget)  # index 0
        self._stacked_widget.addWidget(self._scroll_area)  # index 1

        # initial display is blank
        self.showBlank()

        if selection_changed_handler:
            self.addSelectionChangeCallback(selection_changed_handler)

        # load data and update
        self.popSuspended(emit=False)

    def _item_count(self) -> int:
        """gets the number of inputs matching this view's filter across all pages"""
        return self.model.count(filter=self.filter) if self.model is not None else 0

    def unfilteredCount(self) -> int:
        """gets the number of input items in the model without any filtering"""
        return self.model.unfilteredCount() if self.model is not None else 0

    def setRedrawSelectedIndex(self, index: int):
        """sets the index of the item to select on redraw (ignored if -1)"""
        self._redraw_selected_index = index

    def itemAt(self, index: int):
        """gets the input item as the specified index, None if the index is invalid or the model isn't set"""
        if self.model is not None:
            return self.model.filteredItemAt(index, filter=self.filter)
        return None

    def indexOf(self, input_item: InputItem):
        """gets the index of the input item if in the model"""
        if self.model is not None:
            return self.model.indexOf(input_item)
        return -1

    def addSelectionChangeCallback(self, callback: Callable):
        """adds a selection change callback"""
        assert callable(callback), "invalid callback"
        if callback not in self._selection_change_callbacks:
            self._selection_change_callbacks.append(callback)

    def removeSelectionChangeCallback(self, callback: Callable):
        """removes a selection change callback"""
        if callback in self._selection_change_callbacks:
            self._selection_change_callbacks.remove(callback)

    def _fireSelectionChangeCallbacks(self, old_widget: InputItemWidget, new_widget: InputItemWidget, emit=True):
        """fires the selection change callbacks"""
        for callback in self._selection_change_callbacks:
            callback(old_widget, new_widget, emit)

    def count(self) -> int:
        """gets the number of input items displayed"""
        return len(self._widget_map)

    def setBlankMessage(self, message: str | None = None):
        """sets the blank message, set to None to disable"""
        gremlin.util.InvokeUiMethod(self._set_blank_message_ui, message)

    def _set_blank_message_ui(self, message: str):
        self._blank_message = message
        self._blank_message_widget.setText(message or "")
        self._stacked_widget.setCurrentIndex(0 if message is not None else 1)

    def showBlank(self):
        gremlin.util.InvokeUiMethod(self._show_blank_ui)

    def _show_blank_ui(self):
        """displays a blank page"""
        if not Shiboken.isValid(self) or not Shiboken.isValid(self._stacked_widget):
            return
        if self._stacked_widget is not None:
            self._stacked_widget.setCurrentIndex(0)

    def showContent(self):
        """displays the content page"""
        gremlin.util.InvokeUiMethod(self._show_content_ui)

    def _show_content_ui(self):
        if not Shiboken.isValid(self) or not Shiboken.isValid(self._stacked_widget):
            return
        if self._stacked_widget is not None:
            self._stacked_widget.setCurrentIndex(1)

    def _sync_input(self, input_item):
        gremlin.util.InvokeUiMethod(self._sync_input_ui, input_item)

    def _sync_input_ui(self, input_item):
        if not Shiboken.isValid(self) or not Shiboken.isValid(self._scroll_layout):
            return

        # warning display for fitered inputs
        if self._model:
            if self._warning_widget:
                self._warning_widget.setVisible(self._model.isFiltered())
        else:
            # no model - nothing to do
            if self._warning_widget:
                self._warning_widget.setVisible(False)
            self._clear_widgets()
            return

        if self.model.hasInputItem(input_item):
            index = self.model.indexOf(input_item, filter=self.filter)
            if index == -1:
                return

            if self.paginated:
                # select the page the item is in first
                page_start, page_end = self.pageRange()
                if not page_start <= index < page_end:
                    self.showIndex(index)

            # select the item within the page
            self.scrollToIndex(index)

    def scrollToInput(self, input_item):
        self._sync_input(input_item)

    @property
    def current_index(self) -> int:
        return self._current_index

    def setCurrentIndex(self, index: int, emit=True):
        gremlin.util.InvokeUiMethod(self._set_current_index_ui, index, emit)

    def _set_current_index_ui(self, index: int, emit=True):
        """sets the current index"""
        if self._current_index != index:
            widget = self.widget(index)
            if widget:
                self._select_item_ui(index, emit)

    @property
    def current_device(self):
        """gets the device associated with this list view"""
        return self._device

    def _mapping_changed(self, item_data):
        gremlin.util.InvokeUiMethod(self._mapping_changed_ui, item_data)  # to UI thread if needed

    def _mapping_changed_ui(self, item_data):
        """mapping changed"""
        for index in range(self.model.rows()):
            data = self.model.data(index)
            if data != item_data:
                continue
            self.redraw_index(index)

    def limit_input_types(self, types):
        """Limits the items shown to the given types.

        :param types list of input types to display
        """
        self.shown_input_types = types
        self.model.setAllowedInputTypes(types)  # changes the model to show only the selected types

    def removeRow(self, index):
        """removes the item at the given index"""

        # deselect the current item and pick the next one
        next_index = index + 1 if index + 1 < self.model.rows() else index - 1 if index - 1 >= 0 else None
        if next_index is not None:
            self.selectItemAt(next_index)

        input_item = self.itemAt(index)
        if input_item:
            self.model.remove(input_item)

            # pick a new index if the item was selected
            rowcount = self.model.rows()
            if rowcount == 0:
                new_index = -1
            else:
                # reselect the item at the new index if possible
                new_index = index
                if new_index >= rowcount:
                    new_index = 0

            self._redraw_selected_index = new_index
            self.redraw(True)

    def getWidgets(self):
        """gets the list of widgets in the list view"""
        if not Shiboken.isValid(self._scroll_layout):
            return
        widgets = gremlin.util.get_layout_widgets(self._scroll_layout)
        return widgets

    def widget(self, index):
        """gets a specific widgets at the given index"""
        if index != -1 and index in self._widget_map:
            return self._widget_map[index]

        # if __debug__:
        #     if index != -1:
        #         syslog.warning(f"InputItemListView: widget not found for index {index}")
        #         syslog.warning("Valid indices:")
        #         for valid_index in self._widget_map.keys():
        #             syslog.warning(f"  {valid_index}  {self._widget_map[valid_index]}")
        #         pass
        return None

    def getWidgetForInputItem(self, input_item: InputItem):
        """gets the corresponding widget for the given input item"""
        index = self.model.indexOf(input_item)
        return self.widget(index)

    def getInputItemIndex(self, input_item: InputItem):
        """gets the index in the list of a particular input"""
        return self.model.indexOf(input_item)

    def getWidgetAt(self, index: int) -> InputItemWidget:
        """gets the widget at the given index"""
        return self.widget(index)

    def scrollToWidget(self, widget):
        """scrolls to a specific widget in the list"""
        if widget is not None:
            self._scroll_to_item(widget)

    def scrollToIndex(self, index):
        """scrolls to a specific index"""
        widget = self.widget(index)
        if widget is not None:
            self._scroll_to_item(widget)

    def _clear_widgets(self):
        """clears the scroll area widgets"""
        widgets = list(self._widget_map.values())
        widgets.extend(self._cached_rows.values())
        self._cached_rows.clear()
        self._widget_map.clear()
        self._input_item_map.clear()
        for widget in widgets:
            gremlin.util.delete_widget(widget)
        gremlin.util.clear_widget_references(self)

    def _cleanup_ui(self):
        """clears this list view"""
        self._clear_widgets()
        self._selection_change_callbacks.clear()
        super()._cleanup_ui()

    def create_ui(self):
        """creates or recreates the contents of the input list view (left side input selector)"""
        if not Shiboken.isValid(self):
            return
        if not Shiboken.isValid(self._scroll_layout):
            return
        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_ui_level(1)
        # verbose = True

        if verbose:
            syslog.info(f"InputItemListView: device:[{self.current_device.name}] create ui")
        try:
            # self.setUpdatesEnabled(False)
            # self.setUpdatesEnabled(False)  # disable updates

            # remember the currently selected input
            selected_input_item = self.getSelectedItem()

            with QtCore.QSignalBlocker(self):
                # clear the widgets
                # self._clear_widgets()

                # list of existing input items in the list view that have widgets
                existing_input_items = dict.fromkeys(self._input_item_map)
                self._widget_map.clear()  # rebuild the index to widget map

                if self.model is not None:
                    if verbose:
                        syslog.info(
                            f"ListView: create widgets for [{self.model.display_name}] - included: [{self.model.filteredCount()}] unincluded: [{self.model.unfilteredCount()}]"
                        )

                    page_start, page_end = self.pageRange()
                    data = list(self.model.getFilteredMap(filter=self.filter))[page_start:page_end]
                    for model_index, input_item in data:
                        assert isinstance(input_item, InputItem), "invalid input item"
                        assert isinstance(model_index, int), "invalid index"
                        new_widget = True  # assume creating a new widget
                        widget = None

                        if __debug__:
                            time_start = time.perf_counter()

                        # indicate input item is processed from the list of existing inputs
                        if input_item in existing_input_items:
                            del existing_input_items[input_item]
                            new_widget = False

                            # re-use existing
                            if input_item in self._input_item_map:
                                widget = self._input_item_map[input_item]
                                self._scroll_layout.removeWidget(
                                    widget
                                )  # remove the existing widget because position may have changed so it's added at the right spot

                        elif input_item in self._cached_rows:
                            widget = self._cached_rows.pop(input_item)
                            self._input_item_map[input_item] = widget
                            widget.show()
                            new_widget = False

                        if not widget:
                            # create new input widget
                            identifier = InputIdentifier(
                                input_item.input_type,
                                input_item.device_guid,
                                input_item.input_id,
                                input_item.device_type,
                                input_item.input_name or input_item.display_name,
                                is_axis=input_item.is_axis,
                                is_button=input_item.is_button,
                                input_item=input_item,
                            )

                            if self.custom_widget_handler:
                                # get the widget from the custom handler
                                widget: InputItemWidget = self.custom_widget_handler(
                                    self,
                                    model_index,
                                    identifier,
                                    input_item,
                                    parent=self._scroll_layout,
                                )
                                assert isinstance(widget, InputItemWidget), "custom handler returned an invalid widget "
                                if widget.index == -1:
                                    # use the default model index
                                    widget.index = model_index

                                assert widget.index != -1, "custom handler should index the inputwidget"
                                widget.addSelectionChangeCallback(self._handle_widget_selection_changed)  # hook selection changes

                                assert widget is not None, "Custom widget handler didn't return a widget"
                            else:
                                # create a standard input widget
                                widget = InputItemWidget(
                                    input_item,
                                    selection_changed_callback=self._handle_widget_selection_changed,
                                    model_index=model_index,
                                    mapping_changed_callback=self._handle_mapping_changed,
                                )
                                if input_item.input_type == InputType.JoystickAxis:
                                    prefix = "dark_" if gremlin.shared_state.is_dark_theme else ""
                                    widget.setIcon(f"{prefix}joystick.png")
                                elif input_item.input_type == InputType.JoystickButton:
                                    widget.setJoystickButtonIcon()
                                elif input_item.input_type == InputType.JoystickHat:
                                    widget.setIcon("ei.fullscreen")

                            input_item.setInputWidget(widget)  # keep a reference to the input widget
                            widget.index = model_index

                        if new_widget:
                            # handle new widget updates
                            widget.create_action_icons(input_item)
                            # set the description based on the mapping description
                            widget.setDescription(input_item.description)
                            # id update
                            widget._update_container_id()

                            widget.edit.connect(self._create_edit_callback(input_item))
                            widget.edit_curve.connect(self._create_edit_curve_callback(input_item))
                            widget.delete_curve.connect(self._create_delete_curve_callback(input_item))
                            widget.closed.connect(self._create_closed_callback(input_item))

                            if verbose:
                                syslog.info(
                                    f"\t added input for: [{model_index:02d}] type: {InputType.to_string(input_item.input_type)} input id: [{input_item.input_id}] id: {input_item.id}"
                                )

                            # add new widget to the input map
                            self._input_item_map[input_item] = widget

                        if verbose and __debug__:
                            time_end = time.perf_counter()
                            elapsed = time_end - time_start
                            syslog.info(
                                f"\t added input for: [{model_index:02d}] type: {InputType.to_string(input_item.input_type)} input id: [{input_item.input_id}] id: {input_item.id} time: [{elapsed:.6f}]"
                            )

                        # store a reference to this widget for the model
                        assert widget is not None, "widget should not be None"
                        self._widget_map[model_index] = widget

                        self._scroll_layout.addWidget(widget)

                        widget.index = model_index  # assigned index from the model

                    if existing_input_items:
                        # some widgets were removed - delete them
                        for input_item in existing_input_items:
                            if input_item in self._input_item_map:
                                widget = self._input_item_map[input_item]
                                widget.hide()
                                self._scroll_layout.removeWidget(widget)
                                if self.row_cache_limit:
                                    widget._set_selected_ui(False, emit=False)
                                    self._cached_rows[input_item] = widget
                                    if len(self._cached_rows) > self.row_cache_limit:
                                        gremlin.util.delete_widget(self._cached_rows.pop(next(iter(self._cached_rows))))
                                else:
                                    gremlin.util.delete_widget(widget)

                                del self._input_item_map[input_item]

                    # move the spacer to the bottom of the scroll area
                    if self._scroll_spacer_widget:
                        self._scroll_layout.removeItem(self._scroll_spacer_widget)
                    else:
                        # no spacer created yet
                        self._scroll_spacer_widget = QtWidgets.QSpacerItem(
                            0,
                            0,
                            QtWidgets.QSizePolicy.Expanding,
                            QtWidgets.QSizePolicy.Expanding,
                        )

                    # re-add at the bottom
                    self._scroll_layout.addSpacerItem(self._scroll_spacer_widget)

            count = len(self._widget_map)
            if count == 0:
                if verbose:
                    syslog.info("\tFound no content to display.")
                self.showBlank()
            else:
                self.showContent()

            # handle default selection on view population
            if self._widget_map:
                # has widgets
                index = self._requested_selected_index
                if index == -1:
                    index = self._current_index
                if index == -1:
                    index = self.pageRange()[0]
                selected_input_item = self._widget_map.get(index, None)
        finally:
            index = -1
            if selected_input_item:
                # select the old input that was previously selected before the update if it's still there
                index = selected_input_item.index
            if index is None or index == -1 and self._widget_map:
                index = self.pageRange()[0]  # selection is not on this page - pick the first item of the page
            # Filtering can replace the input at the same row. The mapping
            # panel must follow the new widget even when its index is unchanged.
            if index != -1 and self._current_index != index or self._last_selected_widget is not self.widget(index):
                self.selectItemAt(index)

    def onItemChanged(self, model, index: int, new_item, old_item, operation):
        """override by derived classes as needed"""
        super().onItemChanged(model, index, new_item, old_item, operation)
        match operation:
            case "add":
                # handle add operation
                self._redraw_pending = True
                self._redraw_force = True  # force a complete redraw on next redraw cycle when drawing is allowed again
        self.redraw()  # update if needed

    def _apply_pending_selection_page(self):
        """moves to the page holding a pending selection request without redrawing"""
        if not self.paginated:
            return
        target = self._redraw_selected_index if self._redraw_selected_index != -1 else self._requested_selected_index
        if target < 0 or target >= self._item_count():
            return
        page = self.pageOfIndex(target)
        if page != self._page_index:
            self._page_index = page
            self.page_changed.emit(page, self.page_count)

    def redraw(self, force: bool = False):
        # assert inspect.stack()[1].function == "_fireChanged", "redraw should only be called due to a model trigger"
        gremlin.util.InvokeUiMethod(self._redraw_ui, force)  # ensure on UI thread

    def _redraw_ui(self, force: bool = False):
        """Redraws the entire view.  must be on UI thread"""

        """Redraws the entire model.
        """

        if gremlin.shared_state.is_redraw_suspended():
            return  # don't redraw

        self._apply_pending_selection_page()

        hash_key = self._get_hash_key(self.filter)
        changed = force or (hash_key != self._model_hash)
        if not changed:
            return  # no changes detected, skip redraw
        # model has changed - redraw
        # if "state" in self.model.display_name.lower():
        #     syslog.info("States in model:")
        #     for input_item in self.model.getFilteredItems(self.filter):
        #         syslog.info(f" - {input_item.display_name}")
        #     syslog.info(f"Hash value: {hash_key}")
        #     pass

        self._model_hash = hash_key

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_ui_level(1)
        # verbose = True

        force = force or self._redraw_force
        if verbose and force:
            syslog.info("input item list view - force redraw")

        if self._redraw_lock:
            if verbose and self._redraw_force:
                syslog.info("input item list view - redraw already in progress")
            return

        wm = gremlin.worker.WorkManager()
        widget_count = 0  # number of displayed input item widgets
        try:
            # hourglass cursor to indicate redraw in progress
            wm.pushCursor()
            self._redraw_lock = True
            if not changed:
                # compare rows
                model_count = self.model.count()  # widgets that should be displayed
                widget_count = self.getInputItemWidgetCount()
                input_items = self.model.getFilteredItems()
                if verbose:
                    syslog.info("List view model inputs:")
                    for input_item in input_items:
                        syslog.info(f" - {input_item.display_name}")
                if model_count == widget_count:
                    # check to see if the widgets match the inputs
                    for input_item in input_items:
                        if input_item.id not in self._widget_map:
                            force = True
                            changed = True
                            break
                else:
                    changed = True

            if force or changed:
                # create if the first time or if the model changed
                if verbose:
                    syslog.info("InputItemListView: redraw")
                self.create_ui()
                self._drawn_once = True
                widget_count = self.getInputItemWidgetCount()

            model_count = len(self.model)

            if self._redraw_selected_index != -1 and self._redraw_selected_index < model_count:
                self.setCurrentIndex(self._redraw_selected_index)
                self._redraw_selected_index = -1
            else:
                if self.current_index == -1 and model_count > 0:
                    self.setCurrentIndex(self.pageRange()[0])  # pick the first item if nothing is selected now

            # reselect input and make visible
            widget = self.widget(self.current_index)
            if widget:
                self._deselect_all_ui()  # deselect all first
                if not widget.selected:
                    # ensure selected
                    widget._set_selected_ui(True, emit=False)
                self.scrollToWidget(widget)
        finally:
            # toggle blank/content view
            self._redraw_lock = False
            self._redraw_force = False
            self._redraw_pending = False
            self.resetModelChanged()  # indicate changes are handled
            if self._item_count() == 0:
                self.showBlank()
            else:
                self.showContent()

            el = gremlin.event_handler.EventListener()
            el.device_mapping_changed.emit(self._device.device_id)

            wm.popCursor()

    def _deselect_all_ui(self):
        """Deselects all input item widgets."""
        assert gremlin.util.is_ui_thread(), "Must be called from the UI thread"
        for widget in self._widget_map.values():
            if widget.selected:
                widget._set_selected_ui(False, emit=False)

    def getInputItemWidgetCount(self):
        """gets the number of input widgets in the list"""
        return len(self._widget_map)

    def redraw_index(self, index: int):
        if not gremlin.shared_state.is_running:
            gremlin.util.InvokeUiMethod(self._redraw_index_ui, index)  # ensure on UI thread

    def _redraw_index_ui(self, index: int):
        """Redraws the view entry at the given index.

        :param index the index of the entry to redraw
        """
        assert gremlin.util.is_ui_thread(), "Must be called from the UI thread"

        if not Shiboken.isValid(self):
            # garbage collected
            return

        if gremlin.shared_state.is_redraw_suspended():
            return

        if self.model is None:
            return

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)

        data = self.model.data(index)
        if data is not None and data.id in self._widget_map:
            widget = self._widget_map[data.id]
            if self.custom_widget_handler:
                widget.update_display()
            else:
                widget.create_action_icons(data)
                widget.setDescription(data.description)
                widget.setInputDescription(data.display_name)

            if verbose:
                syslog.info(f"InputItemListView: redraw input item: index: [{index}] id: {data.id}")
        else:
            if verbose:
                syslog.info(f"InputItemListView: redraw input item: widget not found for index: [{index}]")

    def _create_edit_callback(self, input_item: InputItem):
        """Creates a callback handling the edit action of an input widget

        :param index the index of the item to create the callback for
        :return callback to be triggered when the item at the provided index
            is selected
        """
        return lambda x: self._edit_item_cb(input_item)

    def _create_edit_curve_callback(self, input_item: InputItem):
        return lambda: self._edit_curve_item_cb(input_item)

    def _create_delete_curve_callback(self, input_item: InputItem):
        return lambda: self._delete_curve_item_cb(input_item)

    def _create_closed_callback(self, input_item: InputItem):
        """Creates a callback handling the close action of an input widget

        :param input_item the input item to create the callback for
        :return callback to be triggered when the item at the provided index
            is selected
        """

        # get the index for this widget
        return lambda x: self._close_item_cb(input_item)

    def _close_item_cb(self, input_item: InputItem):
        """remove a particular input"""

        # The emitting widget may already have been destroyed during a redraw.
        def current_index():
            if not Shiboken.isValid(self) or self.model is None:
                return -1
            index = self.model.indexOf(input_item, filter=self.filter)
            return index if index >= 0 and self.itemAt(index) is input_item else -1

        index = current_index()
        if index < 0:
            return
        if input_item.containers or input_item.input_type == InputType.KeyboardLatched:
            if not ConfirmBox(
                "Delete confirmation",
                "This will delete associated actions for this entry.\nAre you sure?",
            ):
                return
            # The modal dialog runs a nested event loop and the row may have moved.
            index = current_index()
        if index >= 0:
            self._confirmed_close(index)

    def _confirmed_close(self, index):
        # item = self.model.data(index)
        # self.item_closed.emit(self, index, item)  # widget, index, data

        # widget = self.itemAt(index)
        # input_item = widget.input_item

        self.removeRow(index)

    def _edit_item_cb(self, input_item: InputItem):
        """emits the edit event along with the item being edited"""
        index = self.model.indexOf(input_item)
        self.item_edit.emit(self, index, input_item)  # widget, index, data

    def _edit_curve_item_cb(self, input_item: InputItem):
        index = self.model.indexOf(input_item)
        self.item_edit_curve.emit(self, index, input_item)
        el = gremlin.event_handler.EventListener()
        el.curve_edit.emit(index, input_item)

    def _delete_curve_item_cb(self, input_item: InputItem):
        index = self.model.indexOf(input_item)
        self.item_delete_curve.emit(self, index, input_item)
        el = gremlin.event_handler.EventListener()
        el.curve_delete.emit(index, input_item)

    def _update_value_changed(self, index: int, value: float):
        self.item_input_value_changed.emit(self, index, self.model.data(index), value)

    def update_item(self, index):
        """update the widget with new data"""
        widget = self.widget(index)
        if not widget:
            self._select_item_ui(index)
            widget = self.widget(index)
        if widget:
            widget.update_display()

    def unselect_item(self, index):
        """unselects an item"""

    def _handle_widget_selection_changed(self, widget: InputItemWidget):
        """Handle a widget selection change without the extra worker queue/busy-wait loop."""
        if widget is None or not widget.selected:
            return
        if widget.index == self._current_index and widget is self._last_selected_widget:
            return

        if gremlin.util.is_ui_thread():
            self._execute_widget_selection_changed(widget)
        else:
            gremlin.util.InvokeUiMethod(self._execute_widget_selection_changed, widget)

    def _handle_mapping_changed(self, widget: InputItemWidget, operation: str = "update"):
        """called when the input item widget reports a mapping change for its associated input item"""
        if self.mapping_changed_handler:
            self.mapping_changed_handler(widget.input_item, operation)

    def _execute_widget_selection_changed(self, widget: InputItemWidget):
        if gremlin.shared_state.is_running:
            return
        assert gremlin.util.is_ui_thread(), "must run on Ui thread"

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(
                f"InputListView: input widget selected callback: [{widget.input_item.device_name}] [{widget.input_item.display_name}]  selected [{widget.selected}]"
            )

        if not widget.selected:
            return

        index = widget.index
        if self._current_index == index and widget is self._last_selected_widget:
            return

        old_widget = self._last_selected_widget
        if old_widget is not None and old_widget is not widget:
            old_widget.setSelected(False, False)
            self.item_selected.emit(self._current_index, False)

        self._current_index = index
        self._last_selected_widget = widget

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_inputs or config.verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"InputItemListView: trigger selection for index [{index}]")

        self._fireSelectionChangeCallbacks(old_widget, widget, emit=False)
        self.item_selected.emit(index, True)

    def selectItemAt(self, index, emit=True, force=False, user_selected=False):
        """selects an input by index"""
        gremlin.util.InvokeUiMethod(self._select_item_ui, index, emit, force, user_selected)

    def selectInputItemAt(self, index, emit=True, force=False, user_selected=False):
        """selects the input item at the specified index"""
        gremlin.util.InvokeUiMethod(self._select_item_ui, index, emit, force, user_selected)

    def selectInputItem(self, input_item: InputItem, emit=True, force=False, user_selected=False):
        """selects the input"""
        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_inputs or config.verbose_mode_ui_level(1)
        index = self.indexOf(input_item)
        if index != -1:  # found
            if verbose:
                syslog.info(f"InputItemListView: select input [{input_item.display_name}] index [{index}]")
            gremlin.util.InvokeUiMethod(self._select_item_ui, index, emit, force, user_selected)
        else:
            if verbose:
                syslog.info(f"InputItemListView: select input [{input_item.display_name}] FAIL - input not found in the list]")

    def _select_item_ui(self, index, emit=True, force=False, user_selected=False):
        """Handles selecting a specific item.  this is called whenever an input item is selected

        :param index:the index of the item being selected
        :param emit: flag indicating whether or not a signal is to be emitted when the item is being selected
        :param force: forces an update
        """

        if gremlin.shared_state.is_running:
            return

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_inputs or config.verbose_mode_ui_level(1)

        if verbose:
            syslog.info(f"InputItemListView: request to select input index: [{index}]")
        if not Shiboken.isValid(self._scroll_area):
            return

        model: InputItemListModel = self.model
        if not self._widget_map:
            # no widgets in the list to select - view not populated yet
            if verbose:
                syslog.infog(f"\tno widgets in the input list - requesting index [{index}] when the widgets are loaded")
            self._requested_selected_index = index  # requested selection for when the widget is redrawn
            return

        widget = None  # the widget to select

        # If the index is actually an event we have to correctly translate the
        # event into an index, taking the possible non-contiguous nature of
        # axes into account
        if isinstance(index, gremlin.event_handler.Event):
            event = index
            if event.action_id:
                index = self.mode.action_id_to_index(event.action_id)
            else:
                index = model.event_to_index(event)

        if self.paginated and not self._redraw_lock and index >= 0:
            page_start, page_end = self.pageRange()
            if not page_start <= index < page_end:
                # redrawing the target page selects the requested index
                self._requested_selected_index = index
                self.showIndex(index)
                return

        if index == -1:
            # always reset things if the index is the clear value of -1
            force = True

        if not force and self._current_index == index:
            if verbose:
                syslog.info(f"\tindex [{index}] is already selected")
            widget: InputItemWidget = self.widget(index)
            if widget and widget is self._last_selected_widget and widget.selected:
                widget.trigger()
                return  # nothing to do if the current index is the same as the new index

        if index == -1:
            # get the first selected widget - if any
            widget = next((w for w in self._widget_map.values() if w.selected), None)
            if not widget:
                # select the first one
                widget = self.widget(0)
            if widget:
                index = widget.index  # index is 1 based, widget index is 0 based

        if self.itemAt(index) is None:
            if verbose:
                syslog.warning(f"\tindex [{index}] is not visible")
            return

        self._deselect_all_ui()  # remove any current selection
        last_widget = self._last_selected_widget

        if widget is None:
            widget = self.widget(index)

        assert widget is not None, f"widget [{index}] not found in list - check index"
        widget._set_selected_ui(True, emit=False)
        self._current_index = index
        self._requested_selected_index = -1  # indicate no more request
        self._last_selected_widget = widget
        self._fireSelectionChangeCallbacks(last_widget, widget)  # trigger updates on selection change if any
        self._ensure_visible_ui(widget)  # ensure the selected widget is visible in the scroll area

        return (widget,)

    def getSelectedItem(self) -> InputItem:
        """gets the currently selected input item"""
        return self.itemAt(self._current_index)

    def getSelectedWidget(self) -> InputItemWidget:
        """gets the currently selected input widget"""
        index = self._current_index
        if index in self._widget_map:
            return self._widget_map[index]
        return None

    def clearSelection(self, emit=True):
        widgets = [w for w in gremlin.util.get_layout_widgets(self._scroll_layout)]
        for w in widgets:
            w.setSelected(False, emit=emit)

    def currentIndex(self) -> int:
        """gets the currently selected index, -1 if no selection or list is empty"""
        return self._current_index

    def _create_scroll_callback(self, widget):
        return lambda: self._scroll_to_item(widget)

    def ensureInputVisible(self, input_item: InputItem):
        """ensures the specified input is visible in the input list view"""
        # find the input widget for this input type
        gremlin.util.InvokeUiMethod(self._ensure_input_visible_ui, input_item)

    def _ensure_input_visible_ui(self, input_item: InputItem):
        """ensures the specified input item is visible, must be called from UI thread"""
        assert gremlin.util.is_ui_thread(), "Must be called from the UI thread"
        widget = self._input_item_map.get(input_item, None)
        if widget:
            self._scroll_to_item_ui(widget)

    def ensureSelectedVisible(self):
        """ensures the currently selected widget is visible in the input list view"""
        widget = self.getSelectedWidget()
        if widget:
            self.ensureVisible(widget)

    def ensureVisible(self, widget):
        """makes the widget visible in the scroll area, if it is not already visible"""
        # gremlin.util.singleShot(self._create_scroll_callback(widget))
        if gremlin.util.is_ui_thread():
            self._scroll_to_item_ui(widget)
        else:
            gremlin.util.InvokeUiMethod(self._scroll_to_item_ui, widget)

    def _ensure_visible_ui(self, widget):
        """ensures the widget is visible, must be called from UI thread"""
        assert gremlin.util.is_ui_thread(), "Must be called from the UI thread"
        self._scroll_to_item_ui(widget)

    def ensureVisibleIndex(self, index):
        """makes the widget at the given index visible in the scroll area, if it is not already visible"""
        widget = self.widget(index)
        if widget:
            self.ensureVisible(widget)

    def _scroll_to_item(self, widget):
        gremlin.util.InvokeUiMethod(self._scroll_to_item_ui, widget)

    def _scroll_to_item_ui(self, widget):
        if self._pending_scroll_widget is None:
            # wait for the scrollbar to refresh before scrolling to the item
            QtCore.QTimer.singleShot(0, self, self._prepare_scroll_to_item_ui)
        self._pending_scroll_widget = widget

    def _prepare_scroll_to_item_ui(self):
        if self._pending_scroll_widget is None:
            return
        if self._scroll_layout is None or not Shiboken.isValid(self._scroll_layout):
            self._pending_scroll_widget = None
            return
        self._scroll_layout.activate()
        # update the geometry of the layout and then make the item visible
        QtCore.QTimer.singleShot(0, self, self._flush_scroll_to_item_ui)

    def _flush_scroll_to_item_ui(self):
        widget = self._pending_scroll_widget
        self._pending_scroll_widget = None
        if widget is None or not Shiboken.isValid(widget) or self.widget(widget.index) is not widget:
            return

        # The scroll area may have been cleared since the timer was queued.
        scroll_area = self._scroll_area
        if scroll_area is None or not Shiboken.isValid(scroll_area):
            return
        scroll_area.ensureWidgetVisible(widget, 0, 0)

    def __len__(self):
        return self.count()


class ConditionContainer:
    """holds conditions for containers"""

    def __init__(self):
        self._id = gremlin.util.get_guid()  # unique GUID of this container
        self.activation_condition = BaseActivationCondition(target=self, rule=ActivationRule.All)  # activation condition that applies to the container

    @property
    def condition_count(self):
        return len(self.activation_condition.conditions)

    @property
    def id(self):
        return self._id

    def setId(self, value: str):
        """sets the ID"""
        self._id = value

    def setContainer(self, container: AbstractContainer):
        assert isinstance(container, AbstractContainer), "invalid container"
        self.activation_condition.setContainer(container)
        # self._container = container

    def get_container(self):
        return self.activation_condition.container
        # return self._container


class AbstractContainer(BaseProfileData, ConditionContainer):
    """Base class for action container related information storage."""

    virtual_button_lut: ClassVar[dict[InputType, type | None]] = {
        InputType.JoystickAxis: gremlin.base_buttons.VirtualAxisButton,
        InputType.JoystickButton: None,
        InputType.JoystickHat: gremlin.base_buttons.VirtualHatButton,
        InputType.KeyboardLatched: None,
        InputType.Keyboard: None,
        InputType.OpenSoundControl: None,
        InputType.Midi: None,
    }

    # id_changed = Signal(str, str) # fires when id changes (old_id, new_id)

    # default allowed input types = all
    input_types = InputType.to_list()

    # by default the container works with either axis or momentary inputs
    axis_only = False
    preserve_empty_action_sets = False

    interaction_types: ClassVar[
        list[Interactions]
    ] = []  # list of allowed interactions for derived containers, if empty, the container does not allow interactions on actions sets

    def __init__(
        self,
        parent: InputItem | gremlin.profile_graph.ProfileContainerNode,
        node=None,
        custom_parse_callback: Callable | None = None,
        custom_generate_callback: Callable | None = None,
        custom_action_sets: bool = False,
        content_callback: Callable | None = None,
        extra_data: dict | None = None,
        priority: int = 0,
    ):
        """Creates a new instance.

        :param parent: the InputItem or ProfileContainerNode which is the parent to this action
        :param node: optional XML node for initialization
        :param custom_parse_callback: optional callback to use when parsing action set if it has additional data (node), returns an action set
        :param custom_generate_callback: optional callback to use when generating XML for the action set, returns an XML node
        :param custom_action_sets: indicates if the container uses custom action sets
        :param priority: execution priority of the container when multiple containers are defined, numeric, higher value means higher priority
        """
        import gremlin.profile_graph

        assert isinstance(parent, (InputItem, gremlin.profile_graph.ProfileContainerNode)), "invalid parent type"

        # must exist before parent call
        self._conditions = ConditionModel(self)
        self._activation_condition = BaseActivationCondition(self, ActivationRule.All)  # conditions
        self.mapping_conditions = []  # independent gates preserved when a linked mapping is detached
        self._content_callback = content_callback

        super().__init__(parent, extra_data=extra_data)

        self.parent = parent

        self._abstract_container_generating_xml = False  # true if generating
        self._action_sets = ActionSets(self, content_callback=content_callback)

        self.custom_action_sets = custom_action_sets  # true if the container uses custom action sets (need a converter to produce action_sets)
        self._priority = priority  # container execution priority when multiple containers are defined
        self._condition_enabled = True  # condition flag
        self._virtual_button_enabled = (
            True  # determines if the callbacks can be virtualized or not - if not - the callback is "raw" to the functor - action / container set
        )
        self._virtual_button_user_enabled = True  # determins if callbacks use the virtual button function - user set
        self.virtual_button = None
        self.current_view_type = None
        self.parent_node = node
        self.comment = None  # user comment
        self._description = None  # description
        self._callbacks_enabled = True  # callbacks are enabled by default for this container
        self._collapsed = False  # true if the container is collapsed
        self.actionsetParseCallback = custom_parse_callback  # callback to use when parsing action set if it has additional data (node), returns an action set
        self.actionsetGenerateCallback = custom_generate_callback  # callback to use when generating XML for the action set, returns an XML node
        self.actionsetCustomParseCallback = None  # callback for the complete action set parsing
        self.definition_mode = self.get_mode()

        self._container_changed_callbacks = []  # list of callbacks called when this container changes

        el = gremlin.event_handler.EventListener()
        el.virtual_button_changed.connect(self._virtual_button_changed)

        self._action_sets_callback = None  # callback to return different action sets if needed for containers that do their own thing

        # attached hardware device to this container
        input_item = None
        if isinstance(parent, gremlin.profile_graph.ProfileContainerNode):
            input_item = _get_input_item(parent)
            if not input_item:
                input_item = _get_input_item(parent)
        elif isinstance(parent, InputItem):
            input_item = parent

        if not input_item:
            input_item = _get_input_item(parent)
            if input_item is None:
                input_item = _get_input_item(parent)

        self._input_item = input_item
        assert input_item is not None
        # if input_item is not None:
        self.device_guid = input_item.device_guid
        self.device_input_id = input_item.input_id
        self.device_input_type = input_item.input_type
        self.device = gremlin.joystick_handling.getDevice(self.device_guid)
        self.extra_data = extra_data or {}

    def displayName(self) -> str:
        """returns the display name for this container"""
        if hasattr(self, "name"):
            return f"Container: [{self.name}] id: [{self.id}] Input: [{self._input_item.display_name if self._input_item else 'None'}]"

        return f"Container: [Unnamed] id: [{self.id}] Input: [{self._input_item.display_name if self._input_item else 'None'}]"

    @property
    def display_name(self) -> str:
        return self.displayName()

    def setPriority(self, priority: int):
        """sets the execution priority for this container"""
        self._priority = priority

    def getPriority(self) -> int:
        """returns the execution priority for this container"""
        return self._priority

    @property
    def priority(self) -> int:
        """returns the execution priority for this container"""
        return self._priority

    def setContentCallback(self, callback: Callable):
        """sets the content changed callback for this container"""
        self._content_callback = callback
        self.action_sets.setContentCallback(callback)

    def hasOutput(self) -> bool:
        """returns True if this container has output, meaning it contains an action that has output"""
        for action_set in self._action_sets:
            for action in action_set:
                if action.hasOutput():
                    return True
        return False

    def _fireChangeCallbacks(self):
        """fires the change callbacks for this container"""
        alive = []
        for callback in self._container_changed_callbacks:
            owner = getattr(callback, "__self__", None)
            if owner is not None:
                try:
                    if not Shiboken.isValid(owner):
                        continue
                except Exception:
                    continue
            try:
                callback(self)
            except RuntimeError:
                continue
            alive.append(callback)
        if len(alive) != len(self._container_changed_callbacks):
            self._container_changed_callbacks = alive

    def registerChangeCallback(self, callback: Callable):
        """registers a change callback for this container"""
        assert isinstance(callback, Callable), "invalid callback"
        if callback not in self._container_changed_callbacks:
            self._container_changed_callbacks.append(callback)

    def unregisterChangeCallback(self, callback: Callable):
        """unregisters a change callback for this container"""
        assert isinstance(callback, Callable), "invalid callback"
        if callback in self._container_changed_callbacks:
            self._container_changed_callbacks.remove(callback)

    def mapping_changed(self):
        """fires the mapping changed event to notify UI on mapping changes made to this container"""
        self._fireChangeCallbacks()

    @property
    def debug_name(self) -> str:
        """friendly display name"""
        return f"container: [{self.tag}] id: [{self.id!s}] {self.input_item.debug_name}"

    def getActionsSets(self) -> ActionSets:
        return self._action_sets

    def ensureActionSets(self):
        """convert to an action set if needed"""
        if self.custom_action_sets:
            return
        if not isinstance(self._action_sets, ActionSets):
            self._action_sets = ActionSets(self)

    def setActionSets(self, value: ActionSets | list):
        """sets a custom action set"""
        if self.custom_action_sets:
            raise RuntimeError("sets cannot be redefined when using custom action sets")
        assert value is not None, "actionsets must be provided"
        self._action_sets = value
        self.ensureActionSets()

    def resetActionSets(self):
        """resets actions sets - override in derived class if the action set default should be different"""
        if self.custom_action_sets:
            raise RuntimeError("should be implemented by derived class if using custom action sets")

        if self.action_sets:
            self.action_sets.clear()

    def dumpActionSets(self, action_sets: ActionSets = None, label=None):
        """dumps the container's action sets to the output"""

        if label:
            syslog.info(f"Container action sets: {label}")
        else:
            syslog.info("Container action sets:")

        if action_sets is None:
            action_sets = self.action_sets

        syslog.info(f"\tDUMP: container action set: Found: {len(action_sets)} action sets for container: [{self.display_name}]")
        for index, action_set in enumerate(action_sets):
            self.dumpActionSet(action_set, label=f"Action set [{index}]:", indent="\t")

    def dumpActionSet(self, action_set: ActionSet, label=None, indent=""):
        """dumps a single action set"""
        if label:
            syslog.info(f"{indent}{label}")
        else:
            syslog.info(
                f"{indent}Action set: description: [{action_set.description if action_set.description is not None else 'N/A'}] model description: [{action_set.model_description if action_set.model_description is not None else 'N/A'}]"
            )

        if not action_set:
            syslog.info(f"{indent}\tset is empty")
            return

        empty_sets = [action for action in action_set if not action]
        actions = [action for action in action_set if action]
        syslog.info(f"{indent}\tFound: {len(action_set)} actions, {len(empty_sets)} empty actions, {len(actions)} actions")

        action: AbstractAction
        for index, action in enumerate(action_set):
            if action:
                if hasattr(action, "display_name"):
                    display_name = action.display_name()
                else:
                    display_name = f"class: {action.__class__.__name__}"
                syslog.info(
                    f"{indent}\t\tAction [{index}]: {display_name} id: [{action.id}] priority: [{action.priority}] has conditions: [{action.has_conditions}] is axis: [{action.input_is_axis()}]  is button: [{action.input_is_button()}] enabled: [{action.enabled}]"
                )

    def clear(self):
        """removes all actions from this container"""
        self.action_sets.clear()

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    @collapsed.setter
    def collapsed(self, value: bool):
        self._collapsed = value

    @QtCore.Slot(object, object, object)
    def _virtual_button_changed(self, input_item, container, action):
        """called when an action changes its virtual button setting"""
        if self.id == container.id:
            self.create_or_delete_virtual_button()
            el = gremlin.event_handler.EventListener()
            el.condition_changed.emit(self)

    def getActions(
        self,
        action_type_or_list: AbstractAction | list | tuple = None,
    ) -> list:
        """gets a list of all the actions in this container, of a particualr type if needed"""
        action_list = []
        action_type_list = []
        if action_type_or_list is not None:
            if hasattr(action_type_or_list, "__iter__"):
                action_type_list = action_type_or_list
            else:
                action_type_list = [action_type_or_list]
        for action_set in self.get_action_sets():
            for action in action_set:
                if action:
                    if action_type_list and type(action) not in action_type_list:
                        continue
                    action_list.append(action)

        return action_list

    def generateGuids(self):
        """called when GUIDs for this container need to be reset so they are unique, such as when pasting or importing. Actions and conditions IDs also need to be reset"""

        tracker = ConditionTracker()

        self._id = gremlin.util.get_guid()  # unique GUID of this container

        for action_set in self.get_action_sets():
            for action in action_set:
                action.setId(gremlin.util.get_guid())
                if hasattr(action, "generateGuids"):
                    action.generateGuids()  # action ID change

        if self.activation_condition:
            self.activation_condition.setId(gremlin.util.get_guid())
            for condition in self.activation_condition.conditions:
                data = tracker.getData(condition)
                condition.setId(gremlin.util.get_guid())
                if data:
                    new_data = ConditionTrackerData(data.mode, data.input_item, self, condition, data.rule)
                    tracker.registerCondition(new_data)

            el = gremlin.event_handler.EventListener()
            el.condition_state_changed.emit(self)

    @property
    def input_item(self):
        """gets the associated input item for this container"""
        return _get_input_item(self.parent)

    @property
    def has_conditions(self):
        """true if the container has conditions defined"""
        return self._activation_condition is not None and len(self._activation_condition.conditions) > 0

    def hasConditions(self):
        """true if the container has a condition or contains actions with conditions"""
        return self.has_conditions or self.has_action_conditions or any(group.conditions for group in self.mapping_conditions)

    @property
    def has_action_conditions(self):
        """true if the container has action conditions defined"""
        for action_set in self.action_sets:
            if action_set:
                for action in action_set:
                    if action.has_conditions:
                        return True

        return False

    @property
    def condition_count(self) -> int:
        """gets the count of container conditions currently defined at the container level"""
        return len(self._conditions) + sum(len(group.conditions) for group in self.mapping_conditions)

    @property
    def action_condition_count(self) -> int:
        """gets the count of action conditions currently defined at the action level"""
        count = 0
        for action_set in self.action_sets:
            if action_set:
                count += sum(action.condition_count for action in action_set)
        return count

    @property
    def conditions(self):
        """gets the list of conditions model for this container"""
        return self._conditions

    @property
    def condition_enabled(self):
        """determines if condition tab is enabled"""
        return self._condition_enabled

    @condition_enabled.setter
    def condition_enabled(self, value):
        """determines if condition tab is enabled"""
        self._condition_enabled = value

    @property
    def virtual_button_enabled(self) -> bool:
        """determines if virtual button tab is enabled and virtual buttons is enabled for functor callbacks"""
        return self._virtual_button_enabled

    @virtual_button_enabled.setter
    def virtual_button_enabled(self, value: bool):
        """determines if virtual button tab is enabled and virtual buttons is enabled for functor callbacks"""
        self._virtual_button_enabled = value

    @property
    def virtual_button_user_enabled(self) -> bool:
        """flag for user enable of the virtual button functionality so the user can decide to use it or not"""
        return self._virtual_button_user_enabled

    @virtual_button_user_enabled.setter
    def virtual_button_user_enabled(self, value: bool):
        self._virtual_button_user_enabled = value

    @property
    def input_display_name(self):
        return f"{gremlin.shared_state.get_device_name(self.device_guid)} {self.device_input_id}"

    @property
    def description(self) -> str:
        return self._description

    @description.setter
    def description(self, value: str):
        self._description = value

    def add_action_set(self, action_set: ActionSet) -> int:
        """Adds an action set to this container."""
        index = self.action_sets.add(action_set)
        self._fireChangeCallbacks()
        return index

    def add_action(self, action, index: int | None = None, create=True) -> int:
        """Adds an action to this container.

        :param action the action to add
        :param index the index of the action_set into which to insert the action, by default adds to the next available slot unless specified (0 based)
        :param auto_create: true if the action set should be created if it does not exist
        :returns int: the index of the action set
        """

        if not self.action_sets:
            # ensure there is at least 1 action set
            self.action_sets.add(ActionSet())

        if index is None:
            index = 0

        action_set = self.action_sets.itemAt(index)
        if action_set is None:
            # add a new action set to the container
            action_set = ActionSet()
            index = self.action_sets.add(action_set)

        action_set.append(action)

        # Create activation condition data if needed
        self.create_or_delete_virtual_button()

        # notify of changes to this container
        self._fireChangeCallbacks()

        return index

    def ensureActionSet(self, count: int):
        """ensures there are at least count action sets defined"""
        self.action_sets.ensureCount(count)

    @property
    def action_sets(self) -> ActionSets:
        """gets the action sets for this container"""
        if self._action_sets is None:
            self._action_sets = ActionSets(self)
        return self._action_sets

    @property
    def action_set(self) -> ActionSet:
        """gets the first action set for this container"""
        if self.action_sets:
            return self.action_sets[0]
        return None

    def createActionSet(self, action_list, description: str | None = None, data=None) -> ActionSet:
        """creates an action set from a list of actions"""
        action_set = ActionSet(self, description, data)
        action_set.append(action_list)
        return action_set

    @action_sets.setter
    def action_sets(self, value):
        assert False, "Action set cannot be changed"

    @property
    def action_count(self):
        """returns the total count of defined actions in this container (all action sets)"""
        return len(self.action_sets)

    def getFlatActionSetList(self, action_sets):
        """flattens the action set list if needed"""
        return self._flatten_list(action_sets)

    def _flatten_list(self, items):
        data = []
        if hasattr(items, "__iter__"):
            for item in items:
                data.extend(self._flatten_list(item))
        else:
            data.append(items)

        return data

    def create_or_delete_virtual_button(self):
        """Creates activation condition data as required."""
        need_virtual_button = False
        for actions in [a for a in self.action_sets if a is not None]:
            need_virtual_button = need_virtual_button or any(a.requires_virtual_button() for a in actions if a is not None)

        factory = self.virtual_button_lut.get(self.get_input_type()) if need_virtual_button else None
        if factory is None:
            self.virtual_button = None
        elif not isinstance(self.virtual_button, factory):
            self.virtual_button = factory(self)

    @property
    def has_virtual_button(self) -> bool:
        """true if the container has a virtual button definition"""
        return self._virtual_button_enabled and self._virtual_button_user_enabled and self.virtual_button is not None

    def generate_callbacks(self, parent=None):
        """Returns a list of callback data entries.

        :param parent: optional parent execution graph node
        :return list of container callback entries

        """
        import gremlin.execution_graph

        if not self._callbacks_enabled:
            # callbacks handled a different way by this container
            return []

        callbacks = []

        assert isinstance(parent, gremlin.execution_graph.ExecutionGraphNode) if parent is not None else True, "invalid parent: parent must be graph node"

        # For a virtual button create a callback that sends VirtualButton
        # events and another callback that triggers of these events
        # like a button would.

        callback = gremlin.execution_graph.ContainerCallback(self, parent)
        callbacks.append(CallbackData(callback, None))
        self.extra_data["callback"] = callback  # store the callbacks for this container so they can be queried later
        # if not self.input_item.extra_data:
        #     self.input_item.extra_data = {}
        # self.input_item.extra_data["primary"]=True # mark input as primary

        return callbacks

    def from_xml(self, node, data=None, extra_data=None):
        """Populates the instance with data from the given XML node.

        :param node the XML node to populate fields with
        """

        saved_id = node.get("container_id")
        if saved_id and saved_id.strip():
            self._id = saved_id
        super().from_xml(node, data, extra_data)

        assert node.tag == "container", "Invalid container node"
        assert "type" in node.attrib, "Invalid container node"

        comment = None
        if "comment" in node.attrib:
            comment = node.get("comment")
        if comment:
            self.comment = comment

        self._collapsed = safe_read(node, "collapsed", bool, False)
        self._priority = safe_read(node, "priority", int, 0)

        # read container specific data
        self._parse_xml(node, data, extra_data)
        # parse action seets for the container
        if not extra_data:
            extra_data = {}
        extra_data["container_type"] = node.get("type")

        if self.actionsetParseCallback is not None:
            # custom read the action sets
            self.actionsetParseCallback(node, data, extra_data)
        else:
            if not self.custom_action_sets:
                self._parse_action_set_xml(node, data, extra_data)

        # parse virtual butotn settings for container
        self._parse_virtual_button_xml(node, data, extra_data)
        # parse activation conditions for the container
        self._parse_activation_condition_xml(node, data, extra_data)
        self.mapping_conditions.clear()
        for condition_node in node.findall("mapping-condition"):
            self.load_mapping_condition(condition_node, extra_data)

    def load_mapping_condition(self, node, extra_data=None):
        model = ConditionModel(self, content_callback=self.input_item.notifyContentChanged)
        condition = BaseActivationCondition(self, ActivationRule.All, conditions=model)
        condition.from_xml(node, (self.input_item, self), extra_data)
        self.mapping_conditions.append(condition)

    def to_xml(self):
        """Returns a XML node representing the instance's contents.

        :return XML node representing the state of this instance
        """

        if self._abstract_container_generating_xml:
            syslog.error("ABSTRACT CONTAINER XML: recursion detected")
            return None

        try:
            self._abstract_container_generating_xml = True

            node = self._generate_xml()  # call derived container
            if node is None:
                # not implemented by the derived class - create our own
                node = lxml.etree.Element("container")

            assert node is not None, "Container: failed to get an container node generated"
            if __debug__:
                # ensure old containers no longer create action sets
                nodes = node.xpath("./action-set")
                if nodes:
                    syslog.error(f"Old container is still generating action set data: type [{self.tag}]")
                    raise ValueError(f"Old container is still generating action set data: type [{self.tag}]")

            node.set("container_id", self.id)

            if self.comment:
                node.set("comment", self.comment)

            node.set("priority", safe_format(self._priority, int))

            # generate the action sets
            if self.actionsetGenerateCallback is not None:
                self.actionsetGenerateCallback(node)
            else:
                self._generate_action_set_xml(node)

            node.set("collapsed", safe_format(self._collapsed, bool))  # collapsed state

            # Add activation condition if needed
            if self.virtual_button:
                node.append(self.virtual_button.to_xml())

            if self.activation_condition:
                condition_node = self.activation_condition.to_xml()
                if condition_node is not None:
                    node.append(condition_node)

            for condition in self.mapping_conditions:
                condition_node = condition.to_xml()
                condition_node.tag = "mapping-condition"
                node.append(condition_node)

            return node
        finally:
            self._abstract_container_generating_xml = False

    def _generate_xml(self) -> lxml.etree.Element:
        """this should be overriden in derived containers to write custom data - default is do nothing"""
        assert hasattr(self, "tag"), "Invalid container instance - instance should be derived"

        node = lxml.etree.Element("container")
        node.set("container_id", write_guid(self.id))
        node.set("type", self.tag)
        return node

    def _generate_action_set_xml(self, parent_node: lxml.etree.Element):
        """generates the action set for the container, can be overriden"""
        action_sets = self.action_sets
        for action_set in action_sets:
            node = action_set.to_xml()
            node.set("set-guid", write_guid(self._id))
            if action_sets.description:
                node.set("set-description", html.escape(action_sets.description))
            node.set("set-guid", write_guid(action_sets.id))

            parent_node.append(node)

    def _parse_xml(self, node: lxml.etree.Element, data=None, extra_data=None):
        """this should be implemented by derived containers to read custom data - default is do nothing"""

    def _parse_action_set_xml(self, node, data=None, extra_data=None):
        """Parses the XML content related to actions.

        :param node the XML node to process
        """

        if self.custom_action_sets:
            # custom load
            if self.actionsetCustomParseCallback:
                # handles the complete load via custom callback if the container implements it
                self.actionsetCustomParseCallback(node, data, extra_data)
            return

        model_prefix = None
        if extra_data:
            if "container_type" in extra_data:
                container_type = extra_data["container_type"]
            if "input_item" in extra_data:
                input_item: InputItem = extra_data["input_item"]
                input_name = f"{input_item.device_name} {input_item.display_name}"
                model_prefix = f"Action Set for [{input_name}] container: {container_type}"

        self.action_sets.clear()
        as_read = False
        as_nodes = node.xpath("./action-set")

        for index, child in enumerate(as_nodes):
            action_set = None
            if self.actionsetParseCallback:
                # container needs special handling of action set nodes
                action_set = self.actionsetParseCallback(child)
            if action_set is None:
                action_set = ActionSet(model_description=model_prefix or "Action Set")
            self._parse_action_xml(child, action_set, data, extra_data)
            if action_set or self.preserve_empty_action_sets:
                if index == len(self.action_sets):
                    self.action_sets.append(action_set)
                else:
                    self.action_sets[index] = action_set
            if not as_read:
                as_read = True
                if "set-guid" in child.attrib:
                    self.action_sets.id = read_guid(child, "set-guid")
                if "set-description" in child.attrib:
                    self.action_sets.description = html.unescape(child.get("set-description"))

    def _parse_action_xml(
        self,
        node: lxml.etree.Element,
        action_set: ActionSet,
        input_item: InputItem | None = None,
        extra_data: dict | None = None,
        data=None,
    ):
        """Parses the XML content related to actions in an action-set.

        :param node the XML node to process
        :param action_set: storage for the processed action nodes (usually a list)
        :param input_item: input item this action is attached to
        :param extra_data: any data for extra XML processing
        :param data: data to set the loaded action to

        """
        action_name_map = ActionPlugins().tag_map
        config = gremlin.config.Configuration()

        # get the id of the action set
        if "guid" in node.attrib:
            action_set.id = read_guid(node, "guid")
        elif "set-guid" in node.attrib:
            action_set.id = read_guid(node, "set-guid")
        if "description" in node.attrib:
            action_set.description = html.unescape(node.get("description"))
        elif "set-description" in node.attrib:
            action_set.description = html.unescape(node.get("set-description"))

        action_set.pushSuspend()  # stop notifications while we're adding
        action_set.clear()  # clear existing actions before parsing new ones
        for child in node:
            if child.tag not in action_name_map:
                syslog.warning(f"Unknown node present: {child.tag}")
                continue

            # apply any conversions
            tag = child.tag
            if config.convert_response_curve and _is_curve_tag(tag):
                tag = "response-curve-ex"
                if tag not in action_name_map:
                    # new mapper not found
                    tag = child.tag
            elif config.convert_vjoy_remap and tag == "remap":
                tag = "vjoyremap"
                if tag not in action_name_map:
                    # new mapper not found
                    tag = child.tag

            entry = action_name_map[tag](self)
            entry.from_xml(child, (input_item, self), extra_data)  # pass input item, container as a tuple
            action_set.append(entry)
            if data is not None:
                entry.extraData = data
        action_set.popSuspend(emit=False)  # allow notifications but don't update

    def _parse_virtual_button_xml(self, node, data=None, extra_data=None):
        """Parses the virtual button part of the XML data.

        :param node the XML node to process
        """
        vb_node = node.find("virtual-button")
        _device_guid, _input_type, _input_id, _mode = gremlin.util.get_xml_input_data(node)

        self.virtual_button = None
        if vb_node is not None:
            item = self.virtual_button_lut.get(self.get_input_type())
            if item is not None:
                self.virtual_button = item(self)
                self.virtual_button.from_xml(vb_node, data, extra_data)

    def _parse_activation_condition_xml(self, node, data, extra_data=None):
        """load the container condition"""

        self.activation_condition = BaseActivationCondition(self, ActivationRule.All)
        input_item = data
        activation_node = gremlin.util.get_xml_child(node, "activation-condition")
        if activation_node is not None:
            self.activation_condition.from_xml(activation_node, (input_item, self), extra_data)

    def _is_valid(self):
        """Returns whether or not this container is configured properly.

        :return True if configured properly, False otherwise
        """
        # Check state of the container
        state = self._is_container_valid()

        # Check state of all linked actions
        for actions in [a for a in self.action_sets if a is not None]:
            for action in actions:
                action_valid = action.is_valid()
                if not action_valid:
                    syslog.warning(
                        f"Action warning: {type(action).__name__} reports invalid - hardware {self.hardware_device_name} input: {self.hardware_input_type_name}  {self.hardware_input_id}"
                    )
                state = state & action_valid
        return state

    def is_valid_for_save(self):
        """true if the container can be saved to a profile"""
        state = self._is_container_valid()

        return state

    def latch_extra_inputs(self, container_condition_functors=None, action_condition_functors=None):
        """returns any extra inputs as a list of (device_guid, input_id) to latch to this action (trigger on change)"""
        latched_list = []
        for actions in [a for a in self.action_sets if a is not None]:
            for action in actions:
                if hasattr(action, "latch_extra_inputs"):
                    for key in action.latch_extra_inputs():
                        if key not in latched_list:
                            latched_list.append(key)

        return latched_list

    @abstractmethod
    def _is_container_valid(self):
        """Returns whether or not the container itself is valid.

        :return True container data is valid, False otherwise
        """

    def get_action_sets(self):
        """returns action sets - used for duplication (override if needed)"""
        return self.action_sets

    def __str__(self):
        return self.display_name


class AbstractAction(BaseProfileData):
    """Base class for all actions that can be encoded via the XML and UI system."""

    # allow all input types by default
    input_types = InputType.to_list()
    id_changed = Signal(str, str)  # triggers when the ID changes (old_id, new_id)
    icon_changed = Signal()  # triggers when the icon changes

    def __init__(self, parent, extra_data: dict | None = None):
        """Creates a new instance.

        :parent the container which is the parent to this action
        """
        super().__init__(parent, extra_data)
        self.container = None
        self._priority_callback = None
        if extra_data:
            if "container" in extra_data:
                self.container = extra_data["container"]
            if "priority_callback" in extra_data:
                self._priority_callback = extra_data["priority_callback"]
        else:
            if isinstance(parent, AbstractContainer):
                self.container = parent

        self.parent_container = self.container
        input_item = self.container.input_item if self.container else None
        if input_item and hasattr(input_item, "getHardwareInputIdCallback"):
            self.setHardwareInputIdCallback(input_item.getHardwareInputIdCallback())

        self._abstract_action_generating_xml = False  # true if generating XML
        self._conditions = ConditionModel(self)
        self.activation_condition = BaseActivationCondition(self, ActivationRule.All)  # stores the conditions attached to that action
        self._id = gremlin.util.get_guid()
        self._action_type = None
        self._enabled = False  # true if the action is enabled
        self.singleton = False  # true if the action can only appear once in the input's mapping

        self._is_axis = False
        self._is_hardware = None
        self.comment = None  # user comments/notes
        self._priority = 5  # default priority
        self.data = None  # additional data for runtime purposes, context dependent used to tag actions at runtime for some purpose like action grouping
        self.data_ex = None  # additional data for
        self.condition_view = None  # holds the condition view object for this action
        self._is_multi_mode_action = False  # true if a multimode action
        self._send_mode = SendType.Normal  # normal send type

        # new T83 - remote control configuration object
        self.remote_config = gremlin.remote.RemoteConfig()  # this action does not allow local control

        self._hooked = False
        el = gremlin.event_handler.EventListener()
        el.profile_hook.connect(self.hook)
        el.profile_unhook.connect(self.unhook)
        el.profile_unload.connect(self._cleanup)

    @property
    def debug_name(self) -> str:
        """friendly display name"""
        return f"[action: {self.tag} id: {self.id!s}] input: [{self.get_container().debug_name}]"

    @property
    def conditions(self) -> ConditionModel:
        return self._conditions

    @property
    def condition_count(self) -> int:
        """gets the count of conditions currently defined for this action"""
        return len(self._conditions)

    @property
    def has_conditions(self) -> bool:
        return len(self._conditions) > 0

    def hook(self):
        if not self._hooked:
            self._hooked = True
            el = gremlin.event_handler.EventListener()
            self._profile_slots = []
            for signal, callback, default in (
                (el.profile_start, self.profile_start, AbstractAction.profile_start),
                (el.profile_started, self.profile_started, AbstractAction.profile_started),
                (el.profile_stop, self.profile_stop, AbstractAction.profile_stop),
                (el.profile_after_start, self.profile_post_start, AbstractAction.profile_post_start),
            ):
                if getattr(callback, "__func__", callback) is not default:
                    signal.connect(callback)
                    self._profile_slots.append((signal, callback))

    def unhook(self):
        if self._hooked:
            for signal, callback in self._profile_slots:
                signal.disconnect(callback)
            self._profile_slots.clear()
            self._hooked = False

    @property
    def sendMode(self) -> SendType:
        return self._send_mode

    @sendMode.setter
    def sendMode(self, value: SendType):
        self._send_mode = value

    def sendFlags(self) -> tuple:
        """returns a (is_local, is_remote) boolean tuple based on the action's current send mode"""

        match self._send_mode:
            case SendType.Normal:
                return self.remote_config.state
                # return gremlin.remote.remote_control.state
            case SendType.LocalAndRemote:
                return (True, True)
            case SendType.LocalOnly:
                return (True, False)
            case SendType.RemoteOnly:
                return (False, True)

        syslog.warning(f"Don't know how to handle sendmode: [{self._send_mode}]")
        return self.remote_config.state
        # return gremlin.remote.remote_control.state

    def isMultiMode(self) -> bool:
        """true if the action is a multimode action"""
        return self._is_multi_mode_action

    def profile_start(self):
        """start event - override in subclass as needed"""

    def profile_stop(self):
        """stop event - override in subclass as needed"""

    def profile_post_start(self):
        """post start event - occurs after profile started"""

    def profile_started(self):
        """started event - override in subclass as needed"""

    def getCurves(self) -> list:
        """gets action node siblings"""
        container = self.parent_container
        curve_list = []
        for action_set in container.action_sets:
            for action in action_set:
                if _is_curve_tag(action.tag):
                    curve_data = action.curve_data
                    if curve_data:
                        curve_data.curve_update()
                        curve_list.append(curve_data)
        return curve_list

    @property
    def id(self):
        """unique ID for this condition, persisted"""
        return self._id

    @id.setter
    def id(self, value: str):
        """sets the ID"""
        self.setId(value)

    def setId(self, value: str):
        """sets the ID"""
        if self._id != value:
            old_id = self._id
            self._id = value
            self.id_changed.emit(old_id, value)
        else:
            self._id = value

    @property
    def priority(self):
        if self._priority_callback:
            # custom callback for priority
            return self._priority_callback()
        return self._priority

    def setPriority(self, value: int):
        """sets the priority of the action, numeric, lower priority executes before higher priority"""
        value = gremlin.util.clamp(value, 0, 1000)
        self._priority = value

    def actionDeleted(self):
        """called when the action is deleted"""
        el = gremlin.event_handler.EventListener()
        el.action_deleted.emit(self)
        self._cleanup()

    def _cleanup(self):
        """called when the action should clean itself up"""
        el = gremlin.event_handler.EventListener()
        event = gremlin.event_handler.DeviceChangeEvent()
        event.source = self
        el.icon_changed.emit(event)
        el.profile_unload.disconnect(self._cleanup)

    def get_input_item(self):
        """gets the input item owning this action"""
        input_item = _get_input_item(self.parent_container)
        return input_item

    def get_container(self) -> AbstractContainer:
        return self.parent_container

    def get_sibblings(self):
        """gets action sibblings in the same container"""
        container = self.get_container()
        return container.getActions()

    def setEnabled(self, value):
        """enables or disables the functor - a disabled functor will not receive the start profile event nor will the process_event be called

        This is done to make sure that functors only get called if the plugin is referenced in a profile's execution graph to avoid unecessary initializations

        """
        import gremlin.event_handler

        if self._enabled == value:
            return  # nothing to do
        self._enabled = value

        verbose = gremlin.config.Configuration().verbose_mode_details

        if verbose and value:
            syslog.info(f"ACTION: SET ENABLED STATE: Functor: {self.name} {type(self).__name__} enabled")

    def input_is_axis(self):
        """true if the input is an axis type input"""
        input_item = self.input_item

        if hasattr(input_item, "is_axis"):
            return input_item.is_axis
        is_axis = False

        if hasattr(self, "input_type"):
            input_type: InputType = self.input_type
            if input_type == InputType.JoystickAxis:
                return True

        if hasattr(self.hardware_input_id, "is_axis"):
            is_axis = self.hardware_input_id.is_axis
            return is_axis
        if hasattr(self.input_item, "is_axis") and hasattr(self._input_item, "axis_value"):
            is_axis = is_axis or self.input_item.is_axis

        return is_axis

    def input_is_button(self):
        """true if the input is a button"""
        is_button = False
        input_item = self.input_item
        input_type = input_item.input_type

        # check hat first
        hardware_input_type = self.hardware_raw_input_type

        if not input_type and hasattr(self.parent_container, "get_input_type"):
            input_type = self.parent_container.get_input_type()  # container override input type

        if input_type:
            return input_type == InputType.JoystickButton

        if hardware_input_type == InputType.JoystickHat:
            return False

        if hasattr(input_item, "is_button"):
            is_button = input_item.is_button
            return is_button

        if hasattr(self, "hardware_input_type"):
            input_type: InputType = self.hardware_input_type
            return input_type == InputType.JoystickButton

        if hasattr(self.hardware_input_id, "is_button"):
            is_button = self.hardware_input_id.is_button

        if hasattr(self.hardware_input_id, "is_axis"):
            is_button = not self.hardware_input_id.is_axis

        return is_button

    def input_is_hardware(self):
        """true if the device is a hardware input device"""
        if self._is_hardware is None:
            self._is_hardware = gremlin.joystick_handling.is_hardware_device(self.hardware_device_guid)
        return self._is_hardware

    @property
    def enabled(self):
        return self._enabled

    @property
    def action_id(self):
        """id"""
        return self._id

    @property
    def action_type(self):
        """type name of this action"""
        return self._action_type

    def display_name(self):
        """display name for this action - override in subclasses if needed"""
        return "Action"

    def fireIconChanged(self):
        """fires the icon changed event"""
        self.icon_changed.emit()
        self.notifyContentChanged()  # tell input to update icons as needed

    def from_xml(self, node, data=None, extra_data=None):
        """Populates the instance with data from the given XML node.

        :param node the XML node to populate fields with
        """

        # set the action ID first as it can be read by subsequent code
        _import_data = gremlin.base_profile.ProfileImportData()

        # Cloned XML already has fresh IDs, including references to them.
        # Legacy paste callers retain the ctor ID until generateGuids().
        if "action_id" in node.attrib and not (extra_data and extra_data.get("paste")) or extra_data.get("ids_regenerated"):
            self.id = node.get("action_id")

        if "send-mode" in node.attrib:
            mode_int = safe_read(node, "send-mode", int, 0)
            mode = SendType(mode_int)
            self._send_mode = mode

        comment = None
        if "comment" in node.attrib:
            comment = node.get("comment")
        if comment:
            self.comment = comment

        priority = 5  # default priority for actions
        if "priority" in node.attrib:
            priority = safe_read(node, "priority", int, 5)
            priority = gremlin.util.clamp(priority, 0, 1000)
            self._priority = priority

        if extra_data:
            # pickup any input types to use for this action
            if "override_input_type" in extra_data:
                self.input_type = extra_data["override_input_type"]

            elif "input_type" in extra_data:
                self.input_type = extra_data["input_type"]

        nodes = node.xpath(".//remote-config")
        if nodes:
            self.remote_config.from_xml(nodes[0])

        super().from_xml(node, data, extra_data)

        self.activation_condition = BaseActivationCondition(self, ActivationRule.All)
        for _ in node.findall("activation-condition"):
            cond_node = node.find("activation-condition")
            if cond_node is not None:
                self.activation_condition.from_xml(cond_node, (self.input_item, self), extra_data)

        # record the type of this action
        self._action_name = node.tag

    def to_xml(self):
        """Returns a XML node representing the instance's contents.

        :return XML node representing the state of this instance
        """

        if self._abstract_action_generating_xml:
            syslog.error("ACTION XML: Recusion detected:")
            return None

        try:
            self._abstract_action_generating_xml = True

            node = super().to_xml()
            if self.has_conditions:
                # output the conditions
                node.append(self.activation_condition.to_xml())

            # output the ID
            node.set("action_id", self.action_id)

            # send mode
            if self._send_mode != SendType.Normal:
                # only save if not default
                node.set("send-mode", safe_format(self._send_mode.value, int))

            # output any notes
            if self.comment:
                node.set("comment", self.comment)

            node.set("priority", safe_format(self._priority, int))

            # remote configuration
            rc_node = self.remote_config.to_xml()
            node.append(rc_node)

            return node
        finally:
            self._abstract_action_generating_xml = False

    def requires_virtual_button(self):
        """Returns whether or not the action requires the use of a
        virtual button.

        :return True if a virtual button has to be used, False otherwise
        """
        raise gremlin.error.MissingImplementationError("AbstractAction.requires_virtual_button() not implemented")

    def _is_valid(self):
        raise gremlin.error.MissingImplementationError("AbstractAction._is_valid() not implemented")

    def is_valid_for_save(self):
        """indicates an action can be saved to a profile even if it's not configured - this allows in process profile saving"""
        return True

    def hasOutput(self):
        """Returns whether or not the action has output"""
        return True  # assume the action has output by default - derived actions can change this as needed

    def __str__(self):
        if hasattr(self, "display_name"):
            return self.display_name()
        return super().__str__()

    def __hash__(self):
        # index on the unique ID of each action
        return hash(self._id)


class ActionSet(AbstractCallbackModel):
    """holds action set data with a data and ID attribute - each action set contains a list of AbstractActions"""

    def __init__(self, data=None, content_callback=None, model_description: str | None = None):
        super().__init__(
            allowed_types=(AbstractAction,),
            model_description=f"Action Set Model: [{model_description or 'n/a'}]",
            content_callback=content_callback,
        )
        if not content_callback:
            pass
        self._data = data  # any special tag to identify the action set
        self.description: str = None  # description of the action set (optional)

    def onItemChanged(self, model, index: int, new_item, old_item, operation):
        """override by derived classes as needed"""
        super().onItemChanged(model, index, new_item, old_item, operation)
        match operation:
            case "add":
                # handle add operation
                action = new_item
            case "remove":
                # handle remove operation
                action = old_item
            case _:
                action = None
        if action:
            el = gremlin.event_handler.EventListener()
            el.action_crud.emit(self, action)

    @staticmethod
    def fromList(source: list | tuple):
        """returns an action set from the source list"""
        action_set = ActionSet()
        action_set.pushSuspend()
        for item in source:
            action_set.add(item)
        action_set.popSuspend()
        return action_set

    def clear(self):
        """clears the action set"""
        for action in self:
            if hasattr(action, "actionDeleted"):
                action.actionDeleted()

        super().clear()

    def add_action(self, action: AbstractAction):
        """adds the given action to the set"""
        self.add(action)

    def remove_action(self, action: AbstractAction, delete=True):
        """removes the given action from the set
        :param action: the action
        :param delete: if true, deletes the action from the profile
        """
        if action not in self:
            return
        self.remove(action)
        if delete and hasattr(action, "actionDeleted"):
            action.actionDeleted()

    def removeAction(self, action: AbstractAction, delete=True):
        """removes the given action from the set
        :param action: the action
        :param delete: if true, deletes the action from the profile
        """
        if action not in self:
            return
        self.remove(action)
        if delete and hasattr(action, "actionDeleted"):
            action.actionDeleted()

    def to_xml(self):
        """writes the actions in the action set out"""
        node = lxml.etree.Element("action-set")
        node.set("guid", write_guid(self.id))
        if self.description:
            node.set("description", html.escape(self.description))
        if self.modelDescription:
            node.set("modelDescription", html.escape(self.modelDescription))
        for action in self:
            node.append(action.to_xml())
        return node

    def from_xml(
        self,
        node,
        container: AbstractContainer,
        input_item: InputItem = None,
        extra_data: dict | None = None,
        data=None,
    ):
        """reads an action set"""
        if node.tag == "action-set":
            if "guid" in node.attrib:
                self.id = read_guid(node, "guid")
            if "description" in node.attrib:
                self.description = html.unescape(node.get("description"))
            if "modelDescription" in node.attrib:
                self.setModelDescription(html.unescape(node.get("modelDescription")))

        config = gremlin.config.Configuration()
        self.clear()

        if extra_data is None:
            extra_data = {}
        extra_data["input_item"] = input_item
        extra_data["container"] = container

        # valid action names
        action_name_map = ActionPlugins().tag_map
        for child in node:
            if child.tag not in action_name_map:
                syslog.warning(f"ActionSet XML: don't know how to handle action: [{child.tag}]")
                continue

            if config.convert_response_curve and gremlin.base_classes._is_curve_tag(child.tag):
                tag = "response-curve-ex"
                if tag not in action_name_map:
                    # new mapper not found
                    tag = child.tag
            elif config.convert_vjoy_remap and child.tag == "remap":
                tag = "vjoyremap"
                if tag not in action_name_map:
                    # new mapper not found
                    tag = child.tag
            else:
                tag = child.tag

            entry = action_name_map[tag](self, extra_data=extra_data)
            entry.from_xml(child, (input_item, self), extra_data)  # pass input item, container as a tuple
            self.add(entry)

            if data is not None:
                entry.data = data


class ActionSetModel(AbstractCallbackModel):
    """Model storing a set of actions."""

    def __init__(self, action_set: ActionSet | list = None):
        if action_set is None:
            action_set = []
        if not isinstance(action_set, ActionSet):
            # convert
            action_set = ActionSet.fromList(action_set)

        super().__init__(
            allowed_types=(ActionSet,),
            model_description=f"ActionSetModel: [{action_set.description}]",
        )

        assert isinstance(action_set, ActionSet), "Action set must be provided"
        # change the storage of the model
        self._items = action_set
        self.resetChanges()

    def add_action(self, action):
        """adds an action to the model"""
        self.add(action)
        syslog.info("fire icon change for action add")
        self._fireIconChange(action)

    def _fireIconChange(self, action):
        # fire change event for action icons
        el = gremlin.event_handler.EventListener()
        event = gremlin.event_handler.DeviceChangeEvent()
        event.device_guid = action.hardware_device_guid
        event.device_input_id = action.hardware_input_id
        event.device_input_type = action.hardware_input_type
        event.source = action
        el.icon_changed.emit(event)

    def remove_action(self, action):
        """runs when an action should be deleted"""
        import gremlin.util

        if action in self._items:
            input_item = action.get_input_item()
            container: AbstractContainer = action.get_container()
            self.remove(action)

            el = gremlin.event_handler.EventListener()
            el.action_delete.emit(input_item, container, action)  # tell the UI the action is being deleted

            syslog.info("fire icon change for action delete")

            self._fireIconChange(action)


# class BaseAbstractCondition(QtCore.QObject, metaclass=ABCMetaQObject):
class BaseAbstractCondition:
    """Base class of all individual condition representations."""

    # id_changed = Signal(str, str)  # triggers when the ID changes

    def __init__(self, extra_data: dict | None = None, target: AbstractContainer | AbstractAction = None):
        """Creates a new condition."""

        import gremlin.util

        self._id = gremlin.util.get_guid()
        self._comparison = ""
        self.delay = 0.0  # delay in seconds
        self.data = extra_data
        self._target = target

    @property
    def target(self) -> AbstractContainer | AbstractAction:
        return self._target

    @target.setter
    def target(self, value):
        self._target = value

    @property
    def isContainerCondition(self) -> bool:
        return isinstance(self._target, AbstractContainer)

    @property
    def id(self):
        """unique ID for this condition, persisted"""
        return self._id

    def setId(self, value):
        self._id = value

    @property
    def comparison(self):
        return self._comparison

    @comparison.setter
    def comparison(self, value):
        self._comparison = value

    def from_xml(self, node, data=None, extra_data=None):
        """Populates the object with data from an XML node.

        :param node the XML node to parse for data
        """
        _import_data = gremlin.base_profile.ProfileImportData()
        if "condition_id" in node.attrib:
            self._id = node.get("condition_id")
        self.delay = safe_read(node, "delay", float, 0.0)

    def to_xml(self):
        """Returns an XML node containing the objects data.

        :return XML node containing the object's data
        """
        node = lxml.etree.Element("condition")
        node.set("condition_id", self._id)
        node.set("delay", safe_format(self.delay, float))
        return node

    def is_valid(self):
        """Returns whether or not a condition is fully specified.

        :return True if the condition is properly specified, False otherwise
        """
        return self._comparison != ""

    def __hash__(self):
        # hash on the condition ID
        return hash(self.id)


@SingletonDecorator
class ConditionTracker:
    """tracks conditions"""

    def __init__(self):
        import gremlin.event_handler

        self._cache = {}  # map of known conditions keyed by mode and condition ID
        self._owner_map = {}  # map of condition ID to its input item owner so we know which input item has which condition
        self._data_map = {}  # map of condition ID to tracker data
        el = gremlin.event_handler.EventListener()
        el.shutdown.connect(self.reset)
        el.profile_unloaded.connect(self.reset)

    @QtCore.Slot()
    def reset(self):
        """triggered on app exit or profile unload"""
        self._cache.clear()
        self._owner_map.clear()
        self._data_map.clear()

    def registerCondition(self, data: ConditionTrackerData):
        """registers a condition and its owner - owner is an input_item"""
        mode = data.mode
        condition = data.condition
        input_item = data.input_item
        if mode not in self._cache:
            self._cache[mode] = {}
        self._cache[mode][condition.id] = data
        self._owner_map[condition.id] = input_item
        self._data_map[condition.id] = data
        el = gremlin.event_handler.EventListener()
        el.condition_added.emit(input_item, mode, condition)
        el.condition_state_changed.emit(data.container)
        verbose = gremlin.config.Configuration().verbose_mode_condition
        if verbose:
            syslog = logging.getLogger("system")
            syslog.info(
                f"creating condition: {condition.id} for input: {data.input_item.display_name if hasattr(data.input_item, 'display_name') else data.input_item} mode: {data.mode}"
            )
        # data.condition.id_changed.connect(self._condition_id_changed)

    def unregisterCondition(self, condition: BaseAbstractCondition):
        """unregisters a condition"""
        syslog = logging.getLogger("system")
        syslog.info(f"delete condition: {condition.id}")
        id = condition.id
        for mode in self._cache:
            if id in self._cache[mode]:
                data = self._cache[mode][id]
                del self._cache[mode][id]
                del self._owner_map[id]
                self._data_map.pop(id, None)
                # (input_item, mode, condition)
                el = gremlin.event_handler.EventListener()
                el.condition_removed.emit(data.input_item, data.mode, data.condition)
                if Shiboken.isValid(data.container):
                    el.condition_state_changed.emit(data.container)
                return

    def discardConditionIds(self, condition_ids):
        """Remove conditions registered while reading a paste that failed."""
        for condition_id in condition_ids:
            data = self._data_map.get(condition_id)
            if data is not None:
                self.unregisterCondition(data.condition)

    def count(self):
        """gets a count of registered conditions"""
        return len(self._cache)

    def getInputItemConditionCount(self, input_item, mode: str | None = None):
        """gets a count of registered condition for a specific owner - owner is an input_item"""

        if not mode:
            mode = input_item.profile_mode
        if mode in self._cache:
            id_list = [item.condition.id for item in self._cache[mode].values() if item.input_item == input_item]
            return len(id_list)
        return 0

    def getInputItemConditions(self, input_item, mode: str | None = None):
        """gets the conditions for the specified input"""
        if not mode:
            mode = input_item.profile_mode
        if mode in self._cache:
            condition_list = [item.condition for item in self._cache[mode].values() if item.input_item == input_item]
            return condition_list
        return None

    def getContainerConditionCount(self, container, mode: str | None = None):
        """gets a count of registered condition for a specific owner - owner is an input_item"""

        if not mode:
            input_item = container.parent
            mode = input_item.profile_mode  # gremlin.shared_state.current_mode
        if mode in self._cache:
            id_list = [item.condition.id for item in self._cache[mode].values() if item.container == container]
            return len(id_list)
        else:
            # not in cache
            input_item = container.input_item

        return 0

    def getConditionInputItem(self, condition: BaseAbstractCondition):
        """gets the input item attached to a condition"""
        id = condition.id
        if id in self._owner_map:
            return self._owner_map[id]
        return None

    def getConditionsForInputItem(self, input_item, mode: str):
        """checks to see if conditions are defined for this input item"""
        import gremlin.shared_state

        if not mode:
            mode = gremlin.shared_state.current_mode
        if mode in self._cache:
            id_list = [id for id, item in self._owner_map[mode].items() if item == input_item]
            conditions = [self._cache[mode][id] for id in id_list]
            return conditions
        return None

    def getConditionForAction(self, action):
        """gets a condition for an action"""
        data: ConditionTrackerData = self.getActionData(action)
        if data:
            return data.condition
        return None

    def getRuleForAction(self, action):
        """gets the condition rule for an action"""
        data: ConditionTrackerData = self.getActionData(action)
        if data:
            return data.rule
        return None

    def owner(self, condition: BaseAbstractCondition):
        """what input item owns the condition"""
        if condition.id in self._cache:
            return self._owner_map[condition.id]
        return None

    def getData(self, condition: BaseAbstractCondition):
        """gets the condition tracking data"""
        if condition.id in self._data_map:
            return self._data_map[condition.id]
        return None

    def getActionData(self, action):
        if action.action_id in self._data_map:
            return self._data_map[action.action_id]
        return None


class AbstractCondition(metaclass=ABCMeta):
    """Represents an abstract condition.

    Conditions evaluate to either True or False and are given an event as well
    as possibly processed Value when being evaluated.
    """

    def __init__(self, comparison=None, container_condition=False, target: AbstractContainer | AbstractAction = None):
        """Creates a new condition with a specific comparision operation.

        :param comparison the comparison operation to perform when evaluated
        """
        self.comparison = comparison
        self.id = gremlin.util.get_guid()
        self.manual_callback = False
        self.delay = 0.0  # delay in seconds
        self.isContainerCondition = container_condition  # true if the condition applies to the container, false if it applies to an action
        self._target = target

    @abstractmethod
    def __call__(self, event, value, extra_data=None):
        """Evaluates the condition using the condition and provided data.

        :param event raw event that caused the condition to be evaluated
        :param value the possibly modified value
        :return True if the condition is satisfied, False otherwise
        """

    @abstractmethod
    def process_event(self, event, value, extra_data=None):
        pass

    def condition_name(self) -> str:
        return "condition_name() member not implemented: Condition not set"

    def __hash__(self):
        # hash on the condition ID
        return hash(self.id)


class ABCMetaQObject(ABCMeta, type(QtCore.QObject)):
    pass


class BaseNumericCondition(BaseAbstractCondition):
    """Shared profile representation of single-value and inclusive range tests."""

    tests: ClassVar[dict[str, str]] = {
        "equal": "Equal to",
        "inside": "Within range (inclusive)",
        "outside": "Outside range",
        "less": "Less than",
        "greater": "Greater than",
        "less_equal": "Less than or equal to",
        "greater_equal": "Greater than or equal to",
        "not_equal": "Not equal to",
    }
    ranges: ClassVar[tuple[str, str]] = ("inside", "outside")

    def __init__(self, extra_data=None, target=None):
        super().__init__(extra_data, target)
        self.comparison = "equal"
        self.minimum = 0.0
        self.maximum = 1.0

    def from_xml(self, node, data=None, extra_data=None):
        super().from_xml(node, data, extra_data)
        self.comparison = node.get("comparison", self.comparison)
        if self.comparison in self.tests:
            self.minimum = safe_read(node, "minimum", float, float("nan"))
            self.maximum = safe_read(node, "maximum", float, float("nan") if self.comparison in self.ranges else 1.0)

    def to_xml(self):
        node = super().to_xml()
        node.set("comparison", self.comparison)
        if self.comparison in self.tests:
            node.set("minimum", str(self.minimum))
            if self.comparison in self.ranges:
                node.set("maximum", str(self.maximum))
        return node

    def is_valid(self):
        from math import isfinite

        return (
            self.comparison in self.tests
            and isfinite(self.minimum)
            and (self.comparison not in self.ranges or (isfinite(self.maximum) and self.minimum <= self.maximum))
        )


class BaseModuleCondition(BaseNumericCondition):
    """Saved module predicate or selected boolean or numeric input."""

    def __init__(self, extra_data=None, target=None):
        super().__init__(extra_data, target)
        self.module_condition_id = ""
        self.input_key = ""
        self.comparison = "true"

    def from_xml(self, node, data=None, extra_data=None):
        super().from_xml(node, data, extra_data)
        self.module_condition_id = safe_read(node, "module-condition-id", str, "")
        try:
            self.module_condition_id = str(uuid.UUID(self.module_condition_id))
        except ValueError:
            pass  # Preserve the saved reference for editing.
        self.input_key = node.get("module-input", "")

    def to_xml(self):
        node = super().to_xml()
        node.set("condition-type", "module")
        node.set("module-condition-id", self.module_condition_id)
        if self.input_key:
            node.set("module-input", self.input_key)
        return node

    def is_valid(self):
        # A missing registration may appear after the execution graph is built.
        if not self.module_condition_id:
            return False
        entry = get_module_condition(self.module_condition_id, gremlin.shared_state.current_profile)
        if entry and entry.inputs and not self.input_key:
            return False
        return self.comparison in ("true", "false") or (bool(self.input_key) and super().is_valid())

    def __str__(self):
        return f"Module condition {self.module_condition_id or '(unselected)'} {self.input_key} is {self.comparison}"


class BaseTelemetryCondition(BaseAbstractCondition):
    """Saved condition for an exact OSC or GEX telemetry address."""

    def __init__(self, extra_data=None, target=None):
        super().__init__(extra_data, target)
        self.source = "telemetry"
        self.address = ""
        self.parameter = 0
        self.comparison = "received"
        self.minimum = 0.0
        self.maximum = 1.0

    def from_xml(self, node, data=None, extra_data=None):
        super().from_xml(node, data, extra_data)
        self.source = safe_read(node, "source", str, "telemetry")
        self.address = safe_read(node, "address", str, "")
        self.parameter = safe_read(node, "parameter", int, 0)
        self.comparison = safe_read(node, "comparison", str, "received")
        self.minimum = safe_read(node, "minimum", float, 0.0)
        self.maximum = safe_read(node, "maximum", float, 1.0)

    def to_xml(self):
        node = super().to_xml()
        node.set("condition-type", "telemetry")
        for key in ("source", "address", "parameter", "comparison", "minimum", "maximum"):
            node.set(key, str(getattr(self, key)))
        return node

    def is_valid(self):
        from math import isfinite

        from gremlin.osc_triggers import MESSAGE_CONDITIONS, RANGE_CONDITIONS
        from gremlin.telemetry import _check_address

        try:
            _check_address(self.address)
        except ValueError:
            return False
        return (
            self.source in ("osc", "telemetry")
            and 0 <= self.parameter < 256
            and self.comparison in dict(MESSAGE_CONDITIONS)
            and (self.comparison not in RANGE_CONDITIONS or (isfinite(self.minimum) and isfinite(self.maximum) and self.minimum <= self.maximum))
        )

    def __str__(self):
        return f"{self.source.upper()} {self.address} · {self.comparison}"


class BaseModeCondition(BaseAbstractCondition):
    """mode condition"""

    def __init__(self, extra_data: dict | None = None, target: AbstractContainer | AbstractAction = None):
        super().__init__(extra_data, target=target)

        self.description = None
        self.comparison = "equal"
        self.mode = gremlin.shared_state.edit_mode
        self.ignore_release = False

    def from_xml(self, node, data=None, extra_data=None):
        super().from_xml(node, data, extra_data)

        condition_type = node.get("condition-type")
        if condition_type != "mode":
            return
        assert "mode" in node.attrib
        self.mode = node.get("mode")

        if "description" in node.attrib:
            self.description = node.get("description")

        self.comparison = safe_read(node, "comparison", str, "")
        self.ignore_release = safe_read(node, "ignore-release", bool, False)

    def to_xml(self):
        node = super().to_xml()
        node.set("comparison", str(self.comparison))
        node.set("mode", self.mode if self.mode else "")
        node.set("condition-type", "mode")
        node.set("ignore-release", safe_format(self.ignore_release, bool))
        if self.description:
            node.set("description", self.description)

        return node

    def is_valid(self):
        """Returns whether or not a condition is fully specified.

        :return True if the condition is properly specified, False otherwise
        """
        return super().is_valid() and bool(self.mode)

    def __str__(self):
        return f"Mode Condition:  Mode: [{self.mode}] comparison: {self.comparison}"

    def to_html(self) -> str:
        """html output version"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)
        table.addField("Condition", "Mode")
        table.addField("Comparison", self.comparison)
        table.addField("Mode", self.mode)
        if self.description:
            table.addField("Description", self.description)
        return table.to_html()


class BaseVJoyCondition(BaseAbstractCondition):
    """vJoy device state based condition.

    This condition is based on the state of a vjoy axis, button, or hat.
    """

    def __init__(self, extra_data: dict | None = None, target: AbstractContainer | AbstractAction = None):
        """Creates a new instance."""
        super().__init__(extra_data, target=target)
        self.vjoy_id = 0
        self.input_type = None
        self.input_id = 0
        self.range = [0.0, 0.0]
        self.ignore_release = False

    def from_xml(self, node, data=None, extra_data=None):
        """Populates the object with data from an XML node.

        Parameters
        ==========
        node : lxml.etree.Element
            XML node to parse for data
        """

        super().from_xml(node, data, extra_data)
        self.comparison = safe_read(node, "comparison", str, "")
        if "input" not in node.attrib:
            syslog.error("VJOY XML: invalid input in XML - NULL ")
            return

        self.input_type = InputType.to_enum(safe_read(node, "input", str, ""))

        input_id = safe_read(node, "id", int, 0)
        vjoy_id = gremlin.joystick_handling.parse_virtual_device_key(node.get("vjoy-id", "0"))

        if input_id == 0 or vjoy_id == 0:
            syslog.error(f"VJOY XML: invalid input in XML: device: {vjoy_id}  input: {input_id}")
            return
        self.input_id = input_id
        self.vjoy_id = vjoy_id
        self.ignore_release = safe_read(node, "ignore-release", bool, False)
        self.range = [
            safe_read(node, "range-low", float, 0),
            safe_read(node, "range-high", float, 0),
        ]

    def to_xml(self):
        """Returns an XML node containing the objects data.

        Return
        ======
        lxml.etree.Element
            XML node containing the object's data
        """
        # node = lxml.etree.Element("condition")

        node = super().to_xml()
        node.set("comparison", str(self.comparison))
        node.set("condition-type", "vjoy")

        is_error = False
        if self.input_type is None:
            syslog.error("VJOY CONDITION: invalid data: bad input type (NULL)")
            is_error = True
        if self.input_id == 0:
            syslog.error("VJOY CONDITION: invalid data: bad input 0")
            is_error = True
        if self.vjoy_id == 0:
            syslog.error("VJOY CONDITION: invalid data: bad device ID 0")
            is_error = True

        if not is_error:
            node.set("input", InputType.to_string(self.input_type))
            node.set("id", safe_format(self.input_id, int))
            node.set("vjoy-id", str(self.vjoy_id))
            node.set("range-low", safe_format(self.range[0], float))
            node.set("range-high", safe_format(self.range[1], float))
            node.set("ignore-release", safe_format(self.ignore_release, bool))
        return node

    @property
    def device_name(self):
        handling = gremlin.joystick_handling
        target = handling.get_output_target(self.vjoy_id)
        device = target.device if target is not None else handling.get_virtual_device(self.vjoy_id)
        return device.name if device is not None else f"Virtual output {self.vjoy_id}"

    def is_valid(self):
        """Returns whether or not a condition is fully specified.

        :return True if the condition is properly specified, False otherwise
        """
        valid_key = bool(self.vjoy_id) and (not isinstance(self.vjoy_id, int) or self.vjoy_id > 0)
        return super().is_valid() and self.input_type is not None and valid_key and self.input_id > 0

    def __str__(self):
        return f"Virtual Condition: id: {self.id} comparison: {self.comparison} input type: {self.input_type.name} device: {self.vjoy_id} input id: {self.input_id}  range: [{self.range[0]:0.3f},{self.range[1]:0.3f}]"

    def to_html(self) -> str:
        """html output version"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)
        table.addField("Condition", "Virtual Condition")
        table.addField("Comparison", self.comparison)
        table.addField("Device", self.device_name)
        table.addField("Type", self.input_type.name)
        table.addField("ID", f"{self.input_id}")
        table.addField("Ignore release", "Yes" if self.ignore_release else "No")
        if self.input_type == InputType.JoystickAxis:
            table.addField("Range", f"[{self.range[0]:0.3f},{self.range[1]:0.3f}]")
        return table.to_html()


class BaseInputActionCondition(BaseAbstractCondition):
    """Input item press / release state based condition.

    The condition is for the current input item, triggering based on whether
    or not the input item is being pressed or released.
    """

    def __init__(self, extra_data: dict | None = None, target: AbstractContainer | AbstractAction = None):
        """Creates a new instance."""
        super().__init__(extra_data, target=target)
        self._comparison = "always"  # default comparison is press or release

    def from_xml(self, node, data=None, extra_data=None):
        """Populates the object with data from an XML node.

        :param node the XML node to parse for data
        """
        super().from_xml(node, data, extra_data)
        self.comparison = safe_read(node, "comparison", str, "")

    def to_xml(self):
        """Returns an XML node containing the objects data.

        :return XML node containing the object's data
        """
        # node = lxml.etree.Element("condition")
        node = super().to_xml()
        node.set("condition-type", "action")
        node.set("input", "action")
        node.set("comparison", str(self.comparison))
        return node

    def __str__(self):
        return f"Input Condition: id: [{self.id}] comparison: [{self.comparison}]"

    def to_html(self) -> str:
        """html output version"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)
        table.addField("Condition", "Input")
        table.addField("Comparison", self.comparison)

        return table.to_html()


class ConditionTrackerData:
    def __init__(self, mode, input_item, container, condition, rule):
        self.condition = condition
        self.container = container
        self.input_item = input_item
        self.mode = mode
        self.rule = rule


class ConditionModel(AbstractCallbackModel):
    """Stores and represents condition data."""

    def __init__(
        self,
        container: AbstractContainer | AbstractAction | ConditionContainer,
        content_callback: Callable | None = None,
        *,
        draft: bool = False,
        # condition_data: BaseActivationCondition = None,
    ):
        """Creates a new model to store condition data.

        :param action_data the action data to represent (container, action or condition container)
        :param condition_data the condition data to represent
        """

        assert isinstance(container, (AbstractContainer, AbstractAction, ConditionContainer)), "invalid action_data"
        # assert condition_data is None or isinstance(condition_data, BaseActivationCondition), "invalid condition_data"

        super().__init__(
            allowed_types=(
                BaseAbstractCondition,
                AbstractCondition,
            ),
            content_callback=content_callback,
            model_description="ConditionModel",
        )

        self.container = None
        self.draft = draft
        self.setContainer(container)

    def onItemChanged(self, model, index: int, new_item, old_item, operation):
        """Called when an item in the model changes."""
        super().onItemChanged(model, index, new_item, old_item, operation)
        el = gremlin.event_handler.EventListener()
        el.condition_changed(self.container)

    @property
    def input_item(self) -> InputItem:
        """input item the condition applies to"""
        assert self.container is not None, "container not set for condition model"
        return self.container.input_item

    def setContainer(self, container: AbstractContainer | AbstractAction | ConditionContainer):
        """Sets the container for this condition model."""
        self.target = container  # retain the action owner as well as its enclosing container
        if isinstance(container, AbstractContainer):
            self.container = container
        elif isinstance(container, (AbstractAction, ConditionContainer)):
            self.container = container.get_container()
        else:
            raise TypeError("invalid container type")
        assert self.container is not None, "invalid data"


class BaseActivationCondition(gremlin.base_classes.BaseCallbacks):
    """Dictates under what circumstances an associated code can be executed."""

    activation_condition_modified = Signal()

    rule_lookup: ClassVar[dict[str | ActivationRule, str | ActivationRule]] = {
        # String to enum
        "all": ActivationRule.All,
        "any": ActivationRule.Any,
        # Enum to string
        ActivationRule.All: "all",
        ActivationRule.Any: "any",
    }

    def __init__(self, target: AbstractAction | AbstractContainer, rule: ActivationRule, conditions: ConditionModel = None):
        """Creates a new instance."""
        super().__init__()
        assert rule in (ActivationRule.All, ActivationRule.Any), "invalid rule"
        assert isinstance(target, (AbstractContainer, AbstractAction)), "invalid container type"

        self.condition_lookup = self.condition_factories()
        self._rule = rule
        self._container = target
        # use special conditions if needed
        self._conditions = conditions if conditions is not None else target.conditions
        self._id = gremlin.util.get_guid()

    @staticmethod
    def condition_factories():
        import gremlin.ui.joystick_device
        import gremlin.ui.keyboard_device
        import gremlin.ui.state_device

        return {
            "keyboard": gremlin.ui.keyboard_device.BaseKeyboardCondition,
            "joystick": gremlin.ui.joystick_device.BaseJoystickCondition,
            "vjoy": BaseVJoyCondition,
            "action": BaseInputActionCondition,
            "state": gremlin.ui.state_device.BaseStateCondition,
            "mode": BaseModeCondition,
            "telemetry": BaseTelemetryCondition,
            "module": BaseModuleCondition,
        }

    @property
    def conditions(self):
        return self._conditions

    @property
    def container(self):
        """gets the container or action of owning this activation condition"""
        return self._container

    @property
    def rule(self) -> ActivationRule:
        # rule for the activation condition
        return self._rule

    @rule.setter
    def rule(self, value: ActivationRule):
        self._rule = value

    @property
    def id(self):
        """unique ID for this condition, persisted"""
        return self._id

    def setId(self, value: str):
        """sets the ID"""
        self._id = value

    def from_xml(self, node, data=None, extra_data=None):
        """Extracts activation condition data from an XML node.

        :param node: the XML node to parse
        :param data: tuple containing (input_item, container) associated with this condition
        """
        # import gremlin.base_profile
        # import gremlin.ui.ui_common
        import gremlin.shared_state

        if "condition_id" in node.attrib:
            self._id = node.get("condition_id")

        self.conditions.clear()
        rule = BaseActivationCondition.rule_lookup[safe_read(node, "rule", str, "")]
        tracker = ConditionTracker()
        mode_node = node
        # lookup the containing mode
        while mode_node is not None and mode_node.tag not in ("mode", "state"):
            mode_node = mode_node.getparent()
        if mode_node is not None:
            if mode_node.tag == "state":
                mode = gremlin.shared_state.master_mode
            else:
                mode = mode_node.get("name")
        else:
            mode = (extra_data or {}).get("mode") or gremlin.shared_state.edit_mode
        assert data is not None, f"XML: error: data not provided for activation condition - offending line: {node.sourceline}"
        input_item, container = data
        self.rule = rule

        condition_nodes = node.xpath(".//condition")
        for cond_node in condition_nodes:
            condition_type = safe_read(cond_node, "condition-type", str, "")
            condition = self.condition_lookup[condition_type](target=container)
            condition.from_xml(cond_node, data)
            self.conditions.add(condition)
            if input_item:
                item = ConditionTrackerData(mode, input_item, container, condition, rule)
                tracker.registerCondition(item)

    def to_xml(self):
        """Returns an XML node containing the activation condition information.

        :return XML node containing information about the activation condition
        """
        node = lxml.etree.Element("activation-condition")
        node.set("rule", BaseActivationCondition.rule_lookup[self._rule])
        node.set("condition_id", self._id)

        for condition in self.conditions:
            # save the condition, valid or not so the data is saved
            condition_node = condition.to_xml()
            node.append(condition_node)
        return node

    def condition_name(self):
        return f"Activation Condition: [{self.id}] rule: {self._rule.name} contains: {len(self.conditions)} condition(s)"

    def __str__(self):
        return f"Activation Condition: [{self.id}] rule: {self._rule.name} contains: {len(self.conditions)} condition(s)"


class MultiModeAbstractAction(AbstractAction):
    """indicates the action works with multiple modes"""

    def __init__(self, parent):
        super().__init__(parent)
        self._is_multi_mode_action = True  # indicate this is a multimode action


class ActionSets(AbstractCallbackModel):
    """contains ActionSet objects for a container"""

    def __init__(self, container: AbstractContainer, description: str | None = None, data=None, content_callback: Callable | None = None):
        assert isinstance(container, AbstractContainer), "Invalid container object"

        super().__init__(
            allowed_types=(ActionSet,),
            model_description=f"ActionSets model for container: [{container.debug_name}]",
            content_callback=content_callback,
            data=container,
        )

        self._container = container
        self._input_item = self._container.input_item
        self._description = description
        self._data = data
        self._content_callback = content_callback

        # add at least one action set object
        # load from container

        self.add(ActionSet(content_callback=content_callback))
        assert self.count() == 1, "There should be exactly one action set after initialization"
        assert isinstance(self._input_item, InputItem), "Invalid input item for container"

    def append(self, item):
        """override for data checking"""
        if isinstance(
            item,
            (
                list,
                tuple,
            ),
        ):
            item = ActionSet.fromList(item)
        super().add(item)

    def ensureCount(self, count: int):
        """ensures the actions sets has at least count action set object"""
        if count > 0:
            while self.count() < count:
                self.append(ActionSet(content_callback=self._content_callback))

    def clear(self, recursive=True):
        """clears all the actions"""
        action_set: ActionSet
        if recursive:
            for action_set in self:
                action_set.clear()
        super().clear()

    def reset(self):
        """resets all action sets to their initial state"""
        self.clear()
        self.add(ActionSet(content_callback=self._content_callback))

    @property
    def description(self) -> str:
        return self._description

    @description.setter
    def description(self, value: str):
        self._description = value

    def actionCount(self) -> int:
        """returns the total number of actions in all action set"""
        return sum(action_set.count() for action_set in self)

    def getActions(self):
        """gets a list of all the actions in this actionsets"""
        return [action for action_set in self for action in action_set]

    def to_xml(self, parent_node: lxml.etree.Element):
        """writes the actions in the action set out"""

        for action_set in self:
            node = action_set.to_xml()
            node.set("set-guid", write_guid(self._id))
            if self._description:
                node.set("set-description", html.escape(self._description))
            parent_node.append(node)
        return parent_node

    def from_xml(self, node, extra_data: dict | None = None, data=None):
        """reads container actions sets"""
        self.clear()
        set_read = False
        for child in node.xpath("./action-set"):
            action_set = ActionSet(data)
            action_set.from_xml(child, self._container, self._input_item, extra_data, data)
            self.append(action_set)

            if not set_read:
                # read actions set info on first node
                if "s-guid" in node.attrib:
                    self._id = read_guid(node, "guid")
                    set_read = True
                if "s-description" in node.attrib:
                    self._description = html.unescape(node.get("description"))
                    set_read = True

        if not self.count():
            # add at least one action sett
            self.add(ActionSet())


class ActionSetsView(AbstractView):
    """widget that display container action sets"""

    def __init__(
        self,
        profile: gremlin.base_profile.Profile,
        container: AbstractContainer,
        view_mode: str | ContainerViewTypes = ContainerViewTypes.Action,
        interaction_callback: Callable | None = None,
        add_callback: Callable | None = None,
        paste_callback: Callable | None = None,
    ):
        """init

        :param profile: the profile to use
        :param container: the container to display actions sets for
        :param view_mode: the display mode of the view ("action","condition")
        :param interaction_callback: the callback to execute when the user interacts with the action order
        :param add_callback: handler for adding actions (leave blank unless custom)
        :param paste_callback: handler for pasting actions (leave blank unless custom)
        """

        assert isinstance(profile, gremlin.base_profile.Profile), "invalid profile"
        assert isinstance(container, AbstractContainer), "invalid container"
        assert isinstance(container.action_sets, ActionSets), "container does not have action sets model"
        assert isinstance(interaction_callback, Callable) if interaction_callback is not None else True, "invalid interaction callback"
        assert isinstance(add_callback, Callable) if add_callback is not None else True, "invalid add callback"
        assert isinstance(paste_callback, Callable) if paste_callback is not None else True, "invalid paste callback"
        assert view_mode in ("action", "condition", "virtual") if isinstance(view_mode, str) else True, (
            "invalid view mode - expecting 'action' or 'condition' or 'virtual' "
        )

        super().__init__(container.action_sets)

        self.profile = profile
        self.container = container
        self._widgets = []  # list of created widgets
        self._view_widgets = []  # list of all created view widgets
        self._widget_map = {}  # map of action sets to action set view widgets
        self._mode = view_mode
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self._hash_key = None  # last model hash to determine if a redraw is necessary

        self._interaction_callback = interaction_callback
        self._add_callback = add_callback
        self._paste_callback = paste_callback

        if isinstance(view_mode, str):
            match view_mode:
                case "action":
                    self._view_type = ContainerViewTypes.Action
                case "condition":
                    self._view_type = ContainerViewTypes.Conditions
                case "virtual":
                    self._view_type = ContainerViewTypes.VirtualButton
        else:
            self._view_type = view_mode

        self._create_ui()  # create the UI

    def _create_action_set_widget(
        self,
        action_set: ActionSet,
        label: str | None = None,
        view_type=ContainerViewTypes.Action,
        icon=None,
        icon_size=24,
    ):
        """Adds an action widget to the container widget.

        :param action_set: data of the actions which form the action set
        :param label the label:  to show in the title
        :param view_type visualization type
        :
        :return wrapped widget
        """

        gremlin.util.assert_ui_thread()

        assert isinstance(action_set, ActionSet), "invalid action set model provided"

        # if action_set_data in self._action_widget_map:
        #     return self._action_widget_map[action_set_data]

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"ContainerWidget: created action set model: {action_set.debug_name}")

        action_set_view = ActionSetView(
            profile=gremlin.shared_state.current_profile,
            container=self.container,
            model=action_set,
            label=label,
            view_type=view_type,
            icon=icon,
            icon_size=icon_size,
            interact_callback=self._interaction_callback,
            parent=self,
        )

        return action_set_view

    def getActionSetWidget(self, action_set: ActionSet) -> ActionSetView:
        """returns the action set view widget for the given action set"""
        return self._widget_map.get(action_set, None)

    def _create_action_selector(self, target_actionset: ActionSet = None):
        """creates an action selector"""
        input_item = self.container.input_item
        device = gremlin.joystick_handling.getDevice(input_item.device_guid)
        input_type = gremlin.types.DeviceType.VJoy if device.is_virtual else input_item.input_type

        # not a vjoy device
        action_selector = ActionSelector(input_type=input_type, input_item=input_item, callback=self._handle_new_action, data=target_actionset)

        return action_selector

    def _handle_new_action(self, action: str | AbstractAction, mode: str, target_actionset: object):
        """handles new action"""
        match mode:
            case "add":
                self._add_action(action, target_actionset)
            case "paste":
                self._paste_action(action, self.container, target_actionset)

    def _handle_interaction(self, widget: ActionSetView, action: AbstractAction):
        """handles interactions such as moving actions up/down"""
        if self._interaction_callback:
            self._interaction_callback(widget, action)

    def _add_action(self, action_name: str, target_actionset: ActionSet = None):
        """Adds a new action to the container.

        :param action_name the name of the action to add
        """
        wm = WorkManager()
        wm.submit(callback=self._add_action_worker, args=(action_name, target_actionset))

    def _paste_action(self, action: AbstractAction | str, container: AbstractContainer, target_actionset: ActionSet = None):
        """paste action"""
        gremlin.util.InvokeUiMethod(self._paste_action_worker, (action, container, target_actionset))

    def _paste_action_worker(self, args):
        if not Shiboken.isValid(self):
            return
        action, _container, target_actionset = args
        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action = plugin_manager.duplicate_for_paste(action, self.container)
        if action is None:
            return
        if target_actionset is None:
            self.container.add_action(action)
        else:
            target_actionset.add(action)
            self.container.create_or_delete_virtual_button()
        self.redraw(force=True)

    def _add_action_worker(self, args):
        """worker object for adding actions"""
        from gremlin.clipboard import Clipboard

        action_data, target_actionset = args

        if action_data is None:
            return
        if not Shiboken.isValid(self):
            return

        if isinstance(action_data, str):
            action_name = action_data
            plugin_manager = gremlin.plugin_manager.ActionPlugins()
            action = plugin_manager.get_class(action_name)(self.container)
        elif isinstance(action_data, Clipboard) and action_data.is_action:
            # verify the action in the clipboard is appropriate for this input
            action = plugin_manager.duplicate(action_data.data, self.container)

        if target_actionset is not None:
            action_set: ActionSet = target_actionset
        else:
            action_set = self.model[0]  # first action set

        action_set.add(action)

    def _create_ui(self):
        """recreates the UI to view action sets in a container"""
        self._view_widgets.clear()
        for widget in self._widgets:
            widget.hide()
            self.main_layout.removeWidget(widget)
            gremlin.util.delete_widget(widget)

        action_set: ActionSet
        for index, action_set in enumerate(self.model):
            widgets = [QHorizontalLine()]
            if action_set.description:
                widgets.append(QtWidgets.QLabel(action_set.description))

            widget = getVContainer(widgets, widget_only=True)
            self.main_layout.addWidget(widget)
            self._widgets.append(widget)

            widget = self._create_action_set_widget(action_set=action_set, view_type=self._view_type)
            self._widget_map[action_set] = widget

            # offset it
            widget.setContentsMargins(5, 0, 0, 0)
            self.main_layout.addWidget(widget)
            self._widgets.append(widget)
            self._view_widgets.append(widget)

            self.main_layout.addStretch()

    def redraw(self, force: bool = False):
        # assert inspect.stack()[1].function == "_fireChanged", "redraw should only be called due to a model trigger"
        gremlin.util.InvokeUiMethod(self._redraw_ui, force)  # ensure on UI thread

    def _redraw_ui(self, force: bool = False):
        """redraws the entire view - must be on UI thread"""
        if gremlin.shared_state.is_redraw_suspended():
            return  # don't redraw

        hash_key = self._model.hashKey()
        changed = hash_key != self._hash_key or self._model.modelChanged

        if force or changed:
            self._hash_key = hash_key
            self._create_ui()


class ActionSetView(AbstractView):
    """widget that displays an action set defined in a container"""

    # Signal emitted when an interaction is triggered on an action
    interacted = Signal(Interactions)

    def __init__(
        self,
        profile: gremlin.base_profile.Profile,
        container: AbstractContainer,
        model: ActionSet,
        label: str | None = None,
        view_type=ContainerViewTypes.Action,
        icon=None,
        icon_size=24,
        interact_callback: Callable | None = None,
        allowed_interactions: list[Interactions] | None = None,
        index: int = -1,
        title_widgets: list[QtWidgets.QWidget] | None = None,
        header_widgets: list[QtWidgets.QWidget] | None = None,
        tail_widgets: list[QtWidgets.QWidget] | None = None,
        separator: bool = False,
        parent=None,
    ):
        """
        Creates a widget that contains all actions in a given action set and can be interacted with.  Displays actions, condition or virtual button setup.

        :param profile: current profile
        :param container: the container the action set belongs to
        :param model: the action set model to use for all the actions
        :param label: display label
        :param view_type: the view type, defaults to Action, can be Condition or Virtual button
        :param icon : optional icon to display
        :param icon_size: optional icon size in pixels
        :param interact_callback: optional callback when the user interacts with the view sends (action_set: ActionSet, interaction: Interactions)
        :param allowed_interactions: list of allowed interactions for this view
        :param interact_enabled: whether interactions are enabled for this view
        :param separator: flag to indicate if a separator should be shown above
        :param action_interact_callback: optional callback when the user interacts with an action sends (action: Action, interaction: Interactions)
        :param action_interact_enabled: whether interactions are enabled for actions in this view
        :param index: the index of the item being interacted with
        :param title_widgets: list of widgets to place in the title area of the action set view
        :param header_widgets: list of widgets to place in the header area of the action set view
        :param tail_widgets: list of widgets to place in the tail area of the action set view

        """

        if tail_widgets is None:
            tail_widgets = []
        if header_widgets is None:
            header_widgets = []
        if title_widgets is None:
            title_widgets = []
        if allowed_interactions is None:
            allowed_interactions = []
        assert isinstance(profile, gremlin.base_profile.Profile), "invalid profile"
        assert isinstance(container, AbstractContainer), "invalid container"
        assert isinstance(model, ActionSet), "invalid model"
        assert isinstance(interact_callback, Callable) if interact_callback is not None else True, "invalid interaction callback"

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"Create action set view for model: {model.debug_name}")

        super().__init__(model=model, parent=parent)

        self.pushSuspended()  # supend redraw

        self._interact_callback = interact_callback
        self._interaction_types = allowed_interactions
        self._has_interactions = len(allowed_interactions) > 0
        self._last_action_hash = None  # hash of action model to detect changes
        self._separator = separator

        self._index = index  # index of the action set

        self._redraw_lock = False
        self.profile = profile
        self.container = container  # owning container

        self._widget_map = {}  # holds action widgets that were created

        self.has_edit_controls = False  # assume no edit controls
        self.view_type = view_type

        self._main_layout = QSideBarContainer(
            bar_color=Color().normalColor(),
        )

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self._main_layout)

        # separator for the action set view
        if self._separator:
            self._main_layout.addWidget(QHorizontalLine(size=4, color=Color().normalColor()))

        # header widgets
        for widget in header_widgets:
            self._main_layout.addWidget(widget)

        self.label = label
        self._selected = False  # true if the object is selected
        title_widget = None

        if self.label:
            title_widget = QStepTile(self.label, icon=icon)
        elif icon:
            title_widget = QStepTile(icon=icon)

        self.setObjectName(f"ActionSetView: {'n/a' if label is None else label}")

        verbose_ui = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose_ui:
            syslog.info(f"ActionSetView: create: {self.objectName()}")

        # Create group box contents
        self._action_widget, self._action_layout = getVContainer()

        # Only show edit controls in the basic tab
        widgets = []

        if self.view_type == ContainerViewTypes.Action:
            # built the action title bar
            if title_widget:
                widgets.append(title_widget)  # title widget
            widgets.extend(title_widgets)  # other passed title widgets

            if self._has_interactions:
                widget = self._create_edit_controls()  # move controls
                if widget:
                    widgets.append(("", 100))  # flush control widget all the way right
                    widgets.append(widget)

            if widgets:
                title_container = getHContainer(widgets, widget_only=True, align_top=True) if widgets else None
                self._main_layout.addWidget(title_container)

        self._main_layout.addWidget(self._action_widget)

        # tail widgets
        for widget in tail_widgets:
            self._main_layout.addWidget(widget)

        # Only permit adding actions from the basic tab and if the tab is
        # not associated with a vJoy device

        self._widget_map = {}  # maps the model ID to the wrapper object created in the layout
        self._stacked_widget = QtWidgets.QStackedWidget()
        self._main_layout.addWidget(self._stacked_widget)

        if self.view_type == ContainerViewTypes.Action and container.get_device_type() != DeviceType.VJoy:
            input_type = None
            if hasattr(profile, "override_input_type"):
                # override specified
                input_type = container.override_input_type
            else:
                input_type = container.parent.getInputType()

            if input_type is None:
                input_type = container.input_item.get_input_type()

            self.action_selector = ActionSelector(input_type, container.input_item)
            self.action_selector.inputItem = container.input_item
            self.action_selector.action_added.connect(self._add_action)
            self.action_selector.action_paste.connect(self._paste_action)
            widget = getHContainer(self.action_selector, widget_only=True)
            self._main_layout.addWidget(widget)

        self._blank_widget = QtWidgets.QLabel("Please add an action to this container.")
        widget = getVContainer(self._blank_widget, widget_only=True)
        self._stacked_widget.addWidget(widget)  # index 0 / page 1 of the stacked widget

        # widget and layout that holds the action widgets on page 2 of the stacked widget
        self._container_widget = None
        self._container_layout = None

        self._drawn_once = False  # only load widgets on demand when a redraw is requested

        self._model.addCallback(self._handle_model_changed)

        self.popSuspended()  # supend redraw

        self.refreshModel()  # load the data

    def _handle_model_changed(self, data, force: bool):
        """called when the model changes"""
        if self._model_callback_cleaned:
            return
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._handle_model_changed, data, force)
            return
        if not Shiboken.isValid(self) or self._model is None:
            return
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"ActionSetView: model changed: force: [{force}]  items: {len(self.model)}")
        self.redraw()

    def _cleanup_ui(self):
        container_widget = getattr(self, "_container_widget", None)
        if container_widget and Shiboken.isValid(container_widget):
            gremlin.util.clear_layout(container_widget.layout())
        super()._cleanup_ui()

    @property
    def selected(self) -> bool:
        """returns selected state"""
        return self._selected

    @selected.setter
    def selected(self, value: bool):
        """sets selected state"""
        if value and not self._selected:
            self._selected = True
            background_color = Color().selectedDockTabBackgroundColor()
            if getattr(self.container.input_item, "editor_only", False):
                self.setStyleSheet(f"ActionSetView {{ background: {background_color}; }}")
            else:
                self.setStyleSheet(f"background: {background_color};")
        elif not value and self._selected:
            self._selected = False
            self.setStyleSheet("")

    def _get_action_widget(self, data: AbstractAction):
        """gets the action widget for the action"""
        if data.action_id not in self._widget_map:
            # create the action widget from the plugin
            widget = data.widget(data)
            widget.action_modified.connect(self.model.data_changed.emit)
            widget.action_modified.connect(gremlin.event_handler.EventListener().profile_mappings_changed.emit)
            self._widget_map[data.action_id] = widget
        else:
            widget = self._widget_map[data.action_id]
        return widget

    @gremlin.util.hold_cyclic_gc
    def create_ui(self, force=False):
        """Synchronize action rows while retaining unchanged plugin widgets."""
        import gremlin.config
        import gremlin.joystick_handling

        if not Shiboken.isValid(self._stacked_widget):
            return

        clipboard = gremlin.clipboard.Clipboard()
        clipboard.disable()

        try:
            if force and self._stacked_widget.count() == 2:
                self._action_widget = None
                self._widget_map.clear()
                widget = self._stacked_widget.widget(1)
                self._stacked_widget.removeWidget(widget)
                gremlin.util.clear_layout(widget.layout())
                gremlin.util.delete_widget(widget)

            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)

            if self._stacked_widget.count() != 2:
                self._container_widget, self._container_layout = getVContainer()
                self._stacked_widget.addWidget(self._container_widget)
                self._action_widget = self._container_widget
                if self._separator:
                    self._container_layout.addWidget(QHorizontalLine())

            with QtCore.QSignalBlocker(self.model):  # .data_changed.blocked():
                actions = list(self.model)
                by_id = {action.id: action for action in actions}
                for action_id, wrapped_widget in list(self._widget_map.items()):
                    if action_id not in by_id or not Shiboken.isValid(wrapped_widget) or wrapped_widget.action_data is not by_id[action_id]:
                        del self._widget_map[action_id]
                        if Shiboken.isValid(wrapped_widget):
                            self._container_layout.removeWidget(wrapped_widget)
                            gremlin.util.delete_widget(wrapped_widget)
                # max_index = len(self.model) - 1
                for index, action in enumerate(actions):
                    wrapped_widget = self._widget_map.get(action.id)
                    if wrapped_widget is not None:
                        target_index = index + int(self._separator)
                        if self._container_layout.indexOf(wrapped_widget) != target_index:
                            self._container_layout.insertWidget(target_index, wrapped_widget)
                        continue
                    if verbose:
                        object_name = self.objectName()
                        device = gremlin.joystick_handling.getDevice(self.container.hardware_device_guid)
                        syslog.info(
                            f"ActionSet: create {self.view_type.name} widget: device [{device.name}] input type: [{self.container.hardware_input_type.name}] input id: [{self.container.hardware_input_id}] start: {object_name} for action id [{action.id}]  "
                        )

                    match self.view_type:
                        case ContainerViewTypes.Action:
                            widget = self._get_action_widget(action)
                            wrapped_widget = BasicActionWrapper(widget)
                            wrapped_widget.closed.connect(self._create_closed_cb(widget))

                        case ContainerViewTypes.Conditions:
                            # show the conditions for a given action or container
                            widget = self._get_action_widget(action)
                            wrapped_widget = ConditionActionWrapperWidget(widget)

                        case _:
                            syslog.error(f"Invalid view type in ActionSetview: don't know how to handle: {self.view_type}")
                            return

                    # save the reference widget
                    self._widget_map[action.id] = wrapped_widget
                    # add the new widget to the layout
                    self._container_layout.insertWidget(index + int(self._separator), wrapped_widget)

        finally:
            clipboard.enable()

    def getActionWidget(self, action: AbstractAction):
        """Returns the widget associated with the given action ID."""
        action_id = action.id
        return self._widget_map.get(action_id, None)

    def hasAction(self, action: AbstractAction) -> bool:
        """Returns True if the given action has an associated widget."""
        return action.id in self._widget_map

    def _show_blank(self):
        if not Shiboken.isValid(self._stacked_widget):
            return
        if self._stacked_widget.currentIndex() != 0:
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
            if verbose:
                syslog.info(f"ActionSetView: show blank {self._input_display()}")
            self._stacked_widget.setCurrentIndex(0)

    def _show_content(self):
        if not Shiboken.isValid(self._stacked_widget):
            return
        if self._model.count() == 0:
            # no actions to show
            self._show_blank()
        else:
            if self._stacked_widget.currentIndex() != 1:
                verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
                if verbose:
                    syslog.info(f"ActionSetView: show content device {self._input_display()}")
                self._stacked_widget.setCurrentIndex(1)

    def _input_display(self) -> str:
        """display details for the mapped input"""
        return f"[device [{self.container.hardware_device_name}] type: [{self.container.hardware_input_type.name} input: [{self.container.hardware_input_id}] container: [{self.container.name}] id: [{self.container.id}]"

    def redraw(self, force=False):
        # assert inspect.stack()[1].function == "_fireChanged","redraw should only be called due to a model trigger"
        gremlin.util.InvokeUiMethod(self._redraw_ui, force)  # ensure on UI thread

    @with_wait_cursor
    def _redraw_ui(self, force=False):
        """Redraws the entire view.  must be on UI thread"""
        import gremlin.clipboard

        gremlin.util.assert_ui_thread()
        if self._model_callback_cleaned or not Shiboken.isValid(self):
            return
        if self._model is None or not Shiboken.isValid(getattr(self, "_stacked_widget", None)):
            return

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"ActionSetView: redraw {self._input_display()}")

        widget_count = len(self._widget_map)
        model_count = self.model.count()

        hash_key = self.model.hashKey()
        structure_changed = hash_key != self._last_action_hash

        if not self._drawn_once or force or structure_changed or self.modelChanged() or widget_count != model_count:
            # redraw if first time, no container layout created, or model size is different
            if verbose:
                syslog.info(f"\tcreate UI for [{model_count}] actions")
            self.create_ui(force=force)
            self._drawn_once = True
            self._show_content()
            self._last_action_hash = hash_key
            return  # done

        try:
            clipboard = gremlin.clipboard.Clipboard()
            clipboard.disable()
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)

            # if verbose:
            #     object_name = self.objectName()
            #     syslog.info(f"ActionSet: redraw start: {object_name}")

            assert len(self._widget_map) == self.model.count(), "ActionSetView model and UI are not synchronized"

            for model_index in range(self.model.rows()):
                # re-order the display if needed
                data = self.model.itemAt(model_index)
                assert data.id in self._widget_map, f"ActionSetView model and UI are not synchronized: widget not found for action id [{data.id}]"

                widget = self._widget_map[data.id]
                if not Shiboken.isValid(widget) or widget.action_data is not data:
                    self.create_ui()
                    return
                widget_index = self._container_layout.indexOf(widget)
                target_index = model_index + int(self._separator)
                if target_index != widget_index:
                    # reorder the display to match model index if needed
                    self._container_layout.removeWidget(widget)
                    self._container_layout.insertWidget(target_index, widget)

                if hasattr(widget, "redraw"):
                    widget.redraw()

            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)

            # if verbose: syslog.info(f"ActionSet: redraw complete: {object_name}")

        finally:
            clipboard.enable()

    def _add_action(self, action_name):
        import gremlin.plugin_manager
        import gremlin.ui.ui_common

        plugin_manager = gremlin.plugin_manager.ActionPlugins()

        action = plugin_manager.get_class(action_name)(self.container)
        if action.singleton:
            input_item: InputItem = self.container.input_item
            if input_item.is_action:
                MessageBox(prompt=f"Unable to add [{action_name}].  The action cannot be added to a sub-container.")
                return
            if input_item.hasAction(action_name):
                MessageBox(prompt=f"Unable to add: [{action_name}]. The action can only appear once per input.")
                return

        self.model.add(action)

    def _paste_action(self, action, container):
        """handles action paste operation"""

        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.duplicate_for_paste(action, self.container)
        if action_item is None:
            return
        self.model.add(action_item)
        self.container.create_or_delete_virtual_button()
        self.redraw(force=True)

    def _create_closed_cb(self, widget):
        """Create callbacks to remove individual containers from the model.

        :param widget the container widget to be removed
        :return callback function to remove the provided widget from the
            model
        """
        return lambda: self._remove_model_action_data(widget.action_data)

    def _remove_model_action_data(self, action_data):
        try:
            self.model.remove_action(action_data)
            self.redraw()
        except Exception:
            pass

    def _create_edit_controls(self):
        """Creates interaction controls based on the allowed interactions.

        :param allowed_interactions list of allowed interactions
        """
        self.has_edit_controls = False
        allowed_interactions = self._interaction_types
        if allowed_interactions:
            widget = QInteractWidget(
                index=self._index,
                max_index=self.model.count() - 1,
                data=self,
                allowed_interactions=allowed_interactions,
                callback=self._handle_interaction,
            )

            if widget.has_edit_controls:
                self.controls_widget = widget
                self.has_edit_controls = True
                return widget

        return None

    def _handle_interaction(self, interaction: Interactions, index: int, data=None):
        """called when the user interacts with the UI

        :param interaction the type of interaction
        :param index the index of the item being interacted with
        :param data optional data associated with the interaction
        """
        if self._interact_callback:
            # use callback if available
            self._interact_callback(interaction, index, data)
        else:
            # use event otherwise
            self.interacted.emit(interaction, index, data)


class ActionSelector(QtWidgets.QWidget):
    """Widget permitting the selection of actions."""

    # Signal emitted when an action is going to be added
    action_added = QtCore.Signal(str)  # add button pressed
    action_paste = QtCore.Signal(object, object)  # paste button pressed ()

    def __init__(
        self, input_type: InputType, input_item: InputItem, data=None, callback: Callable | None = None, callback_paste: Callable | None = None, parent=None
    ):
        """Creates a new selector instance.

        :param input_type the input type for which the action selector is being created
        :param input_item: the mapped input type
        :param callback: optional callback to register when an action is selected (add or paste)  (action_name : str, mode : str ("add","paste), data : object)  - the object is usually the target action set
        :param data: optional data object carried by the selector
        :param parent the parent of this widget
        """
        super().__init__(parent)

        # if not input_type in (InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat):
        #     pass

        assert isinstance(input_item, gremlin.input_item.InputItem), "expected an input item, wrong type passed"

        self._cleaned = False
        self._input_item = input_item
        self._lock_input_item = input_item
        input_item.lockedChanged.connect(self._handle_lock_changed)
        # self._input_type = input_type if input_type else self._input_item.getInputType()
        self._input_type = self._input_item.getInputType()
        self._callback_pasted = callback_paste

        self._callbacks = []  # holds callbacks when an action is selected (action_name : str, mode = ("add","paste"), data)
        if callback is not None:
            self.registerCallback(callback)

        self.action_dropdown = QDataComboBox()
        self.action_dropdown.currentIndexChanged.connect(self._action_changed)
        self.refresh()

        self.add_button = Buttons.getAddWidget(callback=self._handle_add_action, tooltip="Adds the selected action")

        # self.help_widget = Buttons.getHelpWidget(callback = self._handle_help)

        # clipboard
        self.paste_button = Buttons.getPasteWidget(callback=self._handle_paste_action)
        self.paste_button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Minimum)

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.action_label = QtWidgets.QLabel("Actions:")

        widget, _ = getHContainer(
            [
                self.action_label,
                self.action_dropdown,
                self.add_button,
                # self.help_widget,
                self.paste_button,
            ]
        )

        self.main_layout.addWidget(widget)
        eh = gremlin.event_handler.EventHandler()
        eh.last_action_changed.connect(self._last_action_changed)

        el = gremlin.event_handler.EventListener()
        el.request_action_list_refresh.connect(self._handle_action_list_refresh)

        self.data = data

        self._container = None

        clipboard = Clipboard()
        clipboard.clipboard_changed.connect(self._clipboard_changed)
        self._handle_lock_changed_ui(input_item)
        if not clipboard.enabled:
            QtCore.QTimer.singleShot(0, self, lambda: self._update_paste_button_ui(clipboard))

    def registerCallback(self, callback: Callable):
        """registers a change callback"""
        assert isinstance(callback, Callable), "invalid callback"
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def unregisterCallback(self, callback: Callable):
        """unregisters a change callback"""
        assert isinstance(callback, Callable), "invalid callback"
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _fireCallbacks(self, action_name: str, mode: str):
        if self._cleaned or not Shiboken.isValid(self):
            return
        for callback in tuple(self._callbacks):
            if self._cleaned or not Shiboken.isValid(self):
                return
            callback(action_name, mode, self.data)

    def _cleanup_ui(self):
        if self._cleaned:
            return
        self._cleaned = True
        Clipboard().clipboard_changed.disconnect(self._clipboard_changed)
        try:
            self._lock_input_item.lockedChanged.disconnect(self._handle_lock_changed)
        except AttributeError, RuntimeError, TypeError:
            pass
        self._lock_input_item = None
        el = gremlin.event_handler.EventListener()
        try:
            el.request_action_list_refresh.disconnect(self._handle_action_list_refresh)
        except RuntimeError, TypeError:
            pass

        eh = gremlin.event_handler.EventHandler()
        try:
            eh.last_action_changed.disconnect(self._last_action_changed)
        except RuntimeError, TypeError:
            pass
        self._callbacks.clear()
        self._callback_pasted = None
        self.data = None
        self._input_item = None
        gremlin.util.clear_widget_references(self)

    def _handle_action_list_refresh(self):
        if self._cleaned:
            return
        gremlin.util.InvokeUiMethod(self._handle_action_list_refresh_ui)

    def _handle_action_list_refresh_ui(self):
        if not self._cleaned and Shiboken.isValid(self):
            self.refresh()

    def _handle_lock_changed(self, input_item):
        if self._cleaned:
            return
        gremlin.util.InvokeUiMethod(self._handle_lock_changed_ui, input_item)  # ensure on UI thread

    def _handle_lock_changed_ui(self, input_item):
        if self._cleaned or not Shiboken.isValid(self) or input_item is None or not Shiboken.isValid(input_item):
            return
        if Shiboken.isValid(self.add_button) and Shiboken.isValid(self.paste_button):
            unlocked = not input_item.locked
            self.add_button.setEnabled(unlocked)
            self._update_paste_button_ui(Clipboard())

    def refresh(self):
        """reloads the selector based on the input"""
        with QtCore.QSignalBlocker(self.action_dropdown):
            self.action_dropdown.clear()
            action_map = self._valid_action_map(self._input_type)
            item_names = [name for name, action in action_map.items()]
            item_names.sort(key=str.casefold)
            self.action_dropdown.addItems(item_names)
            legacy_color = QtGui.QBrush(QtCore.Qt.GlobalColor.darkYellow)
            for index, name in enumerate(item_names):
                # The original keyboard and curve actions have no legacy prefix.
                if name.casefold().startswith("(legacy)") or action_map[name].tag in ("map-to-keyboard", "response-curve"):
                    self.action_dropdown.setItemData(index, legacy_color, QtCore.Qt.ItemDataRole.ForegroundRole)
            config = gremlin.config.Configuration()
            self.action_dropdown.setCurrentText(config.last_action)
            self.action_dropdown.autoSize()

    @property
    def inputItem(self):
        return self._input_item

    @inputItem.setter
    def inputItem(self, value):
        self._input_item = value

    @QtCore.Slot(object, str)
    def _last_action_changed(self, widget, name):
        if self._cleaned:
            return
        gremlin.util.InvokeUiMethod(self._last_action_changed_ui, widget, name)

    def _last_action_changed_ui(self, widget, name):
        gremlin.util.assert_ui_thread()
        if self._cleaned or not Shiboken.isValid(self):
            return
        action_dropdown = self.action_dropdown
        if not Shiboken.isValid(action_dropdown) or not Shiboken.isValid(widget):
            return
        if widget != action_dropdown:
            with QtCore.QSignalBlocker(action_dropdown):
                action_dropdown.setCurrentText(name)

    def _action_changed(self):
        """remember the last selection"""

        if self._cleaned or not Shiboken.isValid(self) or not Shiboken.isValid(self.action_dropdown):
            return
        name = self.action_dropdown.currentText()
        config = gremlin.config.Configuration()
        config.last_action = name
        if config.sync_last_selection:
            eh = gremlin.event_handler.EventHandler()
            eh.last_action_changed.emit(self.action_dropdown, name)

    def _valid_action_list(self, input_type: InputType):
        """Returns a list of valid actions for this InputItemWidget.
           Get a list of valid actions for the input.
        :return list of valid action names
        """
        action_list = []
        # if self.input_type == InputType.JoystickAxis:
        #     action_list.append("Response Curve")
        # else:

        config = gremlin.config.Configuration()
        convert_vjoy = config.convert_vjoy_remap
        convert_curve = config.convert_response_curve
        _control_enabled = config.show_input_enable

        # all_entries = [entry.name for entry in gremlin.plugin_manager.ActionPlugins().repository.values()]
        action_plugins = gremlin.plugin_manager.ActionPlugins()
        for entry in action_plugins.repository.values():
            # if entry.tag == "gremlin-control":
            #     pass
            if not entry.input_types or input_type in entry.input_types:
                if convert_vjoy and entry.name == "Remap" or convert_curve and entry.name == "Response Curve":
                    continue
                # Optional modules stay loaded for profile round-trip; hide from picker when disabled.
                if not action_plugins.is_action_available(entry):
                    continue
                # if entry.name == "Control" and not control_enabled:
                #     continue
                action_list.append(entry.name)
        return sorted(action_list)

    def _valid_action_map(self, input_type: InputType):
        """Returns a dictionary mapping valid action names to their corresponding plugin entries for this InputItemWidget."""
        action_map = {}
        action_plugins = gremlin.plugin_manager.ActionPlugins()
        for entry in action_plugins.repository.values():
            if not entry.input_types or input_type in entry.input_types:
                if not action_plugins.is_action_available(entry):
                    continue
                if hasattr(entry, "aliases"):
                    for alias in entry.aliases:
                        action_map[alias] = entry
                else:
                    action_map[entry.name] = entry
        return action_map

    def _handle_help(self):
        """handles the help box on an action"""
        if self._cleaned or not Shiboken.isValid(self) or not Shiboken.isValid(self.action_dropdown):
            return
        action_name = self.action_dropdown.currentText()
        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action = plugin_manager.get_class(action_name)(self._input_item)
        if hasattr(action, "hint"):
            hint = action.hint
        else:
            hint = gremlin.hints.hint.get(action.tag, "")
        if hint:
            MessageBox(
                title=f"About the {action_name} action:",
                prompt=hint,
                width=300,
                is_warning=False,
            )

    def _handle_add_action(self, clicked=False):
        """Handles selecting of an action to be added.

        :param clicked flag indicating whether or not the action resulted from
            a click
        """
        if self._cleaned or not Shiboken.isValid(self) or not Shiboken.isValid(self.action_dropdown):
            return
        action_name = self.action_dropdown.currentText()
        self._fireCallbacks(action_name, "add")
        self.action_added.emit(action_name)

    def _handle_paste_action(self):
        """handle paste action"""
        if self._cleaned or not Shiboken.isValid(self):
            return
        import gremlin.plugin_manager

        container = None
        # find the container if we can
        parent = self
        while parent is not None:
            if hasattr(parent, "profile_data") and isinstance(parent.profile_data, gremlin.input_item.AbstractContainer):
                container = parent.profile_data
                break
            parent = parent.parent()

        if container is None:
            if self.inputItem is None:
                MessageBox(
                    title="Invalid paste operation",
                    prompt="Unable to paste action because it is not valid for the current input",
                )
                return
            # create a new basic container
            container_plugins = gremlin.plugin_manager.ContainerPlugins()
            container_tag_map = container_plugins.tag_map
            container = container_tag_map["basic"](self.inputItem)

        # Defer object creation until the final paste handler knows its target.
        # Parsing twice would register unused action/condition copies.
        action_list = gremlin.plugin_manager.ActionPlugins().fromClipboard(container, self.inputItem, decode=False)
        if not action_list:
            return

        valid_actions = self._valid_action_list(self._input_type)
        warning = False
        for action in action_list:
            if action.name in valid_actions:
                # valid action - clone it and add it
                # syslog.info("Clipboard paste action trigger...")
                self._fireCallbacks(action, "paste")
                self.action_paste.emit(action, container)

            else:
                warning = True

        if warning:
            MessageBox(
                title="Invalid Action type",
                prompt="Unable to paste one or more actions because the action is invalid for the current input",
            )

    def _clipboard_changed(self, clipboard):
        if not self._cleaned:
            gremlin.util.InvokeUiMethod(self._update_paste_button_ui, clipboard)

    def _update_paste_button_ui(self, clipboard):
        if self._cleaned or not Shiboken.isValid(self) or not Shiboken.isValid(self.paste_button):
            return
        if not Shiboken.isValid(self._lock_input_item):
            self.paste_button.setEnabled(False)
            return
        data = clipboard.data
        tooltip = None
        if data is not None and clipboard.is_action:
            tooltip = f"Paste action ({data.name})"
        elif isinstance(data, ObjectEncoder) and clipboard.is_container:
            # The action paste reader can extract actions from copied containers.
            tooltip = "Paste actions from copied containers"
        self.paste_button.setEnabled(tooltip is not None and not self._lock_input_item.locked)
        self.paste_button.setToolTip(tooltip or "Paste action (not available)")


class ContainerSelector(QtWidgets.QWidget):
    """Allows the selection of a container type."""

    # Signal emitted when a container type is selected
    container_added = Signal(str)  # fires when a container is added (name of the container)
    container_copy = Signal()  # copy all containers
    container_paste = Signal(object, object)  # paste containers (clipboard data, extra_data [optional])
    container_delete = Signal()  # delete all containers
    container_from_template = Signal(dict)  # load a new container from template, passes a dictionary (can be null) of data items
    container_to_template = Signal(object)  # saves the mappings to a template, passes the input_item as the parameter

    def __init__(self, input_type, is_axis=False, data=None, parent=None):
        """Creates a new selector instance.

        :param parent the parent of this widget
        """
        super().__init__(parent)
        self.input_type = input_type
        self.is_axis = is_axis
        self.data = data  # input item

        self.main_layout = QtWidgets.QHBoxLayout(self)
        self.main_layout.addWidget(QtWidgets.QLabel("Container"))

        self.container_dropdown = QDataComboBox()

        self.add_container_widget = Buttons.getAddWidget(tooltip="Adds the selected container", callback=self._add_container)

        self.save_template_widget = Buttons.getSaveWidget(
            callback=self._save_container_to_template,
            tooltip="Save mappings to template",
        )

        self.load_template_widget = Buttons.getFolderWidget(
            callback=self._load_container_from_template,
            tooltip="Load mappings from template",
        )

        self.data.lockedChanged.connect(self._handle_lock_changed)

        default_container = gremlin.config.Configuration().last_container
        self.container_dropdown.setCurrentText(default_container)
        self.container_dropdown.currentIndexChanged.connect(self._container_changed)

        # clipboard
        self.copy_button_widget = Buttons.getCopyWidget(callback=self._copy_container, tooltip="Copy container(s)")
        self.paste_button_widget = Buttons.getPasteWidget(callback=self._paste_container, tooltip="Paste container(s)")
        self.paste_button_widget.data = self.data  # input item doing the paste
        Clipboard().clipboard_changed.connect(self._clipboard_changed)

        # delete all containers
        self.delete_button = Buttons.getDeleteWidget(
            callback=self._delete_container,
            tooltip="Delete container(s)",
        )

        widgets = [
            self.container_dropdown,
            self.add_container_widget,
        ]

        widget = getHContainer(widgets, widget_only=True)
        self.main_layout.addWidget(widget)

        self.main_layout.addWidget(self.save_template_widget)
        self.main_layout.addWidget(self.load_template_widget)
        self.main_layout.addWidget(self.copy_button_widget)
        self.main_layout.addWidget(self.paste_button_widget)
        self.main_layout.addWidget(self.delete_button)

        self.refresh(data)

        self._handle_lock_changed_ui(self.data)

        eh = gremlin.event_handler.EventHandler()
        eh.last_container_changed.connect(self._last_container_changed)

        model = self.data.containers
        callback = self._containers_changed
        model.addCallback(callback)
        self.destroyed.connect(lambda *_: model.removeCallback(callback))

    def _containers_changed(self, data=None, force=False):
        gremlin.util.InvokeUiMethod(self._update_template_controls_ui)

    def _update_template_controls_ui(self):
        if not Shiboken.isValid(self) or self.data is None:
            return
        has_link = any(getattr(container, "catalog_only", False) for container in self.data.containers)
        self.save_template_widget.setEnabled(bool(self.data.containers) and not has_link)
        self.save_template_widget.setToolTip("Convert linked templates to regular mappings before saving" if has_link else "Save mappings to template")
        self.load_template_widget.setEnabled(not self.data.locked)

    def _handle_lock_changed(self, input_item):
        gremlin.util.InvokeUiMethod(self._handle_lock_changed_ui, input_item)  # ensure on UI thread

    def _handle_lock_changed_ui(self, input_item):
        if Shiboken.isValid(self):
            unlocked = not input_item.locked
            self._update_template_controls_ui()
            self.add_container_widget.setEnabled(unlocked)
            self._update_paste_button_ui(Clipboard())
            self.delete_button.setEnabled(unlocked)

    def refresh(self, input_item):
        """reloads the selector based on the input"""
        self.input_type = input_item.input_type
        with QtCore.QSignalBlocker(self.container_dropdown):
            self.container_dropdown.clear()
            for name in input_item.get_valid_container_list():
                self.container_dropdown.addItem(name)
            config = gremlin.config.Configuration()
            self.container_dropdown.setCurrentText(config.last_container)

        self._update_template_controls_ui()

    def _last_container_changed(self, widget, name):
        gremlin.util.InvokeUiMethod(self._last_container_changed_ui, widget, name)  # ensure on UI thread

    def _last_container_changed_ui(self, widget, name):
        if not Shiboken.isValid(self):
            return
        if widget != self.container_dropdown:
            with QtCore.QSignalBlocker(self.container_dropdown):
                self.container_dropdown.setCurrentText(name)

    def _container_changed(self):
        """remember the selection"""
        if not Shiboken.isValid(self):
            return
        name = self.container_dropdown.currentText()
        config = gremlin.config.Configuration()
        config.last_container = name
        if config.sync_last_selection:
            eh = gremlin.event_handler.EventHandler()
            eh.last_container_changed.emit(self.container_dropdown, name)

    def _valid_container_list(self, input_type: InputType):
        """Returns a list of valid actions for this InputItemWidget.

        :return list of valid action names
        """
        container_list = []

        for entry in gremlin.plugin_manager.ContainerPlugins().repository.values():
            if not entry.input_types or input_type in entry.input_types:
                # container requires an axis
                if entry.axis_only and not self.is_axis:
                    continue
                container_list.append(entry.name)
        return sorted(container_list)

    @QtCore.Slot()
    def _add_container(self, clicked=False):
        """Handles add button events.

        :param clicked flag indicating whether or not the button was pressed
        """
        self.container_added.emit(self.container_dropdown.currentText())

    def _handle_help(self):
        """help button"""
        import gremlin.base_profile

        container_name = self.container_dropdown.currentText()
        plugin_manager = gremlin.plugin_manager.ContainerPlugins()

        input_item = self.data
        container = plugin_manager.get_class(container_name)(input_item)
        if hasattr(container, "hint"):
            hint = container.hint
        else:
            hint = gremlin.hints.hint.get(container.tag, "")
        if hint:
            MessageBox(
                title=f"About the {container_name} container:",
                prompt=hint,
                width=300,
                is_warning=False,
            )

    def _clipboard_changed(self, clipboard):
        gremlin.util.InvokeUiMethod(self._update_paste_button_ui, clipboard)

    def _update_paste_button_ui(self, clipboard):
        """Update Paste Container from the clipboard and the mapping lock."""
        if not Shiboken.isValid(self):
            return
        has_container = clipboard.is_container
        self.paste_button_widget.setEnabled(not self.data.locked and has_container)
        if has_container:
            self.paste_button_widget.setToolTip(f"Paste container ({clipboard.data.name})")
        else:
            self.paste_button_widget.setToolTip("Paste container (not available)")

    @QtCore.Slot()
    def _paste_container(self, widget):
        """handle paste containern"""
        clipboard = Clipboard()
        # widget = self.sender()
        input_item = widget.data
        extra_data = input_item.toExtraData()

        # validate the clipboard data is an action and is of the correct type for the input/container
        if clipboard.is_container:
            self.container_paste.emit(clipboard.data, extra_data)

    @QtCore.Slot()
    def _copy_container(self):
        """fires the copy container"""
        self.container_copy.emit()

    @QtCore.Slot()
    def _delete_container(self):
        """delete container"""
        self.container_delete.emit()

    @QtCore.Slot()
    def _save_container_to_template(self):
        """saves a complete mapping to a template"""
        input_item: InputItem = self.data
        self.container_to_template.emit(input_item)

    @QtCore.Slot()
    def _load_container_from_template(self):
        """loads container from template"""
        input_item: InputItem = self.data
        extra_data = input_item.toExtraData()
        self.container_from_template.emit(extra_data)


class ConditionTrackerInfo:
    def __init__(self, input_item, device_guid, input_id, container, widget):
        self.device_guid = device_guid
        self.input_id = input_id
        self.containerWidget = widget
        self.input_item = input_item
        self.container = container

    @property
    def dock_tabs(self):
        if self.containerWidget:
            return self.containerWidget.dock_tabs
        return None


@gremlin.singleton_decorator.SingletonDecorator
class ConditionStateTracker:
    def __init__(self):
        self._cache = {}  # maps input to condition tab
        self._widget_cache = {}  # tracks the dock tab widget for the registered input_item for this mode
        el = gremlin.event_handler.EventListener()
        el.condition_state_changed.connect(self._condition_state_changed)
        el.condition_changed.connect(self._condition_changed)
        el.container_delete.connect(self._container_delete)
        # el.mapping_changed.connect(self._mapping_changed)
        self._icon_enabled = gremlin.util.load_icon(
            "mdi.checkbox-blank-circle",
            qta_color=Color().activeColor(),
        )
        self._icon_disabled = gremlin.util.load_icon(
            "mdi.checkbox-blank-circle",
            qta_color=Color().inactiveColor(),
        )

    def register(self, input_item, container, container_widget):
        """registers a condition tracker"""
        if not isinstance(container, AbstractContainer):
            return

        dock_tab: QtWidgets.QTabWidget = container_widget.dock_tabs

        device_guid = input_item.device_guid
        mode = input_item.profile_mode  # gremlin.shared_state.current_mode
        input_id = input_item.input_id
        if device_guid not in self._cache:
            self._cache[device_guid] = {}
        if mode not in self._cache[device_guid]:
            self._cache[device_guid][mode] = {}
        if input_id not in self._cache[device_guid][mode]:
            self._cache[device_guid][mode][input_id] = {}
        info = ConditionTrackerInfo(input_item, device_guid, input_id, container, container_widget)
        self._cache[device_guid][mode][input_id][container.id] = info

        enabled = info.input_item.hasConditions()
        gremlin.util.InvokeUiMethod(self.set_condition_tab_state, dock_tab, enabled)

    def unregister(self, input_item, container):
        """unregisters a condition tracker"""
        if not isinstance(container, AbstractContainer):
            return
        assert isinstance(container, AbstractContainer)
        device_guid = input_item.device_guid
        mode = input_item.profile_mode  # gremlin.shared_state.current_mode
        input_id = input_item.input_id
        if (
            device_guid in self._cache
            and mode in self._cache[device_guid]
            and input_id in self._cache[device_guid][mode]
            and container.id in self._cache[device_guid][mode][input_id]
        ):
            del self._cache[device_guid][mode][input_id][container.id]

    @QtCore.Slot(object)
    def _condition_state_changed(self, container):
        gremlin.util.InvokeUiMethod(self._condition_state_changed_ui, container)

    def _condition_state_changed_ui(self, container):
        gremlin.util.assert_ui_thread()
        if not isinstance(container, AbstractContainer):
            return
        device_guid = container.hardware_device_guid
        input_id = container.hardware_input_id
        mode = gremlin.shared_state.current_mode
        if (
            device_guid in self._cache
            and mode in self._cache[device_guid]
            and input_id in self._cache[device_guid][mode]
            and container.id in self._cache[device_guid][mode][input_id]
        ):
            info = self._cache[device_guid][mode][input_id][container.id]
            enabled = info.input_item.hasConditions()

            dock_tabs = info.dock_tabs
            self.set_condition_tab_state(dock_tabs, enabled)

    @QtCore.Slot(object)
    def _condition_changed(self, container):
        gremlin.util.InvokeUiMethod(self._condition_changed_ui, container)

    def _condition_changed_ui(self, container):
        gremlin.util.assert_ui_thread()
        if not isinstance(container, AbstractContainer):
            return
        device_guid = container.hardware_device_guid
        input_id = container.hardware_input_id
        mode = gremlin.shared_state.current_mode
        if (
            device_guid in self._cache
            and mode in self._cache[device_guid]
            and input_id in self._cache[device_guid][mode]
            and container.id in self._cache[device_guid][mode][input_id]
        ):
            info = self._cache[device_guid][mode][input_id][container.id]
            container_widget: AbstractContainerWidget = info.containerWidget
            if container_widget is not None and Shiboken.isValid(container_widget):
                container_widget._update_condition_ui(container)
            enabled = info.input_item.hasConditions()
            dock_tabs = info.dock_tabs
            self.set_condition_tab_state(dock_tabs, enabled)

    @QtCore.Slot(object, object)
    def _container_delete(self, input_item, container):
        gremlin.util.InvokeUiMethod(self._container_delete_ui, input_item, container)

    def _container_delete_ui(self, input_item, container):
        gremlin.util.assert_ui_thread()
        if not isinstance(container, AbstractContainer):
            return
        self.unregister(input_item, container)

    @QtCore.Slot()
    def _mapping_changed(self):
        """called when a mapping is changed"""
        # ensure condition "state" is updated following the change

    def set_condition_tab_state(self, dock_tabs: QtWidgets.QTabWidget, enabled: bool):
        """marks the condition tab used or not"""
        gremlin.util.assert_ui_thread()
        if dock_tabs is not None and Shiboken.isValid(dock_tabs):
            try:
                for i in range(dock_tabs.count()):
                    if dock_tabs.tabText(i) == "Conditions":
                        tb = dock_tabs.tabBar()
                        icon = self._icon_enabled if enabled else self._icon_disabled
                        tb.setTabIcon(i, icon)
                        break
            except Exception:
                pass


class _ContainerTabs(QDataTab):
    """Keep the common width, but size the dock to the selected page."""

    def _page_size(self, size, minimum):
        page = self.currentWidget()
        if page is not None:
            hint = page.minimumSizeHint() if minimum else page.sizeHint()
            height = max(page.minimumHeight(), hint.height(), page.minimumSizeHint().height())
            bar = self.tabBar()
            bar_height = bar.minimumSizeHint().height() if minimum else bar.sizeHint().height()
            frame = self.style().pixelMetric(QtWidgets.QStyle.PM_DefaultFrameWidth, None, self)
            size.setHeight(max(height, bar_height) + 2 * frame)
        return size

    def sizeHint(self):
        return self._page_size(super().sizeHint(), False)

    def minimumSizeHint(self):
        return self._page_size(super().minimumSizeHint(), True)


class AbstractContainerWidget(QtWidgets.QDockWidget):
    """Base class for container widgets."""

    header_class = "collapsible_title"

    # Signal which is emitted whenever the widget is closed
    closed = QtCore.Signal(QtWidgets.QWidget)

    # fires when the container is about to be closed
    closing = QtCore.Signal()

    container_modified = QtCore.Signal()  # container contents changed

    # Maps virtual button data to virtual button widgets
    virtual_axis_to_widget: ClassVar = {
        gremlin.base_buttons.VirtualAxisButton: virtual_button.VirtualAxisButtonWidget,
        gremlin.base_buttons.VirtualHatButton: virtual_button.VirtualHatButtonWidget,
    }

    def __init__(self, input_item: InputItem, container: AbstractContainer, parent=None, view=False):
        """Creates a new container widget object.

        :param input_item: the input item to display containers for
        :param container: the specific container to display
        :param interaction_callback: the callback function to handle interactions, handler parameters include the interaction clicked, the index, and whatever data was passed to the control (Interactions, index: int, data : Any)
        :param parent: the parent of the widget
        :param view: true if the container uses the new view model for its action sets
        """

        import gremlin.event_handler
        import gremlin.hints
        import gremlin.shared_state
        import gremlin.ui.ui_common

        assert isinstance(input_item, InputItem)
        assert isinstance(container, AbstractContainer)

        super().__init__(parent)

        self._action_widget_map = {}  # cache for action set [input_item] -> widget
        self._use_view = view
        self._container: AbstractContainer = None
        self._cleanup_started = False

        background_color = Color().containerBackgroundColor()
        if self.header_class == "collapsible_title" and not input_item.editor_only:
            css = f"background-color:{background_color}"
        else:
            # Scope the dock fill so the application theme can paint the custom header.
            css = f"QDockWidget {{ background-color: {background_color}; }}"
        self.setStyleSheet(css)

        (
            self._abstract_container_content_widget,
            self._abstract_container_content_layout,
        ) = getVContainer(no_stretch=True)

        el = gremlin.event_handler.EventListener()
        el.condition_redraw.connect(
            self._condition_redraw
        )  # hook the condition redraw event so we can remove existing references to the UI going away on redraw
        el.condition_changed.connect(self._condition_changed)  # hook condition changed so we can update the UI

        # el.ui_ready.connect(self._ui_ready)
        self._icon_enabled = gremlin.util.load_icon(
            "mdi.checkbox-blank-circle",
            qta_color=Color().activeColor(),
        )
        self._icon_disabled = gremlin.util.load_icon(
            "mdi.checkbox-blank-circle",
            qta_color=Color().inactiveColor(),
        )

        self._container_id_widget = None
        self.container = container  # hook container

        self.input_item = input_item
        self._widget_map = {}  # map of action sets to the action set view widget

        if hasattr(container, "hint"):
            hint = container.hint
        else:
            hint = gremlin.hints.hint.get(self.container.tag, "")
        self._title_bar_widget = TitleBar(
            tooltip=hint,
            close_callback=self._container_remove,
            clipboard_callback=self._copy_container,
            data=container,
            priority_label="Container Execution Order:",
        )

        self.collapsible_widget = QCollapsible(
            title=self._get_header_title(),
            titlebar_widget=self._title_bar_widget,
            header_class=self.header_class,
        )
        self.collapsible_widget.toggled.connect(self._handle_toggled)
        self.collapsible_widget.setMaximumHeight(108)

        self.setTitleBarWidget(self.collapsible_widget)

        # Create tab widget to display various UI controls in
        self.dock_tabs = _ContainerTabs()
        self.dock_tabs.setStyleSheet(Color().cssVerticalTab())

        background_color = Color().selectedDockTabBackgroundColor()
        self.setStyleSheet = f"QDockWidget: {{ background-color: {background_color}; }}"

        self.dock_tabs.setStyleSheet(f"QTabBar::tab:selected {{ background-color: {background_color}; }}")

        self.dock_tabs.setTabPosition(QtWidgets.QTabWidget.East)

        self._abstract_container_content_layout.addWidget(self.dock_tabs)
        self.setWidget(self._abstract_container_content_widget)

        self.dock_tabs.data = self.container  # associated the data tab with the container
        self.activation_condition_widget = None

        # Create the individual tabs
        self._create_action_tab()
        # if self.container.get_device_type() != DeviceType.VJoy:
        if self.container.condition_enabled:
            self._create_activation_condition_tab()
        if self.container.virtual_button_enabled:
            self._create_virtual_button_tab()

        self.dock_tabs.currentChanged.connect(self._tab_changed)

        # Select appropriate tab
        self._select_tab(self.container.current_view_type)

        tracker = ConditionStateTracker()
        tracker.register(self.container.input_item, self.container, self)

        self.container.input_item.lockedChanged.connect(self._handle_lock_changed)

        if not getattr(container, "catalog_only", False):
            save_widget = Buttons.getSaveWidget(tooltip="Save this container to a template", callback=self._save_template)
            self._title_bar_widget.extra_layout.addWidget(save_widget)

        # this is for CONTAINER CONDITIONS only (Action conditions are handled elsewhere) - this hooks the condition state tab to the conditions added to the container
        el = gremlin.event_handler.EventListener()
        el.condition_state_changed.connect(self._update_container)

        # self.activation_count_widget = None

        self._handle_lock_changed_ui(self.container.input_item)

        gremlin.util.singleShot(self._config_visible)

        if self.container.collapsed:
            self.collapsible_widget.collapse(False)
        else:
            self.collapsible_widget.expand(False)

        self.collapsible_widget.setContentWidget(
            self._abstract_container_content_widget, own=False
        )  # content of the collapsible widget holds the container mappings

        el = gremlin.event_handler.EventListener()
        el.collapse_all_containers.connect(self._handle_collapse)
        el.expand_all_containers.connect(self._handle_expand)

        # holds change callbacks for the container widget
        self._container_changed_callbacks = []

        # container ID row
        widget = self._create_container_id_ui()
        self._container_id_widget = AutohideContainerIdWidget(widget)
        self.collapsible_widget.setTitleContentWidget(self._container_id_widget)  # container ID content goes on line 2
        self._update_container_ui(self.container)

    def registerActionSetView(self, action_set: ActionSet, action_view: ActionSetView):
        self._widget_map[action_set] = action_view

    def getActionSetView(self, action_set: ActionSet):
        """gets the action set widget for the given action set"""
        return self._widget_map.get(action_set, None)

    @property
    def container(self):
        return self._container

    @container.setter
    def container(self, value: AbstractContainer):
        assert isinstance(value, AbstractContainer), "invalid container"
        if self._container != value:
            if self._container:
                self._container.unregisterChangeCallback(self._handle_container_changed)
            self._container = value
            if value:
                self._container.registerChangeCallback(self._handle_container_changed)
            self._update_container_id()

    def _create_container_id_ui(self):
        """Creates the container ID UI widget"""
        widgets = []

        id_widget = QDataLabel(
            f"Container type: [{self._container.__class__.__name__ if self._container else 'N/A'}]: [{gremlin.util.normalize_guid(self._container.id) if self._container else 'N/A'}]"
        )
        widgets.append(id_widget)
        count_widget = QDataLabel(f"Actions: [{self.container.action_count if self.container else 'N/A'}]")
        widgets.append(count_widget)
        condition_count_widget = QDataLabel(f"Conditions: [{self.container.condition_count if self.container else 'N/A'}]")
        widgets.append(condition_count_widget)

        widget = getVContainer(widgets, widget_only=True)

        return widget

    def _update_container_id(self):
        if not self._cleanup_started and self._container_id_widget and Shiboken.isValid(self) and Shiboken.isValid(self._container_id_widget):
            gremlin.util.InvokeUiMethod(self._update_container_id_ui)  # on UI thread

    def _update_container_id_ui(self):
        """updates the container ID display for this container"""
        if self._cleanup_started or not Shiboken.isValid(self):
            return
        holder = self._container_id_widget
        if holder is None or not Shiboken.isValid(holder):
            self._container_id_widget = None
            return
        widget = self._create_container_id_ui()
        holder.setWidget(widget)

    def _fireChangeCallbacks(self):
        """fires the change callbacks for this container widget"""
        if self._cleanup_started or not Shiboken.isValid(self):
            return
        alive = []
        for callback in tuple(self._container_changed_callbacks):
            if self._cleanup_started or not Shiboken.isValid(self):
                return
            owner = getattr(callback, "__self__", None)
            if owner is not None:
                try:
                    if not Shiboken.isValid(owner):
                        continue
                except Exception:
                    continue
            try:
                callback(self)
            except RuntimeError:
                continue
            if self._cleanup_started or not Shiboken.isValid(self):
                return
            alive.append(callback)
        if len(alive) != len(self._container_changed_callbacks):
            self._container_changed_callbacks = alive

    def registerChangeCallback(self, callback: Callable):
        """registers a change callback for this container"""
        assert isinstance(callback, Callable), "invalid callback"
        if callback not in self._container_changed_callbacks:
            self._container_changed_callbacks.append(callback)

    def unregisterChangeCallback(self, callback: Callable):
        """unregisters a change callback for this container"""
        assert isinstance(callback, Callable), "invalid callback"
        if callback in self._container_changed_callbacks:
            self._container_changed_callbacks.remove(callback)

    def _handle_container_changed(self, container):
        if self._cleanup_started or not Shiboken.isValid(self):
            return
        gremlin.util.InvokeUiMethod(self._handle_container_changed_ui, container)

    def _handle_container_changed_ui(self, container):
        gremlin.util.assert_ui_thread()
        """handles a change in a container"""
        if self._cleanup_started or not Shiboken.isValid(self):
            return
        self._fireChangeCallbacks()
        self.redrawActionSets()
        self._update_container_id()

    def MappingChanged(self):
        self._handle_container_changed(self.container)

    @QtCore.Slot()
    def _handle_toggled(self):
        if self._cleanup_started or not Shiboken.isValid(self):
            return
        self.container.collapsed = self.collapsible_widget.isCollapsed()

    def _handle_collapse(self):
        if self._cleanup_started:
            return
        gremlin.util.InvokeUiMethod(self._handle_collapse_ui)

    def _handle_collapse_ui(self):
        """collapse the container - ui thread"""
        if self._cleanup_started or not Shiboken.isValid(self.collapsible_widget):
            return
        self.collapsible_widget.collapse(False)

    def _handle_expand(self):
        if self._cleanup_started:
            return
        gremlin.util.InvokeUiMethod(self._handle_expand_ui)

    def _handle_expand_ui(self):
        """expand the container - ui thread"""
        if self._cleanup_started or not Shiboken.isValid(self.collapsible_widget):
            return
        self.collapsible_widget.expand(False)

    def _config_visible(self):
        # if not Shiboken.isValid(self):
        #     return
        # config = gremlin.config.Configuration()
        # self._title_bar_widget.setIdVisible(config.show_container_id)
        pass

    def _handle_lock_changed(self, input_item):
        """enable/disable based on lock state"""
        if self._cleanup_started:
            return
        gremlin.util.InvokeUiMethod(self._handle_lock_changed_ui, input_item)  # ensure on UI thread

    def _handle_lock_changed_ui(self, input_item):
        """enable/disable based on lock state"""
        if self._cleanup_started or not Shiboken.isValid(self) or input_item is None or not Shiboken.isValid(input_item):
            return
        if Shiboken.isValid(self.collapsible_widget):
            self.setEnabled(not input_item.locked)

    @QtCore.Slot()
    def _open_template(self):
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._open_template)
            return
        if not Shiboken.isValid(self) or self.container is None:
            return []
        input_item = self.container.input_item
        if input_item.locked:
            return []
        # Use the mapping editor's batching when this container is displayed.
        parent = self.parent()
        while parent is not None:
            if isinstance(parent, InputItemMappingWidget):
                return parent._load_container_from_template()
            parent = parent.parent()
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Container template", gremlin.shared_state.data_path, "XML files (*.xml)")
        if not fname:
            return []
        plugin_manager = gremlin.plugin_manager.ContainerPlugins()
        try:
            containers = plugin_manager.load_template(fname, input_item)
        except Exception as error:
            syslog.exception("Error loading template: [%s]", fname)
            MessageBox(title="Load Template", prompt=f"Unable to load template:\n{fname}\n\n{error}")
            return []
        input_item.containers.pushSuspend()
        try:
            for container in containers:
                plugin_manager.set_container_data(input_item, container)
                input_item.containers.addContainer(container)
        finally:
            input_item.containers.popSuspend(emit=True)
        return containers

    @QtCore.Slot()
    def _save_template(self):
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._save_template)
            return
        if not Shiboken.isValid(self) or self.container is None:
            return False
        fname, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Container template", gremlin.shared_state.data_path, "XML files (*.xml)")
        if not fname:
            return False
        try:
            return gremlin.plugin_manager.ContainerPlugins().save_template(fname, [self.container])
        except Exception as error:
            syslog.exception("Error writing template to: [%s]", fname)
            MessageBox(title="Save Template", prompt=f"Unable to save template:\n{fname}\n\n{error}")
            return False

    def _update_container(self, container):
        if not Shiboken.isValid(self):
            return
        gremlin.util.InvokeUiMethod(self._update_container_ui, container)

    @QtCore.Slot(object)
    def _update_container_ui(self, container):
        """update the condition icon in the RIGHT PANEL tab"""
        gremlin.util.assert_ui_thread()
        if self.dock_tabs is None or not Shiboken.isValid(self.dock_tabs):
            return
        dock_tabs = self.dock_tabs
        if dock_tabs.data == container:
            # tracker = ConditionTracker()
            # input_item = container.input_item
            # count = tracker.getInputItemConditionCount(input_item)
            enabled = container.hasConditions()  # tracker.getContainerConditionCount(container) > 0
            # count = self.container.condition_count
            # enabled = count > 0 or enabled
            virtual_enabled = self.container.virtual_button_user_enabled
            try:
                for i in range(dock_tabs.count()):
                    if dock_tabs.tabText(i) == "Conditions":
                        tb = dock_tabs.tabBar()
                        icon = self._icon_enabled if enabled else self._icon_disabled
                        tb.setTabIcon(i, icon)

                    if dock_tabs.tabText(i) == "Virtual Button":
                        tb = dock_tabs.tabBar()
                        icon = self._icon_enabled if virtual_enabled else self._icon_disabled
                        tb.setTabIcon(i, icon)

            except Exception:
                pass

        if self.container == container and self.activation_condition_widget:
            # self._update_counts()
            self.activation_condition_widget._update_conditions_ui()

    @QtCore.Slot(object)
    def _condition_changed(self, container):
        if self._cleanup_started:
            return
        gremlin.util.InvokeUiMethod(self._condition_changed_ui, container)

    def _condition_changed_ui(self, container):
        gremlin.util.assert_ui_thread()
        """called when conditions change"""
        if self._cleanup_started or not Shiboken.isValid(self) or container is None or self.container is None:
            return
        if container.id == self.container.id and Shiboken.isValid(self.activation_condition_widget):
            self.activation_condition_widget._update_conditions_ui()

    @QtCore.Slot(object)
    def _condition_redraw(self, data):
        if self._cleanup_started:
            return
        gremlin.util.InvokeUiMethod(self._condition_redraw_ui, data)

    def _condition_redraw_ui(self, data):
        gremlin.util.assert_ui_thread()
        """occurs when a condition redraws"""

        if not self._cleanup_started and Shiboken.isValid(self) and self.container == data:
            self._cleanup_ui()

    def _cleanup_ui(self):
        if self._cleanup_started:
            return
        self._cleanup_started = True

        el = gremlin.event_handler.EventListener()
        for signal, callback in (
            (el.condition_redraw, self._condition_redraw),
            (el.condition_changed, self._condition_changed),
            (el.condition_state_changed, self._update_container),
        ):
            try:
                signal.disconnect(callback)
            except RuntimeError, TypeError, ValueError:
                pass

        if not Shiboken.isValid(self):
            self._widget_map.clear()
            self._action_widget_map.clear()
            self._container_changed_callbacks.clear()
            self._container_id_widget = None
            self._container = None
            gremlin.util.clear_widget_references(self)
            return

        for view in self.findChildren(AbstractView):
            try:
                view._cleanup_ui()
            except Exception:
                pass
        try:
            if self.container is not None:
                tracker = ConditionStateTracker()
                tracker.unregister(self.container.input_item, self.container)
                try:
                    self.container.input_item.lockedChanged.disconnect(self._handle_lock_changed)
                except Exception:
                    pass
                try:
                    self.container.unregisterChangeCallback(self._handle_container_changed)
                except Exception:
                    pass
        except Exception:
            pass
        for widget in list(self._widget_map.values()):
            try:
                gremlin.util.delete_widget(widget)
            except Exception:
                pass
        self._widget_map.clear()
        self._action_widget_map.clear()
        self._container_changed_callbacks.clear()
        self._container_id_widget = None
        gremlin.util.clear_widget_references(self)
        self._container = None

    def _create_action_tab(self):
        """create the widget for the container's action tab"""
        _trace("action tab")
        self._action_tab_container_widget = QtWidgets.QWidget()
        self._action_tab_container_layout = QtWidgets.QVBoxLayout(self._action_tab_container_widget)

        input_item = self.container.input_item
        if input_item.device_type == DeviceType.Plugins:
            input_label = input_item.short_display_name
        else:
            input_label = f"input {self.container.input_display_name}"
        colors = Color()
        template_header = input_item.editor_only or self.header_class == "template_container_title"
        widget = QStepTile(
            f"{self.container.name} Container Mapping Actions for {input_label}",
            background_color=colors.templateHeaderBackgroundColor() if template_header else colors.selectColor(),
            foreground_color=colors.templateHeaderTextColor() if template_header else colors.normalLightColor(),
        )

        self._action_tab_container_layout.addWidget(widget)

        self.action_tab_widget = QtWidgets.QWidget()
        # Create layout and place it inside the dock widget
        self.action_layout = QtWidgets.QVBoxLayout(self.action_tab_widget)

        self._action_tab_container_layout.addWidget(self.action_tab_widget)
        self._action_tab_container_layout.addStretch()

        # Create the actual UI
        self.dock_tabs.addTab(self._action_tab_container_widget, "Actions")
        self._create(self.container)

        if self._use_view:
            profile = gremlin.shared_state.current_profile
            self._action_view = ActionSetsView(profile, self.container, view_mode=ContainerViewTypes.Action)
            self.action_layout.addWidget(self._action_view)
            for action_set in self.container.action_sets:
                self._widget_map[action_set] = self._action_view.getActionSetWidget(action_set)

        else:
            # container widget handles the display
            self._create_action_ui()  # ask to create the action UI

    def _create_activation_condition_tab(self):
        # Create widget to place inside the tab

        self.activation_condition_tab_widget = QtWidgets.QWidget()
        self.activation_condition_tab_layout = QtWidgets.QVBoxLayout(self.activation_condition_tab_widget)
        # self.activation_condition_tab_widget.setContentsMargins(0,0,0,0)
        # self.activation_condition_tab_layout.setContentsMargins(0,0,0,0)

        # Create container condition widget
        self.activation_condition_widget = ActivationConditionWidget(self.container)
        self.activation_condition_widget.activation_condition_modified.connect(self.container_modified.emit)

        # Put everything together
        self.activation_condition_tab_layout.addWidget(self.activation_condition_widget)
        self.condition_tab_index = self.dock_tabs.addTab(self.activation_condition_tab_widget, "Conditions")

        for condition in self.container.mapping_conditions:
            view = ConditionView(self.container, "Mapping entry conditions", activation=condition)
            self.activation_condition_tab_layout.addWidget(view)
            view.redraw()

        # conditions for the actions in the container
        self.action_condition_frame_widget = QBoxFrame()
        self.action_condition_frame_widget.setContentsMargins(0, 0, 0, 0)

        border_color = Color().borderColor()
        background_color = Color().actionBackgroundColor()
        css = f"#frame {{ border 1px solid {border_color}; border-top: none; background-color:{background_color} }}"
        self.action_condition_frame_widget.setStyleSheet(css)

        self.activation_condition_layout = QtWidgets.QVBoxLayout(self.action_condition_frame_widget)
        self.activation_condition_layout.setContentsMargins(0, 0, 0, 0)

        # self.activation_count_widget = QtWidgets.QLabel()
        # self.activation_condition_layout.addWidget(self.activation_count_widget)

        self.activation_condition_tab_layout.addWidget(self.action_condition_frame_widget)

        # create the action container widget
        # widgets are placed in activation_condition_layout

        if self._use_view:
            profile = gremlin.shared_state.current_profile
            self._condition_view = ActionSetsView(profile, self.container, view_mode=ContainerViewTypes.Conditions)
            self.activation_condition_layout.addWidget(self._condition_view)
        else:
            self._create_condition_ui()
        self.activation_condition_layout.addStretch()
        self.activation_condition_tab_layout.addStretch()

        # self._update_counts()

        self._update_selected(self.dock_tabs.currentIndex())

    def _update_condition_ui(self, container):
        """updates the condition UI tab only"""
        self.activation_condition_widget._update_conditions_ui()

    def _create_virtual_button_tab(self):
        # Return if nothing is to be done
        if not self.container.virtual_button:
            return

        # Create widget to place inside the tab
        self.virtual_button_tab_widget = QtWidgets.QWidget()
        self.virtual_button_layout = QtWidgets.QVBoxLayout(self.virtual_button_tab_widget)

        # Create actual virtual button UI
        self.virtual_button_widget = AbstractContainerWidget.virtual_axis_to_widget[type(self.container.virtual_button)](self.container.virtual_button)

        # Put everything together
        self.virtual_button_layout.addWidget(self.virtual_button_widget)
        self.dock_tabs.addTab(self.virtual_button_tab_widget, "Virtual Button")

        self.virtual_button_layout.addStretch(10)

    def _select_tab(self, view_type):
        if view_type is None or self.dock_tabs is None:
            return

        try:
            tab_title = ContainerViewTypes.to_string(view_type).title()
            for i in range(self.dock_tabs.count()):
                if self.dock_tabs.tabText(i) == tab_title:
                    self.dock_tabs.setCurrentIndex(i)

        except gremlin.error.GremlinError:
            return

    def _update_selected(self, index):
        """selection state for the tab page"""
        widget: ActionSetView
        for i, widget in enumerate(self._widget_map.values()):
            widget.selected = i == index

    def _tab_changed(self, index):
        """called when a device tab is selected"""
        self.dock_tabs.updateGeometry()
        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_device
        verbose_detailed = config.verbose_mode_details
        try:
            if verbose:
                syslog.info("Device change begin")
            tab_text = self.dock_tabs.tabText(index)
            self.container.current_view_type = ContainerViewTypes.to_enum(tab_text.lower())
            self._update_selected(index)

        except gremlin.error.GremlinError:
            return
        finally:
            if verbose_detailed:
                syslog.info("Device change end")

    def _get_widget_index(self, widget):
        """Returns the zero based index of the provided widget.

        :param widget the widget for which to return the index
        :return the index of the provided widget, -1 if not present
        """
        for i, entry in enumerate(self._widget_map.values()):
            if entry == widget:
                return i
        return -1

    def _create_action_set_widget(
        self,
        action_set: ActionSet,
        label=None,
        view_type=ContainerViewTypes.Action,
        icon=None,
        icon_size=24,
        interact_callback: Callable | None = None,
        allowed_interactions: list[Interactions] | None = None,
        index: int = -1,
        title_widgets: list[QtWidgets.QWidget] | None = None,
        header_widgets: list[QtWidgets.QWidget] | None = None,
        tail_widgets: list[QtWidgets.QWidget] | None = None,
        separator: bool = False,
    ) -> gremlin.input_item.ActionSetView:
        """Adds an action widget to the action set (each step in the sequence is its own action set)
        :param action_set_data: data of the actions which form the action set
        :param label the label:  to show in the title
        :param view_type visualization type
        :param interact_callback callback function for interaction events
        :param interact_enable flag to enable interaction
        :param index the index of the action set within the container
        :param header_widgets list of widgets to place in the header of the action set view
        :param tail_widgets list of widgets to place in the tail of the action set view
        :param separator flag to indicate if a separator should be shown above

        :return wrapped widget
        """

        if tail_widgets is None:
            tail_widgets = []
        if header_widgets is None:
            header_widgets = []
        if title_widgets is None:
            title_widgets = []
        if allowed_interactions is None:
            allowed_interactions = []
        assert gremlin.util.is_ui_thread(), "not on ui thread"

        assert isinstance(action_set, ActionSet), "invalid action set model provided"

        # if action_set_data in self._action_widget_map:
        #     return self._action_widget_map[action_set_data]

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"ContainerWidget: created action set model: {action_set.debug_name}")

        action_set_view = ActionSetView(
            profile=gremlin.shared_state.current_profile,
            container=self.container,
            model=action_set,
            label=label,
            view_type=view_type,
            icon=icon,
            icon_size=icon_size,
            interact_callback=interact_callback,
            allowed_interactions=allowed_interactions,
            index=index,
            title_widgets=title_widgets,
            header_widgets=header_widgets,
            tail_widgets=tail_widgets,
            separator=separator,
            parent=self,
        )

        # Store the view widget so we can use it for interactions later on
        self.registerActionSetView(action_set, action_set_view)

        return action_set_view

    def _container_remove(self):
        """Emits the closed event when this widget is being closed."""
        self.closed.emit(self)

    def redrawActionSets(self):
        """redraws the action set widgets"""
        assert gremlin.util.is_ui_thread()
        for widget in self._widget_map.values():
            # tell each widget to redraw itself
            if Shiboken.isValid(widget):
                widget._redraw_ui()

    def _copy_container(self, _):
        """Emits the copy clipboard when the widget is being copied"""
        clipboard = Clipboard()
        container = self.container

        # create a new container

        node = container.to_xml()

        xml = lxml.etree.tostring(node)
        encoder = ObjectEncoder(container, xml, container.name, EncoderType.Container)
        encoder.name = container.name
        clipboard.data = encoder
        # clipboard.data = self.container
        verbose = gremlin.config.Configuration().verbose
        if verbose:
            syslog.info(f"container {self.container.name} copied to clipboard")

    def _handle_interaction(self, widget, action):
        """Handles interaction with widgets inside the container.

        :param widget the widget on which the interaction is being carried out
        :param action the action being applied
        """
        raise gremlin.error.MissingImplementationError("AbstractContainerWidget._handle_interaction not implemented in subclass")

    def _create(self, container=None):
        # optional override by subclasses - called before _create_action_ui
        pass

    def _create_action_ui(self, container=None):
        """Creates the UI elements for the widget."""
        if not self._use_view:
            raise gremlin.error.MissingImplementationError("AbstractContainerWidget._create_action_ui not implemented in subclass")

    def _create_condition_ui(self, container=None):
        """Creates the UI elements for the widget."""
        if not self._use_view:
            raise gremlin.error.MissingImplementationError("AbstractContainerWidget._create_condition_ui not implemented in subclass")

    def _update_condition_ui(self, container=None):
        """updates the condition UI for the widget"""

    def _get_header_title(self):
        mode = self.container.get_mode()
        if mode == gremlin.shared_state.master_mode:
            mode = "[Master]"
        return f"{self._get_window_title()} ({mode})"

    def _get_window_title(self):
        """Returns the title to show on the widget."""
        # container name
        return self.container.name


class AbstractActionWidget(QtWidgets.QFrame):
    """Base class for all widgets representing actions from the profile
    module."""

    # Signal which is emitted whenever the widget's contents change
    action_modified = Signal()

    def __init__(self, action_data, layout_type=QtWidgets.QVBoxLayout, parent=None):
        """Creates a new instance.

        :param action_data the sub-classed AbstractAction instance
            associated with this specific action.
        :param layout_type type of layout to use for the widget
        :param parent parent widget
        """

        import gremlin.ui.ui_common

        QtWidgets.QFrame.__init__(self, parent)

        css = f"background-color: {Color().actionBackgroundColor()}"
        self.setStyleSheet(css)

        self.action_data = action_data

        self.main_layout = layout_type(self)

        el = gremlin.event_handler.EventListener()
        el.action_deleted.connect(self._action_delete)

        self._create(action_data)
        self._create_ui()
        self._populate_ui()

    def _cleanup_ui(self):
        """Cleans up the UI elements for the widget."""

    @QtCore.Slot(object)
    def _action_delete(self, action):
        if not Shiboken.isValid(self):
            return
        gremlin.util.InvokeUiMethod(self._action_delete_ui, action)

    def _action_delete_ui(self, action):
        gremlin.util.assert_ui_thread()
        if self.action_data == action and hasattr(self, "_cleanup_ui"):
            self._cleanup_ui()

    def _create(self, action_data=None):
        """called before create_UI if present"""

    def _create_ui(self):
        """Creates all the elements necessary for the widget."""
        raise gremlin.error.MissingImplementationError("AbstractActionWidget._create_ui not implemented in subclass")

    def _populate_ui(self):
        """Updates this widget's representation based on the provided
        AbstractAction instance.
        """
        raise gremlin.error.MissingImplementationError("ActionWidget._populate_ui not implemented in subclass")

    def _get_input_type(self):
        """Returns the input type this widget's action is associated with.

        :return InputType corresponding to this action
        """
        return self.action_data.hardware_input_type

    def _get_device_id(self):
        """returns the device ID of the input associated with the action"""
        return self.action_data.hardware_device_guid

    def _get_input_id(self):
        """gets the input id for the input associated with the action"""
        return self.action_data.hardware_input_id

    def _get_profile_root(self):
        """Returns the root of the entire profile.

        :return root Profile instance
        """

        return gremlin.shared_state.current_profile

    @property
    def is_running(self):
        """true if the profile is running"""
        return gremlin.shared_state.is_running


class AbstractActionWrapper(QtWidgets.QDockWidget):
    """Base class for all action widget wrappers.

    The specializations of this class will be used to contain an action
    widget while rendering the UI components needed for a specific view.
    """

    def __init__(self, action_widget, parent=None):
        """Wrapes a widget inside a docking container.

        :param action_widget the action widget to wrap
        :param parent the parent of this widget
        """
        super().__init__(parent)
        self.action_widget = action_widget

        # Create widget sitting in the root of the dock element
        self.dock_widget = QtWidgets.QFrame()
        self.dock_widget.setFrameShape(QtWidgets.QFrame.Box)
        self.dock_widget.setObjectName("frame")
        border_color = Color().borderColor()
        background_color = Color().actionBackgroundColor()
        css = f"#frame {{ border 1px solid {border_color}; border-top: none; background-color:{background_color} }}"
        self.dock_widget.setStyleSheet(css)
        self.setWidget(self.dock_widget)

        # Create default layout
        self.main_layout = QtWidgets.QVBoxLayout(self.dock_widget)

    @property
    def action_data(self):
        """Returns the action associated with this wrapper."""
        if self.action_widget:
            return self.action_widget.action_data
        return None


class TitleBar(QtWidgets.QWidget):
    """Represents a titlebar for use with dock widgets.

    This titlebar behaves like the default DockWidget title bar with the
    exception that it has a "help" button which will display some information
    about the content of the widget.
    """

    def __init__(
        self,
        label: str | None = None,
        tooltip: str | None = None,
        close_callback: Callable | None = None,
        clipboard_callback: Callable | None = None,
        parent: object = None,
        data: object = None,
        prompt_on_close: bool = False,
        priority_label: str | None = None,
    ):
        """Creates a new instance.

        :param label the label of the title bar
        :param hint the hint to show if needed
        :param close_cb the function to call when closing the widget
        :param clipboard_cb the function to call for clipboard operations (optional)
        :param parent the parent of this widget
        :param prompt_on_close whether to prompt the user for confirmation before closing the widget
        :param priority_label the label indicating the priority of the container (optional)
        """

        super().__init__(parent)

        self.setContentsMargins(0, 0, 0, 0)

        self._id_value = None

        self.hint = tooltip
        if tooltip:
            self.setToolTip(tooltip)

        self._prompt_on_close = prompt_on_close

        self.label = QDataLabel(label, label_width=200) if label else None
        self._close_callback = close_callback
        size = 12

        widget, layout = getHContainer()
        self.extra_widget = widget
        self.extra_layout = layout

        # help button
        self.help_button = TitleBarButton()

        icon_help = load_icon("mdi.help")
        pixmap_help = icon_help.pixmap(size, size)  # load_pixmap(icon_help)
        if not pixmap_help or pixmap_help.isNull():
            self.help_button.setText("?")
        else:
            icon = QtGui.QIcon()
            pixmap_help = pixmap_help.scaled(size, size, QtCore.Qt.KeepAspectRatio)
            icon.addPixmap(pixmap_help, QtGui.QIcon.Normal)
            self.help_button.setIcon(icon)
        self.help_button.setToolTip("Help")

        self.help_button.clicked.connect(self._show_hint)

        # close button
        self.close_button = TitleBarButton()
        close_icon = load_icon("mdi.delete")

        pixmap_close = close_icon.pixmap(size, size)  # load_pixmap("close.png")
        if not pixmap_close or pixmap_close.isNull():
            self.close_button.setText("X")
        else:
            icon = QtGui.QIcon()
            pixmap_close = pixmap_close.scaled(size, size, QtCore.Qt.KeepAspectRatio)
            icon.addPixmap(pixmap_close, QtGui.QIcon.Normal)
            self.close_button.setIcon(icon)
        self.close_button.setToolTip("Delete Mapping")

        self.close_button.clicked.connect(self._delete_cb)

        # clipboard copy button - only if a handler is given
        if clipboard_callback:
            self.copy_button = TitleBarButton()
            copy_icon = Icons.copyIcon()
            pixmap_copy = load_pixmap(copy_icon)
            icon = QtGui.QIcon()
            pixmap_copy = pixmap_copy.scaled(size, size, QtCore.Qt.KeepAspectRatio)
            icon.addPixmap(pixmap_copy, QtGui.QIcon.Normal)
            self.copy_button.setIcon(icon)
            self.copy_button.clicked.connect(clipboard_callback)
            self.copy_button.setToolTip("Copy")

        self.comment_widget = QDataLineEdit()
        self.comment_widget.data = data
        if hasattr(data, "comment"):
            self.comment_widget.setText(data.comment)
        self.comment_widget.textChanged.connect(self._comment_changed)

        if hasattr(data, "priority"):
            self.priority_widget = QIntLineEdit(data, min_range=0, max_range=1000, value=data.priority, chars=4)
            self.priority_widget.setToolTip("Execution priority.  Lower priority runs first.  Priority only impacts the execution order of the current group.")
            self.priority_widget.valueChanged.connect(self._priority_changed)
            self.priority_container = getHContainer(
                self.priority_widget,
                "Priority:" if priority_label is None else priority_label,
                widget_only=True,
                right_stretch=False,
                left_stretch=False,
            )
        else:
            self.priority_widget = None
            self.priority_container = None

        widgets = [
            self.label,
            "||",
            self.priority_container,
            "Notes:",
            self.comment_widget,
            self.extra_widget,
            self.copy_button if clipboard_callback else None,
            self.help_button,
            self.close_button,
        ]

        widget = getHContainer(widgets, widget_only=True, right_stretch=False, left_stretch=False)

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.addWidget(widget)

    def setIdValue(self, value: str):
        self._id_value = value

    @QtCore.Slot()
    def _comment_changed(self):
        """called when comment text is changed"""
        widget = self.sender()
        data = widget.data
        data.comment = widget.text()

    def _priority_changed(self, value):
        widget = self.sender()
        data = widget.data
        data.setPriority(value)

    def _show_hint(self):
        """Displays a hint, explaining the purpose of the action."""
        QtWidgets.QWhatsThis.showText(self.help_button.mapToGlobal(QtCore.QPoint(0, 10)), self.hint)

    def _delete_cb(self):
        """called on delete button"""
        assert gremlin.util.is_ui_thread()
        if self._prompt_on_close:
            result = ConfirmBox("Are you sure you want to delete this item?")
        else:
            result = True
        if result and self._close_callback:
            self._close_callback()


class InteractableActionWrapper(QtWidgets.QWidget):
    def __init__(self, action_widget, action_interact_callback: Callable | None = None, index: int = 0, max_index: int = 0, parent=None):
        super().__init__(parent)
        self._action_interact_callback = action_interact_callback

        self.action_widget = action_widget
        self.action_data = action_widget.action_data

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.interact_widget = QInteractWidget(index, max_index, data=action_widget)
        if self._action_interact_callback:
            self.interact_widget.interacted.connect(self._action_interact_callback)

        widgets = [("", 100), self.interact_widget]

        container_widget = getHContainer(widgets, widget_only=True)

        self.main_layout.addWidget(container_widget)
        self.main_layout.addWidget(action_widget)

    def updateIndex(self, index: int, max_index: int):
        self.interact_widget.updateIndex(index, max_index)


class BasicActionWrapper(AbstractActionWrapper):
    """Wraps an action widget and displays the basic config dialog."""

    # Signal which is emitted whenever the widget is closed
    closed = QtCore.Signal(QtWidgets.QWidget)

    def __init__(self, action_widget, parent=None):
        """Wraps an existing action widget.

        :param action_widget the action widget to wrap
        :param parent the parent of the widget
        """
        super().__init__(action_widget, parent)

        self.action_widget = action_widget
        action = action_widget.action_data
        mode = action.get_mode()

        if hasattr(action, "hint"):
            hint = action.hint
        else:
            hint = gremlin.hints.hint.get(action.tag, "")

        self._title_bar_widget = TitleBar(
            f"{action.name} ({mode})",
            hint,
            self._remove,
            self._clipboard_copy,
            data=action_widget.action_data,
            prompt_on_close=True,
            priority_label="Action Execution Order:",
        )

        self.title_frame_widget = QBorderWidget()
        self.title_frame_widget.addWidget(self._title_bar_widget)

        if getattr(action.input_item, "editor_only", False):
            self.title_frame_widget.setProperty("cssClass", "template_container_title")
            self.title_frame_widget.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground)
        else:
            self.title_frame_widget.setBackgroundColor(Color().actionBackgroundColor())
        self.setTitleBarWidget(self.title_frame_widget)

        self.main_layout.addWidget(self.action_widget)

    def _config_visible(self):
        if not Shiboken.isValid(self):
            return
        config = gremlin.config.Configuration()
        self._title_bar_widget.setIdVisible(config.show_container_id)

    def _remove(self):
        """Emits the closed event when this widget is being closed."""
        self.closed.emit(self)

    def _cleanup_ui(self):
        """cleans the object"""
        # if hasattr(self.action_widget, "_cleanup_ui"):
        #     self.action_widget._cleanup_ui()
        gremlin.util.clear_layout(self.main_layout)

    def _clipboard_copy(self, _):
        """clipboard copy event"""
        clipboard = Clipboard()
        action = self.action_widget.action_data
        node = action.to_xml()
        xml = lxml.etree.tostring(node)
        encoded = ObjectEncoder(action, xml, action.name, EncoderType.Action)
        # clipboard.data = action
        clipboard.data = encoded
        syslog.info(f"copy to clipboard: {action.name}")


class ConditionActionWrapperWidget(AbstractActionWrapper):
    """Wraps an action widget and displays the condition config dialog."""

    def __init__(self, action_widget, parent=None):
        """Wraps an existing action widget.

        :param action_widget the action widget to wrap
        :param parent the parent of the widget
        """
        super().__init__(action_widget, parent)

        # Disable all dock features and give it a title
        self.setFeatures(QtWidgets.QDockWidget.NoDockWidgetFeatures)
        title = f"{action_widget.action_data.name}"
        if action_widget.action_data.comment:
            title += f" ({action_widget.action_data.comment})"
        self.setWindowTitle(title)

        # Setup activation condition UI
        action_data = action_widget.action_data
        if isinstance(action_data, AbstractAction):
            action = action_data
        else:
            raise TypeError(f"Unsupported action widget type: {type(action_widget)}")

        if action.activation_condition is None:
            action.activation_condition = BaseActivationCondition(action, ActivationRule.All)

        self.condition_model = action.activation_condition.conditions
        verbose = gremlin.config.Configuration().verbose_mode_condition
        if verbose:
            syslog.info(
                f"Conditions input: [{action.input_item.device_name} {action.input_item.display_name}] for: {action.name} type: [{action.__class__.__name__}] count: {len(action.conditions)}"
            )
        self.condition_view = ConditionView(action, f"Action conditions for {action.name}")
        action.condition_view = self.condition_view
        self.condition_view.setContainer(action)
        self.condition_view.setModel(self.condition_model)
        self.condition_view.redraw()
        self.main_layout.addWidget(self.condition_view)


class ContainerModel(AbstractCallbackModel):
    """container model for input mapping widget"""

    def __init__(self, input_item, content_callback: Callable | None = None, parent=None):
        """Creates a new instance.

        :param input_item:  the input item owning the container
        :param content_callback: the callback to invoke when the container or actions in containers change
        :param input_item_widget: the mapping widget displaying all containers
        :param input_type: the override input type if different from the input item configuration
        :param parent: the parent of this widget
        """
        assert isinstance(input_item, InputItem), "Invalid input item object"
        super().__init__(
            allowed_types=(AbstractContainer,),
            model_description=f"ContainerModel for input: [{input_item.device_name} {input_item.display_name}]",
            data=input_item,
            content_callback=content_callback,
        )

        self._input_item = input_item

    @property
    def input_item(self) -> InputItem:
        """gets the associated input item"""
        return self._input_item

    @property
    def input_type(self) -> InputType:
        """gets the associated input type"""
        return self._input_item.input_type

    def addContainer(self, container: AbstractContainer):
        """Adds a container to the model.

        :param container the container instance to be added
        """
        container.setContentCallback(self._content_callback)

        self.add(container)

    def clear(self):
        """clears all containers from the model"""
        for container in list(self):
            self.removeContainer(container)

    def removeContainer(self, container: AbstractContainer):
        """Removes an existing container from the model.
        :param container the container instance to remove
        """

        if container not in self:
            return

        if getattr(container, "catalog_only", False):
            container.release_children()
        el = gremlin.event_handler.EventListener()
        el.container_delete.emit(self._input_item, container)

        # tell actions in this container they are being deleted
        for action_set in container.action_sets:
            action_set.clear()
        self.remove(container)

    def onItemChanged(self, model: ContainerModel, index: int, new_value: AbstractContainer, old_value: AbstractContainer, operation: str):
        super().onItemChanged(model, index, new_value, old_value, operation)
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(
                f"ContainerModel: container changed: operation: [{operation}] new: [{new_value.display_name if new_value else 'n/a'}]  old: [{old_value.display_name if old_value else 'n/a'}]"
            )


class ContainerView(AbstractView):
    """widget that displays container mappings for an input item"""

    def __init__(self, model: ContainerModel, parent=None):
        """Creates a new view instance.

        :param parent the parent of the widget
        """

        assert isinstance(model, ContainerModel), "invalid container model"
        input_item = model.input_item
        self._input_item = input_item
        self._model = model
        self._last_hash = None

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"Creating container view for: {model.debug_name}")

        super().__init__(model, parent=parent)

        self._cleaned = False
        self._blank_widget = None
        self._widget_map = {}
        self._drawn_once = False

        self.pushSuspended()  # suspend updates

        # Create required UI items
        self._main_layout = QtWidgets.QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._redraw_lock = False

        if verbose:
            self._main_layout.addWidget(QtWidgets.QLabel(f"ContainerView: [{input_item.display_name}]"))

        self._create_ui()

        self._model.addCallback(self._handle_model_changed)

        self.popSuspended()  # allow updates

    def _handle_model_changed(self, data, force: bool):
        """called when the model changes"""
        if getattr(self, "_cleaned", False):
            return
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._handle_model_changed, data, force)
            return
        if not self._is_alive():
            return
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"ContainerView: model changed: force: [{force}]  items: {len(self._model)}")
        self.redraw()

    @property
    def input_item(self):
        """gets the associated input item for the container view"""
        return self._input_item

    def _cleanup_ui(self):
        """widget cleanup"""
        if getattr(self, "_cleaned", False):
            return
        self._cleaned = True
        try:
            if getattr(self, "_model", None) is not None:
                self._model.removeCallback(self._handle_model_changed)
        except Exception:
            pass
        self._clear_widgets(show_blank=False)
        gremlin.util.clear_widget_references(self)

    def _clear_widgets(self, show_blank=True):
        """clears the scroll area widgets"""
        widgets = list(self._widget_map.values())
        self._widget_map.clear()
        for widget in widgets:
            try:
                widget.closed.disconnect()
            except Exception:
                pass
            gremlin.util.delete_widget(widget)
        if show_blank and not getattr(self, "_cleaned", False):
            self._show_blank()

    def _is_alive(self) -> bool:
        return (
            not getattr(self, "_cleaned", False)
            and Shiboken.isValid(self)
            and getattr(self, "_blank_widget", None) is not None
            and Shiboken.isValid(self._blank_widget)
        )

    def _create_ui(self):
        # use a two page widget - one that shows blank content, the other that shows the contents
        self._stacked_widget = QtWidgets.QStackedWidget()
        self._main_layout.addWidget(self._stacked_widget)

        # blank widget - index 0
        self._blank_widget = QtWidgets.QLabel("Please add a container or action.")
        widget = getVContainer([self._blank_widget, "||", QEmptyWidget(), "||"], widget_only=True)
        self._stacked_widget.addWidget(widget)

        self._scroll_area = QtWidgets.QScrollArea()

        # Configure the widget holding the layout with all the buttons
        self._scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # Horizontal scroll lives on the outer device-tab pane; dual H-scroll
        # nested areas crash Qt during paste/rebuild (access violation).
        self._scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._scroll_widget, self._scroll_layout = getVContainer()
        self._scroll_widget.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self._scroll_area.setWidget(self._scroll_widget)

        self._scroll_area.setWidgetResizable(True)

        # Add the scroll area to the main layout - index 1
        self._stacked_widget.addWidget(self._scroll_area)  # index 1

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"create ContainerView [{self._input_item.display_name if self._input_item else 'no input'}]")

        self._widget_map = {}  # map of container ID to container widget

        self._show_blank()

        self._drawn_once = False  # draw on demand only on first redraw

    @gremlin.util.hold_cyclic_gc
    def create_ui(self, force=False):
        """Synchronize container rows, retaining unchanged container editors."""
        import gremlin.util

        if not self._is_alive():
            return

        assert self._input_item is not None, "Input item not associated with container"
        assert self._model is not None, "Model must be associated with container"

        with QtCore.QSignalBlocker(self.model):
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
            if verbose:
                syslog.info(f"Draw container view for: {self.model.debug_name}")

            # update the blank message based on the input

            msg = "Please add a container or action."
            if verbose:
                syslog.info(f"container view create_ui: {msg}")
            self._blank_widget.setText(msg)

            if force:
                self._clear_widgets(show_blank=False)
            containers = list(self.model)
            by_id = {container.id: container for container in containers}
            for container_id, widget in list(self._widget_map.items()):
                if container_id not in by_id or not Shiboken.isValid(widget) or widget.container is not by_id[container_id]:
                    del self._widget_map[container_id]
                    if Shiboken.isValid(widget):
                        self._scroll_layout.removeWidget(widget)
                        gremlin.util.delete_widget(widget)

            container_count = self.model.count()
            if verbose:
                syslog.info(f"ContainerView: found {container_count} to display")
            if container_count > 0:
                # has containers
                # display container widgets in the defined order

                for index, container in enumerate(containers):
                    # data = self.model.data(model_index)

                    # create the container widget for that plugin
                    if verbose:
                        syslog.info(f"\tCreate container widget: [{container.name}]")
                    _trace(f"container view build {container.name}")
                    widget = self._widget_map.get(container.id)
                    if widget is None:
                        widget = container.widget(self.input_item, container)
                        widget.closed.connect(self._create_closed_cb(widget))
                        self._widget_map[container.id] = widget
                    if self._scroll_layout.indexOf(widget) != index:
                        self._scroll_layout.insertWidget(index, widget)

                if not self._scroll_layout.count() or self._scroll_layout.itemAt(self._scroll_layout.count() - 1).spacerItem() is None:
                    self._scroll_layout.addStretch()

                self._show_content()

            else:
                self._show_blank()

    def ensureActionVisible(self, action: AbstractAction):
        gremlin.util.InvokeUiMethod(self._ensure_action_visible_ui, action)

    def _ensure_action_visible_ui(self, action: AbstractAction):
        """ensures the given action is visible in the UI"""
        container: AbstractContainer = action.parent_container
        # find the container widget
        container_widget: AbstractContainerWidget = self._widget_map.get(container.id)
        if container_widget is None or not Shiboken.isValid(container_widget):
            return
        container_widget.collapsible_widget.expand(animate=False)
        container_widget._select_tab(ContainerViewTypes.Action)
        for action_set in container.action_sets:
            if action_set and action in action_set:
                action_set_view = container_widget.getActionSetView(action_set)
                widget = action_set_view.getActionWidget(action) if action_set_view is not None else None
                self._scroll_to_item(widget if widget is not None else container_widget)
                break

    def _scroll_to_item(self, widget):
        gremlin.util.InvokeUiMethod(self._scroll_to_item_ui, widget)

    def _scroll_to_item_ui(self, widget):
        # runs on UI thread
        if Shiboken.isValid(self):
            # update layout just in case the widgets have changed size
            self._scroll_widget.layout().activate()

            pos_map = gremlin.util.getWidgetPositionInHierarchy(widget, self._scroll_area)
            pos = pos_map[-1][1] if pos_map else QtCore.QPoint(0, 0)
            y = pos.y()
            bar = self._scroll_area.verticalScrollBar()
            bar.setValue(y)

    def setBlankMessage(self, message: str | None = None):
        """updates the blank message"""
        if self._blank_widget:
            self._blank_widget.setText(message or "")
            self._blank_widget.setVisible(message is not None)

    def _show_blank(self):
        stacked = getattr(self, "_stacked_widget", None)
        if stacked is None or not Shiboken.isValid(stacked):
            return
        if stacked.currentIndex() != 0:
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
            if verbose:
                syslog.info(f"ContainerView: show blank [{self._input_item.display_name if self._input_item else 'no input'}]")
            stacked.setCurrentIndex(0)

    def _show_content(self):
        stacked = getattr(self, "_stacked_widget", None)
        if stacked is None or not Shiboken.isValid(stacked):
            return
        if self._model.count() == 0:
            # no containers to show
            self._show_blank()
        else:
            if stacked.currentIndex() != 1:
                verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
                if verbose:
                    syslog.info(f"ContainerView: show content [{self._input_item.display_name if self._input_item else 'no input'}]")
                stacked.setCurrentIndex(1)

    def redraw(self, force=False):
        # assert inspect.stack()[1].function == "_fireChanged","redraw should only be called due to a model trigger"
        gremlin.util.InvokeUiMethod(self._redraw_ui, force)  # ensure on UI thread

    @with_wait_cursor
    def _redraw_ui(self, force=False):
        """Redraws the entire view.  must be on UI thread"""

        if not self._is_alive():
            return
        if self._redraw_lock:
            return
        if not self._blank_widget or not self._stacked_widget or not Shiboken.isValid(self._stacked_widget) or not Shiboken.isValid(self._blank_widget):
            return

        model_hash = self.model.hashKey()
        structure_changed = self._last_hash != model_hash
        self._last_hash = model_hash

        try:
            self._redraw_lock = True
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
            if verbose:
                syslog.info(f"ContainerView: redraw for [{self._input_item.display_name if self._input_item else 'no input'}]")

            widget_count = len(self._widget_map)
            model_count = self.model.count()

            if force or structure_changed or not self._drawn_once or widget_count != model_count:
                if verbose:
                    syslog.info(f"\tcreate UI for [{model_count}] containers")
                self.create_ui(force=force)
                self._drawn_once = True
                self._show_content()
                return  # done

            with QtCore.QSignalBlocker(self.model):
                verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
                container_count = self.model.rows()

                if container_count > 0:
                    # has containers

                    if verbose:
                        syslog.info(f"\t[{container_count}] containers to display")
                    # display container widgets in the defined order
                    for model_index, container in self.model.getFilteredMap():
                        if (
                            container is None
                            or container.id not in self._widget_map
                            or not Shiboken.isValid(self._widget_map[container.id])
                            or self._widget_map[container.id].container is not container
                        ):
                            self.create_ui()
                            self._show_content()
                            return

                        # widget already exist, re-order if needed
                        widget = self._widget_map[container.id]
                        widget_index = self._scroll_layout.indexOf(widget)
                        if model_index != widget_index:
                            # reorder
                            self._scroll_layout.removeWidget(widget)
                            self._scroll_layout.insertWidget(model_index, widget)

                        # redraw the action sets
                        widget.redrawActionSets()

                    self._show_content()

                else:
                    if verbose:
                        syslog.info("\tno containers to display")
                    msg = "Please add a container or action"
                    if verbose:
                        syslog.info(f"container view redraw ui: {msg}  input item id: {self.input_item.id}")
                    if self._blank_widget is not None and Shiboken.isValid(self._blank_widget):
                        self._blank_widget.setText(msg)
                    self._show_blank()

        finally:
            self._redraw_lock = False

    def _create_closed_cb(self, widget):
        """Create callbacks to remove individual containers from the model.

        :param widget the container widget to be removed
        :return callback function to remove the provided widget from the
            model
        """

        return lambda: self._delete_container(widget.container)

    def _delete_container(self, container):
        """called when delete container button clicked"""
        gremlin.util.InvokeUiMethod(self._delete_container_ui, container)

    def _delete_container_ui(self, container):
        if not self._is_alive():
            return
        if ConfirmBox("Delete this container?"):
            self.model.removeContainer(container)
            self._redraw_ui()
            # el = gremlin.event_handler.EventListener()
            # el.update_action_icons.emit(self._input_item)


class InputItemMappingWidget(QtWidgets.QWidget):
    """right panel widget that displays mappings"""

    # Signal emitted when the description changes
    description_changed = Signal(str)  # indicates the description was changed
    description_clear = Signal()  # clear the description field
    expired = Signal(object, QtWidgets.QWidget)  # (key, widget) fires when the input mapping expires to notify the owner

    def __init__(
        self,
        input_item: InputItem = None,
        input_type: InputType = None,
        object_name: str | None = None,
        spacer_height=32,
        parent=None,
    ):
        """Creates a new object instance.

        :params:

        item_data =profile data associated with the item, can be none to display an empty box
        input_type = override input type if the input type is not that of the item_data (InputItem) - controls what containers/actions are available
        spacer_height = hack margin at top
        parent = the parent of this widget

        """
        super().__init__(parent)

        if input_item is None:
            return  # empty shell

        assert isinstance(input_item, InputItem), "invalid input type"
        assert input_item.input_id is not None, "invalid input id on input item"
        assert input_item.input_type is not None, "input type cannot be derived be specified"

        if not input_type:
            input_type = input_item.input_type

        # remember the params for re-creation if needed
        self.params = (input_item, input_type, object_name, spacer_height, parent)

        assert input_item is not None, "Input Item must be provided"
        self._input_item = input_item
        self._input_type = input_type
        self._container_model = input_item.containerModel
        self._container_model.addOnItemChangedCallback(self.onContainerModelChanged)

        self._last_container_hash = None  # hash for the container model to determine if we need to redraw or not

        # self.setObjectName(object_name if object_name else "(object name not provided)")
        self.id = gremlin.util.get_guid()
        self.setObjectName(object_name if object_name else f"InputItemMappingWidget#{input_item.display_name}")

        self._main_layout = QtWidgets.QVBoxLayout(self)

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            self._main_layout.addWidget(QtWidgets.QLabel("InputItemMappingWidget"))

        self._stacked_widget = QtWidgets.QStackedWidget()
        self._main_layout.addWidget(self._stacked_widget)

        self._container_widget = None

        # blank mapping widget
        widget = QEmptyContainerWidget("Please select an input.")
        self._blank_widget = widget
        self._stacked_widget.addWidget(widget)  # index 0

        self._spacer_height = spacer_height

        self._container_view = None

        self._drawn_once = False

        self._show_blank()

    def onContainerModelChanged(self, model: AbstractCallbackModel, index: int, old_value: object, new_value: object, operation: str):
        """callback for when an input item changes"""
        if operation in ("add", "update"):
            self.refresh()

    def _mapping_changed(self, input_item: InputItem):
        """occurs when a device mapping changed through user interaction with the UI"""

        if input_item != self._input_item:
            # not ours
            return
        self.refresh()

    def isBlank(self):
        """true if not associated with any data (blank widget)"""
        return self._input_item is None

    def _disconnect_model_callbacks(self):
        if self._container_model is not None:
            self._container_model.removeOnItemChangedCallback(self.onContainerModelChanged)
        if self._input_item is not None:
            self._input_item.containerModel.removeCallback(self._mapping_changed)

    def _cleanup_ui(self):
        """called when widget is deleted"""
        self._disconnect_model_callbacks()
        if self._container_view:
            self._container_view._cleanup_ui()
            self._container_view = None
        gremlin.util.clear_widget_references(self)

    @property
    def containerModel(self) -> ContainerModel:
        """gets the mapping container model"""
        return self.input_item.containers

    def refresh(self):
        """refreshes the current content with any changes"""
        if self._container_view:
            self.redraw()

    @property
    def input_item(self) -> InputItem:
        """gets the associated item data"""
        return self._input_item

    def getInputItem(self):  # InputItem:
        """gets the associated item data"""
        return self._input_item

    def clearInputItem(self):
        """clears the associated item data"""
        self._disconnect_model_callbacks()
        self._input_item = None
        self._input_type = None
        self._container_model = None

    def setInputItem(self, input_item: InputItem):
        """sets the item data and redraws the control"""

        if not Shiboken.isValid(self):
            return

        assert isinstance(input_item, InputItem), "invalid input type"
        assert input_item.input_type is not None, "input type cannot be derived be specified"
        if self._input_item.input_id == input_item.input_id:
            return  # no change

        old_input_item = self._input_item
        if old_input_item and old_input_item != input_item:
            # disconnect old signals
            self._input_item.containerModel.removeCallback(self._mapping_changed)

        self._input_item = input_item
        self._input_type = input_item.input_type
        self._drawn_once = False  # recreate the UI
        if input_item:
            self.profile_mode = self._input_item.profile_mode
            if hasattr(input_item, "input_type"):
                self._input_type = input_item.input_type
            self._show_content()
            self._input_item.containerModel.addCallback(self._mapping_changed)

        else:
            # no item selected
            # self._container_model = None
            self._show_blank()

    def _show_blank(self):
        if not Shiboken.isValid(self._stacked_widget):
            return
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info("InputItemMappingWidget: show blank")
        self._stacked_widget.setCurrentIndex(0)

    def _show_content(self):
        if not Shiboken.isValid(self._stacked_widget):
            return
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"InputItemMappingWidget: show content: [{self._input_item.display_name}]")
        self._stacked_widget.setCurrentIndex(1)

    def create_ui(self):
        """creates the UI for this input mapping widget"""

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_ui_level(1)

        input_item: InputItem = self._input_item
        device = gremlin.joystick_handling.getDevice(input_item.device_guid)

        # delete any existing widget and re-create
        if self._stacked_widget.count() == 2:
            widget = self._stacked_widget.widget(1)
            old_view = self._container_view
            self._container_view = None  # free up the widget reference
            if old_view is not None:
                try:
                    if getattr(old_view, "_model", None) is not None:
                        old_view._model.removeCallback(old_view._handle_model_changed)
                except Exception:
                    pass
                try:
                    old_view._cleanup_ui()
                except Exception:
                    pass
            if widget is not None and Shiboken.isValid(widget):
                self._stacked_widget.removeWidget(widget)
                gremlin.util.delete_widget(widget)
            input_item.setMappingWidget(None)

        # main widget container
        container_widget, container_layout = getVContainer()
        container_layout.setContentsMargins(0, 0, 0, 0)

        if not input_item.is_action:
            # description header
            self._create_description(container_layout)

        # container toolbar
        if input_item.device_type == DeviceType.VJoy:
            self._create_vjoy_dropdowns(container_layout)
        else:
            self._create_mapping_toolbar(container_layout)

        if verbose:
            msg = f"InputMappingWidget: [{device.name}]: input type: [{input_item.input_type.name}] input [{input_item.input_id}] {input_item.display_name}"
            syslog.info(msg)
            container_layout.addWidget(QtWidgets.QLabel(msg))

        # syslog.info(f"using container id: {self._input_item.containers.id} for input item: [{self._input_item.display_name}]")
        container_view_widget = ContainerView(self.input_item.containers, parent=self)

        # header widget - shows what mappings this is for
        widget = QStepTile(
            f"Mappings for input {self.input_item.display_name}",
            background_color=Color().selectColor(),
            foreground_color=Color().normalLightColor(),
        )

        container_layout.addWidget(widget)
        # container_layout.addWidget(QtWidgets.QLabel("Content Area"))
        container_layout.addWidget(container_view_widget)

        container_view_widget.setContentsMargins(0, 0, 0, 0)

        # add to the stacked widget
        self._stacked_widget.addWidget(container_widget)  # index 2
        index = self._stacked_widget.indexOf(container_widget)
        if verbose:
            syslog.info(f"InputItemMappingWidget: display widget index [{index}] container view for [{container_view_widget.input_item.display_name}]")
        self._stacked_widget.setCurrentIndex(index)

        # save a reference to the visualization of the input mapping
        input_item.setMappingWidget(container_view_widget)

        # setup the container widget reference
        plugin_manager = gremlin.plugin_manager.ContainerPlugins()
        plugin_manager.set_widget(self._input_item, self)

        # update the container view contents
        container_view_widget.redraw()  # update the container view

        # reference the widget so we can update it
        self._container_view = container_view_widget

        # syslog.info(f"created container view for input item [{input_item.display_name}] - mapping widget id: {self.id}")

    def getContainerView(self) -> ContainerView:
        """gets the container view"""
        return self._container_view

    def ensureActionVisible(self, action: AbstractAction):
        """ensures the given action is visible in the UI"""
        input_item = self._input_item
        syslog.info(f"ensure action visible: input item [{input_item.display_name}] - mapping widget id: {self.id}")
        container_view = self.getContainerView()
        if not container_view:
            self.redraw(force=True)  # force an update
            container_view = self.getContainerView()

        assert container_view is not None, "Container view is not set"
        container_view.ensureActionVisible(action)

    def redraw(self, force=False):
        # assert inspect.stack()[1].function == "_fireChanged","redraw should only be called due to a model trigger"
        gremlin.util.InvokeUiMethod(self._redraw_ui, force)

    @with_wait_cursor
    def _redraw_ui(self, force=False):

        if not Shiboken.isValid(self) or (self._container_view is not None and not Shiboken.isValid(self._container_view)):
            # destroyed or in the process of being destroyed
            return

        assert self._input_item is not None, "invalid item data "

        # look for changes in the model

        container_hash = self._input_item.containers.hashKey()

        if force or not self._drawn_once or self._container_view is None:
            if self._input_item is not None:
                # syslog.info(f"redraw input item id [{self._input_item.id}] container count: [{self._input_item.containers.count()}]")
                self._drawn_once = True  # indicate drawn at least once since creation
                self.create_ui()
        elif container_hash != self._last_container_hash:
            # Keep the toolbar, description and existing container editors.
            self._container_view.redraw()
        self._last_container_hash = container_hash

        # update page to display
        self._update_page()

        assert self._container_view is not None, "container view should be created after create_ui"

    def _update_page(self):
        """updates the display page based on the containers defined in the input"""
        input_item: InputItem = self._input_item

        if input_item:
            # input has at least one container defined
            self._show_content()
            return

        # show no container display
        self._show_blank()

    def _add_action(self, action_name):
        """Adds a new action to the input item.   add button

        :param action_name name of the action to be added
        """
        import container_plugins.basic
        import gremlin.plugin_manager
        import gremlin.ui.ui_common

        assert self._input_item is not None, "InputItemMappingWidget: input id not set while adding action"

        # If this is a vJoy item then do not permit adding an action if
        # there is already one present, as only response curves can be added
        # and only one of them makes sense to exist
        if self._input_item.get_device_type() == DeviceType.VJoy and len(self._input_item.containers) > 0:
            return

        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        container = container_plugins.basic.BasicContainer(self._input_item)
        action = plugin_manager.get_class(action_name)(container)

        if action.singleton:
            # action can only exist once in the container list
            if self._input_item.is_action:
                MessageBox(prompt=f"Unable to add [{action_name}].  The action cannot be added to a sub-container.")
                return
            if self._input_item.hasAction(action_name):
                MessageBox(prompt=f"Unable to add: [{action_name}]. The action can only appear once per input.")
                return

        container.add_action(action)
        self._container_model.addContainer(container)

    def notify_changed(self):
        """notifies the item has changed"""

        el = gremlin.event_handler.EventListener()
        event = gremlin.event_handler.DeviceChangeEvent()
        event.device_guid = self._input_item.device_guid
        event.device_name = self._input_item.device_name
        event.device_input_type = self._input_item.input_type
        event.device_input_id = self._input_item.input_id
        event.vjoy_id = 0
        event.vjoy_input_id = 0
        event.source = self._input_item
        el.profile_device_changed.emit(event)
        el.icon_changed.emit(event)

    def _paste_action(self, data_or_action, container):
        """paste action to the input item"""
        import container_plugins.basic
        import gremlin.base_profile
        import gremlin.plugin_manager

        if self._input_item.get_device_type() == DeviceType.VJoy and len(self._input_item.containers) > 0:
            return

        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        try:
            container = container_plugins.basic.BasicContainer(self._input_item)
            action_item = plugin_manager.duplicate(data_or_action, container, self._input_item)
        except Exception:
            syslog.exception("Unable to paste an action into the input mapping")
            return
        container.add_action(action_item)
        self._add_containers_batched([container])
        self.notify_changed()

    def _add_container(self, container_name):
        """Adds a new container to the input item.

        :param container_name name of the container to be added
        """

        plugin_manager = gremlin.plugin_manager.ContainerPlugins()
        container = plugin_manager.get_class(container_name)(self._input_item)
        if hasattr(container, "action_model"):
            container.action_model = self._container_model
        self._container_model.addContainer(container)
        plugin_manager.set_container_data(self._input_item, container)

        _eh = gremlin.event_handler.EventListener()
        # eh.mapping_changed.emit(self._input_item)

        self.redraw()  # update

        return container

    def _copy_container(self):
        """copies all containers to the clipboard"""
        if len(self._input_item.containers) > 0:
            clipboard = Clipboard()

            root = lxml.etree.Element("multi_containers")
            for container in self._input_item.containers:
                node = container.to_xml()
                root.append(node)

            # change the GUIDs in the copied data

            xml = lxml.etree.tostring(root)
            # debug
            # filename = gremlin.util.save_xml("copy_container.xml", root)
            # gremlin.util.display_file(filename)
            encoded = ObjectEncoder(self._input_item.containers, xml, "multi", EncoderType.MultiContainer)
            clipboard.data = encoded
            syslog.info("multi container copied to clipboard")

    def _save_container_to_template(self, item):
        """Save a complete mapping set to a template."""
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._save_container_to_template, item)
            return
        if not Shiboken.isValid(self) or item is None:
            return False
        fname, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save template", gremlin.util.userprofile_path(), "XML files (*.xml)")
        if not fname:
            return False
        try:
            return gremlin.plugin_manager.ContainerPlugins().save_template(fname, item.containers)
        except Exception as error:
            syslog.exception("Error writing template to: [%s]", fname)
            MessageBox(title="Save Template", prompt=f"Unable to save template:\n{fname}\n\n{error}")
            return False

    def _load_container_from_template(self, extra_data=None):
        """Load new mappings with one rebuild of the existing container view."""
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._load_container_from_template, extra_data)
            return
        if not Shiboken.isValid(self) or self._input_item is None or self._input_item.locked:
            return []
        input_item = self._input_item
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Container template", gremlin.util.userprofile_path(), "XML files (*.xml)")
        if not fname or not Shiboken.isValid(self) or self._input_item is not input_item:
            return []
        plugin_manager = gremlin.plugin_manager.ContainerPlugins()
        try:
            containers = plugin_manager.load_template(fname, input_item, extra_data)
        except Exception as error:
            syslog.exception("Error loading template: [%s]", fname)
            MessageBox(title="Load Template", prompt=f"Unable to load template:\n{fname}\n\n{error}")
            return []
        if containers:
            self._add_containers_batched(containers, plugin_manager)
            self.notify_changed()
        return containers

    def _add_containers_batched(self, container_list, plugin_manager=None, replace_container=None):
        """Add multiple containers with a single UI rebuild (avoids Qt UAF on paste)."""
        if not container_list:
            return
        _trace(f"paste batch {len(container_list)}")
        if plugin_manager is None:
            plugin_manager = gremlin.plugin_manager.ContainerPlugins()

        view = self._container_view
        if view is not None and Shiboken.isValid(view):
            view.pushSuspended()
        self._container_model.pushSuspend()
        try:
            for new_container in container_list:
                if hasattr(new_container, "action_model"):
                    new_container.action_model = self._container_model
                plugin_manager.set_container_data(self._input_item, new_container)
                self._container_model.addContainer(new_container)
            if replace_container is not None:
                old_index = self._container_model.unfilteredIndexOf(replace_container)
                new_index = self._container_model.unfilteredIndexOf(container_list[0])
                self._container_model.swap(old_index, new_index, emit=False)
                self._container_model.removeContainer(replace_container)
        finally:
            self._container_model.popSuspend(emit=False)
            if view is not None and Shiboken.isValid(view):
                view.popSuspended(reset=True, emit=False)

        # One redraw of the existing ContainerView — avoid MappingWidget.create_ui
        # tear-down while nested scroll/splitter layouts are still settling.
        _trace("paste redraw")
        if self._container_view is not None and Shiboken.isValid(self._container_view):
            self._container_view.redraw(force=True)
            self._last_container_hash = self._input_item.containers.hashKey()
        else:
            self.redraw(force=True)

    def add_configured_container(self, container):
        """Insert a container whose actions have already been configured."""
        self._add_containers_batched([container])
        self.notify_changed()

    def replace_configured_container(self, source, replacement):
        """Replace a mapping in place after its replacement has been validated."""
        if self._input_item.locked or source not in self._container_model:
            return False
        if replacement.input_item is not self._input_item:
            return False
        self._add_containers_batched([replacement], replace_container=source)
        self.notify_changed()
        return True

    @QtCore.Slot(object)
    def _paste_container(self, container, extra_data=None, replace_empty=None):
        """Adds containers to the input item or replaces one empty container.

        :param container container to be added
        """
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._paste_container, container, extra_data, replace_empty)
            return
        if replace_empty is not None and (replace_empty not in self._container_model or any(replace_empty.action_sets)):
            return []
        plugin_manager = gremlin.plugin_manager.ContainerPlugins()
        container_list = []
        _trace("paste container")
        extra_data = dict(extra_data or {})
        extra_data["paste"] = True  # indicate paste mode for xml readers
        extra_data["ids_regenerated"] = True
        nodes = []
        try:
            if isinstance(container, ObjectEncoder):
                if container.encoder_type not in (EncoderType.Container, EncoderType.MultiContainer):
                    return []
                root = gremlin.plugin_manager.clone_xml_for_paste(container.data)
                expected = "container" if container.encoder_type == EncoderType.Container else "multi_containers"
                if root.tag != expected:
                    raise ValueError(f"Expected {expected}, found {root.tag}")
                nodes = [root] if expected == "container" else [gremlin.plugin_manager.clone_xml_for_paste(node) for node in root]
            elif isinstance(container, AbstractContainer):
                nodes = [gremlin.plugin_manager.clone_xml_for_paste(container.to_xml())]
            else:
                return []
            if replace_empty is not None and len(nodes) != 1:
                return []
            valid_names = self._input_item.get_valid_container_list()
            for node in nodes:
                factory = plugin_manager.tag_map.get(node.get("type"))
                linked = factory is not None and getattr(factory, "catalog_only", False)
                if node.tag != "container" or factory is None or (factory.name not in valid_names and not linked):
                    syslog.warning("Skipping an unsupported container in the clipboard: %s", node.get("type"))
                    continue
                if linked:
                    if getattr(self._input_item, "editor_only", False):
                        raise ValueError("Convert a linked template to a regular mapping before pasting it into a template.")
                    from container_plugins.template_reference import check_compatible
                    from gremlin.template_catalog import user_catalog

                    template = user_catalog().get(node.get("template-id"))
                    if template is not None:
                        check_compatible(template, self._input_item)
                new_container = factory(self._input_item)
                new_container.from_xml(node, data=self._input_item, extra_data=extra_data)
                container_list.append(new_container)
        except Exception:
            for node in nodes:
                gremlin.plugin_manager.discard_pasted_conditions(node)
            syslog.exception("Unable to paste containers from the clipboard")
            return []

        if container_list:
            self._add_containers_batched(container_list, plugin_manager, replace_empty)
            self.notify_changed()

        return container_list

    def _delete_container(self):
        """call to delete all containers"""
        if not self._input_item.containers:
            # nothing to do
            return
        # do a confirmation box just in case
        message_box = QtWidgets.QMessageBox()
        message_box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        message_box.setText("This will remove the current container set and any actions.")
        message_box.setInformativeText("Are you sure?")
        message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Cancel | QtWidgets.QMessageBox.StandardButton.Ok)
        gremlin.util.centerDialog(message_box)
        result = message_box.exec()
        if result == QtWidgets.QMessageBox.StandardButton.Cancel:
            return

        self._container_model.clear()

        # update
        self.redraw()

    def _remove_container(self, container):
        """Removes an existing container from the InputItem.

        :param container the container instance to be removed
        """

        self._container_model.remove_container(container)

    def _create_description(self, layout: QtWidgets.QLayout):
        """Creates the description input for the input item."""
        self.description_layout = QtWidgets.QHBoxLayout()
        self.description_layout.addWidget(QtWidgets.QLabel("Mapping Description:"))
        self.description_field = QtWidgets.QLineEdit()
        self.description_field.setText(self._input_item.mapping_description)
        self.description_field.textChanged.connect(self._edit_description_cb)
        self.description_layout.addWidget(self.description_field)
        # self.description_field.setReadOnly(self._input_item.descriptionReadOnly)
        self.description_clear_button = Buttons.getEraserWidget(
            callback=self._delete_description_cb,
            tooltip="Reset description to default",
            width=20,
            height=20,
        )
        self.description_layout.addWidget(self.description_clear_button)

        layout.addLayout(self.description_layout)

    def _create_mapping_toolbar(self, layout: QtWidgets.QLayout):
        """Creates a drop down selection with actions that can be
        added to the current input item.
        """

        # check for an override for the inputs that can change types (such as OSC)
        input_type = self._input_item.getInputType()

        self.sync_widget = Buttons.getListSyncWidget(callback=self._sync_list)

        # action selector for the toolbar
        self.action_selector = ActionSelector(None, self._input_item)
        self.action_selector.inputItem = self._input_item
        self.action_selector.action_added.connect(self._add_action)
        self.action_selector.action_paste.connect(self._paste_action)

        # container selector for the toolbar
        self.container_selector = ContainerSelector(input_type, self._input_item.is_axis, data=self._input_item)

        self.container_selector.container_added.connect(self._add_container)
        self.container_selector.container_copy.connect(self._copy_container)
        self.container_selector.container_paste.connect(self._paste_container)

        if self._input_item.editor_only:
            self.container_selector.save_template_widget.hide()
            self.container_selector.load_template_widget.hide()
        else:
            self.container_selector.container_from_template.connect(self._open_template_catalog)
            self.container_selector.container_to_template.connect(self._save_to_template_catalog)
        self.container_selector.container_delete.connect(self._delete_container)
        self.always_execute = QtWidgets.QCheckBox("Always execute")
        self.always_execute.setToolTip("If enabled, the mapping continues to process triggers even if the profile is paused.")
        self.always_execute.setChecked(self._input_item.always_execute)
        self.always_execute.stateChanged.connect(self._always_execute_cb)

        self.collapse_all_widget = Buttons.getCollapseAllWidget(callback=self._handle_collapse_all)
        self.expand_all_widget = Buttons.getExpandAllWidget(callback=self._handle_expand_all)

        widgets = [
            self.sync_widget,
            self.action_selector,
            self.container_selector,
            self.collapse_all_widget,
            self.expand_all_widget,
            "|",
            self.always_execute,
        ]

        if self._input_item.is_action or self._input_item.getRawInputType() == InputType.OverlayButton:
            # Embedded editors have less horizontal space than a device tab.
            widgets.remove(self.container_selector)
            layout.addWidget(getHContainer(self.container_selector, widget_only=True))

        self.dropdown_widget, self.dropdown_layout = getHContainer(widgets)
        layout.addWidget(self.dropdown_widget)
        # Do not lock minimumWidth to sizeHint — that forced the right splitter
        # pane (and Stream Deck designer) to stay wide. Narrow panes H-scroll.

    def _open_template_catalog(self):
        from gremlin.ui.template_catalog import open_catalog

        open_catalog(self, self._input_item)

    def _save_to_template_catalog(self, item):
        from gremlin.ui.template_catalog import save_input_mapping

        save_input_mapping(self, item)

    def _sync_list(self):
        input_item = self._input_item
        el = gremlin.event_handler.EventListener()
        el.sync_input.emit(input_item)

    def _handle_collapse_all(self):
        """collapses all containers"""
        el = gremlin.event_handler.EventListener()
        el.collapse_all_containers.emit()

    def _handle_expand_all(self):
        """expands all containers"""
        el = gremlin.event_handler.EventListener()
        el.expand_all_containers.emit()

    def updateSelectors(self, input_type, item_data):
        self.action_selector.refresh(input_type, item_data)
        self.container_selector.refresh(input_type, item_data)

    def _create_vjoy_dropdowns(self, layout: QtWidgets.QLayout):
        """Creates the action drop down selection for vJoy devices."""
        self.action_selector_widget = QtWidgets.QWidget()
        self.action_selector_layout = QtWidgets.QHBoxLayout(self.action_selector_widget)

        self.action_selector = ActionSelector(
            input_type=gremlin.types.DeviceType.VJoy,
            input_item=self._input_item,
            data=None,
            parent=self.action_selector_widget,
        )
        self.action_selector.action_added.connect(self._add_action)
        self.action_selector.action_paste.connect(self._paste_action)
        self.action_selector_layout.addWidget(self.action_selector)
        layout.addWidget(self.action_selector_widget)

    @QtCore.Slot(str)
    def _edit_description_cb(self, text):
        """Handles changes to the description text field.

        :param text the new contents of the text field
        """
        self._input_item.description = text
        self.description_changed.emit(text)

    @QtCore.Slot()
    def _delete_description_cb(self):
        """deletes the description text.

        :param text the new contents of the text field
        """
        self._input_item.description = None
        self.description_clear.emit()

    def _always_execute_cb(self, state):
        """Handles changes to the always execute checkbox.

        :param state the new state of the checkbox
        """
        self._input_item.always_execute = self.always_execute.isChecked()

    def _valid_action_names(self):
        """Returns a list of valid actions for this InputItemWidget.

        :return list of valid action names
        """
        action_names = []
        if self._input_item.input_type == gremlin.types.DeviceType.VJoy:
            entry = gremlin.plugin_manager.ActionPlugins().repository.get("response-curve-ex", None)
            if entry is not None:
                action_names.append(entry.name)
            else:
                raise gremlin.error.GremlinError("Response curve plugin is missing")
        else:
            action_plugins = gremlin.plugin_manager.ActionPlugins()
            for entry in action_plugins.repository.values():
                if self._input_item.input_type in entry.input_types:
                    if not action_plugins.is_action_available(entry):
                        continue
                    action_names.append(entry.name)
        return sorted(action_names)

    def __eq__(self, other):
        if other is None:
            return False
        if not isinstance(other, InputItemMappingWidget):
            return False
        if hasattr(self, "item_data") and not hasattr(other, "item_data"):
            return False
        if self._input_item and other._input_item:
            return self._input_item.callbackKey() == other._input_item.callbackKey()

        if self._input_item and other._input_item:
            return self._input_item == other._input_item
        return False


@SingletonDecorator
class ConditionHelper:
    """helper class to manipulate conditions"""

    _clipboard_tags: ClassVar[dict[EncoderType, str]] = {
        EncoderType.Condition: "condition",
        EncoderType.ActivationCondition: "activation-condition",
    }

    @classmethod
    def get_paste_widget(cls, callback):
        button = Buttons.getPasteWidget("Paste Condition", callback=callback)
        clipboard = Clipboard()

        def update_button(current_clipboard):
            if Shiboken.isValid(button):
                data = current_clipboard.data
                button.setEnabled(isinstance(data, ObjectEncoder) and data.encoder_type in cls._clipboard_tags)

        def clipboard_changed(current_clipboard):
            gremlin.util.InvokeUiMethod(update_button, current_clipboard)

        clipboard.clipboard_changed.connect(clipboard_changed)
        button.destroyed.connect(lambda: clipboard.clipboard_changed.disconnect(clipboard_changed))
        update_button(clipboard)
        if not clipboard.enabled:
            # Action editors can be built while clipboard access is suspended.
            QtCore.QTimer.singleShot(0, button, lambda: update_button(clipboard))
        return button

    def __init__(self):
        el = gremlin.event_handler.EventListener()
        el.paste_condition.connect(self.paste_condition)
        el.copy_condition.connect(self.copy_condition)

    @QtCore.Slot(object, object)
    def paste_condition(self, container, oc, activation=None):
        """pastes a condition to a container

        :param container: the container object receiving the condition
        :param oc: object encoder data to paste

        """
        from gremlin.clipboard import ObjectEncoder

        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self.paste_condition, container, oc, activation)
            return
        if isinstance(container, ConditionModel):
            container = getattr(container, "target", container.container)
        if not isinstance(container, (AbstractContainer, AbstractAction)):
            syslog.warning("Unable to paste conditions: invalid destination %s", type(container).__name__)
            return False
        input_item = container.input_item
        if input_item is None or not isinstance(oc, ObjectEncoder):
            return False
        expected_tag = self._clipboard_tags.get(oc.encoder_type)
        if expected_tag is None:
            return False

        try:
            node = gremlin.plugin_manager.clone_xml_for_paste(oc.data)
            if node.tag != expected_tag:
                raise ValueError(f"Expected {expected_tag}, found {node.tag}")
            destination = activation or container.activation_condition or BaseActivationCondition(container, ActivationRule.All)
            nodes = [node] if expected_tag == "condition" else node.findall("condition")
            conditions = []
            for condition_node in nodes:
                condition_type = safe_read(condition_node, "condition-type", str, "").casefold()
                factory = destination.condition_lookup.get(condition_type)
                if factory is None:
                    raise ValueError(f"Unknown condition type: {condition_type}")
                condition = factory(target=container)
                condition.from_xml(condition_node, (input_item, container))
                condition.target = container
                conditions.append(condition)
        except Exception:
            syslog.exception("Unable to paste conditions from the clipboard")
            return False

        if not conditions:
            return False
        if activation is None:
            container.activation_condition = destination
        model = destination.conditions
        tracker = None if getattr(model, "draft", False) else ConditionTracker()
        model.pushSuspend()
        try:
            for condition in conditions:
                model.add(condition)
                if tracker is not None:
                    tracker.registerCondition(ConditionTrackerData(input_item.profile_mode, input_item, container, condition, destination.rule))
        finally:
            model.popSuspend()
        if tracker is not None:
            self.update_condition_ui(container.get_container() if isinstance(container, AbstractAction) else container)
        return True

    def update_condition_ui(self, container):
        """asks the container UI to update"""

        el = gremlin.event_handler.EventListener()
        el.condition_changed.emit(container)

    @QtCore.Slot(object)
    def copy_condition(self, condition):
        """copies a condition or activation condition to the clipboard"""
        from gremlin.clipboard import Clipboard, EncoderType, ObjectEncoder

        clipboard = Clipboard()
        if isinstance(condition, ConditionModel):
            target = getattr(condition, "target", condition.container)
            condition = target.activation_condition if target is not None else None
        if isinstance(condition, BaseActivationCondition):
            node = condition.to_xml()
            xml = lxml.etree.tostring(node)
            encoded = ObjectEncoder(condition, xml, "activation-condition", EncoderType.ActivationCondition)
            clipboard.data = encoded
            syslog.info("activation condition copied to clipboard")
        elif isinstance(condition, (BaseAbstractCondition, AbstractCondition)):
            # regular condition
            node = condition.to_xml()
            xml = lxml.etree.tostring(node)
            encoded = ObjectEncoder(condition, xml, "condition", EncoderType.Condition)
            clipboard.data = encoded
            syslog.info("condition copied to clipboard")
        else:
            syslog.warning("Unable to copy data - unsupported condition type")


_condition_helper = ConditionHelper()


class AbstractConditionWidget(QtWidgets.QGroupBox):
    """Abstract class for condition ui widgets."""

    # Signal emitted when a condition is deleted
    # deleted = Signal(base_classes.AbstractCondition)
    deleted = Signal(object)

    def __init__(
        self, condition: AbstractCondition | BaseAbstractCondition, remove_callback: Callable | None = None, extra_data: dict | None = None, parent=None
    ):
        """Creates a new widget.

        :param condition_data the data to be represented by the widget
        :param parent the parent of this widget
        """
        super().__init__(parent)
        assert condition is not None, "Condition cannot be None"
        assert isinstance(condition, (AbstractCondition, BaseAbstractCondition)), "Condition must be an instance of AbstractCondition or BaseAbstractCondition"
        self.condition = condition
        self.main_layout = QtWidgets.QVBoxLayout(self)

        # attached input item for the condition - this is the trigger input item
        self.attached_input_item = extra_data.get("input_item") if extra_data else None
        self._condition_activation = extra_data.get("activation") if extra_data else None
        self._remove_callback = remove_callback

        self._create(extra_data)

        self._create_ui(extra_data)

    def _create(self, extra_data: dict | None = None):
        """Creates the configuration UI for this widget."""

    def _create_ui(self, extra_data: dict | None = None):
        """Creates the configuration UI for this widget."""

    @QtCore.Slot()
    def _copy_condition(self):
        helper = ConditionHelper()
        helper.copy_condition(self.condition)

    @QtCore.Slot()
    def _paste_condition(self):
        clipboard = gremlin.clipboard.Clipboard()
        helper = ConditionHelper()
        helper.paste_condition(self.condition.target, clipboard.data, getattr(self, "_condition_activation", None))

    def handle_remove(self):
        if self._remove_callback:
            self._remove_callback(self.condition)
        else:
            self.deleted.emit(self.condition)


class ModuleConditionPicker(QDataComboBox):
    """Refresh available providers whenever the dropdown is opened."""

    def __init__(self, condition, parent=None):
        super().__init__(parent=parent)
        self.condition = condition
        self.refresh()
        self.currentIndexChanged.connect(self._selection_changed)

    def refresh(self):
        selected_id = self.condition.module_condition_id
        entries = available_module_conditions(gremlin.shared_state.current_profile)
        counts = collections.Counter(entry.name for entry in entries)
        with QtCore.QSignalBlocker(self):
            self.clear()
            self.addItem("Select a module condition", "")
            for entry in entries:
                label = f"{entry.name} ({entry.id})" if counts[entry.name] > 1 else entry.name
                self.addItem(label, entry.id)
                description = f"{entry.description}\n{entry.id}" if entry.description else entry.id
                self.setItemData(self.count() - 1, description, Qt.ItemDataRole.ToolTipRole)
            index = self.findData(selected_id)
            if index == -1:
                self.addItem(f"Unavailable ({selected_id})", selected_id)
                index = self.count() - 1
            self.setCurrentIndex(index)
        self._selection_changed()

    def showPopup(self):
        self.refresh()
        super().showPopup()

    def _selection_changed(self):
        self.condition.module_condition_id = self.currentData()
        self.setToolTip(self.itemData(self.currentIndex(), Qt.ItemDataRole.ToolTipRole) or "")


class ModuleInputPicker(QDataComboBox):
    """Refresh schema-dependent inputs even while the editor stays open."""

    opening = Signal()

    def showPopup(self):
        self.opening.emit()
        super().showPopup()


class ModuleConditionWidget(AbstractConditionWidget):
    """Select a registered module predicate and the result required to pass."""

    def _create_ui(self, extra_data=None):
        self.setTitle("Module Condition")
        delete = Buttons.getDeleteWidget(callback=self.handle_remove, tooltip="Delete condition")
        self.main_layout.addWidget(getHContainer(delete, left_stretch=True, widget_only=True))
        form = QtWidgets.QFormLayout()
        self.main_layout.addLayout(form)
        picker = ModuleConditionPicker(self.condition, self)
        condition = self.condition
        inputs = ModuleInputPicker()
        comparison = QDataComboBox()
        lower = QtWidgets.QDoubleSpinBox()
        upper = QtWidgets.QDoubleSpinBox()
        for spin, value in ((lower, condition.minimum), (upper, condition.maximum)):
            spin.setDecimals(10)
            spin.setRange(-1e100, 1e100)
            spin.setValue(value)
        form.addRow("Condition", picker)
        form.addRow("Input", inputs)
        form.addRow("Test", comparison)
        form.addRow("Value", lower)
        form.addRow("Maximum", upper)

        def update_test():
            condition.comparison = comparison.currentData()
            numeric = condition.comparison in condition.tests
            ranged = condition.comparison in condition.ranges
            form.labelForField(lower).setText("Minimum" if ranged else "Value")
            form.setRowVisible(lower, numeric)
            form.setRowVisible(upper, ranged)

        def update_input():
            condition.input_key = inputs.currentData() or ""
            entry = get_module_condition(condition.module_condition_id, gremlin.shared_state.current_profile)
            item = entry.inputs().get(condition.input_key) if entry and entry.inputs else None
            numeric = item.numeric if item else condition.comparison in condition.tests and bool(condition.input_key)
            tests = condition.tests if numeric else {"true": "Is true", "false": "Is false"}
            with QtCore.QSignalBlocker(comparison):
                comparison.clear()
                for key, label in tests.items():
                    comparison.addItem(label, key)
                comparison.setCurrentIndex(max(0, comparison.findData(condition.comparison)))
            update_test()

        def update_provider(reset=False):
            if reset:
                condition.input_key = ""
            entry = get_module_condition(condition.module_condition_id, gremlin.shared_state.current_profile)
            catalog = entry.inputs() if entry and entry.inputs else {}
            with QtCore.QSignalBlocker(inputs):
                inputs.clear()
                inputs.addItem("Select an input", "")
                for key, item in sorted(catalog.items(), key=lambda pair: pair[1].label.casefold()):
                    inputs.addItem(item.label, key)
                    inputs.setItemData(inputs.count() - 1, key, Qt.ItemDataRole.ToolTipRole)
                index = inputs.findData(condition.input_key)
                if index == -1:
                    inputs.addItem(f"Unavailable ({condition.input_key})", condition.input_key)
                    index = inputs.count() - 1
                inputs.setCurrentIndex(index)
            form.setRowVisible(inputs, bool(catalog or condition.input_key))
            update_input()

        picker.currentIndexChanged.connect(lambda: update_provider(True))
        inputs.opening.connect(update_provider)
        inputs.currentIndexChanged.connect(update_input)
        comparison.currentIndexChanged.connect(update_test)
        lower.valueChanged.connect(lambda value: setattr(condition, "minimum", value))
        upper.valueChanged.connect(lambda value: setattr(condition, "maximum", value))
        update_provider()


class TelemetryConditionWidget(AbstractConditionWidget):
    """Configure the source, address, and comparison for a message condition."""

    def _create_ui(self, extra_data=None):
        from gremlin.osc_triggers import MESSAGE_CONDITIONS, RANGE_CONDITIONS
        from gremlin.telemetry.picker import TelemetryCommandPicker

        self.setTitle("Telemetry Condition")
        condition = self.condition
        delete = Buttons.getDeleteWidget(callback=self.handle_remove, tooltip="Delete condition")
        self.main_layout.addWidget(getHContainer(delete, left_stretch=True, widget_only=True))
        form = QtWidgets.QFormLayout()
        self.main_layout.addLayout(form)
        source = QDataComboBox(source=[("GEX telemetry", "telemetry"), ("Incoming OSC", "osc")], value=condition.source)
        address = QtWidgets.QLineEdit(condition.address)
        address.setPlaceholderText("/panel/control")
        picker = TelemetryCommandPicker(condition.address if condition.source == "telemetry" else "")
        comparison = QDataComboBox(source=[(label, key) for key, label in MESSAGE_CONDITIONS], value=condition.comparison)
        argument = QtWidgets.QSpinBox()
        argument.setRange(1, 256)
        argument.setValue(condition.parameter + 1)
        bounds = QtWidgets.QWidget()
        warning = QtWidgets.QLabel("Choose an address and enter a valid argument or range.")
        warning.setWordWrap(True)
        row = QtWidgets.QHBoxLayout(bounds)
        row.setContentsMargins(0, 0, 0, 0)
        minimum, maximum = QtWidgets.QDoubleSpinBox(), QtWidgets.QDoubleSpinBox()
        for spin, key, label in ((minimum, "minimum", "Minimum"), (maximum, "maximum", "Maximum")):
            spin.setRange(-1e15, 1e15)
            spin.setDecimals(8)
            spin.setKeyboardTracking(False)
            spin.setValue(getattr(condition, key))
            spin.setAccessibleName(label)
            spin.setToolTip(label)
            row.addWidget(spin)
        form.addRow("Source", source)
        form.addRow("OSC address", address)
        form.addRow(picker)
        form.addRow("Test", comparison)
        form.addRow("Argument", argument)
        form.addRow("Minimum and maximum", bounds)
        form.addRow(warning)

        def refresh():
            is_osc = source.currentData() == "osc"
            form.setRowVisible(address, is_osc)
            form.setRowVisible(picker, not is_osc)
            form.setRowVisible(argument, comparison.currentData() != "received")
            form.setRowVisible(bounds, comparison.currentData() in RANGE_CONDITIONS)
            form.setRowVisible(warning, not condition.is_valid())

        def update():
            condition.source = source.currentData()
            condition.address = address.text().strip() if condition.source == "osc" else picker.address
            condition.comparison = comparison.currentData()
            condition.parameter = argument.value() - 1
            condition.minimum, condition.maximum = minimum.value(), maximum.value()
            gremlin.event_handler.EventListener().profile_mappings_changed.emit()
            refresh()

        source.currentIndexChanged.connect(update)
        address.textChanged.connect(update)
        picker.selection_changed.connect(update)
        comparison.currentIndexChanged.connect(update)
        argument.valueChanged.connect(update)
        for spin in (minimum, maximum):
            spin.valueChanged.connect(update)
        refresh()


class ModeConditionWidget(AbstractConditionWidget):
    """mode condition UI"""

    def __init__(
        self, condition: AbstractCondition | BaseAbstractCondition, remove_callback: Callable | None = None, extra_data: dict | None = None, parent=None
    ):

        super().__init__(condition, remove_callback=remove_callback, extra_data=extra_data, parent=parent)
        self.setTitle("Mode Condition")

    def _create_ui(self, extra_data: dict | None = None):
        if not Shiboken.isValid(self):
            return

        self.delete_button_widget = Buttons.getDeleteWidget(
            callback=self.handle_remove,
            tooltip="Delete condition",
        )
        widget = getHContainer(self.delete_button_widget, left_stretch=True, widget_only=True)
        self.main_layout.addWidget(widget)

        self.mode_selector = QModeSelector()
        if not self.condition.mode:
            self.condition.mode = gremlin.shared_state.edit_mode
        self.mode_selector.setMode(self.condition.mode)

        self.mode_selector.modeChanged.connect(self._handle_mode_changed)

        self.comparison_dropdown = QDataComboBox()
        self.comparison_dropdown.addItem("Equal", "equal")
        self.comparison_dropdown.addItem("Not Equal", "not_equal")
        self.comparison_dropdown.setWidthToContent()
        if self.condition.comparison:
            index = self.comparison_dropdown.findData(self.condition.comparison)
            if index != -1:
                self.comparison_dropdown.setCurrentIndex(index)

        # if self.condition.comparison: self.comparison_dropdown.setCurrentText(self.condition.comparison.capitalize())
        self.comparison_dropdown.currentIndexChanged.connect(self._comparison_changed_cb)

        self.key_label = QtWidgets.QLabel("")

        self.ignore_release_widget = QtWidgets.QCheckBox("Apply condition on press only")
        self.ignore_release_widget.setToolTip(
            "When enabled, the condition will only apply to a press (on) event and always succeed on a release (off) event.\nThis option only has meaning on press events."
        )
        self.ignore_release_widget.setChecked(self.condition.ignore_release)
        self.ignore_release_widget.clicked.connect(self._ignore_release_cb)

        widgets = [
            "Activate if current mode is",
            self.comparison_dropdown,
            "to",
            self.mode_selector,
            self.ignore_release_widget,
        ]

        widget = getHContainer(widgets, widget_only=True)
        self.main_layout.addWidget(widget)

        self.description_widget = QtWidgets.QLabel()
        widget = getHContainer(["Description:", self.description_widget], widget_only=True)
        self.main_layout.addWidget(widget)

    def _handle_mode_changed(self, mode):
        self.condition.mode = mode

    @QtCore.Slot(bool)
    def _ignore_release_cb(self, checked: bool):
        self.condition.ignore_release = checked

    def setDescription(self, value):
        self.description_widget.setText(value if value else "n/a")

    @QtCore.Slot(str)
    def _comparison_changed_cb(self, text):
        """update comparison"""
        self.condition.comparison = self.comparison_dropdown.currentData()


class VJoyConditionWidget(AbstractConditionWidget):
    """Widget allowing the configuration of a virtual device condition."""

    def __init__(
        self, condition: AbstractCondition | BaseAbstractCondition, remove_callback: Callable | None = None, extra_data: dict | None = None, parent=None
    ):

        self.input_event = None
        super().__init__(condition, remove_callback=remove_callback, extra_data=extra_data, parent=parent)
        self.setTitle("Virtual Condition")

    def _create_ui(self, extra_data: dict | None = None):
        """Creates the configuration UI for this widget."""
        if not Shiboken.isValid(self):
            return
        clear_layout(self.main_layout)

        self.grid_widget = QtWidgets.QWidget()
        self.grid_layout = QtWidgets.QGridLayout(self.grid_widget)

        self.vjoy_selector = VJoySelector(
            self._modify_vjoy,
            [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat],
            include_disconnected=True,
        )
        handling = gremlin.joystick_handling
        key = self.condition.vjoy_id
        device = handling.get_virtual_device(key)
        if device is None:
            target = handling.get_output_target(key)
            device = target.device if target is not None else None
        if device is not None:
            key = device.device_guid
        self.vjoy_selector.set_selection(self.condition.input_type, key, self.condition.input_id)

        self.copy_widget = Buttons.getCopyWidget("Copy Condition", callback=self._copy_condition)
        self.paste_widget = ConditionHelper().get_paste_widget(self._paste_condition)

        self.record_button_widget = Buttons.getEditWidget(label="Listen", callback=self._request_user_input)
        self.delete_button_widget = Buttons.getDeleteWidget(
            callback=self.handle_remove,
            tooltip="Delete condition",
        )

        widget = getHContainer(
            [
                self.copy_widget,
                self.paste_widget,
                self.record_button_widget,
                self.delete_button_widget,
            ],
            widget_only=True,
        )

        self.ui_container_widget = QtWidgets.QWidget()
        self.ui_container_layout = QtWidgets.QGridLayout(self.ui_container_widget)

        label = QtWidgets.QLabel("Activate if:")
        label.setStyleSheet("background: none")

        is_trigger = True
        if self.condition.input_type == InputType.JoystickAxis:
            is_trigger = False  # does not have a release mode
            self._axis_ui()
        elif self.condition.input_type == InputType.JoystickButton:
            self._button_ui()
        elif self.condition.input_type == InputType.JoystickHat:
            self._hat_ui()

        self.grid_layout.addWidget(self.vjoy_selector, 0, 0)
        self.grid_layout.addWidget(QtWidgets.QWidget(), 0, 2)
        self.grid_layout.addWidget(widget, 0, 3)
        self.grid_layout.setColumnStretch(2, 2)

        if is_trigger:
            self.ignore_release_widget = QtWidgets.QCheckBox("Apply condition on press only")
            self.ignore_release_widget.setToolTip(
                "When enabled, the condition will only apply to a press (on) event and always succeed on a release (off) event.\nThis option only has meaning on press events."
            )
            self.ignore_release_widget.setChecked(self.condition.ignore_release)
            self.ignore_release_widget.clicked.connect(self._ignore_release_cb)

        self.main_layout.addWidget(label)
        self.main_layout.addWidget(self.grid_widget)
        self.main_layout.addWidget(self.ui_container_widget)

        if is_trigger:
            self.main_layout.addWidget(self.ignore_release_widget)

        input_type = self.condition.input_type
        match input_type:
            case InputType.JoystickAxis:
                self._axis_ui()
            case InputType.JoystickButton:
                self._button_ui()
            case InputType.JoystickHat:
                self._hat_ui()

    @QtCore.Slot(bool)
    def _ignore_release_cb(self, checked: bool):
        self.condition.ignore_release = checked

    @QtCore.Slot()
    def _request_user_input(self):
        self.input_dialog = InputListenerWidget(
            [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat],
            return_kb_event=False,
            multi_keys=False,
            filter_func=self._filter_input,
        )
        self.input_dialog.item_selected.connect(self._input_pressed_cb)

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

    def _filter_input(self, event) -> bool:
        # only accept virtual events
        return event.is_virtual

    def _input_pressed_cb(self, event):
        """Processes input events to update the UI and model.

        :param event the input event to process
        """
        device = gremlin.joystick_handling.getDevice(event.device_guid)
        if device is None or not device.is_virtual:
            return
        self.condition.vjoy_id = gremlin.joystick_handling.virtual_device_key(device)
        self.condition.device_guid = event.device_guid
        self.condition.input_type = event.event_type
        self.condition.input_id = event.identifier
        gremlin.event_handler.EventListener().profile_mappings_changed.emit()

        if event.event_type == InputType.JoystickAxis:
            self.condition.comparison = "inside"
        elif event.event_type == InputType.JoystickButton:
            self.condition.comparison = "pressed"
        elif event.event_type == InputType.JoystickHat:
            self.condition.comparison = gremlin.util.hat_tuple_to_direction(event.value)
        self._create_ui()

    def _axis_ui(self):
        """Creates the UI needed to configure an axis based condition."""
        self.lower_widget = QFloatLineEdit()
        self.lower_widget.setMinimum(-1.0)
        self.lower_widget.setMaximum(1.0)

        self.lower_widget.setValue(self.condition.range[0])
        self.lower_widget.valueChanged.connect(self._range_lower_changed_cb)
        self.upper_widget = QFloatLineEdit()
        self.upper_widget.setMinimum(-1.0)
        self.upper_widget.setMaximum(1.0)

        self.upper_widget.setValue(self.condition.range[1])
        self.upper_widget.valueChanged.connect(self._range_upper_changed_cb)

        self.comparison_widget = QDataComboBox()
        self.comparison_widget.addItem("Inside")
        self.comparison_widget.addItem("Outside")
        if self.condition.comparison not in ("inside", "outside"):
            self.condition.comparison = "inside"
        self.comparison_widget.setCurrentText(self.condition.comparison.capitalize())
        self.comparison_widget.currentTextChanged.connect(self._comparison_changed_cb)

        range_layout = QtWidgets.QHBoxLayout()
        range_layout.addWidget(self.comparison_widget)
        range_layout.addWidget(self.lower_widget)
        range_layout.addWidget(QtWidgets.QLabel("and"))
        range_layout.addWidget(self.upper_widget)
        range_layout.addStretch()

        input_label = QtWidgets.QLabel(f"<b>{self.condition.device_name} Axis {self.condition.input_id:d}</b>")
        input_label.setWordWrap(True)

        layout = QtWidgets.QHBoxLayout()
        layout.addWidget(input_label)
        layout.addWidget(QtWidgets.QLabel("is"))
        layout.addLayout(range_layout)
        layout.addStretch()
        self.ui_container_layout.addLayout(layout, 0, 1)

    def _button_ui(self):
        """Creates the UI needed to configure a button based condition."""
        self.comparison_widget = QDataComboBox()
        self.comparison_widget.addItem("Pressed")
        self.comparison_widget.addItem("Released")
        self.comparison_widget.setWidthToContent()
        self.comparison_widget.setWidthToContent()
        if self.condition.comparison not in ("pressed", "released"):
            self.condition.comparison = "pressed"
        self.comparison_widget.setCurrentText(self.condition.comparison.capitalize())
        self.comparison_widget.currentTextChanged.connect(self._comparison_changed_cb)

        layout = QtWidgets.QHBoxLayout()
        layout.addWidget(QtWidgets.QLabel(f"<b>{self.condition.device_name} Button {self.condition.input_id:d}</b>"))
        layout.addWidget(QtWidgets.QLabel("is"))
        layout.addWidget(self.comparison_widget)
        layout.addStretch()

        self.ui_container_layout.addLayout(layout, 0, 1)

    def _hat_ui(self):
        """Creates the UI needed to configure a hat based condition."""
        directions = [
            "Center",
            "North",
            "North East",
            "East",
            "South East",
            "South",
            "South West",
            "West",
            "North West",
        ]
        self.comparison_widget = QHatSelectorComboBox()
        if not self.condition.comparison or self.condition.comparison.capitalize() not in directions:
            self.condition.comparison = "center"
        self.comparison_widget.setValue(self.condition.comparison)
        self.comparison_widget.valueChanged.connect(self._comparison_changed_cb)

        layout = QtWidgets.QHBoxLayout()

        layout.addWidget(QtWidgets.QLabel(f"<b>{self.condition.device_name} Hat {self.condition.input_id:d}</b>"))
        layout.addWidget(QtWidgets.QLabel("is"))
        layout.addWidget(self.comparison_widget)
        layout.addStretch()

        self.ui_container_layout.addLayout(layout, 0, 1)

    def _modify_vjoy(self, data):
        if not data or data.get("device_id") is None or data.get("input_id") is None:
            return
        # fix: 5/29/24 EMCS don't override prior value if already a valid value to prevent a condition reset
        self.condition.vjoy_id = data["device_id"]
        self.condition.input_type = data["input_type"]
        self.condition.input_id = data["input_id"]
        gremlin.event_handler.EventListener().profile_mappings_changed.emit()

        if data["input_type"] == InputType.JoystickAxis:
            if self.condition.comparison not in ("inside", "outside"):
                self.condition.comparison = "inside"
        elif data["input_type"] == InputType.JoystickButton:
            if self.condition.comparison not in ("pressed", "released"):
                self.condition.comparison = "pressed"
        elif data["input_type"] == InputType.JoystickHat:
            directions = (
                "center",
                "north",
                "north-east",
                "east",
                "south-east",
                "south",
                "south-west",
                "west",
                "north-west",
            )
            if self.condition.comparison not in directions:
                self.condition.comparison = "center"
        self._create_ui()

    def _range_lower_changed_cb(self, value):
        """Updates the lower part of an axis range.

        :param value the new value
        """
        self.condition.range[0] = value

    def _range_upper_changed_cb(self, value):
        """Updates the upper part of an axis range.

        :param value the new value
        """
        self.condition.range[1] = value

    def _comparison_changed_cb(self, data):
        """Updates the comparison operation to use.

        :param text the new comparison operation name
        """
        if self.condition.input_type == InputType.JoystickButton:
            self.condition.comparison = data.casefold()
        elif self.condition.input_type == InputType.JoystickHat:
            self.condition.comparison = gremlin.types.HatDirection.to_string(data)
        elif self.condition.input_type == InputType.JoystickAxis:
            self.condition.comparison = data.casefold()
        else:
            syslog.warning(f"Invalid input type encountered: {self.condition.input_type}")


class InputActionConditionWidget(AbstractConditionWidget):
    """Creates the UI needed to configure an input action based condition."""

    def __init__(
        self, condition: AbstractCondition | BaseAbstractCondition, remove_callback: Callable | None = None, extra_data: dict | None = None, parent=None
    ):
        self.input_event = None
        super().__init__(condition, remove_callback=remove_callback, extra_data=extra_data, parent=parent)
        self.setTitle("Action Condition")

    def _create_ui(self, extra_data: dict | None = None):
        """Creates the configuration UI for this widget."""
        if not Shiboken.isValid(self):
            return
        clear_layout(self.main_layout)
        self.grid_widget = QtWidgets.QWidget()
        self.grid_layout = QtWidgets.QGridLayout(self.grid_widget)

        self.copy_widget = Buttons.getCopyWidget("Copy Condition", callback=self._copy_condition)
        self.paste_widget = ConditionHelper().get_paste_widget(self._paste_condition)

        self.state_dropdown = QDataComboBox()
        self.state_dropdown.addItem("Pressed")
        self.state_dropdown.addItem("Released")
        self.state_dropdown.setWidthToContent()
        if self.condition.comparison:
            self.state_dropdown.setCurrentText(self.condition.comparison.capitalize())
        else:
            self.condition.comparison = "pressed"
        self.state_dropdown.currentTextChanged.connect(self._state_selection_changed)

        self.delete_button_widget = Buttons.getDeleteWidget(
            callback=self.handle_remove,
            tooltip="Delete Condition",
        )
        widgets = getHContainer(
            [
                self.copy_widget,
                self.paste_widget,
                self.delete_button_widget,
            ],
            widget_only=True,
        )

        self.grid_layout.addWidget(QtWidgets.QLabel("Activate when"), 0, 0)
        self.grid_layout.addWidget(QtWidgets.QLabel("<b>this input</b>"), 0, 1)
        self.grid_layout.addWidget(QtWidgets.QLabel("is"), 0, 2)
        self.grid_layout.addWidget(self.state_dropdown, 0, 3, alignment=QtCore.Qt.AlignLeft)

        self.grid_layout.addWidget(QtWidgets.QWidget(), 0, 4)
        self.grid_layout.addWidget(widgets, 0, 6)
        self.grid_layout.setColumnStretch(4, 2)
        self.main_layout.addWidget(self.grid_widget)

    def _state_selection_changed(self, label):
        """Updates the activation state of the condition.

        :param label the new activation state
        """
        self.condition.comparison = label.lower()


class ConditionView(AbstractView):
    """Widget visualizing a condition model instance."""

    # Mapping between data and ui classes

    # Mapping between application rule label and enumeration
    rules_map: ClassVar[dict[str | ActivationRule, str | ActivationRule]] = {
        "All": ActivationRule.All,
        "Any": ActivationRule.Any,
        ActivationRule.All: "All",
        ActivationRule.Any: "Any",
    }

    def __init__(self, container: AbstractContainer | AbstractAction, title: str = "Conditions", parent=None, *, exclude=(), show_rule=True, activation=None):
        """Creates a new instance.

        :param parent the parent of this widget
        """
        from gremlin.ui.joystick_device import BaseJoystickCondition, JoystickConditionWidget
        from gremlin.ui.keyboard_device import BaseKeyboardCondition, KeyboardConditionWidget
        from gremlin.ui.state_device import BaseStateCondition, StateConditionWidget

        assert isinstance(container, AbstractContainer | AbstractAction), "invalid container"
        self._activation = activation
        super().__init__(model=activation.conditions if activation is not None else container.conditions, parent=parent)

        self.condition_map = {
            "Keyboard": [BaseKeyboardCondition, KeyboardConditionWidget],
            "Joystick": [BaseJoystickCondition, JoystickConditionWidget],
            "Virtual": [BaseVJoyCondition, VJoyConditionWidget],
            "Action": [BaseInputActionCondition, InputActionConditionWidget],
            "State": [BaseStateCondition, StateConditionWidget],
            "Mode": [BaseModeCondition, ModeConditionWidget],
            "Telemetry": [BaseTelemetryCondition, TelemetryConditionWidget],
            "Module": [BaseModuleCondition, ModuleConditionWidget],
        }

        for name in exclude:
            self.condition_map.pop(name, None)

        self._container = container
        self._input_item = container.input_item
        self._draw_once = False
        self._hash_key = None  # last model hash to determine if a redraw is necessary

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self._title = title
        colors = Color()
        template_header = getattr(container, "catalog_only", False) or getattr(self._input_item, "editor_only", False)
        self.title_widget = QStepTile(
            title,
            font_size=12,
            background_color=colors.templateHeaderBackgroundColor() if template_header else None,
            foreground_color=colors.templateHeaderTextColor() if template_header else None,
        )
        self.main_layout.addWidget(self.title_widget)

        self.controls_layout = QtWidgets.QHBoxLayout()
        self.controls_layout.setSpacing(8)
        self.conditions_layout = QtWidgets.QVBoxLayout()

        self.main_layout.addLayout(self.controls_layout)
        self.main_layout.addLayout(self.conditions_layout)

        # Condition truth rules
        self.rule_selector = QDataComboBox()
        self.rule_selector.addItem("All")
        self.rule_selector.addItem("Any")
        activation = self._activation if self._activation is not None else container.activation_condition
        if activation is not None:
            self.model.rule = activation.rule
            self.rule_selector.setCurrentText(self.rules_map[activation.rule])
        self.rule_selector.currentTextChanged.connect(self._rule_changed_cb)
        if show_rule:
            self.controls_layout.addWidget(QtWidgets.QLabel("Requires"))
            self.controls_layout.addWidget(self.rule_selector)
            self.controls_layout.addWidget(QtWidgets.QLabel("condition(s):"))
        else:
            self.rule_selector.setParent(self)
            self.rule_selector.hide()

        self.controls_layout.addStretch()

        # Condition selector
        config = gremlin.config.Configuration()
        last_selector = config.condition_selector
        if last_selector in ("vJoy Condition", "Virtual Device Condition"):
            last_selector = "Virtual Condition"
        items = [f"{name} Condition" for name in self.condition_map]
        self.condition_selector = QDataComboBox(source=items, value=last_selector, callback=self._handle_condition_selector_changed)

        self.condition_add_button = Buttons.getAddWidget(tooltip="Adds a condition", callback=self._add_condition)

        self.controls_layout.addWidget(self.condition_selector)
        self.controls_layout.addWidget(self.condition_add_button)

        self.help_button = Buttons.getHelpWidget(callback=self._show_hint)
        self.controls_layout.addWidget(self.help_button)

        copy_widget = Buttons.getCopyWidget(callback=self._copy_condition)
        paste_widget = ConditionHelper().get_paste_widget(self._paste_condition)

        self.controls_layout.addWidget(copy_widget)
        self.controls_layout.addWidget(paste_widget)

        self.model.addCallback(self._handle_model_changed)

        self._update_count_ui()

    def _handle_model_changed(self, data, force: bool):
        """called when the model changes"""
        if self._model_callback_cleaned:
            return
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._handle_model_changed, data, force)
            return
        if not Shiboken.isValid(self) or self._model is None:
            return
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"ConditionView: model changed: force: [{force}]  items: {len(self.model)}")
        self.redraw()

    def onItemChanged(self, model, index: int, new_item, old_item, operation):
        """update the count whenever the model changes"""
        super().onItemChanged(model, index, new_item, old_item, operation)
        gremlin.util.InvokeUiMethod(self._update_count_ui)

    def _update_count_ui(self):
        if self._model_callback_cleaned or not Shiboken.isValid(self):
            return
        if self._model is None or not Shiboken.isValid(self.title_widget):
            return
        count = len(self.model)
        self.title_widget.setText(f"{self._title} ({count if count > 0 else 'None'})")

    def setTitle(self, title):
        self._title = title
        self._update_count_ui()

    @property
    def input_item(self) -> InputItem:
        return self._container.input_item if self._container else None

    def setContainer(self, container):
        """sets the container"""
        self.model.setContainer(container)
        self._container = container

    @QtCore.Slot()
    def _copy_condition(self):
        helper = ConditionHelper()
        helper.copy_condition(getattr(self, "_activation", None) or self._container.activation_condition)

    @QtCore.Slot()
    def _paste_condition(self):
        clipboard = gremlin.clipboard.Clipboard()
        helper = ConditionHelper()
        helper.paste_condition(self._container, clipboard.data, getattr(self, "_activation", None))

    @QtCore.Slot()
    def _handle_condition_selector_changed(self, data):
        config = gremlin.config.Configuration()
        config.condition_selector = self.condition_selector.currentText()

    def _create_ui(self, extra_data: dict | None = None):
        """recreates the UI based on the model"""
        if self._model_callback_cleaned or not Shiboken.isValid(self):
            return
        if self._model is None or not Shiboken.isValid(self.conditions_layout):
            return

        gremlin.util.clear_layout(self.conditions_layout)

        # create a widget for each condition
        lookup = {}
        for entry in self.condition_map.values():
            lookup[entry[0]] = entry[1]

        condition: AbstractCondition
        extra_data = {"input_item": self.input_item, "container": self._container, "activation": getattr(self, "_activation", None)}
        for condition in self.model:
            condition_widget = lookup[type(condition)](condition, remove_callback=self._handle_remove, extra_data=extra_data)
            self.conditions_layout.addWidget(condition_widget)

        self._update_count_ui()

    def _handle_remove(self, condition):
        self.model.remove(condition)
        self.redraw()

    def redraw(self, force=False):
        # assert inspect.stack()[1].function == "_fireChanged","redraw should only be called due to a model trigger"
        gremlin.util.InvokeUiMethod(self._redraw_ui, force)  # ensure on UI thread

    def _redraw_ui(self, force=False):
        """Redraws the entire view.  must be on UI thread"""

        gremlin.util.assert_ui_thread()
        if self._model_callback_cleaned or not Shiboken.isValid(self) or self._model is None:
            return

        hash_key = self._model.hashKey()
        changed = hash_key != self._hash_key or self._model.modelChanged

        # syslog.info("condition view: redraw")
        if force or not self._draw_once or changed:
            # only update the UI on model change
            self._hash_key = hash_key
            self._create_ui()
            self._draw_once = True  # indicate drawn

    def _add_condition(self):
        """Adds a condition to the view's model."""
        data_type = self.condition_map[self.condition_selector.currentText().split()[0]][0]
        extra_data = {"input_item": self.input_item}
        condition = data_type(extra_data, target=self._container)
        syslog.info(f"adding condition to model: {self.model.id}")
        self._model.add(condition)
        self.redraw()

    def _rule_changed_cb(self, text):
        """Updates the rule of the model.

        :param text the new rule value
        """
        self._model.rule = ConditionView.rules_map[text]
        activation = self._activation if self._activation is not None else self._container.activation_condition
        if activation is not None:
            activation.rule = self._model.rule
            if not getattr(self.model, "draft", False):
                self.input_item.notifyContentChanged()

    def _model_changed(self):
        """Updates the view when the model changes."""
        self.rule_selector.setCurrentText(ConditionView.rules_map[self._model.rule])
        self.redraw()

    def _show_hint(self, state):
        """Shows a help message regarding the condition types.

        :param state push button state
        """
        QtWidgets.QWhatsThis.showText(
            self.help_button.mapToGlobal(QtCore.QPoint(0, 10)),
            gremlin.hints.hint.get("cond:types", ""),
        )


class ActivationConditionWidget(QtWidgets.QWidget):
    """Widget displaying the UI used to configure activation conditions."""

    # Signal which is emitted whenever the widget's contents change
    activation_condition_modified = Signal()

    # Maps activation type name to index
    activation_type_to_index: ClassVar[dict[str | None, int]] = {
        None: 0,
        "action": 1,
        "container": 2,
    }

    def __init__(self, container: AbstractContainer, parent=None):
        """Creates a new instance.

        :param profile_data the profile data associated with the conditions
        :param parent the parent widget of this
        """
        assert isinstance(container, AbstractContainer), "invalid container"
        super().__init__(parent)
        self.container = container
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self._create_ui()

        # el = gremlin.event_handler.EventListener()
        # el.condition_state_changed.connect(self._update_ui)

    def _create_ui(self, extra_data: dict | None = None):
        """Creates the configuration UI."""
        if not Shiboken.isValid(self):
            return
        self.help_button = Buttons.getHelpWidget(callback=self._show_hint)
        self.help_button.setMaximumWidth(20)

        colors = Color()
        template_header = getattr(self.container, "catalog_only", False) or getattr(self.container.input_item, "editor_only", False)
        widget = QStepTile(
            f"Mapping conditions for input {self.container.input_display_name}",
            background_color=colors.templateHeaderBackgroundColor() if template_header else colors.selectColor(),
            foreground_color=colors.templateHeaderTextColor() if template_header else colors.normalLightColor(),
        )

        widgets = [(widget, 100), self.help_button]

        self.control_widget = getHContainer(widgets, widget_only=True)
        self.main_layout.addWidget(self.control_widget)

        # conditions for the container

        self.container_condition_frame_widget = QBoxFrame()
        self.container_condition_frame_widget.setContentsMargins(0, 0, 0, 0)
        self.container_condition_frame_layout = QtWidgets.QVBoxLayout(self.container_condition_frame_widget)

        # self.activation_count_widget = QtWidgets.QLabel()
        # self.container_condition_frame_layout.addWidget(self.activation_count_widget)
        self.container_condition_view = ConditionView(self.container, f"{self.container.name} Container conditions")
        self.container_condition_frame_layout.addWidget(self.container_condition_view)

        self.main_layout.addWidget(self.container_condition_frame_widget)

        self.container_condition_view.redraw()

        # el = gremlin.event_handler.EventListener()
        # el.condition_changed.connect(self._handle_condition_changed)

        # trigger_containers = [self.container]
        # for action_set in self.container.action_sets:
        #     trigger_containers.extend(action for action in action_set)
        # self.trigger_containers = trigger_containers

        # self._update_counts()

    # def _handle_condition_changed(self, container):
    #     """Handles the condition changed signal."""
    #     if container in self.trigger_containers:
    #         self._update_counts()

    def _update_condition(self):
        gremlin.util.InvokeUiMethod(self._update_conditions_ui)

    @QtCore.Slot()
    def _update_conditions_ui(self):
        """updates the condition UI for this container"""
        # self.activation_condition_modified.emit()
        self.container_condition_view.redraw()

    # @QtCore.Slot(object)
    # def _update_ui(self, container):
    #     if self.container.id == container.id:
    #         self._update_counts_ui()

    # def _update_counts(self):
    #     gremlin.util.InvokeUiMethod(self._update_counts_ui)

    # def _update_counts_ui(self):
    #     """refreshes counts"""
    #     if not Shiboken.isValid(self.activation_count_widget):
    #         return
    #     if self.container:
    #         container_condition_count = self.container.condition_count
    #         action_condition_count = self.container.action_condition_count

    #         self.activation_count_widget.setText(f"Container conditions: {container_condition_count if container_condition_count > 0 else 'n/a'} Action conditions: {action_condition_count if action_condition_count > 0 else 'n/a'}")
    #     else:
    #         # not a container
    #         self.activation_count_widget.setText("Conditions:")

    def _show_hint(self, state):
        """Shows a help message.

        :param state push button state
        """
        QtWidgets.QWhatsThis.showText(
            self.help_button.mapToGlobal(QtCore.QPoint(0, 10)),
            gremlin.hints.hint.get("cond:granularity", ""),
        )


class VirtualAsInputDialog(QRememberDialog):
    """Pick vJoy and Maestro virtual joysticks to use as profile inputs."""

    def __init__(self, profile_settings: gremlin.base_profile.Settings, parent=None):
        """
        :param profile_settings: the settings of the profile
        :param parent: parent widget, optional
        """
        super().__init__(self.__class__.__name__, parent=parent)
        import gremlin.joystick_handling

        self.settings = profile_settings
        self._widgets = []
        self.virtual_map = {}  # (provider, device index) -> selected

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.setWindowTitle("Virtual as Input")
        self.setModal(True)

        label = QInfoBox(
            "Selected vJoy and Maestro joysticks can be used like physical input devices. "
            "Take care to avoid endless loops when the input triggers an output that is also used as input.\n"
            "Only connected joysticks available through local DirectInput are listed."
        )
        self.main_layout.addWidget(label)

        group = QtWidgets.QGroupBox("Select virtual joysticks for input:")
        group_layout = QtWidgets.QVBoxLayout(group)
        devices = gremlin.joystick_handling.virtual_input_candidates()
        for dev in sorted(devices, key=lambda dev: (dev.device_type, dev.name.casefold())):
            enabled = self.settings.getVirtualAsInput(dev)
            is_vjoy = dev.device_type == DeviceType.VJoy
            _, index = self.settings._virtual_input_key(dev, dev.device_type)
            label = f"{'vJoy' if is_vjoy else 'Maestro'}: {dev.name}"
            if isinstance(index, str):
                label += f" [{index}]"
            widget = QDataCheckbox(label, data=(dev.device_type, index), value=enabled, callback=self._handle_state_changed)

            self.virtual_map[(dev.device_type, index)] = enabled
            group_layout.addWidget(widget)
            self._widgets.append(widget)
        group_layout.addStretch()

        scroll_area = QScrollableWidget(group)
        scroll_area.setMinimumHeight(150)
        self.main_layout.addWidget(scroll_area)

        select_all = QDataPushButton("Select all", callback=lambda: self._set_all(True))
        select_none = QDataPushButton("Select none", callback=lambda: self._set_all(False))
        ok_widget = QDataPushButton("Ok", callback=self.accept)
        cancel_widget = QDataPushButton("Cancel", callback=self.reject)

        widgets = [select_all, select_none, "||", ok_widget, cancel_widget]
        widget = getHContainer(widgets, widget_only=True, auto_size=True)
        self.main_layout.addWidget(widget)

    def _handle_state_changed(self, widget, checked: bool):
        self.virtual_map[widget.data] = checked

    def _set_all(self, checked: bool):
        for widget in self._widgets:
            widget.setChecked(checked)


class BaseDeviceTabWidget(QSplitTabWidget):
    """Widget used to display the input joystick device."""

    input_list_view_class = InputItemListView

    # inputChanged = Signal(
    #     str, object, object
    # )  # indicates the input selection changed sends (device_guid string, input_type, input_id)

    def __init__(
        self,
        device: DeviceSummary,
        profile: gremlin.base_profile.Profile,
        mode: str,
        create_callback: Callable | None = None,  # custom create widget handler if needed
        object_name="Joystick",
        enable_filter=False,  # true if the widget supports input item filters
        model_empty_callback: Callable | None = None,  # optional, called if UI is ready and no data is visible in the model
        custom_input_widget_callback: Callable | None = None,  # custom input widget handler
        blank_input_message: str = "No inputs found.",
        data=None,
        parent=None,
    ):
        """Creates a new object instance.

        :param device device information about this widget's device
        :param profile profile data of the entire device
        :param mode the current mode to display
        :param object_name: display title
        :param create_callback: (input_item) -> widget, callback to create a mapping widget if needed
        :param parent the parent of this widget
        """

        assert device is not None, "Device must be provided"
        assert profile is not None, "Profile cannot be None"

        assert isinstance(profile, gremlin.base_profile.Profile), "Invalid profile type"
        assert mode is not None and mode != "", "Mode cannot be None or empty"

        super().__init__(
            object_name=object_name,
            device_guid=device.device_guid,
            enable_filter=enable_filter,
            parent=parent,
        )

        self._filter = None
        self._ui_loading = False  # true if UI is being loaded
        self.device = device
        self.profile = profile
        self.device_node = profile.getDeviceNode(device.device_guid)

        assert isinstance(custom_input_widget_callback, Callable) if custom_input_widget_callback is not None else True, (
            "Invalid custom input widget create callback"
        )
        self._custom_widget_handler = custom_input_widget_callback

        assert isinstance(model_empty_callback, Callable) if model_empty_callback is not None else True, "Invalid model empty callback"
        self._model_empty_callback = model_empty_callback

        self._ui_created = False  # true if UI was created for this widget

        self.jump_widget: InputJumpWidget = None  # holds the jump widget for navigating to mapped inputs
        self.pagination_widget: PaginationWidget = None  # holds the pagination widget for the list view

        self._input_item_list_view: InputItemListView = None  # holds the input item list view
        self._input_item_list_model: InputItemListModel = None  # holds the input item model
        self._input_item_mapping_widget = None  # mapping display
        self._input_item_blank_message = blank_input_message

        # last index selected, -1 means none
        self._last_selected_index = -1  # last selected input index in the input list view
        self._last_selected_input_item: InputItem = None  # last selected input
        self._last_selected_widget: InputItemMappingWidget = None  # last selected input mapping widget

        if __debug__ and create_callback:
            assert callable(create_callback), "invalid create widget callback"
        self._create_widget_callback = create_callback
        self.addRegisteredWidgetCallback(self._handle_widget_registered)
        self.addUnregisteredWidgetCallback(self._handle_widget_unregistered)

        # global event handling
        el = gremlin.event_handler.EventListener()
        el.tab_selected.connect(self._handle_tab_changed)
        el.input_deleted.connect(self._handle_input_deleted)
        el.all_inputs_deleted.connect(self._handle_all_inputs_deleted)
        el.jump_to_mapped_input.connect(self._handle_jump_to_mapped_input)
        el.device_mapping_changed.connect(self._handle_device_mapping_changed)
        # el.profile_before_start.connect(self._handle_profile_before_start)
        # el.profile_stopped.connect(self._handle_profile_stopped)

        if self.filtersEnabled:
            el.input_filtered_change.connect(self._handle_input_filter_changed)

        # holds the header widgets above the list view in the left side
        self.left_panel_header_container = QtWidgets.QWidget()
        self.left_panel_header_layout = QtWidgets.QVBoxLayout(self.left_panel_header_container)

        self.addLeftPanelWidget(self.left_panel_header_container)

        # holds the input list on the left side below the header
        self.listview_stackwidget = QtWidgets.QStackedWidget()
        self.listview_stackwidget.addWidget(QEmptyWidget())  # QtWidgets.QLabel("Not loaded"))  # index 0 = blank placeholder

        self.listview_container = QtWidgets.QWidget()
        self.listview_container_layout = QtWidgets.QVBoxLayout(self.listview_container)
        self.listview_container_layout.setContentsMargins(0, 0, 0, 0)
        self.listview_stackwidget.addWidget(self.listview_container)  # index 1 = actual list view container

        self.addLeftPanelWidget(self.listview_stackwidget)
        self._blank_input()

    # def _handle_profile_before_start(self):
    #     """called before the profile starts"""
    #     gremlin.util.InvokeUiMethod(self._enable_ui, False)

    # def _handle_profile_stopped(self):
    #     """called when the profile has stopped"""
    #     gremlin.util.InvokeUiMethod(self._enable_ui, True)

    # def _enable_ui(self, enable: bool):
    #     """enables or disables the UI"""
    #     if self.left_panel_header_container is not None:
    #         self.left_panel_header_container.setEnabled(enable)
    #     if self.listview_container is not None:
    #         self.listview_container.setEnabled(enable)

    def notifyInputsChanged(self):
        """tell the UI the inputs changed"""
        if self.device:
            el = gremlin.event_handler.EventListener()
            el.device_mapping_changed.emit(self.device.device_id)

    def pushSuspended(self):
        """pushes the input item list view into a suspended state"""
        if self._input_item_list_view is not None:
            self._input_item_list_view.pushSuspended()

    def popSuspended(self, reset: bool = False):
        """pops the input item list view from a suspended state"""
        if self._input_item_list_view is not None:
            self._input_item_list_view.popSuspended(reset)

    def itemAt(self, index: int):
        """gets the input item as the specified index, None if the index is invalid or the model isn't set"""
        if self._input_item_list_model is not None:
            return self._input_item_list_model.itemAt(index)
        return None

    def indexOf(self, input_item: InputItem):
        """gets the index of the input item if in the model"""
        if self._input_item_list_model is not None:
            return self._input_item_list_model.indexOf(input_item)
        return -1

    def ensureSelectedVisible(self):
        """ensures the currently selected input item is visible in the input list view"""
        if self._input_item_list_view is not None:
            self._input_item_list_view.ensureSelectedVisible()

    def addLeftPanelHeaderWidget(self, widget):
        """adds a widget to the left panel header (above the input list)"""
        assert isinstance(widget, QtWidgets.QWidget), "invalid widget"
        self.left_panel_header_layout.addWidget(widget)

    def clearLeftPanelHeaderWidget(self):
        """removes all the widgets in the left panel header"""
        gremlin.util.clear_layout(self.left_panel_header_layout)

    def _cleanup_ui(self):
        """widget cleanup"""

        # unhook event listeners
        el = gremlin.event_handler.EventListener()
        for signal, slot in (
            (el.lock_inputs, self._handle_lock_inputs),
            (el.unlock_inputs, self._handle_unlock_inputs),
            (el.tab_selected, self._handle_tab_changed),
            (el.input_deleted, self._handle_input_deleted),
            (el.input_filtered_change, self._handle_input_filter_changed),
            (el.all_inputs_deleted, self._handle_all_inputs_deleted),
            (el.jump_to_mapped_input, self._handle_jump_to_mapped_input),
            (el.device_mapping_changed, self._handle_device_mapping_changed),
        ):
            try:
                signal.disconnect(slot)
            except Exception:
                pass

        # Detach every device tab's model before callbacks or child cleanup
        # can observe disposed filter maps. State and voice tabs keep aliases.
        model = self._input_item_list_model
        self.setInputItemListModel(None)
        if model is not None:
            for attribute in ("model", "_model"):
                if self.__dict__.get(attribute) is model:
                    setattr(self, attribute, None)

        if self._input_item_list_view is not None and Shiboken.isValid(self._input_item_list_view):
            gremlin.util.delete_widget(self._input_item_list_view)

        super()._cleanup_ui()
        gremlin.util.clear_layout(self.main_layout)

        self._input_item_list_view = None
        if model is not None:
            model.dispose()

        self.setInputItemListView(None)
        el.input_deleted.disconnect(self._handle_input_deleted)

        self._custom_widget_handler = None
        self._last_selected_widget = None
        self._create_widget_callback = None
        self.listview_container = None
        self.listview_container_layout = None
        self.listview_stackwidget = None
        self.left_panel_header_container = None
        self.left_panel_header_layout = None
        self.pagination_widget = None
        self.jump_widget = None
        self._model_empty_callback = None

        self._registered_callbacks.clear()

    def _handle_input_deleted(self, input_item: InputItem):
        """handles the input_deleted event - marshals to UI thread"""
        if input_item is None:
            return
        if not gremlin.util.compare_guid(input_item.device_guid, self.device_guid):
            # not ours
            return
        if not Shiboken.isValid(self):
            return
        gremlin.util.InvokeUiMethod(self._handle_input_deleted_ui, input_item)

    def _handle_input_deleted_ui(self, input_item: InputItem):
        gremlin.util.assert_ui_thread()
        """handles the input_deleted event"""
        self.clearInputItemMappingWidget(input_item)

    def _handle_all_inputs_deleted(self, device_guid: str):
        """handles the all_inputs_deleted event - marshals to UI thread"""
        if not gremlin.util.compare_guid(device_guid, self.device_guid):
            # not ours
            return
        if not Shiboken.isValid(self):
            return
        gremlin.util.InvokeUiMethod(self._handle_all_inputs_deleted_ui, device_guid)

    def _handle_all_inputs_deleted_ui(self, device_guid: str):
        gremlin.util.assert_ui_thread()
        """handles the all_inputs_deleted event"""
        self._handle_device_mapping_changed_ui(device_guid)

    def _handle_device_mapping_changed(self, device_guid):
        """handles the device_mapping_changed event - marshals to UI thread"""
        if not gremlin.util.compare_guid(device_guid, self.device_guid):
            # not ours
            return
        if not Shiboken.isValid(self):
            return
        gremlin.util.InvokeUiMethod(self._handle_device_mapping_changed_ui, device_guid)

    def _handle_device_mapping_changed_ui(self, device_guid: str):
        gremlin.util.assert_ui_thread()
        """handles the device_mapping_changed event"""
        self.showContent()

    def ensureInputVisible(self, input_item: InputItem):
        """ensures the specified input is visible in the input list view"""
        if self._input_item_list_view is not None:
            self._input_item_list_view.ensureInputVisible(input_item)

    def ensureLoaded(self):
        """ensures the device has inputs loaded because the inputs are delay loaded until the tab is visible"""
        # Always marshal — is_ui_thread() can disagree with QThread affinity under
        # Python 3.14 / foreign Qt callbacks, and InputItemListView asserts UI thread.
        gremlin.util.InvokeUiMethod(self._ensureLoaded_ui)

    def isLoaded(self) -> bool:
        """true if the widget is loaded"""
        return self._input_item_list_model is not None and self._input_item_list_view is not None

    def _ensureLoaded_ui(self):
        """ensures the data is loaded into the widget - runs on UI thread"""
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._ensureLoaded_ui)
            return
        if not Shiboken.isValid(self):
            return
        # Shiboken.isValid(None) can return True — never treat None as a live widget.
        if self._input_item_list_view is None:
            result = self._create_ui()
            if not result:
                # create failed - happens if QT discarded objects already
                return
        elif not Shiboken.isValid(self._input_item_list_view):
            return

        assert self._input_item_list_model is not None, "invalid model"
        assert self._input_item_list_view is not None, "invalid view"

        if self._input_item_list_model.rows() == 0:
            if self._model_empty_callback:
                self._model_empty_callback()
            else:
                self._input_item_list_model.trigger()

    def isInputListViewCreated(self) -> bool:
        """true if the input list view has been created"""
        return self._input_item_list_view is not None

    def onInputListViewCreated(self):
        """called when the input list view is created"""

    def onInputListViewRemoved(self):
        """called when the input list view is removed"""

    def _create_ui(self):
        """load the list view for the joystick device if not loaded yet"""
        # if there are no inputs in the model, pick the default filter for the devices
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._create_ui)
            return False
        assert not self._ui_created, "_create_ui should only be called once per widget life"
        if not Shiboken.isValid(self) or not Shiboken.isValid(self.listview_stackwidget):
            return False
        if self._input_item_list_view is not None and not Shiboken.isValid(self._input_item_list_view):
            return False

        if not isinstance(self._input_item_list_model, InputItemListModel):
            raise TypeError(f"DeviceWidget: CreateUi() - invalid model - got [{type(self._input_item_list_model)}]")
        try:
            self._ui_loading = True

            if self._input_item_list_model.count() == 0 and self._input_item_list_model.rows():
                # no inputs in the model, but the device has inputs
                model = self._input_item_list_model
                input_filter = model.getFilteredItems()
                input_items = model.getUnfilteredItems()
                for device_guid in input_filter:
                    for input_type in input_filter[device_guid]:
                        for input_id in input_filter[device_guid][input_type]:
                            input_item: gremlin.input_item.InputItem
                            input_item = next(
                                (
                                    item
                                    for item in input_items
                                    if item.device_guid == device_guid and item.input_type == input_type and item.input_id == input_id
                                ),
                                None,
                            )
                            if input_item:
                                model.setItemFiltered(input_item, True, False)

                    device = gremlin.joystick_handling.getDevice(device_guid)
                    syslog.info(f"JOYSTICK: load defaults for device [{device.name}]")

            if self._input_item_list_view is None:
                device = self.device
                # view that displays all the inputs in the model, which can be filtered

                widget = self.input_list_view_class(
                    name=device.name,
                    custom_widget_handler=self._custom_widget_handler,  # called when an input widget has to be created in the list view
                    selection_changed_handler=self._handle_input_item_selected,  # called when the selected input changes
                    mapping_changed_handler=self._handle_mapping_changed,
                    device_guid=device.device_id,
                    model=self._input_item_list_model,
                    blank_message=self._input_item_blank_message,
                )

                self.setInputItemListView(widget)  # registers handlers
                assert self._input_item_list_view is not None, "Input item list view was not created successfully"

                # flip display to the active list view
                if Shiboken.isValid(self.listview_stackwidget):
                    self.listview_stackwidget.setCurrentIndex(1)

                # update the selection if nothing is selected
                selected_index = widget.currentIndex()
                if selected_index is not None and selected_index != -1:
                    self.selectInputItemIndex(selected_index)

            # jump widget for navigating to mapped inputs
            if not self.jump_widget:
                self.jump_widget = InputJumpWidget(widget)
                self.listview_container_layout.addWidget(self.jump_widget)
            else:
                self.jump_widget.setView(widget)

            # update/set pagination widget for the list view
            if not self.pagination_widget:
                self.pagination_widget = PaginationWidget(widget)
                self.listview_container_layout.addWidget(self.pagination_widget)
            else:
                self.pagination_widget.setView(widget)

            # indicate created
            self._ui_created = True

            new_widget = self._input_item_list_view.getSelectedWidget()
            if new_widget:
                # a selection was found
                self._handle_input_item_selected_ui(None, new_widget)
        except Exception as e:
            if __debug__:
                syslog.error(f"BaseDevice: failed to create input item widget: {e}")
                syslog.error(traceback.format_exc())
            return False
        finally:
            self._ui_loading = False

        return True

    def _handle_create_widget(self, input_item: InputItem):

        index = self._input_item_list_model.indexOf(input_item)
        assert index != -1, "input item is not in the list"

        prefix = input_item.input_type.name
        widget = InputItemMappingWidget(input_item=input_item, object_name=f"{prefix}: {input_item.display_name}")
        device_name = gremlin.joystick_handling.device_name_from_guid(self.device_guid)
        widget.setObjectName(f"InputItemConfig for device {device_name} index: {index} input item: [{input_item.display_name}] ")
        widget.description_changed.connect(lambda x: self._mapping_description_changed(index, x))
        widget_ref = weakref.ref(widget)  # avoid widget -> lambda -> widget cycle
        widget.description_clear.connect(lambda: self._description_clear_cb(index, widget_ref()))
        input_item.setMappingWidget(widget)  # keep a reference to the mapping widget
        return widget

    def _mapping_description_changed(self, index, text):
        """called when the description text of the widget changes to update the description on the input item

        :param: index = the index of the input widget to update with the new text

        """
        view = self.inputItemListView
        if view is None:
            # Stream Deck has no classic input list. The description is already on the input item.
            return
        widget = view.widget(index)
        if widget:
            assert hasattr(widget, "setMappingDescription"), "invalid widget - missing setMappingDescription method"
            widget.setMappingDescription(text)
            widget.input_item.mapping_description = text
        else:
            syslog.error(f"set description (joystick input) failed: index: [{index}] does not exist.")

    def _description_clear_cb(self, index, widget):
        """delete description entry"""
        # with QtCore.QSignalBlocker(widget.description_field):
        #     widget.description_field.setText("")
        view = self.inputItemListView
        if view is None:
            return
        item_widget = view.widget(index)
        if item_widget:
            assert hasattr(item_widget, "setMappingDescription"), "invalid widget - missing setMappingDescription method"
            item_widget.setMappingDescription(None)

    def _handle_tab_changed(self, device_guid):
        """occurs when a tab is made visible"""

    def _handle_widget_registered(self, key, index, widget):
        """called when a mapping widget is added"""

    def _handle_widget_unregistered(self, key, index, widget):
        """called when a mapping widget is removed"""
        if self._last_selected_widget == widget:
            # remove the reference
            self._last_selected_widget = None

        # self.inputItemListModel.refresh()  # indicate the list should be refreshed because it has changed

    def _handle_jump_to_mapped_input(self):
        gremlin.util.InvokeUiMethod(self._handle_jump_to_mapped_input_ui)

    def _handle_jump_to_mapped_input_ui(self):
        """jumps to the first mapped input"""
        if Shiboken.isValid(self):
            for input_item in self.inputItemListModel.getFilteredItems():
                if input_item.hasContainers:
                    self.selectInputItem(input_item)
                    break

    def _handle_input_filter_changed(self, device_guid):
        """called when input filter is changed"""
        if not gremlin.util.compare_guid(device_guid, self.device_guid) or self._input_dirty:
            # not ours
            return

        verbose = gremlin.config.Configuration().verbose_mode_filter
        if verbose:
            device = gremlin.joystick_handling.getDevice(device_guid)
            syslog.info(f"FILTER: [{device.name}] inputs marked dirty")

        self.inputItemListModel.refresh()  # indicate the list should be refreshed because it has changed

    def _handle_lock_inputs(self, data):
        gremlin.util.InvokeUiMethod(self._handle_lock_inputs_ui, data)  # ensure on UI thread

    def _handle_unlock_inputs(self, data):
        gremlin.util.InvokeUiMethod(self._handle_unlock_inputs_ui, data)  # ensure on UI thread

    def _handle_lock_inputs_ui(self, data):
        """lock all inputs event"""
        if Shiboken.isValid(self) and data == self.device_guid:
            # ours
            # self.setUpdatesEnabled(False)
            for input_item in self.inputItemListModel.getFilteredItems():
                input_item.locked = True
            # self.setUpdatesEnabled(True)

    def _handle_unlock_inputs_ui(self, data):
        """unlock all inputs event"""
        if Shiboken.isValid(self) and data == self.device_guid:
            # ours
            # self.setUpdatesEnabled(False)
            for input_item in self.inputItemListModel.getFilteredItems():
                input_item.locked = False
            # self.setUpdatesEnabled(True)

    @property
    def inputItemListModel(self) -> InputItemListModel:
        """input item model for the mapping widget (left tab)"""
        return self._input_item_list_model

    @inputItemListModel.setter
    def inputItemListModel(self, model: InputItemListModel):
        self.setInputItemListModel(model)

    def setInputItemListModel(self, model: InputItemListModel, change_callback: Callable | None = None):
        """sets the model"""

        model_callback = getattr(self, "_handle_model_changed", None) if change_callback is None else change_callback

        if self._input_item_list_model != model:
            if self._input_item_list_model is not None:
                self._input_item_list_model.removeOnItemChangedCallback(self.onInputItemChange)
                if model_callback is not None:
                    self._input_item_list_model.removeCallback(model_callback)
                model_callback = getattr(self, "_handle_model_changed", None)
                if model_callback is not None:
                    self._input_item_list_model.removeCallback(model_callback)
            self._input_item_list_model = model
        if self._input_item_list_view is not None:
            self._input_item_list_view.setModel(model)
            if model is not None and model_callback is not None:
                self._input_item_list_model.addCallback(model_callback)

        # trap input item add/remove events
        if self._input_item_list_model is not None:
            self._input_item_list_model.addOnItemChangedCallback(self.onInputItemChange)

    def onInputItemChange(self, model: AbstractCallbackModel, index: int, old_value: object, new_value: object, operation: str):
        """callback for when an input item changes"""
        if operation in ("add", "update"):
            self.updateMappingContent(new_value)

    @property
    def inputItemListView(self) -> InputItemListView:
        """input item list view for the mapping widget (left tab)"""
        return self._input_item_list_view

    def setInputItemListView(self, widget):
        gremlin.util.InvokeUiMethod(self._set_input_list_view_ui, widget)

    def _set_input_list_view_ui(self, widget):
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(3)
        if not Shiboken.isValid(self) or not Shiboken.isValid(widget) or not Shiboken.isValid(self.listview_stackwidget):
            return

        current_widget = self._input_item_list_view
        if self.listview_container_layout is None:
            # cleared by cleanup
            return

        if current_widget != widget and current_widget:
            current_widget.removeSelectionChangeCallback(self._handle_input_item_selected)  # unhook selected callback
            self.onInputListViewRemoved()
            current_widget.hide()
            self.listview_container_layout.removeWidget(current_widget)
            gremlin.util.delete_widget(current_widget)

        if widget is not None:
            if verbose:
                syslog.info(f"DeviceTabWidget: set input item view for device: [{widget.name}]")
            self._input_item_list_view = widget
            self._input_item_list_view.addSelectionChangeCallback(
                self._handle_input_item_selected
            )  # hook selected callback - called whenever an input is selected
            self.listview_container_layout.insertWidget(0, widget)  # change the list view at the top of the container
            self.onInputListViewCreated()
            self._input_item_list_view.setModel(self.inputItemListModel)
            self._input_item_list_view._redraw_ui()

    def setLastSelectedIndex(self, value: int):
        self._last_selected_index = value

    def setLastSelectedInputItem(self, input_item: InputItem):
        self._last_selected_input_item = input_item

    def setLastSelectedWidget(self, widget: InputItemMappingWidget):
        self._last_selected_widget = widget

    @property
    def lastSelectedInputItem(self) -> InputItem:
        return self._last_selected_input_item

    @property
    def lastSelectedIndex(self) -> int:
        """index of the last selected list view input"""
        return self._last_selected_index

    @property
    def lastSelectedWidget(self) -> InputItemMappingWidget:
        return self._last_selected_widget

    def getSelectedInputItem(self) -> gremlin.base_profile.input_item:
        """gets the last selected input item"""
        # make sure the item is still in the input list
        view = self.inputItemListView
        if not view:
            return None
        selected_item = view.getSelectedItem()
        if not selected_item:
            return None
        return selected_item
        # return self._last_selected_input_item

    @property
    def inputItemCount(self) -> int:
        """number of inputs in the device"""
        return self._input_item_list_model.rows()

    @property
    def inputWidgetCount(self) -> int:
        """number of input widgets currently in the device"""
        return len(self._input_item_list_view)

    def showBlank(self):
        self._right_panel_stacked_widget.setCurrentIndex(0)

    def showContent(self):
        """shows the mapping widget for the currently selected input"""
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        input_item = self.getSelectedInputItem()
        if verbose:
            syslog.info(f"BASE DEVICE: Showing content for selected input item: {input_item}")
        if input_item:
            mapping_widget = self.getInputItemMappingWidget(input_item)
            if mapping_widget:
                index = self._right_panel_stacked_widget.indexOf(mapping_widget)
                if verbose:
                    syslog.info(f"\tFound mapping widget index [{index}]")
                if index != -1:
                    self._right_panel_stacked_widget.setCurrentIndex(index)
        else:
            # indicate no input is selected
            if verbose:
                syslog.info("\tShowing blank.")
            self.showBlank()

    def updateMappingContent(self, input_item: InputItem = None):
        """updates the mapping content for the given input item or all input items if none is specified"""
        if input_item:
            self.showInputItemMapping(input_item)
            mapping_widget: InputItemMappingWidget = self.getInputItemMappingWidget(input_item)
            if mapping_widget:
                index = self._right_panel_stacked_widget.indexOf(mapping_widget)
                if index != -1:
                    self._right_panel_stacked_widget.setCurrentIndex(index)
                mapping_widget.refresh()

    def getInputItemMappingWidget(self, input_item: InputItem) -> InputItemMappingWidget:
        """gets the mapping widget associated with the input item - the widget is created if needed"""
        if input_item:
            index = self._input_item_list_model.indexOf(input_item)
            if index == -1:
                # input item is not in the input list
                return None

            key = self.getInputItemWidgetKey(input_item)
            widget = self.getRegisteredWidget(key)
            if widget is None:
                if self._create_widget_callback:
                    widget = self._create_widget_callback(input_item)
                    assert widget is not None, f"failed to get a mapping widget via custom callback for [{input_item.display_name}]"
                else:
                    # create a new widget and register it (this adds it to the page)
                    widget = self._handle_create_widget(input_item)

                self.registerMappingWidget(key, widget)

            assert widget is not None, f"failed to get a mapping widget for [{input_item.display_name}]"
            if __debug__:
                r_widget = self.getRegisteredWidget(key)
                assert r_widget == widget, f"Registered widget does not match the expected widget for [{input_item.display_name}]"

            return widget
        return None

    def clearInputItemMappingWidget(self, input_item: InputItem):
        """clears all registered input item mapping widgets"""
        if input_item:
            key = self.getInputItemWidgetKey(input_item)
            self.unregisterWidget(key)

    def getInputItemMappingWidgetAt(self, index: int) -> InputItemMappingWidget:
        """gets the mapping widget for an input item at the given index"""
        return self.getInputItemMappingWidget(self.getInputItemAt(index))

    def getInputWidget(self, input_item: InputItem) -> InputItemWidget:
        """gets the input widget for a given input item"""
        return self._input_item_list_view.getWidgetForInputItem(input_item)

    def getInputWidgetAt(self, index: int) -> InputItemWidget:
        """gets the input widget by index"""
        return self._input_item_list_view.getWidgetAt(index)

    def getFilteredInputItemAt(self, index: int):
        """gets the input item as the specified position"""
        return self._input_item_list_model.itemAt(index)

    def getInputItemAt(self, index: int):
        """gets the input item at the specified postion - unfiltered"""
        return self._input_item_list_model.getInputItemAt(index)

    def _select_input_item_mapping_widget_ui(self, input_item: InputItem) -> InputItemMappingWidget:
        """activates the mapping widget for the given input item
        the widget is created if it doesn't exist or needs to be recreated
        """
        if input_item:
            widget = self.getInputItemMappingWidget(input_item)
            if widget:
                # show the mapping for the selected input item in the right panel
                self.showInputItemMapping(input_item)
                self.setLastSelectedInputItem(input_item)
                self.setLastSelectedWidget(widget)
                widget.redraw()  # update if needed
                self._input_item_mapping_widget = widget

        return self._last_selected_widget

    def refresh(self, force=False, emit=False):
        if not force and gremlin.shared_state.is_redraw_suspended():
            return
        if self._input_item_list_view is None:
            return  # not loaded yet
        if self.isInputListViewCreated():
            gremlin.util.InvokeUiMethod(self._refresh_ui, force, emit)  # ensure on UI thread

    @with_wait_cursor
    def _refresh_ui(self, force=False, emit=False):
        """Refreshes the current selection, ensuring proper synchronization. - ensure on UI thread"""

        if not self.isInputListViewCreated():
            return

        self.inputItemListModel.refresh()

        index = self._input_item_list_view.current_index
        if index == -1 and self.inputItemListModel.count():  # nothing selected; filtered count has items
            index = 0  # pick the first one

        self.inputItemListModel.trigger(False)
        self.selectInputItemIndex(index, force=force, emit=emit)

    def selectInputItem(self, input_item: InputItem, force=False, emit=True):
        """selects a specific input item"""
        if self._input_item_list_view is None:
            return
        if not Shiboken.isValid(self._input_item_list_view):
            return
        self._input_item_list_view.selectInputItem(input_item, force=force, emit=emit)

    def selectInputItemIndex(self, index, force: bool = False, emit: bool = True):
        gremlin.util.InvokeUiMethod(self._select_input_item_index_ui, index, force, emit)

    def _select_input_item_index_ui(self, index, force: bool = False, emit: bool = True):
        """Selects an input by index on the UI thread.

        A queued re-selection can fire during tab/mode rebuild before the list
        view has been reconstructed \u2014 ignore until the view exists.
        """
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._select_input_item_index_ui, index, force, emit)
            return
        if not Shiboken.isValid(self):
            return
        if self._input_item_list_view is None or not Shiboken.isValid(self._input_item_list_view):
            return
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if index != -1:
            if verbose:
                syslog.info(f"DeviceTabWidget: select input index [{index}]")
            self._input_item_list_view.selectInputItemAt(index, force=force, emit=emit)
            self._input_item_list_view.ensureVisibleIndex(index)

            # display the correspnding mapping
            input_item = self._input_item_list_view.itemAt(index)
            self._select_input_item_mapping_widget_ui(input_item)

        elif verbose:
            syslog.info("DeviceTabWidget: select input index - nothing to select")

    def _handle_mapping_changed(self, widget: InputItemWidget, operation: str):
        """called when the input item widget reports a mapping change for its associated input item"""
        if operation == "update":
            self.updateMappingContent(widget.input_item)

    def _handle_input_item_selected(self, old_widget: InputItemWidget, new_widget: InputItemWidget, emit=True):
        gremlin.util.InvokeUiMethod(self._handle_input_item_selected_ui, old_widget, new_widget, emit)

    def _handle_input_item_selected_ui(self, old_widget: InputItemWidget, widget: InputItemWidget, emit: bool = True):
        """called when an input is selected or deselected"""
        gremlin.util.assert_ui_thread()

        if not Shiboken.isValid(self):
            return

        if not widget or not widget.selected:
            # ignore deselects
            return

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_ui_level(1)

        input_item: InputItem = widget.input_item
        assert input_item is not None, "unexpected: widget should reference a valid input item"

        if self._last_selected_input_item == input_item:
            # same input - ignore reselect
            return

        if verbose:
            syslog.info(f"BaseDeviceTabWidget: input selected: [{input_item.display_name}] index: [{widget.index}]")

        if verbose:
            syslog.info("BaseDeviceWidget: widget selected start")

        device = gremlin.joystick_handling.getDevice(self.device_guid)

        current_mode = gremlin.shared_state.edit_mode

        if verbose:
            if input_item:
                syslog.info(f"Selecting input config item for {device.name} input index [{widget.index}] mode: {current_mode}: {input_item.debug_name}")
            else:
                syslog.info(f"Selecting input config item for {device.name} input index [{widget.index}] mode: {current_mode}: Empty content")

        # select the RIGHT panel item for the input
        device_guid = self.device_guid
        input_type = input_item.input_type
        input_id = input_item.input_id

        if config.debug_ui:
            self._debug_widget.setText(f"Contents for : {input_item.debug_name}")

        # make the mapping widget visible and redraw if needed
        self._select_input_item_mapping_widget_ui(input_item)

        # update container display if blank
        self._update_container_view_blank_message_ui(input_item)

        # remember the last selection
        self._last_selected_input_item = input_item  # update selection

        # update the main UI and persisted data on selection
        if not self._ui_loading:
            gremlin.shared_state.ui.saveLastSelection(device_guid, input_type, input_id)

        if emit:
            el = gremlin.event_handler.EventListener()
            el.input_selection_changed.emit(device_guid, input_type, input_id)

            # self.inputChanged.emit(
            #     input_item.device_guid, input_item.input_type, input_item.input_id
            # )

        if verbose:
            syslog.info("BaseDeviceWidget: widget selected end")


# class AdvancedInputItemListModel(InputItemListModel, QSortFilterProxyModel):
class AdvancedInputItemListModel(InputItemListModel):
    """proxy filter for input items with search, optional category, and optional attribute filtering"""

    def __init__(
        self,
        profile: gremlin.base_profile.Profile,
        device_guid,
        mode: str,
        allowed_types: list | None = None,
        custom_load_handler: Callable[[object], bool] | None = None,
        custom_remove_handler: Callable[[object], None] | None = None,
        custom_clear_handler: Callable | None = None,
        custom_filter_handler: Callable[[object], bool] | None = None,
        custom_delete_confirm_handler: Callable | None = None,
        custom_change_handler: Callable[[object], None] | None = None,
        custom_sort_handler: Callable[[object], tuple] | None = None,
        show_master_mode: bool = False,
        show_filtered_only: bool = False,
    ):

        self._custom_filter_handler = custom_filter_handler

        self._search_string_map = {}
        self._search_string_map[self.DEFAULT_FILTER] = None

        self._category_map = {}  # [filter: category] - map of filters to category
        self._category_map[self.DEFAULT_FILTER] = None

        self._active_attributes_map = {}  # [filter : set] - map of filters to active attributes
        self._active_attributes_map[self.DEFAULT_FILTER] = set()

        InputItemListModel.__init__(
            self,
            profile=profile,
            device_guid=device_guid,
            mode=mode,
            allowed_types=allowed_types,
            custom_load_handler=custom_load_handler,
            custom_remove_handler=custom_remove_handler,
            custom_clear_handler=custom_clear_handler,
            custom_filter_handler=None,
            custom_delete_confirm_handler=custom_delete_confirm_handler,
            custom_change_handler=custom_change_handler,
            custom_sort_handler=custom_sort_handler,
            show_master_mode=show_master_mode,
            show_filtered_only=show_filtered_only,
        )

        self._initializing = True

        self.registerFilter(InputItemListModel.DEFAULT_FILTER, self._handle_custom_filter)

        self._initializing = False

    def setFilterCallback(self, filter, callback: Callable):
        """sets a filter for a given callback, registering it if necessary"""
        self.registerFilter(filter, callback)

    def registerFilter(self, filter, callback: Callable | None = None):
        """registers a filter and an optional associated callback"""
        if filter not in self._category_map:
            self._category_map[filter] = None
        if filter not in self._active_attributes_map:
            self._active_attributes_map[filter] = set()
        if filter not in self._search_string_map:
            self._search_string_map[filter] = None

        super().registerFilter(filter, callback)
        super().registerFilter(filter, self._handle_custom_filter)

    def unregisterFilter(self, filter, callback: Callable | None = None):
        super().unregisterFilter(filter, callback)
        if filter in self._category_map:
            del self._category_map[filter]
        if filter in self._active_attributes_map:
            del self._active_attributes_map[filter]

    def _handle_custom_filter(self, item, filter=InputItemListModel.DEFAULT_FILTER):
        """apply search filters for category and active attributes, and delegate to custom filter if present"""
        if self._search_string_map[filter] and self._search_string_map[filter] not in item.key.casefold():
            return False
        if self._category_map[filter] is not None and hasattr(item, "category"):
            item_category = item.category
            if item_category and item.category.name and item_category.name.casefold() != self._category_map[filter]:
                return False
        if self._active_attributes_map[filter]:
            getter = getattr(item, "getAttributes", None)
            if not callable(getter):
                return False
            values = getter()
            item_attributes = {attr.casefold() for attr in (values or []) if isinstance(attr, str)}
            if not self._active_attributes_map[filter].issubset(item_attributes):
                return False

        return True

    def setSearchString(self, text, filter=InputItemListModel.DEFAULT_FILTER, emit=True):
        if text:
            self._search_string_map[filter] = text.casefold()
        else:
            self._search_string_map[filter] = None
        self._refilter(filter=filter, emit=emit)

    def setCategory(self, category: str | None, filter=InputItemListModel.DEFAULT_FILTER, emit=True):
        assert isinstance(category, str) or category is None, "Category must be a valid string or None"
        if filter:
            self._category_map[filter] = category.casefold() if category else None
            self._refilter(filter=filter, emit=emit)

    def setActiveAttributes(self, attributes: list | set | tuple, filter=InputItemListModel.DEFAULT_FILTER, emit=True):
        assert isinstance(attributes, (list, set, tuple)), "Attributes must be a list, set, or tuple"
        self._active_attributes_map[filter] = {a.casefold() for a in attributes}
        self._refilter(filter=filter, emit=emit)

    def _refilter(self, filter=InputItemListModel.DEFAULT_FILTER, emit=True):
        """re-applies the filter and forces attached views to redraw even if the model hash is unchanged"""
        if getattr(self, "_refiltering", False):
            return  # view redraw can call back into the model
        self._refiltering = True
        try:
            self.applyFilter(emit=emit, filter=filter)
            self._fireChanged(emit)
        finally:
            self._refiltering = False


class FilterChip(QWidget):
    def __init__(self, key, label, on_remove, foreground=None, background=None, border=None, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)  # plain QWidget subclasses don't paint QSS background/border otherwise
        self._foreground_color = foreground or Color().keyForegroundColor()
        self._background_color = background or Color().keyBackgroundColor()
        self._border_color = border or Color().keyBorderColor()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 6, 2)
        layout.setSpacing(4)
        layout.addWidget(QLabel(label))
        button = QPushButton("\u00d7")
        button.setFixedSize(22, 22)
        button.clicked.connect(lambda: on_remove(key))
        layout.addWidget(button)
        self.setMaximumHeight(28)
        self._update_style()

    def setColors(self, foreground, background, border):
        self._foreground_color = foreground
        self._background_color = background
        self._border_color = border
        self._update_style()

    def setForegroundColor(self, color):
        self._foreground_color = color
        self._update_style()

    def setBackgroundColor(self, color):
        self._background_color = color
        self._update_style()

    def setBorderColor(self, color):
        self._border_color = color
        self._update_style()

    def _update_style(self):
        background_color = self._background_color
        foreground_color = self._foreground_color
        border_color = self._border_color
        self.setStyleSheet(f"""
            FilterChip {{background: {background_color}; border: 2px solid {border_color};
                        border-radius: 12px;}}
            FilterChip QLabel {{color: {foreground_color}; background: transparent; border: none;}}
            FilterChip QPushButton {{background: transparent; border: none;
                                    color: {foreground_color}; font-weight: bold;}}
        """)


class FilterControlWidget(QWidget):
    searchChanged = QtCore.Signal(str)
    categoryChanged = QtCore.Signal(object)  # None means all categories
    attributesChanged = QtCore.Signal(list)

    def __init__(self, input_items=None, parent=None, *, show_presets=True):
        super().__init__(parent)
        self.input_items = []
        self.profile_path = None
        self.active_chips = {}
        self.attribute_actions = {}
        self._build_ui(show_presets)
        if input_items is not None:
            self.setInputItems(input_items)

    def _build_ui(self, show_presets):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        controls = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by name...")
        self.search_input.setClearButtonEnabled(True)
        controls.addWidget(self.search_input, 3)
        self.category_combo = QComboBox()
        self.category_combo.addItem("All categories", None)
        controls.addWidget(self.category_combo, 1)
        self.attr_button = QPushButton("Attributes \u25bc")
        self.attr_menu = QMenu(self)
        self.attr_button.setMenu(self.attr_menu)
        controls.addWidget(self.attr_button, 1)
        main_layout.addLayout(controls)

        self.chips_scroll = QScrollArea()
        self.chips_scroll.setWidgetResizable(True)
        self.chips_scroll.setFixedHeight(32)
        self.chips_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chips_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chips_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chips_scroll.setVisible(False)
        container = QWidget()
        self.chips_layout = QHBoxLayout(container)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.addStretch()
        self.chips_scroll.setWidget(container)
        self.chips_scroll.setStyleSheet("QScrollArea { border: none; }")

        main_layout.addWidget(self.chips_scroll)

        widgets = ["Saved search:"]

        self.preset_combo = QComboBox()
        self.preset_combo.setMinimumWidth(190)
        widgets.append(self.preset_combo)

        save = QDataPushButton("Save...")
        save.clicked.connect(self.saveFilters)
        load = QDataPushButton("Recall")
        load.clicked.connect(self.loadFilters)
        delete = QDataPushButton("Delete")
        delete.clicked.connect(self.deleteFilters)
        reset = QDataPushButton("Clear Filters")
        reset.clicked.connect(self.clearFilters)
        widgets.extend([save, load, delete, reset])

        presets_row = getHContainer(widgets, widget_only=True)
        main_layout.addWidget(presets_row)
        presets_row.setVisible(show_presets)

        self.search_input.textChanged.connect(self._on_search)
        self.category_combo.currentIndexChanged.connect(self._on_category)

    def addWidget(self, widget):
        """appends an extra widget below the filter controls"""
        self.layout().addWidget(widget)

    def setInputItems(self, items):
        self.input_items = list(items)
        categories = sorted({value for item in self.input_items if isinstance(value := getattr(item, "category_name", None), str)})
        attributes = sorted(
            {
                attr
                for item in self.input_items
                if callable(getattr(item, "getAttributes", None))
                for attr in (item.getAttributes() or [])
                if isinstance(attr, str)
            }
        )
        # Hide optional controls unless at least one item supplies the field.
        self.category_combo.setVisible(bool(categories))
        self.attr_button.setVisible(bool(attributes))
        current_categories = [self.category_combo.itemData(index) for index in range(1, self.category_combo.count())]
        if categories == current_categories and attributes == list(self.attribute_actions):
            return

        options = self.getFilterOptions()
        with QtCore.QSignalBlocker(self.category_combo):
            self.category_combo.clear()
            self.category_combo.addItem("All categories", None)
            for category in categories:
                self.category_combo.addItem(category, category)
        self.attr_menu.clear()
        self.attribute_actions.clear()
        for attr in attributes:
            action = self.attr_menu.addAction(attr)
            action.setCheckable(True)
            action.toggled.connect(lambda checked, a=attr: self._on_attribute(a, checked))
            self.attribute_actions[attr] = action
        # Category and attribute chips are restored from the rebuilt controls.
        for key in list(self.active_chips):
            if key != "search":
                self._set_chip(key, None)
        self.setFilterOptions(options)

    def _on_search(self, text):
        self._set_chip("search", text if text else None, background_color=Color().nameColor())
        self.searchChanged.emit(text)

    def _on_category(self, _index):
        category = self.category_combo.currentData()
        self._set_chip("category", category if category is not None else None, background_color=Color().categoryColor())
        self.categoryChanged.emit(category)

    def _on_attribute(self, attr, checked):
        self._set_chip(f"attr_{attr}", attr if checked else None, background_color=Color().attributeColor())
        self.attributesChanged.emit([name for name, action in self.attribute_actions.items() if action.isChecked()])

    def _set_chip(self, key, label, foreground_color=None, background_color=None, border_color=None):
        old = self.active_chips.pop(key, None)
        if old is not None:
            self.chips_layout.removeWidget(old)
            old.deleteLater()
        if label:
            chip = FilterChip(key, label, self._remove_chip, foreground=foreground_color, background=background_color, border=border_color)
            self.chips_layout.insertWidget(self.chips_layout.count() - 1, chip)
            self.active_chips[key] = chip
        self.chips_scroll.setVisible(bool(self.active_chips))

    def _remove_chip(self, key):
        """called when the user clicks on the chip close button"""
        if key == "search":
            self.search_input.clear()
        elif key == "category":
            self.category_combo.setCurrentIndex(0)
        elif key.startswith("attr_"):
            attr = key[len("attr_") :]
            action = self.attribute_actions.get(attr)
            if action is not None:
                action.setChecked(False)

    def clearFilters(self):
        self.setFilterOptions({"search": "", "category": None, "attributes": []})

    def getFilterOptions(self):
        return {
            "search": self.search_input.text(),
            "category": self.category_combo.currentData(),
            "attributes": sorted([attr for attr, action in self.attribute_actions.items() if action.isChecked()]),
        }

    def setFilterOptions(self, options):
        """Restore available values; ignore unknown categories/attributes."""
        search = options.get("search", "")
        category = options.get("category")
        attrs = options.get("attributes", [])
        if not isinstance(search, str) or not (category is None or isinstance(category, str)):
            raise ValueError("Invalid search or category in saved filter options")
        if not isinstance(attrs, list) or any(not isinstance(a, str) for a in attrs):
            raise ValueError("Invalid attributes in saved filter options")
        self.search_input.setText(search)
        index = self.category_combo.findData(category)
        self.category_combo.setCurrentIndex(max(index, 0))
        selected = set(attrs)
        for attr, action in self.attribute_actions.items():
            action.setChecked(attr in selected)
        # Always emit final values, even if a control didn't change.
        self.searchChanged.emit(self.search_input.text())
        self.categoryChanged.emit(self.category_combo.currentData())
        self.attributesChanged.emit([a for a, action in self.attribute_actions.items() if action.isChecked()])

    @staticmethod
    def sidecarPath(profile_path):
        if profile_path:
            return Path(gremlin.util.swapext(profile_path, ".json", suffix=".filters"))
        return Path()

    def _read_presets(self):
        """Read version 2 presets, or migrate a version 1 single filter."""
        path = self.sidecarPath(self.profile_path)
        if not path.exists():
            return {"version": 2, "selected": None, "presets": {}}
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise TypeError("Invalid filter sidecar")
        if payload.get("version") == 1:
            return {"version": 2, "selected": "Default", "presets": {"Default": {key: payload.get(key) for key in ("search", "category", "attributes")}}}
        if payload.get("version") != 2 or not isinstance(payload.get("presets"), dict):
            raise TypeError("Unsupported filter sidecar format/version")
        for name, options in payload["presets"].items():
            if not isinstance(name, str) or not isinstance(options, dict):
                raise TypeError("Invalid saved search entry")
        return payload

    def _write_presets(self, payload):
        path = self.sidecarPath(self.profile_path)
        temp = path.with_name(path.name + ".tmp")
        try:
            temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

    def _refresh_presets(self, payload, selected=None):
        self.preset_combo.clear()
        self.preset_combo.addItems(sorted(payload["presets"], key=str.casefold))
        name = selected if selected is not None else payload.get("selected")
        index = self.preset_combo.findText(name) if isinstance(name, str) else -1
        if index >= 0:
            self.preset_combo.setCurrentIndex(index)

    def setProfile(self, profile_path, auto_load=True):
        """Set XML profile; restore last recalled search when available."""
        if profile_path is None or not os.path.isfile(profile_path):
            # nothing to load
            return
        profile = Path(profile_path).expanduser().resolve()
        self.sidecarPath(profile)
        if not profile.is_file():
            raise FileNotFoundError(f"Profile not found: {profile}")
        self.profile_path = profile
        self.clearFilters()
        self.preset_combo.clear()
        try:
            payload = self._read_presets()
            self._refresh_presets(payload)
            if auto_load and payload.get("selected") in payload["presets"]:
                self.setFilterOptions(payload["presets"][payload["selected"]])
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Load failed", str(exc))

    def saveFilters(self):
        if self.profile_path is None:
            QMessageBox.information(self, "Select profile", "Choose a profile XML first.")
            return
        suggested = self.preset_combo.currentText() or "My Search"
        name, ok = QInputDialog.getText(self, "Save named search", "Search name:", text=suggested)
        if not ok:
            return
        name = name.strip()
        if not name:
            QMessageBox.warning(self, "Invalid name", "Enter a non-empty search name.")
            return
        try:
            payload = self._read_presets()
            if name in payload["presets"]:
                answer = QMessageBox.question(self, "Replace search?", f"Overwrite '{name}'?")
                if answer != QMessageBox.StandardButton.Yes:
                    return
            payload["presets"][name] = self.getFilterOptions()
            payload["selected"] = name
            self._write_presets(payload)
            self._refresh_presets(payload, name)
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.critical(self, "Save failed", str(exc))

    def loadFilters(self, show_missing=True):
        if self.profile_path is None:
            QMessageBox.information(self, "Select profile", "Choose a profile XML first.")
            return
        name = self.preset_combo.currentText()
        if not name:
            if show_missing:
                QMessageBox.information(self, "No saved searches", "Save a named search first.")
            return
        try:
            payload = self._read_presets()
            if name not in payload["presets"]:
                raise ValueError(f"Saved search not found: {name}")
            self.setFilterOptions(payload["presets"][name])
            payload["selected"] = name
            self._write_presets(payload)
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Recall failed", str(exc))

    def deleteFilters(self):
        if self.profile_path is None:
            QMessageBox.information(self, "Select profile", "Choose a profile XML first.")
            return
        name = self.preset_combo.currentText()
        if not name:
            return
        if QMessageBox.question(self, "Delete search?", f"Delete saved search '{name}'?") != QMessageBox.StandardButton.Yes:
            return
        try:
            payload = self._read_presets()
            payload["presets"].pop(name, None)
            if payload.get("selected") == name:
                payload["selected"] = None
            self._write_presets(payload)
            self._refresh_presets(payload)
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Delete failed", str(exc))
