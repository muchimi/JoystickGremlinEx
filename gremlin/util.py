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

import collections
import ctypes
import functools
import gc
import hashlib
import html
import importlib
import inspect
import json
import logging
import math
import os
import random
import re
import shutil
import sys
import threading
import time
import traceback
import uuid
from ctypes import Structure, c_long
from typing import Any, Callable

import qtawesome as qta
import win32api
import win32con
from lxml import etree as ElementTree
from psygnal import Signal
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtGui import QColor
from shiboken6 import Shiboken
from win32api import HIWORD, LOWORD, GetFileVersionInfo

import dinput
import gremlin.singleton_decorator

from . import error

syslog = logging.getLogger("system")


# Table storing which modules have been imported already
g_loaded_modules = {}

syslog = logging.getLogger("system")

GEX_DEV_ENABLED = "GEX_DEV_ENABLED" in os.environ and os.environ["GEX_DEV_ENABLED"].lower() in ("1", "true", "yes")
PACKAGED = hasattr(sys, "_MEIPASS") and not GEX_DEV_ENABLED


def debug_only(func):
    """decorator to mark a call as a no-op in production mode (when __debug__ is False)"""
    if PACKAGED:
        return lambda *args, **kwargs: None
    return func


class FileWatcher(QtCore.QObject):
    """Watches files in the filesystem for changes."""

    # Signal emitted when the watched file is modified
    file_changed = Signal(str)

    def __init__(self, file_names, parent=None):
        """Creates a new instance.

        :param file_names list of files to watch
        :param parent parent of this object
        """
        QtCore.QObject.__init__(self, parent)
        self._file_names = file_names
        self._last_size = {}
        for fname in self._file_names:
            self._last_size[fname] = 0

        self._is_running = True
        self._watch_thread = threading.Thread(target=self._monitor, daemon=False)
        self._watch_thread.name = "file watcher"
        self._watch_thread.start()

    def stop(self):
        """Terminates the thread monitoring files."""
        self._is_running = False
        gremlin.util.safeJoin(self._watch_thread)
        self._watch_thread = None

    def _monitor(self):
        """Continuously monitors files for change."""
        while self._is_running:
            for fname in self._file_names:
                stats = os.stat(fname)
                if stats.st_size != self._last_size[fname]:
                    self._last_size[fname] = stats.st_size
                    self.file_changed.emit(fname)
            time.sleep(1)


def is_user_admin():
    """Returns whether or not the user has admin privileges.

    :return True if user has admin rights, False otherwise
    """
    return ctypes.windll.shell32.IsUserAnAdmin() == 1


def axis_calibration(value, minimum, center, maximum):
    """Returns the calibrated value for a normal style axis.

    :param value the raw value to process range -1 to +1
    :param minimum the minimum value of the axis
    :param center the center value of the axis
    :param maximum the maximum value of the axis
    :return the calibrated value in [-1, 1] corresponding to the
        provided raw value
    """

    value = clamp(value, -1.0, 1.0)

    if center is None:
        # if no center provided, use the slider function with no center
        return slider_calibration(value, minimum, maximum)

    if value < center:
        div = float(center - minimum)
        if div == 0.0:
            return 0.0
        return (value - center) / div + 0.0
    else:
        div = float(maximum - center)
        if div == 0.0:
            return 0.0
        return (value - center) / div + 0.0


def slider_calibration(value, minimum, maximum):
    """Returns the calibrated value for a slider type axis.

    :param value the raw value to process
    :param minimum the minimum value of the axis
    :param maximum the maximum value of the axis
    :return the calibrated value in [-1, 1] corresponding to the
        provided raw value
    """
    value = scale_to_range(value, minimum, maximum)
    return value


def create_calibration_function(minimum, center, maximum):
    """Returns a calibration function appropriate for the provided data.

    :param minimum the minimal value ever reported
    :param center the value in the neutral position
    :param maximum the maximal value ever reported
    :return function which returns a value in [-1, 1] corresponding
        to the provided raw input value
    """
    if center is None or minimum == center or maximum == center:
        return lambda x: slider_calibration(x, minimum, maximum)
    else:
        return lambda x: axis_calibration(x, minimum, center, maximum)


def truncate(text, left_size, right_size):
    """Returns a truncated string matching the specified character counts.

    :param text the text to truncate
    :param left_size number of characters on the left side
    :param right_size number of characters on the right side
    :return string truncated to the specified character counts if required
    """
    if len(text) < left_size + right_size:
        return text

    return f"{text[:left_size]}...{text[-right_size:]}"


def script_path():
    """Returns the path to the scripts location.

    :return path to the scripts location
    """
    return get_root_folder()


_user_profile_path: str = None


def userprofile_path():
    """Returns the path to the user's profile folder, %userprofile%."""

    global _user_profile_path
    if _user_profile_path is not None:
        return _user_profile_path

    import gremlin.config

    config = gremlin.config.Configuration()
    path = config.data_path()

    _user_profile_path = path

    if not os.path.isdir(path):
        # profile folder does not exist - see if we can create it from the original profile
        source_path = os.path.abspath(os.path.join(os.getenv("userprofile"), config.GEX_PROFILE_FOLDER))
        if os.path.isdir(source_path):
            try:
                # copy from original profile
                shutil.copytree(source_path, path)
                syslog.info(f"First run - copied {config.GEX_PROFILE_FOLDER} profiles to {config.GEX_PROFILE_FOLDER}")
            except Exception as error:
                syslog.error(f"Unable to copy profile from Joystick Gremlin to {config.GEX_PROFILE_FOLDER}:\n{error}")
        if not os.path.isdir(path):
            try:
                # just create it
                os.mkdir(path)
            except Exception as error:
                syslog.error(f"Unable to create profile folder for {config.GEX_PROFILE_FOLDER}:\n{error}")

        if not os.path.isdir(path):
            from gremlin.error import GremlinError

            raise GremlinError(f"Critical error: Unable to create profile folder: {path}")

    return os.path.normcase(path)


def copy_tree_if_newer(src: str, dst: str):
    """Copies a directory tree from src to dst, only if the source files
    are newer than the destination files or if the destination file does not exist.
    """
    if os.path.exists(dst):
        for item in os.listdir(src):
            s = os.path.join(src, item)
            d = os.path.join(dst, item)
            if os.path.isdir(s):
                copy_tree_if_newer(s, d)
            else:
                if not os.path.exists(d) or os.stat(s).st_mtime > os.stat(d).st_mtime:
                    shutil.copy2(s, d)  # copy with metadata
    else:
        shutil.copytree(src, dst)


def resource_path(relative_path: str):
    """Get absolute path to resource, handling development and pyinstaller
    based usage.

    :param relative_path the relative path to the file of interest
    :return properly normalized resource path
    """
    base_path = script_path()
    return os.path.normcase(os.path.join(base_path, relative_path))


def display_error(msg):
    """Displays the provided error message to the user.

    :param msg the error message to display
    """

    # verify an application exist
    app = QtWidgets.QApplication.instance()
    app_created = False
    if not app:
        app = QtWidgets.QApplication()
        app_created = True

    QtWidgets.QApplication.restoreOverrideCursor()

    box = QtWidgets.QMessageBox(
        QtWidgets.QMessageBox.Critical,
        "Joystick Gremlin Ex Error",
        msg,
        QtWidgets.QMessageBox.Ok,
    )
    box.exec()

    if app_created:
        app.quit()


def log(msg):
    """Logs the provided message to the user log file.

    :param msg the message to log
    """
    logging.getLogger("user").debug(str(msg))


def log_sys(msg):
    """logs to the system log"""
    syslog.info(str(msg))


def log_info(msg):
    """logs to the system log"""
    syslog.info(str(msg))


def log_sys_warn(msg):
    """logs to the system log"""
    syslog.warning(str(msg))


def log_sys_error(msg):
    """logs to the system error log"""
    syslog.error(str(msg))


def format_name(name):
    """Returns the name formatted as valid python variable name.

    :param name the name to format
    :return name formatted to be suitable as a python variable name
    """
    return re.sub("[^A-Za-z]", "", name.lower()[0]) + re.sub("[^A-Za-z0-9]", "", name.lower()[1:])


def valid_python_identifier(name):
    """Returns whether a given name is a valid python identifier.

    :param name the name to check for validity
    :return True if the name is a valid identifier, False otherwise
    """
    return re.match(r"^[^\d\W]\w*\Z", name) is not None


def valid_integer_string(text):
    return re.match(r"^-?\d+$", text) is not None


def clamp(value, min_val=-1.0, max_val=1.0):
    """Returns the value clamped to the provided range.

    :param value the input value
    :param min_val minimum value (can be null)
    :param max_val maximum value (can be null)
    :return the input value clamped to the provided range
    """
    if min_val is not None and max_val is not None:
        if min_val > max_val:
            min_val, max_val = max_val, min_val

    if min_val is not None:
        if value < min_val:
            value = min_val
    if max_val is not None:
        if value > max_val:
            value = max_val
    return value


def hat_tuple_to_direction(value):
    """Converts a hat event direction value to it's textual equivalent.

    :param value direction tuple from a hat event
    :return textual equivalent of the event tuple
    """
    lookup = {
        (0, 0): "center",
        (0, 1): "north",
        (1, 1): "north-east",
        (1, 0): "east",
        (1, -1): "south-east",
        (0, -1): "south",
        (-1, -1): "south-west",
        (-1, 0): "west",
        (-1, 1): "north-west",
    }
    return lookup[value]


def hat_index_to_tuple(index):
    lookup = {
        "center": (0, 0),
        "north": (0, 1),
        "north-east": (1, 1),
        "east": (1, 0),
        "south-east": (1, -1),
        "south": (0, -1),
        "south-west": (-1, -1),
        "west": (-1, 0),
        "north-west": (-1, 1),
    }
    keys = list(lookup.keys())
    if index < len(keys):
        return lookup[keys[index]]
    return None


def hat_tuples():
    lookup = {
        (0, 0): "center",
        (0, 1): "north",
        (1, 1): "north-east",
        (1, 0): "east",
        (1, -1): "south-east",
        (0, -1): "south",
        (-1, -1): "south-west",
        (-1, 0): "west",
        (-1, 1): "north-west",
    }
    return list(lookup.keys())


def hat_direction_to_name(value):
    lookup = {
        (0, 0): "center",
        (0, 1): "north",
        (1, 1): "north-east",
        (1, 0): "east",
        (1, -1): "south-east",
        (0, -1): "south",
        (-1, -1): "south-west",
        (-1, 0): "west",
        (-1, 1): "north-west",
    }
    if value in lookup:
        return lookup[value]
    return None


def hat_direction_to_tuple(value):
    """Converts a direction string to a tuple value.

    :param value textual representation of a hat direction
    :return tuple corresponding to the textual direction
    """
    lookup = {
        "center": (0, 0),
        "north": (0, 1),
        "north-east": (1, 1),
        "east": (1, 0),
        "south-east": (1, -1),
        "south": (0, -1),
        "south-west": (-1, -1),
        "west": (-1, 0),
        "north-west": (-1, 1),
    }
    value = value.casefold()
    if value in lookup:
        return lookup[value]
    return None


"""
workaround to QT's deferred delete mechanism for QWidget objects to keep python references in sync with QT's C++ references
most of the problems with QT's memory management arise from its deferred delete mechanism for QWidget objects and teardown
planning is required to avoid dangling references and ensure proper cleanup of QWidget objects.

"""

_logtabs = ""
_cleaned_widgets = []
_gc_holds = 0
_pinned_deletes = []
_pinned_stuck = []
_pin_release_scheduled = False
_PIN_TURNS = 8


@debug_only
def _trace(label: str) -> None:
    """Append one crash-trail breadcrumb. Never raises."""
    try:
        from gremlin.diagnostics import breadcrumb

        breadcrumb(label)
    except Exception:
        pass


def install_idle_collector():
    """Leave cyclic collection off for the life of the process.

    Collecting a Python-owned QWidget runs ~QWidget. That destructor calls
    Qt6Widgets through a QObjectData vtable and faults, whether the collection
    starts inside json.load, inside a layout query, or from a timer between
    events. Refcount frees still run. Cycles are kept until exit.
    """
    gc.disable()


def hold_cyclic_gc(fn):
    """Keep cyclic collection off across this rebuild.

    install_idle_collector already disables it for the process. This hold
    disables it again so a later gc.enable() cannot arm a collection while
    the rebuild is still on the stack.
    """

    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        _hold_cyclic_gc()
        try:
            return fn(*args, **kwargs)
        finally:
            _release_cyclic_gc()

    return wrapped


def _hold_cyclic_gc():
    global _gc_holds
    _gc_holds += 1
    gc.disable()


def _release_cyclic_gc():
    global _gc_holds
    _gc_holds -= 1
    _gc_holds = max(_gc_holds, 0)


def _pin_deleted_widget(widget):
    """Keep a wrapper alive until Qt has processed its deferred delete."""
    global _pin_release_scheduled
    _pinned_deletes.append([widget, 0])
    if _pin_release_scheduled:
        return
    _pin_release_scheduled = True
    QtCore.QTimer.singleShot(0, _release_pinned_deletes)


def _release_pinned_deletes():
    global _pin_release_scheduled, _pinned_deletes
    batch = _pinned_deletes
    _pinned_deletes = []
    kept = []
    finished = []
    for widget, turns in batch:
        turns += 1
        if widget is None or not Shiboken.isValid(widget):
            finished.append(widget)
        elif turns >= _PIN_TURNS:
            _pinned_stuck.append(widget)
        else:
            kept.append([widget, turns])
    finished.clear()
    _pinned_deletes.extend(kept)
    if _pinned_deletes:
        QtCore.QTimer.singleShot(0, _release_pinned_deletes)
        return
    _pin_release_scheduled = False


def clear_layout(layout):
    """removes all widgets and layouts from the given layout"""
    if isinstance(layout, QtWidgets.QLayout):
        _clear_layout(layout)


def _clear_layout(layout):
    """clear all widgets and layouts from the given layout"""
    if not layout or not Shiboken.isValid(layout):
        return
    for index in reversed(range(layout.count())):
        item = layout.takeAt(index)
        widget = item.widget()
        if widget is not None and Shiboken.isValid(widget):
            delete_widget(widget)
        elif item.layout():
            _clear_layout(item.layout())


def delete_widget(widget: QtWidgets.QWidget):
    """removes a widget from memory - calls teardown methods if available on the object to avoid a desync between python and QT memory management"""
    if widget and Shiboken.isValid(widget):
        # Pin before teardown. Dropping the last Python reference here lets the
        # cyclic collector run ~QWidget inside the rebuild that is still on the stack.
        _pin_deleted_widget(widget)
        widget.hide()  # hide the widget from the UI
        # clear any widget layout to release contents as well
        if hasattr(widget, "unhook"):
            widget.unhook()
        if hasattr(widget, "_cleanup_ui"):
            widget._cleanup_ui()
        # Do not setParent(None) — that creates a transient top-level HWND flash.
        widget.deleteLater()  # tell QT to free the widget from memory


def clear_widget_references(instance):
    """cleans up widget references in instances"""
    for name, value in list(vars(instance).items()):
        if isinstance(value, QtWidgets.QWidget):
            setattr(instance, name, None)


def get_widget_references(instance, type: type = QtWidgets.QWidget) -> list:
    """returns a list of widget references in the given instance"""
    widgets = []
    for name, value in list(vars(instance).items()):
        if isinstance(value, QtWidgets.QWidget):
            if type is None or isinstance(value, type):
                widgets.append(value)
    return widgets


def get_layout_widgets(layout: QtWidgets.QLayout) -> list:
    """returns a list of layout widgets"""
    widgets = []
    if layout and Shiboken.isValid(layout):
        index = layout.count()
        while index >= 0:
            child = layout.itemAt(index)
            if child is not None and Shiboken.isValid(child):
                if child.layout():
                    widgets.extend(get_layout_widgets(child.layout()))
                elif child.widget():
                    widget = child.widget()
                    if Shiboken.isValid(widget):
                        widgets.append(widget)
            index -= 1

    return widgets


def dumpWidgets(widget, title=None):
    """outputs layout contents to the log file"""
    layout = widget.layout() if isinstance(widget, QtWidgets.QWidget) else widget
    if layout:
        widgets = get_layout_widgets(layout)
        if title:
            syslog.info(f"---------------- widget dump for {title}--------------------")
        else:
            syslog.info("---------------- widget dump --------------------")
        if widgets:
            for widget in widgets:
                w_text = widget.text() if hasattr(widget, "text") else ""
                w_value = str(widget.value()) if hasattr(widget, "value") else ""
                w_name = widget.objectName()
                syslog.info(f"\tWidget: [{type(widget)}] name: [{w_name}] text: [{w_text}] value: [{w_value}]")
        else:
            syslog.info("\tNo widgets.")


def get_layout_horizontal_size(layout: QtWidgets.QLayout) -> QtCore.QSize:
    """gets the desired size of a layout"""
    widgets = get_layout_widgets(layout)
    size = QtCore.QSize()
    h = 0
    widget: QtWidgets.QWidget
    for widget in widgets:
        w_size = widget.sizeHint()
        wh = w_size.height()
        if wh > h:
            h = wh
        w_size.setHeight(0)
        size += w_size
    size.setHeight(h)
    return size


def layout_contains(layout, widget):
    """true if widget is contained in the given layout"""
    while layout.count() > 0:
        child = layout.takeAt(0)
        if child.layout():
            # sublayout
            if layout_contains(child.layout(), widget):
                return True
        if widget == child:
            return True
    return False


def layout_remove(layout, widget):
    """removes widget from the layout if the layout includes that widget"""
    while layout.count() > 0:
        child = layout.takeAt(0)
        if child.layout():
            # sublayout
            if layout_contains(child.layout(), widget):
                return True
        if widget == child:
            layout.removeWidget(widget)
            return True
    return False


dill_hat_lookup = {
    -1: (0, 0),
    0: (0, 1),
    4500: (1, 1),
    9000: (1, 0),
    13500: (1, -1),
    18000: (0, -1),
    22500: (-1, -1),
    27000: (-1, 0),
    31500: (-1, 1),
}


def load_module(name):
    """Imports  the given module.

    :param name the name of the module
    :return the loaded module
    """
    global g_loaded_modules
    if name in g_loaded_modules:
        importlib.reload(g_loaded_modules[name])
    else:
        g_loaded_modules[name] = importlib.import_module(name)
    return g_loaded_modules[name]


def deg2rad(angle):
    """Returns radian value of the provided angle in degree.

    :param angle angle in degrees
    :return angle in radian
    """
    return angle * (math.pi / 180.0)


def rad2deg(angle):
    """Returns degree value of the provided angle in radian.

    :param angle angle in radian
    :return angle in degree
    """
    return angle * (180.0 / math.pi)


def get_dll_version(path, as_string=True):
    """gets the dll file version number

    :param path - the full path to the file
    :returns file major, file minor, product version major, product version minor as integers
    """
    if not os.path.isfile(path):
        if as_string:
            return None
        return (0, 0, 0, 0)

    try:
        info = GetFileVersionInfo(path, "\\")
        ms = info["FileVersionMS"]
        ls = info["FileVersionLS"]

        f_major = HIWORD(ms)
        f_minor = LOWORD(ms)
        p_major = HIWORD(ls)
        p_minor = LOWORD(ls)

        if as_string:
            return f"{f_major}.{f_minor}.{p_major}.{p_minor}"
        return (f_major, f_minor, p_major, p_minor)
    except Exception:
        syslog = logging.getLogger("system")
        syslog.warning(f"Unable to get file version information due to an OS error for: {path} ")
        return None


def version_valid(v, v_req):
    """compares two versions

    :param v - version as string in x.x.x.x format
    :param r - version required as string in x.x.x.x format

    """

    def compare_version(version1, version2):
        def parse_version(version):
            version_parts = version.split(".")
            version_ints = [int(part) for part in version_parts]
            return version_ints

        v1_parts = parse_version(version1)
        v2_parts = parse_version(version2)
        for i in range(max(len(v1_parts), len(v2_parts))):
            v1_num = v1_parts[i] if i < len(v1_parts) else 0
            v2_num = v2_parts[i] if i < len(v2_parts) else 0

            if v1_num < v2_num:
                return -1  # version1 is smaller
            elif v1_num > v2_num:
                return 1  # version2 is smaller
        return 0  # equal

    return compare_version(v, v_req) >= 0


def grouped(iterable, n):
    """returns n items for a given iterable item"""
    return zip(*[iter(iterable)] * n)


def get_dinput_guid():
    """gets a DirectInput compatible GUID"""
    return parse_guid(get_guid(strip=False, no_brackets=True))


def find_files(root_folder, source_pattern="*") -> list:
    """runs native file search to find files without blowing up on borked sym links in windows unlike rglob - returns full paths to the found file pattern"""
    import subprocess

    if not os.path.isdir(root_folder):
        return []

    try:
        wd = os.getcwd()
        os.chdir(root_folder)
        process = subprocess.Popen(
            ["cmd", "/c", "dir", source_pattern, "/b", "/s"],
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.PIPE,
        )
        out, err = process.communicate()
        os.chdir(wd)
        encoding = "utf-8"
        # the link will be in square brackets
        if out:
            lines = str(out, encoding)
            if lines:
                lines = lines.replace("\r", "")
                lines = lines.split("\n")
                lines = [ln.casefold() for ln in lines if ln]
                return lines
    except Exception as e:
        syslog.error(f"FindFiles: Error in finding files in [{root_folder}] with pattern [{source_pattern}]")
        syslog.error(f"Exception: {e}")
        syslog.error(traceback.format_exc())

    return []


def find_folders(root_folder, source_pattern="*") -> list:
    """looks for a subfolder off the root folder"""
    if not os.path.isdir(root_folder):
        return []

    folders = os.listdir(root_folder)
    return [os.path.join(root_folder, folder) for folder in folders]


@gremlin.singleton_decorator.SingletonDecorator
class SearchCache:
    """file search cache service"""

    def __init__(self):
        self.cache = {}

    @staticmethod
    def _cache_key(file_path, root_folder=None):
        root_folder = os.path.abspath(root_folder) if root_folder else None
        normalized_path = os.path.normcase(os.path.normpath(file_path))
        return (root_folder, normalized_path)

    def find_file(self, file_path, root_folder=None):
        key = self._cache_key(file_path, root_folder)
        if key not in self.cache:
            item = _find_file(file_path, root_folder)
            self.cache[key] = item
            return item
        return self.cache[key]


def find_file(file_path, root_folder=None):
    cache = SearchCache()
    return cache.find_file(file_path, root_folder)


def find_sound(file_path):
    """locates a sound file"""
    root_folder = gremlin.shared_state.root_path
    return find_file(file_path, os.path.join(root_folder, "sounds"))


def find_icon(icon_file):
    """locates an icon file"""
    if os.path.isfile(icon_file):
        return icon_file

    root_folder = get_root_folder()
    # usual locations for images
    folder_list = ["icons", "sounds"]
    for folder in folder_list:
        full_folder = os.path.join(root_folder, folder)
        if os.path.isdir(full_folder):
            new_icon_file = os.path.join(full_folder, icon_file)
            if os.path.isfile(new_icon_file):
                return new_icon_file

    # not found - look in the action or container gfx folders
    import gremlin.plugin_manager

    pm_list = [gremlin.plugin_manager.ActionPlugins(), gremlin.plugin_manager.ContainerPlugins()]
    for pm in pm_list:
        folder_list = pm.getPluginFolderMap().values()
        for folder in folder_list:
            full_folder = os.path.join(folder, "gfx")
            if os.path.isdir(full_folder):
                new_icon_file = os.path.join(full_folder, icon_file)
                if os.path.isfile(new_icon_file):
                    return new_icon_file

    return None


def get_root_folder() -> str:
    """gets the root folder"""
    import os
    import pathlib
    import sys

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        # as exe via pyinstallaler
        application_path = sys._MEIPASS
    else:
        application_path = pathlib.Path(os.path.dirname(__file__)).parent
    return application_path


def find_package_file(file_path):
    """find a package file"""
    syslog = logging.getLogger("system")
    # get the execution folder
    root_folder = None
    if getattr(sys, "frozen", False):
        app = QtWidgets.QApplication.instance()
        root_folder = app.applicationDirPath()
    elif __file__:
        root_folder = os.path.dirname(__file__)

    syslog.info(f"Application Execution folder: {root_folder}")
    return find_file(file_path, root_folder)


def _find_file(file_path, root_folder=None):
    """finds a file"""

    from pathlib import Path

    import gremlin.shared_state
    from gremlin.config import Configuration

    verbose = Configuration().verbose_mode_details

    file_path = file_path.lower().replace("/", os.sep)
    sub_folders = None
    folders = []

    if not root_folder:
        root_folder = gremlin.shared_state.root_path
    if not os.path.isdir(root_folder):
        return None

    # Fast path: if the caller already provided a direct path or a path relative to the root,
    # avoid walking the entire tree before checking the obvious candidate locations.
    direct_candidates = []
    if os.path.isabs(file_path):
        direct_candidates.append(file_path)
    else:
        direct_candidates.extend(
            [
                os.path.join(root_folder, file_path),
                os.path.join(root_folder, os.path.basename(file_path)),
            ]
        )

    for candidate in direct_candidates:
        if os.path.isfile(candidate):
            return candidate

    circuit_breaker = 1000
    if os.sep in file_path:
        # we have folders
        splits = file_path.split(os.sep)
        folders = splits[:-1]
        file_path = splits[-1]
        sub_folders = os.path.join("", *folders)

    files = []
    if not os.path.isfile(file_path):
        # path not found
        file_root, ext = os.path.splitext(file_path)
        if ext:
            extensions = [ext]
        else:
            extensions = [".svg", ".png"]

        for dirpath, dirnames, filenames in os.walk(root_folder):
            # prune hidden folders before descending to reduce the search space and avoid traversing
            # git metadata and other non-user content that won't contain game resources.
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            if any([part.startswith(".") for part in Path(dirpath).relative_to(root_folder).parts]):
                continue
            circuit_breaker -= 1
            if circuit_breaker == 0:
                break
            if sub_folders and not dirpath.endswith(sub_folders):
                continue
            for filename in [f.lower() for f in filenames]:
                for ext in extensions:
                    if filename.endswith(ext) and filename.startswith(file_root):
                        files.append(os.path.join(dirpath, filename))

    if files:
        files.sort(key=lambda x: len(x))  # shortest to largest
        found_path = files.pop(0)  # grab the first one
        if verbose:
            syslog.info(f"Find_files() - found : {found_path} for {file_path}")
        return found_path

    if circuit_breaker == 0:
        syslog.error(f"Find_files() - search exceeded maximum when searching for: {file_path}")

    if verbose or circuit_breaker == 0:
        syslog.error(f"Find_files() failed for: {file_path}")
    return None


def get_icon_path(path):
    """
    gets an icon path

    """

    from gremlin.config import Configuration

    verbose = Configuration().verbose_mode_details

    import gremlin.shared_state

    # be aware of runtime environment
    if path:
        the_path = path.casefold()
    else:
        # no path provided
        return None

    if os.path.isfile(path):
        return path

    if the_path in gremlin.shared_state._icon_path_cache.keys():
        return gremlin.shared_state._icon_path_cache[the_path]

    # root folder
    root_path = get_root_folder()

    # find the file
    if "/" not in the_path and os.sep not in the_path:
        # raw find fine
        icon_file = find_icon(path)
        if not icon_file:
            icon_file = _find_file(the_path, root_path)

        if icon_file and os.path.isfile(icon_file):
            gremlin.shared_state._icon_path_cache[the_path] = icon_file
            return icon_file

    if "icons" in the_path.casefold():
        search_path = [the_path]
    else:
        search_path = [the_path, os.path.normpath(os.path.join("icons", the_path))]
    for stub_path in search_path:
        # syslog.info(f"icon path: {the_path}  root: {root_path}")
        icon_file = os.path.join(root_path, stub_path)
        icon_file = icon_file.replace("/", os.sep).lower()
        if icon_file:
            if os.path.isfile(icon_file):
                if verbose:
                    syslog.info(f"Icon file (straight) found: {icon_file}")
                gremlin.shared_state._icon_path_cache[the_path] = icon_file
                return icon_file
            if not icon_file.endswith(".png"):
                icon_file_png = icon_file + ".png"
                if os.path.isfile(icon_file_png):
                    if verbose:
                        syslog.info(f"Icon file (png) found: {icon_file_png}")
                    gremlin.shared_state._icon_path_cache[the_path] = icon_file_png
                    return icon_file_png
            if not icon_file.endswith(".svg"):
                icon_file_svg = icon_file + ".svg"
                if os.path.isfile(icon_file_svg):
                    if verbose:
                        syslog.info(f"Icon file (svg) found: {icon_file_svg}")
                    gremlin.shared_state._icon_path_cache[the_path] = icon_file_svg
                    return icon_file_svg
            brute_force = find_file(the_path)
            if brute_force and os.path.isfile(brute_force):
                gremlin.shared_state._icon_path_cache[the_path] = brute_force
                return brute_force

    syslog.error(f"Icon file not found: {icon_file}")

    # cache it to avoid the search next time
    gremlin.shared_state._icon_path_cache[the_path] = None

    return None


def load_pixmap(path, size=24, qta_color=None):
    """gets a pixmap from the path"""
    import gremlin.ui.ui_common

    if not path:
        return None

    if isinstance(size, QtCore.QSize):
        desired_size = size
    else:
        desired_size = QtCore.QSize(size, size)

    if isinstance(path, QtGui.QIcon):
        return path.pixmap(desired_size)
    elif isinstance(path, str):
        path = path.casefold()

    # see if a built-in icon
    exts = (".png", ".svg", ".jpg", ".ico", ".bmp")
    is_image = False
    for ext in exts:
        if ext in path:
            is_image = True
            break

    if not is_image:
        if not qta_color:
            qta_color = gremlin.ui.ui_common.Color().normalColor()
        if isinstance(qta_color, str):
            assert qta_color.startswith("#") and len(qta_color) == 7
        icon = None
        try:
            icon = QtGui.QIcon(qta.icon(path, color=qta_color))
        except Exception as e:
            icon = gremlin.util.get_generic_icon()
            syslog.error(
                f"ICON: (load pixmap) QTA reported load error for [{path}] color [{qta_color}], using generic icon"
            )
            syslog.error(traceback.format_exc())

        if icon:
            return icon.pixmap(desired_size)
            # actual_size = icon.actualSize( QtCore.QSize(64, 64))
            # pixmap = icon.pixmap(actual_size) # original size
            # scaled_pixmap = pixmap.scaled(size, size, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
            # return scaled_pixmap

    the_path = get_icon_path(path)
    if the_path:
        # syslog.info(f"load_pixmap(): {the_path}")
        pixmap = QtGui.QPixmap(the_path)
        if pixmap.isNull():
            syslog.warning(f"load_pixmap(): pixmap failed: {the_path}")
            return None
        return pixmap

    # return a dummy pixmap so the code doesn't blow up
    syslog.error(f"load_pixmap(): invalid path: {the_path} {path}")
    icon: QtGui.QIcon = load_icon("ri.error-warning-line", qta_color=gremlin.ui.ui_common.Color().warningColor())
    return icon.pixmap(desired_size)


def load_icon(*paths, use_qta=False, qta_color=None):
    icon = _load_icon(*paths, use_qta=use_qta, qta_color=qta_color)
    if not icon:
        icon = get_generic_icon()
    return icon


def _load_icon(*paths, use_qta=False, qta_color=None):
    """gets an icon (returns a QIcon) - uses the qtawesome library or does a raw file search"""
    import gremlin.config
    import gremlin.shared_state
    import gremlin.ui.ui_common

    verbose = gremlin.config.Configuration().verbose_mode_details
    # verbose = True

    is_dark = gremlin.shared_state.is_dark_theme

    the_path = paths[0]
    if not the_path:
        syslog.warning("ICON: no path provided, using generic icon.")
        return get_generic_icon()
    if isinstance(the_path, QtGui.QIcon):
        return the_path

    _, ext = os.path.splitext(the_path.casefold())

    if ext == ".svg":
        if not os.path.isfile(the_path):
            new_path = find_icon(the_path)
            if not new_path:
                syslog.warning(f"ICON: unable to find icon: [{the_path}], using generic.")
                return get_generic_icon()
            the_path = new_path

        if os.path.isfile(the_path):
            if is_dark:
                dark_path = dark_file(the_path)
                if not os.path.isfile(dark_path):
                    # create the dark version automatically
                    create_dark_svg(the_path, dark_path)
                if os.path.isfile(dark_path):
                    # load the dark equivalent
                    the_path = dark_path

    icon = None
    if ext == "" or ext not in (".png", ".ico", ".svg") or use_qta:
        # assume a QTA icon if no extension
        try:
            if not qta_color:
                qta_color = gremlin.ui.ui_common.Color().normalColor()
            if isinstance(qta_color, str):
                assert qta_color.startswith("#") and len(qta_color) == 7
            try:
                icon = QtGui.QIcon(qta.icon(the_path, color=qta_color))
            except Exception:
                syslog.error(
                    f"ICON: (_load_icon) QTA reported load error for [{the_path}] color [{qta_color}], using generic icon"
                )
                syslog.error(traceback.format_exc())
                icon = get_generic_icon()

        except Exception:
            pass
    if not icon:
        pixmap = load_pixmap(*paths)
        if not pixmap or pixmap.isNull():
            if verbose:
                syslog.info(f"LoadIcon() using generic icon - failed to locate: {paths}")
            return get_generic_icon()

        icon = QtGui.QIcon()
        icon.addPixmap(pixmap, QtGui.QIcon.Normal)
        if verbose:
            syslog.info(f"LoadIcon() found icon: {paths}  path: {toUrl(the_path)}")

    return icon


def dark_file(image_path):
    """gets the dark file name for an icon, if it exists"""
    the_path = image_path.casefold()
    dirname, basefile = os.path.split(the_path)
    basename, ext = os.path.splitext(basefile)
    if not basename.startswith("dark_"):
        return os.path.join(dirname, f"dark_{basename}{ext}")
    return image_path


def create_dark_svg(source_path, dark_path, hexcolor=""):
    if os.path.isfile(source_path):
        if not os.path.isfile(dark_path):
            new_color = "#CCCCCC"
            new_gray_color = "#AAAAAA"
            new_stroke = "#666666"
            with open(source_path, "r") as fin:
                with open(dark_path, "w") as fout:
                    for line in fin.readlines():
                        line = line.replace("#ffffff", new_stroke)
                        line = line.replace("#666666", new_gray_color)
                        line = line.replace("#000000", new_color)
                        line = line.replace("#000005;", new_color)

                        fout.write(line)
                    fout.flush()
                    fout.close()
                fin.close()


def recolor_icon_pixmap(image_path, color="red"):
    """recolors non-transparent pixels in an icon image
    :Returns: pixmap of the recolored item
    """
    syslog.info(f"Recolor pixmap: {image_path}")
    the_path = get_icon_path(image_path)
    if the_path:
        tmp = QtGui.QImage(the_path)
        if tmp:
            tmp = tmp.convertToFormat(QtGui.QImage.Format.Format_ARGB32)
            if tmp:
                c = QtGui.QColor(color)
                for y in range(tmp.height()):
                    for x in range(tmp.width()):
                        c.setAlpha(tmp.pixelColor(x, y).alpha())
                        tmp.setPixelColor(x, y, color)

                pixmap = QtGui.QPixmap.fromImage(tmp)
                syslog.info("Recolor complete")
                return pixmap
    return None


def load_image(*paths):
    """loads an image"""
    import gremlin.config

    verbose = gremlin.config.Configuration().verbose_mode_details
    the_path = get_icon_path(*paths)
    if the_path:
        if verbose:
            syslog.info(f"LoadImage() found image: {paths}")
        return QtGui.QImage(the_path)
    if verbose:
        syslog.info(f"LoadImage() failed to locate: {paths}")
    return None


def get_generic_icon():
    """gets a generic icon"""
    return load_icon("mdi.alert-circle-outline", qta_color="#FFAE00")  # fallback icon


def write_guid(guid):
    """Returns the string representation of a GUID object.

    :param guid the GUID object to turn into a string
    :return string representation of the guid object
    """
    return normalize_guid(guid)


def safe_read(node, key, type_cast, default_value, unescape: bool = False):
    """Safely reads an attribute from an XML node.

    If the attempt at reading the attribute fails, due to the attribute not
    being present, an exception will be thrown.

    :param node the XML node from which to read an attribute
    :param key the attribute to read
    :param type_cast the type to which to cast the read value, if specified
    :param default_value value to return in case the key is not present
    :param unescape: unescape string value if html encoded (only use if the string is html encoded)
    :return the value stored in the node with the given key
    """
    # Attempt to read the value and if present use the provided default value
    # in case reading fails
    syslog = logging.getLogger("system")
    value = default_value
    if key not in node.attrib:
        if default_value is None:
            match type_cast:
                case str():
                    default_value = ""
                case int():
                    default_value = 0
                case float():
                    default_value = 0.0
                case bool():
                    default_value = False
                case _:
                    pass

        return default_value
    else:
        value = node.get(key)

    if type_cast is not None:
        try:
            if type_cast is bool and isinstance(value, str):
                value = value.strip().casefold()
                value = value == "true"
            else:
                if value == "none" or value == "None":
                    value = None
                elif value == "special":
                    value = 0
                else:
                    try:
                        if type_cast is int and isinstance(value, str) and isNumeric(value):
                            value = int(float(value))
                        elif type_cast is float and isinstance(value, str) and isNumeric(value):
                            value = float(value)
                        elif unescape and type_cast is str and isinstance(value, str):
                            value = html.unescape(value)

                        else:
                            value = type_cast(value)
                    except Exception:
                        syslog.error(
                            f"XML: safe read - unable to convert type: {type_cast} value: [{value}] - using default: {default_value}"
                        )
                        value = default_value

        except ValueError:
            msg = f"XML: Failed casting '{value}' to type '{type_cast!s}'"
            syslog.error(msg)
            raise error.ProfileError(msg)
    return value


def safe_format(value, data_type, formatter=str, escape: bool = False):
    """Returns a formatted value ensuring type correctness.

    This function ensures that the value being formatted is of correct type
    before attempting formatting. Raises an exception on non-matching data
    types.

    :param value the value to format
    :param data_type expected data type of the value
    :param formatter function to format value with
    :return value formatted according to formatter
    """
    if value is None:
        return "none"
    if data_type is int:
        return str(value)
    elif data_type is float:
        value = float(value)
        return f"{value:0.8f}"
    elif data_type is bool:
        if isinstance(value, str) and isNumeric(value):
            value = float(value) != 0
        else:
            return formatter(bool(value))
    elif data_type is str and escape:
        # safe format for xml
        return html.escape(value)

    if isinstance(value, data_type):
        return formatter(value)
    else:
        raise error.ProfileError(f'Value "{value}" has type {type(value)} when {data_type} is expected')


def get_xml_child(node, tag: str, multiple=False):
    """gets a specific xml child node by tag - None if not found

    :param: multiple - if set, returns all matching subnodes as a list, blank list if nothing found - if not set, returns None or the first node found

    """

    value = tag.casefold()
    if multiple:
        nodes = []
        for child in list(node):
            if child.tag is not ElementTree.Comment:
                if child.tag.casefold() == value:
                    nodes.append(child)
        return nodes

    for child in list(node):
        if child.tag is ElementTree.Comment:
            continue
        if child.tag.casefold() == value:
            return child
    return None


def get_xml_parent(node, tag: str):
    """gets the first parent node of that tag"""
    _value = tag.casefold()
    parent = node.getparent()
    while parent is not None:
        if parent.tag.casefold() == tag:
            return parent
        parent = parent.getparent()
    return None


def get_xml_mode(node):
    """gets the mode from a parent xml node"""
    import gremlin.shared_state

    # grab the mode
    mode_node = node
    while mode_node is not None and mode_node.tag in ("mode", "state"):
        mode_node = mode_node.getparent()

    if mode_node is not None:
        if mode_node.tag == "state":
            mode = gremlin.shared_state.master_mode
        else:
            mode = mode_node.get("name")
        return mode

    return None


def get_xml_input_data(node, extra_data=None):
    """for a given XML node, find in the parent hierarchy of a profile the device_guid, mode, input_type and input_id

    :param node: the child node
    :returns: (device_guid, input_type, input_id, mode)

    """
    from gremlin.input_types import InputType

    device_guid = None
    device_type = None
    input_id = None
    mode = None
    input_type = None

    device_node = node
    while device_node is not None and device_node.tag != "device":
        device_node = device_node.getparent()

    if device_node is not None:
        device_guid = parse_guid(device_node.get("device-guid"))
        device_type = device_node.get("type")

    # grab the mode
    mode_node = node
    while mode_node is not None and mode_node.tag != "mode":
        mode_node = mode_node.getparent()

    if mode_node is not None:
        mode = mode_node.get("name")

    # grab the input type and input id this applies to
    input_node = node
    tags = ["axis", "button", "hat", "osc", "midi", ]

    n = input_node
    while n is not None and n.tag  not in tags:
        n = n.getparent()

    if n is not None:
        match n.tag:
            case "axis":
                input_type = InputType.JoystickAxis
                input_id = safe_read(n, "id", int, 0)
            case "button":
                input_type = InputType.JoystickButton
                input_id = safe_read(n, "id", int, 0)
            case "hat":
                input_type = InputType.JoystickHat
                input_id = safe_read(n, "id", int, 0)
            case "osc":
                child = get_xml_child(n, "input")
                input_type = InputType.OpenSoundControl
                input_id = str(parse_guid(child.get("guid")))
            case "midi":
                child = get_xml_child(n, "input")
                input_type = InputType.Midi
                input_id = str(parse_guid(child.get("guid")))


    return (device_guid, input_type, input_id, mode)


def parse_guid(value) -> dinput.GUID:
    """Reads a string GUID representation into the internal data format.

    This transforms a GUID of the form {B4CA5720-11D0-11E9-8002-444553540000}
    into the underlying raw and exposed objects used within Gremlin.

    :param value the string representation of the GUID
    :param dinput.GUID object representing the provided value
    """
    import dinput

    try:
        if value is None or value == "None" or not value:
            value = None
        elif isinstance(value, dinput.GUID):
            pass
        elif isinstance(value, uuid.UUID):
            value = dinput.GUID(value.int)
        elif hasattr(value, "toId"):
            # Handle _GUID-like objects and any wrapper exposing a canonical id.
            value = dinput.GUID(value.toId())
        else:
            if not isinstance(value, str):
                value = str(value)
            if len(value) < 32:
                value = None
            else:
                tmp = uuid.UUID(value)
                try:
                    value = dinput.GUID(tmp.int)
                except Exception:
                    value = None
    except Exception:
        syslog.error(f"Failed parsing GUID from value [{value!r}]")
        raise ValueError(f"Failed parsing GUID from value [{value!r}]")

    assert value is None or isinstance(value, dinput.GUID), "conversion failed"
    return value


def parse_bool(value, default_value=False):
    """Returns the boolean representation of the provided value.

    :param value the value as string to parse
    :param default_value value to return in case no valid value was provided
    :return representation of value as either True or False
    """
    # Terminate early if the value is None to start with, i.e. we know it will
    # fail
    if value is None:
        return default_value

    # Attempt to parse the value
    try:
        if isNumeric(value):
            int_value = int(float(value))
            if int_value in [0, 1]:
                return int_value == 1
            else:
                raise error.ProfileError(f"Invalid bool value used: {value}")
        else:
            value = value.lower()
            if value in ["true", "false"]:
                return value == "true"
            else:
                raise error.ProfileError(f"Invalid bool value used: {value}")
    except ValueError:
        value = value.lower()
        if value in ["true", "false"]:
            return value == "true"
        else:
            raise error.ProfileError(f"Invalid bool value used: {value}")
    except TypeError:
        raise error.ProfileError(f"Invalid type provided: {type(value)}")


def read_guid(node, key, default_value=None) -> uuid.UUID:
    """reads a GUID"""

    if key in node.attrib:
        try:
            s_guid = node.get(key)
            # return dinput.GUID(s_guid)
            return uuid.UUID(s_guid)
        except Exception:
            pass
    return default_value


def read_bool(node, key, default_value=False):
    """Attempts to read a boolean value.

    If there is an error when reading the given field from the node
    the default value is returned instead.

    :param node the node from which to read the value
    :param key the key to read from the node
    :param default_value the default value to return in case of errors
    """
    if key in node.attrib:
        return parse_bool(node.get(key), default_value)
    return default_value


def byte_string_to_list(value: str) -> list:
    """converts a text string of sequential bytes separated by a space"""
    tokens = value.split()
    data = []
    for token in tokens:
        try:
            value = int(token, 16)  # expecting a hexadecimal number
            data.append(value)
        except Exception:
            raise ValueError(f"Unable to convert byte string to list, offending value: {token}")

    return data


def byte_list_to_string(data, as_hex=True):
    """converts a byte list to a string"""
    result = ""
    for value in data:
        if as_hex:
            result += f"{value:02x} "
        else:
            result += f"{value} "

    # strip the last space
    result = result[:-1]
    return result


def scale_to_range(
    value,
    source_min=-1.0,
    source_max=1.0,
    target_min=-1.0,
    target_max=1.0,
    invert=False,
):
    """scales a value on one range to the new range

    value: the value to scale
    r_min: the source value's min range
    r_max: the source value's max range
    new_min: the new range's min
    new_max: the new range's max
    invert: true if the value should be reversed
    """
    if value is None:
        return None

    if source_min == source_max:
        syslog.warning("SCALE: scaling failed: source range is identical")
        return value

    # bracket value to input range if outside that range
    if value < source_min:
        value = source_min
    elif value > source_max:
        value = source_max

    if invert:
        result = (((source_max - value) * (target_max - target_min)) / (source_max - source_min)) + target_min
    else:
        result = (((value - source_min) * (target_max - target_min)) / (source_max - source_min)) + target_min
    return result + 0


def list_to_csv(data) -> str:
    """converts an input list to a CSV stream  - returns a single row"""
    if not data:
        return ""
    assert isinstance(data, tuple) or isinstance(data, list)
    import csv
    import io

    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)
    writer.writerow(data)
    return output.getvalue().strip()  # remove new lines


def floatlist_to_csv(data, decimals=3) -> str:
    """converts an input list to a CSV stream  - returns a single row"""
    if not data:
        return ""
    assert isinstance(data, tuple) or isinstance(data, list)
    import csv
    import io

    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)
    writer.writerow([f"{x:.{decimals}f}" if isinstance(x, float) else x for x in data])
    return output.getvalue().strip()  # remove new lines


def csv_to_list(value) -> list:
    """converts a single row csv input to a list"""
    if value:
        import csv
        import io

        input = io.StringIO(value)
        try:
            reader = csv.reader(input, delimiter=",")
            for row in reader:
                return row
        except Exception:
            syslog.error(f"Unable to convert data stream {value} to a list")
    return []


def csv_to_floatlist(value) -> list:
    """converts a single row csv input to a list of floating point values"""
    if value:
        import csv
        import io

        input = io.StringIO(value)
        try:
            reader = csv.reader(input, delimiter=",")
            for row in reader:
                values = [float(v) for v in row]
                return values
        except Exception:
            syslog.error(f"Unable to convert data stream {value} to a list")
    return []


def compare_path(a, b):
    """compare two paths"""
    if a is None and b is None:
        return True
    if a is None:
        return False
    if b is None:
        return False
    af = a.replace("\\", "/").casefold().strip()
    bf = b.replace("\\", "/").casefold().strip()
    return af == bf


def fix_path(a):
    if a:
        return a.replace("\\", "/").casefold().strip()
    return a


def compare_nocase(a: str, b: str):
    """compares two strings - not case sensitive"""
    if a is None and b is None:
        return True
    if a == "" and b == "":
        return True
    return a.casefold() == b.casefold()


def getSignal(oObject: QtCore.QObject, signal_name: str):
    """gets a reference to an object signal"""
    if oObject is None:
        return False
    oMetaObj = oObject.metaObject()
    for i in range(oMetaObj.methodCount()):
        oMetaMethod = oMetaObj.method(i)
        if not oMetaMethod.isValid():
            continue
        if oMetaMethod.methodType() == QtCore.QMetaMethod.Signal and oMetaMethod.name() == signal_name:
            return oMetaMethod
    return None


def isSignalConnected(oObject: QtCore.QObject, signal_name: str):
    """true if a signal is connected"""
    if oObject is None:
        return False
    mm = getSignal(oObject, signal_name)
    return mm is not None and oObject.isSignalConnected(mm)


def centerDialog(dialog: QtWidgets.QDialog, width: int | None = None, height: int | None = None, parent=None):
    """centers the dialog on top of the UI"""
    # Display the dialog centered in the middle of the UI
    import gremlin.shared_state

    root = dialog

    if width is None:
        width = dialog.width()
    if height is None:
        height = dialog.height()

    if parent:
        geom = parent.geometry()
    else:
        if not root.parent():
            if gremlin.shared_state.ui is not None:
                geom = gremlin.shared_state.ui.geometry()
            else:
                screen = root.screen() or QtGui.QGuiApplication.primaryScreen()
                if screen is None:
                    return
                geom = screen.availableGeometry()
        else:
            while root.parent():
                root = root.parent()
            geom = root.geometry()

    dialog.move(geom.center() - dialog.rect().center())


def swapext(path, ext=None, prefix="", suffix=""):
    """replaces a file extension with a different one with an additional prefix / suffix"""
    dirname, filename = os.path.split(path)
    base, old_ext = os.path.splitext(filename)
    if ext:
        if ext != "" and not ext.startswith("."):
            ext = "." + ext
    else:
        ext = old_ext
    if dirname:
        return os.path.normpath(os.path.join(dirname, prefix + base + suffix + ext).casefold())
    return os.path.normpath((prefix + base + suffix + ext).casefold())


def get_ext(path):
    # gets an extension
    _, filename = os.path.split(path)
    _, ext = os.path.splitext(filename)
    if ext:
        return ext.lower()
    return None


def strip_ext(path):
    if path:
        tokens = path.split(".")
        return tokens[0]
    return ""


def swap_ext(path, ext=None, prefix="", suffix=""):
    return swapext(path, ext, prefix, suffix)


def write_profile_json(path, data: dict) -> bool:
    """Replace a profile JSON sidecar only after its full contents are written."""
    path = QtCore.QDir.fromNativeSeparators(os.path.normpath(path))
    content = json.dumps(data, sort_keys=True, indent=4).encode("utf-8")
    output = QtCore.QSaveFile(path)
    if (
        not output.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        or output.write(content) != len(content)
        or not output.commit()
    ):
        syslog.warning("Profile: could not write JSON sidecar %s: %s", path, output.errorString())
        return False
    return True


def get_next_file(path: str, max_index=100, roundrobin: bool = True, delete=True):
    if os.path.isfile(path):
        index = 1
        width = len(str(max_index))
        current = swap_ext(path, suffix=f".{index:0{width}}")
        file_list = []
        while os.path.isfile(current):
            file_list.append(current)
            index += 1
            if index > max_index:
                # round robin the file
                if roundrobin and file_list:
                    # get the oldest file
                    flist = [(fname, os.path.getmtime(fname)) for fname in file_list]
                    flist.sort(key=lambda x: x[1])  # oldest first
                    blitz, _ = flist[0]
                    if delete:
                        try:
                            os.unlink(blitz)
                        except Exception:
                            syslog.error(f"NEXT: roundrobin: unable to delete file: {blitz}")
                            return None
                    return blitz

                return None
            current = swap_ext(path, suffix=f".{index:0{width}}")
    else:
        current = path  # no index
    return current


def display_file(path):
    """opens a file in the current editor associated with the extension"""
    import webbrowser

    if os.path.isfile(path):
        webbrowser.open(path)
    else:
        syslog.error(f"DISPLAYFILE: warning: file not found: {path}")


def open_folder(path):
    """opens the folder for a file or folder in explorer"""
    path = os.path.normpath(path)
    if os.path.isfile(path):
        path = os.path.dirname(path)
    if os.path.isdir(path):
        os.startfile(path)


def debug_pickle(instance, exception=None, string="", first_only=True):
    """
    Recursively go through all attributes of instance and return a list of whatever
    can't be pickled.

    Set first_only to only print the first problematic element in a list, tuple or
    dict (otherwise there could be lots of duplication).
    """
    problems = []
    import dill

    if isinstance(instance, tuple) or isinstance(instance, list):
        for k, v in enumerate(instance):
            try:
                dill.dumps(v)
            except BaseException as e:
                problems.extend(debug_pickle(v, e, string + f"[{k}]"))
                if first_only:
                    break
    elif isinstance(instance, dict):
        for k in instance:
            try:
                dill.dumps(k)
            except BaseException as e:
                problems.extend(debug_pickle(k, e, string + f"[key type={type(k).__name__}]"))
                if first_only:
                    break
        for v in instance.values():
            try:
                dill.dumps(v)
            except BaseException as e:
                problems.extend(debug_pickle(v, e, string + f"[val type={type(v).__name__}]"))
                if first_only:
                    break
    else:
        try:
            for k, v in instance.__dict__.items():
                try:
                    dill.dumps(v)
                except BaseException as e:
                    print(k)
                    problems.extend(debug_pickle(v, e, string + "." + k))
        except Exception:
            # ignore types that have no attributes
            pass

    # if we get here, it means pickling instance caused an exception (string is not
    # empty), yet no member was a problem (problems is empty), thus instance itself
    # is the problem.
    if string != "" and not problems:
        problems.append(string + f" (Type '{type(instance).__name__}' caused: {exception})")

    return problems


def is_close(a, b, tolerance=0.0001):
    """compares two floating point numbers with approximate precision"""
    if a is None and b is None:
        return True
    if a is None and b is not None:
        return False
    return math.isclose(a, b, abs_tol=tolerance)


class _UiMethodDispatcher(QtCore.QObject):
    """One persistent receiver for calls posted by Python worker threads."""

    _called = QtCore.Signal(object, object)

    def __init__(self, app):
        super().__init__()
        self._app = app
        self._called.connect(self._execute, QtCore.Qt.ConnectionType.QueuedConnection)
        self.moveToThread(app.thread())

    @QtCore.Slot(object, object)
    def _execute(self, method, params):
        # Parenting is a mutation of both objects: do it on their owning thread,
        # never in the worker that first creates this dispatcher.
        if self.parent() is None:
            self.setParent(self._app)
        InvokeUiMethod._exec(method, *params)


_ui_method_dispatcher = None
_ui_method_dispatcher_lock = threading.Lock()


class InvokeUiMethod:
    """Invoke on the UI thread without allocating a QObject for every call."""

    def __init__(
        self,
        method: Callable,
        p0=None,
        p1=None,
        p2=None,
        p3=None,
        p4=None,
        p5=None,
        p6=None,
        p7=None,
    ):
        """Invokes a method on the main ui thread.

        :params: method: lambda expression

        """

        assert method is not None, "Method not provided"
        params = (p0, p1, p2, p3, p4, p5, p6, p7)
        if is_ui_thread():
            self._exec(method, *params)
            return

        app = QtWidgets.QApplication.instance()
        if app is None or QtCore.QCoreApplication.closingDown():
            return

        global _ui_method_dispatcher
        with _ui_method_dispatcher_lock:
            if _ui_method_dispatcher is None or not Shiboken.isValid(_ui_method_dispatcher):
                _ui_method_dispatcher = _UiMethodDispatcher(app)
            dispatcher = _ui_method_dispatcher
        # The queued payload owns the callable and arguments until delivery.
        dispatcher._called.emit(method, params)

    @staticmethod
    def _exec(method, p0, p1, p2, p3, p4, p5, p6, p7):
        receiver = getattr(method, "__self__", None)
        if isinstance(receiver, QtCore.QObject) and not Shiboken.isValid(receiver):
            # A queued bound method keeps its Python wrapper alive, but its
            # C++ widget may already have been deleted by the time we get here.
            return
        try:
            sig = inspect.signature(method)
            pcount = len(sig.parameters)
        except ValueError, TypeError:
            # built in C function, signature cannot be inspected
            pcount = 0

        match pcount:
            case 0:
                method()
            case 1:
                method(p0)
            case 2:
                method(p0, p1)
            case 3:
                method(p0, p1, p2)
            case 4:
                method(p0, p1, p2, p3)
            case 5:
                method(p0, p1, p2, p3, p4)
            case 6:
                method(p0, p1, p2, p3, p4, p5)
            case 7:
                method(p0, p1, p2, p3, p4, p5, p6)
            case 8:
                method(p0, p1, p2, p3, p4, p5, p6, p7)


def is_ui_thread():
    """true if the current thread is the UI thread"""
    app = QtWidgets.QApplication.instance()
    if app is None:
        # Import / early init — no Qt app yet; treat as safe for sync work
        return True
    try:
        # Stable across PySide wrapper identity; `currentThread() == app.thread()`
        # has been observed to disagree with isMainThread() and break marshaling.
        return bool(QtCore.QThread.isMainThread())
    except Exception:
        try:
            current_thread = QtCore.QThread.currentThread()
            ui_thread = app.thread()
            return current_thread is ui_thread or current_thread == ui_thread
        except Exception:
            return False


@debug_only
def assert_ui_thread():
    """throws an assertion if not running on UI thread which is needed for QT"""
    assert is_ui_thread(), "call not on UI thread"


def highlight_qcolor(color: QColor, factor: float = 1.1) -> QColor:
    """
    computes a highlight color from a QT color object

    :param color: a QT color
    :param factor: optional, factor
    :returns: the new QColor object

    """
    h, s, v, a = color.getHsv()
    v = clamp(v * factor, 0, 255)
    new_color = color.fromHsv(h, s, v, a)
    return new_color


def highlight_color(hex_color: str, factor: float = 1.1):
    """'
    computes a highlight color from a hex color

    :param hex_color: a hex color in the format "#aabbcc
    :param factor: optional, factor
    :returns: the new hex color as a string
    """
    import colorsys

    hex_color = hex_color.lstrip("#")
    r, g, b = tuple(int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
    # luminance = 0.299 * r + 0.587 * g + 0.114 * b
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    v = v * factor
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return f"#{r:02x}{g:02x}{b:02x}"


a_90 = math.radians(90)
a_45 = math.radians(45)


def snap_to_grid(
    x: float,
    y: float,
    grid_size: int = 50,
    ref_x: float | None = None,
    ref_y: float | None = None,
) -> tuple[float, float]:
    """snaps a coordinate 0 to 1 to a grid"""
    spacing = 1 / grid_size
    gx = spacing * round(x / spacing)
    gy = spacing * round(y / spacing)

    sx = gx
    sy = gy

    # get the rotational snaps
    if ref_x is not None and ref_y is not None:
        # reference point provided
        dx = x - ref_x
        dy = y - ref_y
        d = math.dist([ref_x, ref_y], [x, y])
        signed_a = math.atan2(dy, dx)
        a = abs(signed_a)
        factor = 1 if signed_a > 0 else -1
        a_t = math.radians(3)

        if a <= a_t:
            # snap horizontal
            sy = ref_y
            sx = x
        elif a_t >= (a_90 - a_t):
            # snap vertical
            sx = ref_x
            sy = y

        elif a >= a_45 - a_t and a <= a_45 + a_t:
            # snap 45 degrees
            sy = ref_y + d * math.sin(a_45) * factor
            sy = ref_x + d * math.cos(a_45) * factor

    return (sx, sy)


def float_to_xml(value: float, decimals=5) -> str:
    """converts a float to a string for xml saving"""
    return f"{value:0.{decimals}f}"


def is_binary_string(data):
    """true if the string is a binary string"""
    if data is None:
        return False
    return isinstance(data, bytes)


def getHostName() -> str:
    """gets the current machine's host name"""
    import socket

    try:
        return socket.getfqdn()
    except Exception:
        return "localhost"


def getHostIp() -> list:
    """gets the list of the current machine's IP address"""
    import socket

    # get the local, non VPN, non loopback address

    try:
        # this can blow up on some systems
        hostname = socket.getfqdn()
        ip_list = socket.gethostbyname_ex(hostname)[2]
        return [ipa for ipa in ip_list if not ipa.startswith("127.")]
    except Exception:
        pass
    # use the old method
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0)
    try:
        s.connect(("10.254.254.254", 1))  # dummy address
        host_ip = s.getsockname()[0]
    except Exception:
        host_ip = "127.0.0.1"
    finally:
        s.close()

    return [host_ip]


def getHostIpSingle():
    import gremlin.config

    host = gremlin.config.Configuration().broadcast_host_ip
    if host == "127.0.0.1":
        if host == "127.0.0.1":
            host = getHostIp()[0]
    return host


def to_byte_string(source) -> tuple:
    """converts a byte string or regular string to (string, bytestring)"""
    if source is None:
        return (None, None)
    if isinstance(source, bytes):
        return (source.decode(), source)
    return (source, source.encode("utf-8"))


class CallbackEvent(QtCore.QEvent):
    """Custom event designed to pass a Python function across threads."""

    EVENT_TYPE = QtCore.QEvent.Type(QtCore.QEvent.registerEventType())

    def __init__(self, callback: Callable[[], None]):
        super().__init__(self.EVENT_TYPE)
        self.callback = callback


class SingleShotInvoker(QtCore.QObject):
    def __init__(self, app):
        super().__init__()
        self._app = app
        # Profile parsing can be the first caller (e.g. gated-axis actions).
        # Python pool threads have no Qt event loop to deliver these callbacks.
        self.moveToThread(app.thread())

    def event(self, event: QtCore.QEvent) -> bool:
        if event.type() == CallbackEvent.EVENT_TYPE:
            if self.parent() is None:
                self.setParent(self._app)
            receiver = getattr(event.callback, "__self__", None)
            if isinstance(receiver, QtCore.QObject) and not Shiboken.isValid(receiver):
                return True
            event.callback()  # Executes safely on the UI thread
            return True
        return super().event(event)


# Global invoker lazily initialized to ensure QApplication exists
_single_shot_invoker = None
_single_shot_invoker_lock = threading.Lock()


def singleShot(callback: Callable[[], None]):
    # syslog.info("single shot util")
    """Fires callback in the UI thread - returns immediately to caller"""
    global _single_shot_invoker
    app = QtCore.QCoreApplication.instance()
    if app is None:
        raise RuntimeError("singleShot requires a Qt application")
    if QtCore.QCoreApplication.closingDown():
        return
    with _single_shot_invoker_lock:
        if _single_shot_invoker is None or not Shiboken.isValid(_single_shot_invoker):
            _single_shot_invoker = SingleShotInvoker(app)
        invoker = _single_shot_invoker

    # Safely posts the event to the UI thread's event loop
    QtCore.QCoreApplication.postEvent(invoker, CallbackEvent(callback))


def cubic_progression(num_points, start, end):
    """computes a cubic progression between two numbers"""
    progression = []
    for i in range(num_points):
        t = i / (num_points - 1)  # Normalized parameter from 0 to 1
        value = start + (end - start) * (3 * t**2 - 2 * t**3)
        progression.append(value)

    return progression


class ResetTimer(threading.Thread):
    """a reusable/resettable timer"""

    def __init__(self, interval, target, args=None, kwargs=None):
        super().__init__()
        self.interval = interval
        self.function = target
        self.args = args if args is not None else []
        self.kwargs = kwargs if kwargs is not None else {}
        self.finished = threading.Event()
        self._is_reset = True
        self._started = False

    def cancel(self):
        """stops the timer"""
        self.finished.set()

    @property
    def started(self) -> bool:
        return self._started

    def run(self):
        self._started = True
        while self._is_reset:
            self._is_reset = False
            self.finished.wait(self.interval)

        if not self.finished.isSet():
            self.function(*self.args, **self.kwargs)
        self.finished.set()
        self._started = False

    def reset(self, interval=None):
        """Reset the timer"""

        if interval is not None:
            self.interval = interval

        self._is_reset = True
        self.finished.set()
        self.finished.clear()


def getPythonVersion() -> str:
    """gets the python environment version as a string"""
    return f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"


def decode(data) -> str:
    """decodes data and handles invalid characters"""
    if data:
        text = data.decode("ascii", errors="replace")
        return text.replace("\ufffd", "")  # remove junk characters
    return ""


def valueInRange(value: float, r1: float, r2: float, exclusive: bool = False) -> bool:
    """true if the value is within bounds, inclusive of boundaries
    :param value: the floating point value to compare
    :param r1: floating point value, first bound
    :param r2: floating point value, second bound
    :param exclusive: include the boundaries in the comparison or not
    :returns: true if in range, false if not

    """
    import gremlin.config

    if value is None or r1 is None or r2 is None:
        return False
    if r1 > r2:
        # swap
        r2, r1 = r1, r2

    if exclusive:
        # do not include boundaries in the comparison
        return value > r1 and value < r2

    # include boundaries in the comparison

    if value > r1 and value < r2:
        # in range
        return True

    # handle floating point comparison resolution at boundary conditions
    decimals = gremlin.config.Configuration().range_comparison_decimals
    # floating point evaluation for tolerance at boundary conditions
    if not decimals:
        return False

    tolerance = 1 / (10**decimals)
    low = math.isclose(value, r1, abs_tol=tolerance)
    if low:
        return True
    high = math.isclose(value, r2, abs_tol=tolerance)
    return high


def validateIp(ip_address: str) -> bool:
    import ipaddress

    try:
        _ip = ipaddress.ip_address(ip_address)
        return True
    except Exception:
        pass
    return False


def create_folder(path) -> bool:
    """creates a folder if it doesn't exist - returns True on ok"""
    if not os.path.isdir(path):
        try:
            os.makedirs(path)
        except OSError as err:
            syslog.error("Error: Creating directory." + path, -1)
            syslog.error(">> {}".format(err))
            return False
    return True


def str_to_bool(str_value) -> bool:
    """converts a boolean string value to a bool because for some reason bool('false') returns True in python..."""
    if str_value:
        str_value = str_value.casefold()
        if str_value == "true":
            return True
        if str_value == "false":
            return False
        if str_value == "1":
            return True
        if str_value == "0":
            return False
        if str_value.isnumeric():
            return int(str_value) > 0
    return False


def isNumeric(input_string):
    """since str.isnumeric is broken, borrowed this from : https://nextjournal.com/avidrucker/detecting-valid-number-strings-in-python"""

    def is_period(input_char):
        return input_char == "."

    def is_hyphen(input_char):
        return input_char == "-"

    def is_zero(input_char):
        return input_char == "0"

    def xs_in_string(pred, input_string):
        return list(filter(pred, input_string))

    def count_xs(pred, input_string):
        return len(xs_in_string(pred, input_string))

    is_digit = str.isdigit

    if input_string is None or len(input_string) == 0:
        return False

    for char in input_string:
        if (char != "-") and (char != ".") and (not char.isdigit()):
            return False

    if count_xs(is_hyphen, input_string) > 1:
        return False

    if (count_xs(is_hyphen, input_string) == 1) and (input_string[0] != "-"):
        return False

    if count_xs(is_digit, input_string) == 0:  # post-refactor
        return False

    if (input_string[0] == ".") or (input_string[-1] == "."):
        return False

    if count_xs(is_period, input_string) > 1:
        return False

    if (input_string[0] == "-") and (input_string[1] == "."):
        return False

    if (len(input_string) > 1) and (
        (
            (input_string[0] == "0") and (input_string[1] != ".")
        )  # eg. "05" number starts with a zero and is followed by another digit (i.e. not a period)
        or (len(input_string) > 2)
        and ((input_string[0] == "-") and (input_string[1] == "0") and (input_string[2] != "."))
    ):  # eg. -01 number starts with a hyphen, followed by a zero, followed by another digit (i.e. not a period)
        return False

    if (input_string[0] == "-") and (count_xs(is_digit, input_string) == count_xs(is_zero, input_string)):
        return False

    return True


def get_guid(strip=True, no_brackets=False) -> str:
    """generates a reasonably lowercase unique guid string"""
    import uuid

    guid = f"{uuid.uuid4()}"
    if strip:
        guid = guid.replace("-", "")
    if no_brackets:
        guid = guid.replace("{", "").replace("}", "")
    return guid


def get_uuid() -> uuid.UUID:
    """gets a unique ID"""
    return uuid.uuid4()


def is_guid(value):
    """verifies the quantity is a valid GUID"""

    if value is None:
        return False

    value = normalize_guid(value)

    if re.match(value, r"^[0-9a-fA-F]{32}$"):
        return True
    return False


def idString(value):
    """converts a value to an id string"""
    if not isinstance(value, str):
        value = str(value)
    value = value.casefold()
    value = value.replace("-", "")
    value = value.replace("{", "").replace("}", "")
    return value


def normalize_guid(device_guid) -> str:
    """normalizes a device GUID to a string"""
    if device_guid is None:
        return None
    if not isinstance(device_guid, str):
        if hasattr(device_guid, "toId"):
            device_guid = device_guid.toId()
        else:
            device_guid = str(device_guid).casefold().replace("-", "").replace("{", "").replace("}", "")
    else:
        # string
        device_guid = device_guid.casefold().replace("-", "").replace("{", "").replace("}", "")
    return device_guid


def to_guid(device_guid) -> dinput.GUID:
    """converts a device guid in whatever form to a dinput GUID"""
    if device_guid is None:
        return None
    if isinstance(device_guid, dinput.GUID):
        return device_guid
    value = dinput.GUID(device_guid)
    # assert str(value) == str(device_guid),"conversion failed"
    return value


def to_uuid(device_guid) -> uuid.UUID:
    """converts a string GUID to a GUID"""
    if device_guid is None:
        return None
    if isinstance(device_guid, uuid.UUID):
        return device_guid
    if isinstance(device_guid, dinput.GUID):
        return uuid.UUID(int=device_guid._guid_int)
    if hasattr(device_guid, "toId"):
        device_guid = device_guid.toId()
    if isinstance(device_guid, str):
        return uuid.UUID(device_guid)
    raise ValueError(f"Unable to convert [{device_guid}] to a UUID")


def compare_guid(id1, id2) -> bool:
    """compares two GUIDs and returns true if equal - the second parameter can be a list of IDs to check against"""
    nid2 = normalize_guid(id2)
    nid1 = normalize_guid(id1)
    return nid2 == nid1


def getTemporaryFile(ext=None):
    """gets a temporary file - the temporary file location is in the user folder"""
    config = gremlin.config.Configuration()
    return config.getTemporaryFile(ext)


def compare_float_lists(l1: list, l2: list):
    """compares two lists of floats - returns True if the lists are different"""
    if l1 is None and l2 is None:
        return False
    if l1 is None or l2 is None:
        return True
    count = len(l1)
    if count != len(l2):
        return True
    for index in range(count):
        v1 = l1[index]
        v2 = l2[index]
        if not is_close(v1, v2):
            return True
    return False


def decorate_filter(filter) -> str:
    """wraps a filter with wildcards if not provided"""
    if filter:
        filter = filter.casefold().strip()
        if "*" not in filter and "?" not in filter:
            filter = f"*{filter}*"  # add wild cards
    return filter


def xmlNodeDepth(node):
    """gets the depth of a given xml node"""
    return _xml_depth(node, 0)


def _xml_depth(node, depth) -> int:
    d = depth
    for child in node:
        d = max(d, _xml_depth(child, depth + 1))
    return d


def _xml_paste_mode(node, extra_data) -> bool:
    """true if the xml should be read in paste mode"""
    return extra_data and "paste" in extra_data


def find_executable(starts_with_name, exe_name):
    """
    performs a windows registry search for the published name of an executable and the executable name
    Warning: not exactly fast as every key is searched.
    Useful when app is not in the search path
    """

    import winreg

    def find_hive(hive, flag, starts_with_name):
        aReg = winreg.ConnectRegistry(None, hive)
        aKey = winreg.OpenKey(
            aReg,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            0,
            winreg.KEY_READ | flag,
        )

        count_subkey = winreg.QueryInfoKey(aKey)[0]

        software_list = []

        for i in range(count_subkey):
            software = {}
            try:
                asubkey_name = winreg.EnumKey(aKey, i)
                asubkey = winreg.OpenKey(aKey, asubkey_name)
                name = winreg.QueryValueEx(asubkey, "DisplayName")[0]
                syslog.info(name)

                if name and name.casefold().startswith(starts_with_name):
                    software["name"] = name
                    try:
                        software["version"] = winreg.QueryValueEx(asubkey, "DisplayVersion")[0]
                    except EnvironmentError:
                        software["version"] = "undefined"
                    try:
                        software["publisher"] = winreg.QueryValueEx(asubkey, "Publisher")[0]
                    except EnvironmentError:
                        software["publisher"] = "undefined"
                    try:
                        software["path"] = winreg.QueryValueEx(asubkey, "InstallLocation")[0]
                    except EnvironmentError:
                        software["path"] = ""
                    software_list.append(software)
            except EnvironmentError:
                continue

        return software_list

    if starts_with_name == "" or exe_name == "":
        return None

    starts_with_name = starts_with_name.casefold()
    # look in 64 bit stuff
    software_list = find_hive(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, starts_with_name)
    if not len(software_list):
        # look in 32 bit stuff
        software_list = find_hive(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, starts_with_name)
    if not len(software_list):
        software_list = find_hive(winreg.HKEY_CURRENT_USER, 0, starts_with_name)

    if len(software_list):
        path = software_list[0]["path"]
        exe = os.path.join(path, exe_name)
        if os.path.exists(exe):
            return exe

    return None


def next_file(file_base, include_extension=True) -> str:
    """gets the next file name

    :param file_base: input file with full path and optional extension
    :param include_extension: if true, the new file has an extension, if false, it does not.
    """
    if not file_base:
        no_ext_file = getTemporaryFile()
        extension = None
    else:
        no_ext_file, extension = os.path.splitext(file_base)
    no_ext_file_base = no_ext_file
    ext_file_base = no_ext_file + extension
    # find the next file index that doesn't exist
    index = 1
    while os.path.isfile(ext_file_base):
        no_ext_file = f"{no_ext_file_base}_{index}"
        ext_file_base = no_ext_file + ".pdf"
        index += 1

    if include_extension:
        return ext_file_base
    return no_ext_file


def save(file_name, text):
    """
    saves text to a file
    - file is overwritten if it exists
    - placed in the user profile folder if no folder is provided
    """
    if not text:
        syslog.warning("SAVE: nothing to write")
        return
    if isinstance(text, bytes):
        text = text.decode()
    if not isinstance(text, str):
        text = f"{text!s}"

    dir_name = os.path.dirname(file_name)
    if not dir_name:
        file_name = os.path.join(userprofile_path(), file_name)
    if os.path.exists(file_name):
        os.unlink(file_name)
    with open(file_name, "w") as f:
        f.write(text)
        f.flush()
        f.close()

    syslog.info(f"File written to: {file_name}")
    return file_name


def save_xml(file_name, root):
    from lxml import etree

    dir_name = os.path.dirname(file_name)
    if not dir_name:
        file_name = os.path.join(userprofile_path(), file_name)
    if os.path.exists(file_name):
        os.unlink(file_name)
    tree = etree.ElementTree(root)
    tree.write(file_name, pretty_print=True, xml_declaration=True, encoding="utf-8")

    syslog.info(f"File written to: {file_name}")
    return file_name


def ansiText(value, color=None, bold=False):
    """converts a value to an ansi colored expression"""
    from gremlin.ui.ui_common import Color

    ansiReset = Color().ansiReset()
    if not color and isinstance(value, bool):
        if value:
            ansiColor = Color().ansiYellow(bold)
        else:
            ansiColor = Color().ansiGreen(bold)
    else:
        match color:
            case "red":
                ansiColor = Color().ansiRed(bold)
            case "green":
                ansiColor = Color().ansiGreen(bold)
            case "yellow":
                ansiColor = Color().ansiYellow(bold)
            case "blue":
                ansiColor = Color().ansiBlue(bold)
            case "magenta":
                ansiColor = Color().ansiMagenta(bold)
            case "cyan":
                ansiColor = Color().ansiCyan(bold)
            case "white":
                ansiColor = Color().ansiWhite(bold)
            case "black":
                ansiColor = Color().ansiBlack(bold)
            case _:
                ansiColor = color

    return f"{ansiColor}{value}{ansiReset}"


def ansiBold(value: str):
    """converts a value to an ansi bold expression"""
    from gremlin.ui.ui_common import Color

    ansiReset = Color().ansiReset()
    ansiBold = Color().ansiBold()
    return f"{ansiBold}{value}{ansiReset}"


def ansiRed(value: str, bold=False):
    return ansiText(value, color="red", bold=bold)


def ansiGreen(value: str, bold=False):
    return ansiText(value, color="green", bold=bold)


def ansiYellow(value: str, bold=False):
    return ansiText(value, color="yellow", bold=bold)


def ansiBlue(value: str, bold=False):
    return ansiText(value, color="blue", bold=bold)


def ansiMagenta(value: str, bold=False):
    return ansiText(value, color="magenta", bold=bold)


def ansiCyan(value: str, bold=False):
    return ansiText(value, color="cyan", bold=bold)


def ansiWhite(value: str, bold=False):
    return ansiText(value, color="white", bold=bold)


def ansiBlack(value: str, bold=False):
    return ansiText(value, color="black", bold=bold)


def ansiResult(result: bool):
    """returns an ansi colored result based on the boolean value"""
    if result:
        return ansiOk()
    else:
        return ansiFail()


def ansiBool(value: bool):
    """returns an ansi colored boolean value"""
    return ansiGreen("True", bold=True) if value else ansiRed("False", bold=True)


def ansiFail():
    return ansiRed("FAIL", bold=True)


def ansiOk():
    return ansiGreen("OK", bold=True)


def ansiPass():
    return ansiGreen("PASS", bold=True)


def triplets(items):
    """returns triplets"""
    t_list = []
    # pad to NULL
    for t in [items[i : i + 3] for i in range(0, len(items), 3)]:
        count = len(t)
        if count == 1:
            t.extend([None, None])
        elif count == 2:
            t.append(None)
        t_list.append(t)
    return t_list


def textWordsToUnderscore(text: str, word_count: int = 5):
    """takes an arbitrary text string and return the specified word count as an underscored string - strips punctuation"""
    if not text:
        return None
    source = text.strip().casefold()
    words = re.findall(r"\w+", source)
    selected_words = words[:word_count]
    suggested_name = ""
    for word in selected_words:
        if suggested_name:
            suggested_name += "_"
        suggested_name += word
    return suggested_name


class MONITORINFO(Structure):
    _fields_ = [
        ("cbSize", c_long),
        ("rcMonitor", c_long * 4),
        ("rcWork", c_long * 4),
        ("dwFlags", c_long),
    ]


def getMouseMonitorHandle():
    """gets the handle of the monitor the mouse cursor is currently on"""
    x, y = win32api.GetCursorPos()
    hwnd = win32api.MonitorFromPoint((x, y), win32con.MONITOR_DEFAULTTONEAREST)
    if hwnd is None:
        return None

    return hwnd


def getMonitorOrientation(hwnd):
    info = win32api.GetMonitorInfo(hwnd)
    if info is not None:
        device_name = info["Device"]
        settings = win32api.EnumDisplaySettings(device_name, win32con.ENUM_CURRENT_SETTINGS)
        orientation = settings.DisplayOrientation
        orientations = {
            0: "Landscape (Normal)",
            1: "Portrait (90 degrees)",
            2: "Landscape (Flipped/Inverted)",
            3: "Portrait (270 degrees)",
        }

        return orientation, orientations.get(orientation, "Unknown")
    return None, None


def timeit(callback, *args, **kwargs):
    """times a call"""
    start_time = time.perf_counter()
    value = callback(*args, **kwargs)
    end_time = time.perf_counter()
    elapsed = end_time - start_time
    syslog.info(f"Perf: [{callback.__module__}] [{callback.__name__}] time: [{elapsed:.6f}]")
    return value


class TriggerDict(collections.UserDict):
    """hashable dict that fires callbacks when data is changed"""

    def __init__(self, name: str | None = None, *args, **kwargs):
        self._on_change_callbacks = []
        self.id = uuid.uuid4()  # unique ID of this dict
        self._suspend_stack = 0
        self._callback_pending = False
        self._name = name if name else "TriggerDict"
        super().__init__(*args, **kwargs)

    @staticmethod
    def copyFrom(source: dict, deep=False):
        import copy

        assert isinstance(source, (dict, TriggerDict)), "Source must be a dictionary"
        new_dict = TriggerDict()
        data = source.data if isinstance(source, TriggerDict) else source
        # A new dictionary has no observers; copy its storage directly.
        new_dict.data = copy.deepcopy(data) if deep else data.copy()
        return new_dict

    @property
    def name(self) -> str:
        return self._name

    def setName(self, name: str):
        self._name = name

    def pushSuspend(self):
        """suspends callbacks on change"""
        self._suspend_stack += 1

    def popSuspend(self, reset=False):
        """restores callbacks on change"""
        if reset:
            self._suspend_stack = 0
        if self._suspend_stack > 0:
            self._suspend_stack -= 1

    def addCallback(self, callback: Callable):
        """Registers a function to run on changes."""
        if callback and callback not in self._on_change_callbacks:
            self._on_change_callbacks.append(callback)

    def update(self, *args, **kwargs):
        """updates the dictionary and triggers callbacks"""
        for key, value in dict(*args, **kwargs).items():
            self.__setitem__(key, value)

    def clearCallbacks(self):
        """clears any change callbacks"""
        self._on_change_callbacks.clear()

    def __setitem__(self, key, value):
        old_value = self.data.get(key)
        super().__setitem__(key, value)
        # run callbacks
        if self._suspend_stack == 0:
            for callback in self._on_change_callbacks:
                callback(self, key, old_value, value)

    def __delitem__(self, key):
        old_value = self.data.get(key)
        super().__delitem__(key)
        # run callbacks
        if self._suspend_stack == 0:
            for callback in self._on_change_callbacks:
                callback(self, key, old_value, None)

    def __hash__(self):
        """make this dict hashable"""
        return hash(frozenset(self.values()))

    def __eq__(self, other):
        if not isinstance(other, (type(self), dict)):
            return NotImplemented
        data = other if isinstance(other, dict) else other.data
        return self.data == data


class TriggerList(list):
    """list that triggers an event on change"""

    def __init__(self, iterable=None, on_change: Callable[[str, Any], None] | None = None):
        """Initializes the TriggerList with an optional iterable and an optional on_change callback.

        Args:
            iterable (iterable, optional): Initial items for the list. Defaults to None.
            on_change (Callable, optional): Callback function to be called on [operation, data]
        """
        super().__init__(iterable or [])
        self.on_change = on_change

    def _fire(self, action, data=None):
        if callable(self.on_change):
            self.on_change(action, data)

    def append(self, item):
        super().append(item)
        self._fire("added", item)

    def extend(self, iterable):
        items = list(iterable)
        super().extend(items)
        self._fire("extended", items)

    def insert(self, index, item):
        super().insert(index, item)
        self._fire("add", item)

    def remove(self, item):
        super().remove(item)
        self._fire("remove", item)

    def pop(self, index=-1):
        item = super().pop(index)
        self._fire("remove", item)
        return item

    def clear(self):
        super().clear()
        self._fire("clear", None)

    def __setitem__(self, index, value):
        old_value = self[index]
        super().__setitem__(index, value)
        self._fire("replace", {"index": index, "old": old_value, "new": value})

    def __delitem__(self, index):
        if isinstance(index, slice):
            items = self[index]
        else:
            items = self[index]
        super().__delitem__(index)
        self._fire("remove", items)


def sortDict(d: dict):
    """sorts a dictionary by value"""
    if not isinstance(d, dict):
        return d
    # Sort keys of the current dict and apply recursively to values
    return {k: sortDict(v) for k, v in sorted(d.items())}


class jsonDictEncoder(json.JSONEncoder):
    """custom json encoder for dictionaries with unique types that need converted"""

    def default(self, obj):
        if isinstance(obj, dinput.GUID):
            return ("dinput.GUID", obj._guid_int)
        if isinstance(obj, uuid.UUID):
            return ("uuid.UUID", obj.int)
        return super().default(obj)()


def hashDict(d: dict):
    """computes a hash of a dictionary - all keys and items in the dict must be json serializable"""
    dump = json.dumps(d, sort_keys=True).encode(
        "utf-8"
    )  # sort keys so they are in the same sequence between dictionaries
    return hash(dump)


def toUrl(fname: str):
    """converts a file name to a URL link format"""
    import pathlib

    try:
        path = pathlib.Path(os.path.abspath(os.path.expanduser(str(fname))))
        return path.as_uri()
    except Exception as ex:
        syslog.error(f"URL: Failed to resolve path [{fname}]: {ex}")
        return fname


def getWidgetPositionInHierarchy(widget: QtWidgets.QWidget, relative_to: QtWidgets.QWidget = None):
    x, y = 0, 0
    current = widget

    pos_map = []  # map of widget to position in the hierarchy
    found = False if relative_to is not None else True

    # Traverse upward through the parent chain
    while current is not None:
        pos = current.pos()
        x += pos.x()
        y += pos.y()
        pos_map.append((current, QtCore.QPoint(x, y)))
        if current == relative_to:
            found = True
            break
        current = current.parentWidget()

    # syslog.info(f"Position in hierarchy for widget: {widget.__class__.__name__}")
    # for widget, pos in pos_map:
    #     syslog.info(f"Widget: {widget.__class__.__name__}, Position: ({pos.x()}, {pos.y()})")
    if relative_to is None or found:
        return pos_map

    return []


def isHashable(obj):
    """checks if an object is hashable"""
    try:
        hash(obj)
        return True
    except TypeError:
        return False


def hashString(text: str):
    """generate a unique key from a string"""
    hash_object = hashlib.sha256(text.encode("utf-8"))
    # Return the hexadecimal representation of the hash
    return hash_object.hexdigest()


class TimedRandomInt:
    def __init__(self, min_val: int = 0, max_val: int = 10, cooldown_period: float = 5.0):
        """
        :param min_val: The minimum value for the random integer (inclusive).
        :param max_val: The maximum value for the random integer (inclusive).
        :param cooldown_period: The time period in seconds during which a number cannot be reused.
        """
        self.min_val = min_val
        self.max_val = max_val
        self.cooldown_period = cooldown_period
        # Store used numbers with their timestamp: {number: timestamp}
        self.used_numbers = {}

    def setMin(self, value: int):
        self.min_val = value
        self.used_numbers.clear()  # reset

    def setMax(self, value: int):
        self.max_val = value
        self.used_numbers.clear()  # reset

    def _cleanup_used_numbers(self):
        """Removes numbers from the used list if their cooldown period has passed."""
        current_time = time.time()
        # Use list() to iterate over a copy of keys, allowing modification of the dict
        for number, timestamp in list(self.used_numbers.items()):
            if current_time - timestamp > self.cooldown_period:
                del self.used_numbers[number]

    def getValue(self):
        """Generates a random integer that hasn't been used in the cooldown period."""
        self._cleanup_used_numbers()

        # Determine the pool of available numbers
        available_numbers = [
            num
            for num in range(self.min_val, self.max_val + 1)  # range is inclusive left, exclusive right
            if num not in self.used_numbers
        ]

        if not available_numbers:
            # Handle the case where all numbers are in cooldown
            # return a random number
            new_number = random.randint(self.min_val, self.max_val)  # randint is inclusive of both bounds

        else:
            # Select a random number from the available pool
            new_number = random.choice(available_numbers)

        # Mark the new number as used with the current timestamp
        self.used_numbers[new_number] = time.time()

        return new_number


def getSafeFilename(s):
    """Generates a safe filename by removing unsafe characters and truncating to 255 characters."""
    s = s.strip()
    s = s.replace(" ", "_")
    s = re.sub(r"(?u)[^-\w.]", "", s)
    return s[:255]


def clearFolder(folder_path: str):
    """Clears all files in the specified folder."""
    if os.path.exists(folder_path):
        try:
            shutil.rmtree(folder_path)
            os.makedirs(folder_path, exist_ok=True)
            return True
        except Exception as ex:
            syslog.error(f"Unable to clear folder: {folder_path} - {ex!s}")
    return False


def safeJoin(thread: threading.Thread | None, timeout: float = 2.0):
    """safely join a thread while guarding against intermittent runtime lock errors
    started with some versions of Python 3.14 - handles daemon threads
    """
    if thread is None:
        return
    try:
        if thread.is_alive() and not thread.daemon:
            # Only join the thread if it is alive and not a daemon thread
            thread.join(timeout=timeout)
    except RuntimeError as ex:
        pass

    return


def safeReplace(src, dst, retries=5, delay=0.1):
    for attempt in range(retries):
        try:
            os.replace(src, dst)  # @IgnoreException
            break
        except PermissionError as e:
            if attempt < retries - 1:
                time.sleep(delay)
            else:
                raise e


def phraseSplit(phrase: str) -> list[str]:
    """Splits a phrase into segments based on |, newline, or carriage return + newline or <br> tags."""
    if not phrase:
        return []
    pattern = r"\||\n|\r\n|<br\s*/?>"
    phrase = phrase.casefold().strip()
    result = [item.strip() for item in re.split(pattern, phrase) if item.strip()]
    return result


def getSidecarFiles(path: str) -> list[str]:
    """Returns a list of sidecar JSON files for the given XML file path."""
    from pathlib import Path

    xml_path = Path(path)
    if not xml_path.is_file():
        return []
    base_name = xml_path.stem
    sidecar_files = list(xml_path.parent.glob(f"{base_name}*.json"))
    return [str(f) for f in sidecar_files]


def hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    """Converts a hexadecimal color string to an RGB tuple."""
    hex_str = hex_str.lstrip("#")
    return tuple(int(hex_str[i : i + 2], 16) for i in (0, 2, 4))
