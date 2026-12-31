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
import re
import shutil
import sys
import threading
import time
import traceback
from collections import deque
from enum import IntFlag, auto, unique

import filelock
from psygnal import Signal
from PySide6 import QtCore, QtWidgets

import gremlin.shared_state
import gremlin.singleton_decorator
from gremlin.input_types import InputType
from gremlin.module_conditions import module_conditions
from gremlin.types import DeviceType, PlayMode
from gremlin.util import safeReplace

syslog = logging.getLogger("system")

GEX_PROFILE_FOLDER = "Joystick Gremlin Ex"
STATE_VISUALIZER_PAGE_SIZES = (8, 16, 32, 64)
OVERLAY_WEB_DEFAULT_PORT = 9100  # default port for the web server serving web panel pages

GEX_DEV_ENABLED = "GEX_DEV_ENABLED" in os.environ and os.environ["GEX_DEV_ENABLED"].lower() in ("1", "true", "yes")
PACKAGED = not GEX_DEV_ENABLED and hasattr(sys, "_MEIPASS")
DIAGNOSTIC_MODE = "GEX_DIAGNOSTIC_MODE" in os.environ and os.environ["GEX_DIAGNOSTIC_MODE"].lower() in (
    "1",
    "true",
    "yes",
)


# general override flags for builds and execution - these override configuration settings from the config file
# this is used to simplify diagnostics and help with development of work in progress modules
# T62L: Overlay / AFCS / StreamDeck / Voice are unlocked (same as MIDI/OSC) so Options → Modules
# works from a frozen exe without requiring launch_gex.cmd env vars.

VOICE_ENABLED = (
    "GEX_VOICE_ENABLED" in os.environ and os.environ["GEX_VOICE_ENABLED"].strip().casefold() in ("1", "true", "yes")
    if "GEX_VOICE_ENABLED" in os.environ
    else True
)
MIDI_ENABLED = (
    "GEX_MIDI_ENABLED" in os.environ and os.environ["GEX_MIDI_ENABLED"].strip().casefold() in ("1", "true", "yes") if "GEX_MIDI_ENABLED" in os.environ else True
)
OSC_ENABLED = (
    "GEX_OSC_ENABLED" in os.environ and os.environ["GEX_OSC_ENABLED"].strip().casefold() in ("1", "true", "yes") if "GEX_OSC_ENABLED" in os.environ else True
)

SIMCONNECT_ENABLED = (
    "GEX_SIMCONNECT_ENABLED" in os.environ and os.environ["GEX_SIMCONNECT_ENABLED"].strip().casefold() in ("1", "true", "yes")
    if "GEX_SIMCONNECT_ENABLED" in os.environ
    else True
)


OVERLAY_ENABLED = (
    "GEX_OVERLAY_ENABLED" in os.environ and os.environ["GEX_OVERLAY_ENABLED"].strip().casefold() in ("1", "true", "yes")
    if "GEX_OVERLAY_ENABLED" in os.environ
    else True
)
AFCS_ENABLED = (
    "GEX_AFCS_ENABLED" in os.environ and os.environ["GEX_AFCS_ENABLED"].strip().casefold() in ("1", "true", "yes") if "GEX_AFCS_ENABLED" in os.environ else True
)
STREAMDECK_ENABLED = (
    "GEX_STREAMDECK_ENABLED" in os.environ and os.environ["GEX_STREAMDECK_ENABLED"].strip().casefold() in ("1", "true", "yes")
    if "GEX_STREAMDECK_ENABLED" in os.environ
    else True
)
OCTAVI_ENABLED = (
    "GEX_OCTAVI_ENABLED" in os.environ and os.environ["GEX_OCTAVI_ENABLED"].strip().casefold() in ("1", "true", "yes")
    if "GEX_OCTAVI_ENABLED" in os.environ
    else True
)
PROFILE_GRAPH_ENABLED = (
    "GEX_PROFILE_GRAPH_ENABLED" in os.environ and os.environ["GEX_PROFILE_GRAPH_ENABLED"].strip().casefold() in ("1", "true", "yes")
    if "GEX_PROFILE_GRAPH_ENABLED" in os.environ
    else True
)
GEX_MAESTRO_ENABLED = (
    "GEX_MAESTRO_ENABLED" in os.environ and os.environ["GEX_MAESTRO_ENABLED"].strip().casefold() in ("1", "true", "yes")
    if "GEX_MAESTRO_ENABLED" in os.environ
    else True
)
VJOY_ENABLED = (
    "GEX_VJOY_ENABLED" in os.environ and os.environ["GEX_VJOY_ENABLED"].strip().casefold() in ("1", "true", "yes") if "GEX_VJOY_ENABLED" in os.environ else True
)

SEQUENCE_TEXT_ENABLED = (
    "GEX_SEQUENCE_TEXT_ENABLED" in os.environ and os.environ["GEX_SEQUENCE_TEXT_ENABLED"].strip().casefold() in ("1", "true", "yes")
    if "GEX_SEQUENCE_TEXT_ENABLED" in os.environ
    else False
)


@unique
class VerboseMode(IntFlag):
    NotSet = 0
    Keyboard = auto()  # keyboard input only
    Joystick = auto()  # joystick input
    Inputs = auto()  # list inputs
    Mouse = auto()  # mouse output
    MouseInput = auto()  # mouse input
    SimConnect = auto()  # simconnect interface
    Details = auto()  # user interface details
    Condition = auto()  # conditions diagnostics / execution graph
    OSC = auto()  # OSC data
    Process = auto()  # process changes
    Exec = auto()  # execution trees
    Midi = auto()  # midi mode
    Device = auto()  # device change modes
    Macro = auto()  # macro
    Gate = auto()  # auto
    Outputs = auto()  # list outputs
    UI = auto()  # UI mode
    ExecDetails = auto()
    VJoy = auto()
    State = auto()  # state management
    Extra = auto()  # extra info for any other mode
    Remote = auto()  # remote receive
    Container = auto()  # container debug mode
    Octavi = auto()
    StreamDeck = auto()
    dinput = auto()
    Curve = auto()
    TTS = auto()
    Sound = auto()
    Filter = auto()
    Perf = auto()
    Events = auto()
    Calib = auto()
    Hooks = auto()
    Merge = auto()
    Sequence = auto()
    Mode = auto()
    InputItems = auto()
    Switch = auto()
    Select = auto()
    L1 = auto()
    L2 = auto()
    L3 = auto()
    Plugin = auto()
    Voice = auto()
    Maestro = auto()  # maestro mode
    StarCitizen = auto() # star citizen telemetry server on the game
    SpaceMouse = auto()  # space mouse
    Overlay = 1 << 49  # preserve existing verbose masks
    All = (
        Keyboard
        | Joystick
        | Inputs
        | Mouse
        | MouseInput
        | Details
        | SimConnect
        | Condition
        | Process
        | Exec
        | Midi
        | Device
        | Macro
        | Gate
        | Outputs
        | UI
        | ExecDetails
        | VJoy
        | State
        | Extra
        | Remote
        | Container
        | Octavi
        | StreamDeck
        | dinput
        | Curve
        | TTS
        | Sound
        | Filter
        | Perf
        | Events
        | Calib
        | Hooks
        | Merge
        | Sequence
        | Mode
        | InputItems
        | Switch
        | Select
        | L1
        | L2
        | L3
        | Plugin
        | Voice
        | Maestro
        | StarCitizen
        | SpaceMouse
        | Overlay
    )

    def __contains__(self, item):
        return (self.value & item.value) == item.value


@gremlin.singleton_decorator.SingletonDecorator
class Configuration(QtCore.QObject):
    """configuration data"""

    changed = Signal(str, object)  # fires on some configuration value changes, passes the method to get the value that has changed

    _save_requested = QtCore.Signal()
    _SAVE_DELAY_MS = 200
    _RELOAD_RETRY_MS = 250
    _RELOAD_MAX_RETRIES = 4

    def get_config(self) -> str:
        """local config file (version based)"""
        config_file = os.path.join(self.data_path(), "config.json")
        if __debug__:
            dev_config_file = os.path.join(self.data_path(), "dev_config.json")
            if os.path.isfile(config_file) and not os.path.isfile(dev_config_file):
                try:
                    shutil.copy(config_file, dev_config_file)
                except OSError as err:
                    syslog.warning("CONFIG: unable to copy debug configuration: %s", err)

        return config_file

    def get_backup_config(self) -> str:
        import gremlin.util

        fname = gremlin.util.swap_ext(self.get_config(), suffix=".backup")
        return fname

    def get_profile_config(self):
        """profile specific config file"""
        if self._profile_fname:
            fname, _ = os.path.splitext(self._profile_fname)
            return fname + ".json"
        return None

    def __init__(self):
        """Creates a new instance, loading the current configuration."""
        import gremlin.util

        super().__init__()

        self._lock = threading.Lock()
        self._save_request_lock = threading.Lock()
        self._pending_save = False
        self._save_timer = None
        self._reload_retry_timer = None
        self._reload_attempts = 0
        self._started = False
        self._save_requested.connect(self._schedule_save_ui)
        self._data = self._init_data()  # gremlin items - version specific
        self._profile_data = {}  # profile specific options
        self._profile_loaded = False
        self._profile_fname = None  # current profile to use for the conig
        self._profile_config_fname = None  # config file specific to the profile
        self._app_path = None  # path where data is stored
        self._profile_path = self.data_path()
        self._visuals_hidden_map = None
        self._last_version = None  # version string of the last version that ran
        self._last_version_path = None  # path to last used version
        self._saved_version = None
        self._startup_options = {}

        self._midi_enabled = None
        self._osc_enabled = None

        fname = self.get_config()
        basedir = os.path.dirname(fname)
        if not os.path.isdir(basedir) and not gremlin.util.create_folder(basedir):
            msg = f"CONFIG: Unable to create data folder: {basedir}.\nCheck that you have the permissions to create this folder or create it manually."
            gremlin.util.display_error(msg)
            syslog.error(msg)

        self.getLastVersion()

        if not os.path.isfile(fname):
            # create a stub - first time run
            syslog.info("CONFIG: no configuration found - creating default")
            self.save()

        gettrace = getattr(sys, "gettrace", None)
        frozen = getattr(sys, "frozen", False)
        if frozen:
            self._is_debug = False
        else:
            self._is_debug = gettrace is not None and gettrace() is not None

        self._last_reload = None
        self._last_profile_reload = None
        gremlin.shared_state.data_path = self.data_path()

        self.reload()
        self._startup_loopback_enabled = self.loopback_enabled
        self._startup_space_mouse_enabled = self.space_mouse_enabled

    def logModuleOptions(self):
        """Logs the status of various module options."""
        enabled_text = gremlin.util.ansiText("enabled", "green")
        disabled_text = gremlin.util.ansiText("disabled", "red")
        syslog.info("CONFIG: module options:")
        syslog.info(f"\tVoice module: {enabled_text if self.voice_enabled else disabled_text}")
        syslog.info(f"\tOSC module: {enabled_text if self.osc_enabled else disabled_text}")
        syslog.info(f"\tMIDI module: {enabled_text if self.midi_enabled else disabled_text}")
        syslog.info(f"\tOverlay module: {enabled_text if self.overlay_enabled else disabled_text}")
        syslog.info(f"\tAFCS module: {enabled_text if self.afcs_enabled else disabled_text}")

    def start(self):
        """Start the config watcher and deferred saves on the UI thread."""
        if not self._started:
            self._save_timer = QtCore.QTimer(self)
            self._save_timer.setSingleShot(True)
            self._save_timer.setInterval(self._SAVE_DELAY_MS)
            self._save_timer.timeout.connect(self._flush_pending_save_ui)

            self._reload_retry_timer = QtCore.QTimer(self)
            self._reload_retry_timer.setSingleShot(True)
            self._reload_retry_timer.setInterval(self._RELOAD_RETRY_MS)
            self._reload_retry_timer.timeout.connect(self._retry_reload)

            fname = self.get_config()
            self.watcher = QtCore.QFileSystemWatcher([fname])
            self.watcher.fileChanged.connect(self._config_changed)
            with self._save_request_lock:
                self._started = True
            if self._reload_attempts:
                self._reload_retry_timer.start()

    def stop(self):
        """Stop watching and write any pending config before shutting down."""
        with self._save_request_lock:
            self._started = False
        if self._save_timer is not None:
            self._save_timer.stop()
            self._save_timer.deleteLater()
            self._save_timer = None
        if self._reload_retry_timer is not None:
            self._reload_retry_timer.stop()
            self._reload_retry_timer.deleteLater()
            self._reload_retry_timer = None
        if hasattr(self, "watcher"):
            self.watcher.fileChanged.disconnect(self._config_changed)
            del self.watcher

        self._flush_pending_save_ui()

    def setup_userprofile(self):
        """Initializes the data folder in the user's profile folder."""
        import gremlin.shared_state

        folder = gremlin.shared_state.data_path
        if not os.path.exists(folder):
            try:
                os.makedirs(folder)
            except Exception as err:
                syslog.error("Unable to create data folder:")
                syslog.error(f"{err}\n{traceback.format_exc()}")

        elif not os.path.isdir(folder):
            syslog.error(f"Unable to find data folder: {folder}")
            sys.exit(-1)

    def plugins_path(self):
        """Return the shared plugin folder in the user's GEX profile."""
        self.ensureProfilePath()
        path = os.path.join(self._profile_path, "plugins")
        os.makedirs(path, exist_ok=True)
        return path

    def backup(self) -> bool:
        """backs the config up"""
        import gremlin.ui.ui_common
        import gremlin.util

        backup_fname = self.get_backup_config()
        try:
            if os.path.isfile(backup_fname):
                # backup to an alternate file
                max_count = 5  # number of backups to maintain
                index = 1
                flist = [backup_fname]
                c1 = gremlin.util.swap_ext(backup_fname, suffix=f".{index}")
                while os.path.isfile(c1):
                    flist.append(c1)
                    index += 1
                    c1 = gremlin.util.swap_ext(backup_fname, suffix=f".{index}")

                count = len(flist)
                # cascade the backup files
                while count > max_count:
                    c2 = flist.pop()
                    os.unlink(c2)
                    count -= 1

                alt_backup = c1

                if alt_backup:
                    shutil.copy(backup_fname, alt_backup)
                os.unlink(backup_fname)

            self.save(backup_fname)
            gremlin.ui.ui_common.MessageBoxInfo(title="Backup Configuration", prompt="Backup saved")
        except Exception:
            gremlin.ui.ui_common.MessageBoxWarning(
                title="Backup Configuration",
                prompt="The backup file could not be saved due to a file I/O error.",
            )
            return False
        return True

    def restore(self) -> bool:
        import gremlin.ui.ui_common

        backup_fname = self.get_backup_config()
        if os.path.isfile(backup_fname):
            fname = self.get_config()
            try:
                if os.path.isfile(fname):
                    os.unlink(fname)
                shutil.copy(backup_fname, fname)
                syslog.info("CONFIG: backup restored")
                if not self._reload():
                    raise OSError("Restored configuration could not be read.")
                gremlin.ui.ui_common.MessageBoxInfo(title="Restore Configuration", prompt="Backup restored")
            except Exception:
                gremlin.ui.ui_common.MessageBoxWarning(
                    title="Restore Configuration",
                    prompt="The backup file could not be restored due to a file I/O error.",
                )
                return False
        else:
            gremlin.ui.ui_common.MessageBoxWarning(
                title="Restore Configuration",
                prompt="The backup file could not be restored.\nNo Backup found.",
            )

        return True

    def _clean_string(self, value):
        chars = ". "
        for char in chars:
            value = value.replace(char, "_")
        if value:
            return value.casefold().strip()
        return ""

    def _clean_version(self, app_main=None, app_base=None):
        import gremlin.version

        if not app_main:
            app_main = self._clean_string(gremlin.version.APPLICATION_MAIN)
        if not app_base:
            app_base = self._clean_string(gremlin.version.APPLICATION_BASE)  # can be blank
        return f"{app_main}_{app_base}" if app_base else app_main

    def ensureProfilePath(self):
        if not self._profile_path:
            user_profile_path = os.path.abspath(os.path.join(os.getenv("userprofile"), GEX_PROFILE_FOLDER))
            self._profile_path = user_profile_path
            os.path.makedirs(self._profile_path, exist_ok=True)

    def versionString(self):
        """returns the version string for the current application"""
        self.ensureProfilePath()
        return self._clean_version()

    def ensureVersion(self):
        """ensures that the data folder for the current version exists and copies data from the previous version if necessary"""
        self.ensureProfilePath()
        self.getLastVersion()
        current_data_path = self.data_path()
        if not os.path.isdir(current_data_path):
            try:
                os.makedirs(current_data_path)
                self.saveVersion()
            except Exception as err:
                syslog.error(f"Unable to create data folder for current version: {err}")
                sys.exit(-1)

    def getVersionFile(self):
        """returns the path to the last version file"""
        self.ensureProfilePath()
        return os.path.join(self._profile_path, "version.json")

    def getLastVersion(self):
        if self._last_version is None:
            version_file = self.getVersionFile()
            if os.path.isfile(version_file):
                try:
                    with open(version_file, "r", encoding="utf-8") as f:
                        data = json.load(f)

                    self._last_version = data.get("last_version", None)
                    self._last_version_path = data.get("last_version_path", None)
                    self._saved_version = (version_file, data)
                    if not self._last_version:
                        self._last_version = self.versionString()
                        self._last_version_path = self.data_path()

                    syslog.info(f"CONFIG: last version found: {self._last_version}")
                except Exception as err:
                    syslog.error(f"Unable to read last version file: {err}")

            # save the new version
            self.saveVersion()
        return self._last_version

    def saveVersion(self):
        """Write the version marker if its contents have changed."""
        version_file = self.getVersionFile()
        data = {
            "last_version": self.versionString(),
            "last_version_path": self.data_path(),
        }
        marker = (version_file, data)
        if marker == self._saved_version and os.path.isfile(version_file):
            return
        if self._write_json_atomic(version_file, data):
            self._saved_version = marker

    def data_path(self):
        """returns a path to the data folder for the current application version - this folder is located in the user profile
        and as of m74t5 depends on the user option to create a folder for each version of the software or not

        if a new version is detected, the contents of the most recent version folder is copied over

        """

        if not self._app_path:
            enable_version = self.enable_log_version
            user_profile_path = os.path.abspath(os.path.join(os.getenv("userprofile"), GEX_PROFILE_FOLDER))
            self._profile_path = user_profile_path

            if enable_version:
                # store the log in a folder
                app_path = f"{user_profile_path}_{self._clean_version()}"
                if not os.path.isdir(app_path):
                    try:
                        os.makedirs(app_path)

                    except Exception:
                        print(
                            f"Error: unable to create application data folder: {app_path}",
                            file=sys.stderr,
                        )
                        sys.exit(-1)
            else:
                app_path = user_profile_path

            self._app_path = app_path

        return self._app_path

    @QtCore.Slot(str)
    def _config_changed(self, fname):
        if fname not in self.watcher.files() and os.path.isfile(fname):
            self.watcher.addPath(fname)
        self._reload_attempts = 0
        self.reload(force=True)

    @QtCore.Slot()
    def _retry_reload(self):
        self.reload(force=True)

    def reload(self, force=False):
        with self._save_request_lock:
            if self._pending_save:
                # A watcher notification can refer to an older config snapshot.
                return

        if not force and self._last_reload is not None and time.time() - self._last_reload < 1:
            return

        timer = self._reload_retry_timer
        if self._reload():
            self._last_reload = time.time()
            self._reload_attempts = 0
            if timer is not None:
                timer.stop()
            if hasattr(self, "watcher"):
                fname = self.get_config()
                if fname not in self.watcher.files() and os.path.isfile(fname):
                    self.watcher.addPath(fname)
        elif self._reload_attempts < self._RELOAD_MAX_RETRIES:
            self._reload_attempts += 1
            if timer is not None:
                timer.start()

    def _init_data(self):
        """new data set"""
        return {"calibration": {}, "profiles": {}, "last_mode": {}}

    def _reload(self):
        """Reload the config, returning False when the file could not be read."""

        fname = self.get_config()

        data = self._data if isinstance(self._data, dict) else self._init_data()
        try:
            with open(fname, "r", encoding="utf-8") as hdl:  # @IgnoreException
                contents = hdl.read()
            if contents.strip():
                loaded = json.loads(contents)
                if not isinstance(loaded, dict):
                    raise ValueError("configuration JSON must contain an object")
                data = loaded
        except FileNotFoundError:
            # An external writer may be replacing the file.
            return False
        except OSError as err:
            syslog.warning("CONFIG: unable to read %s: %s", fname, err)
            return False
        except ValueError:
            self._archive_broken_config(fname, "invalid JSON while reloading config")

        # Ensure required fields are present and if they are missing
        # add empty ones.

        field_list = ["calibration", "profiles", "last_mode"]

        for field in field_list:
            if field not in data:
                data[field] = {}

        # Honor the receive role when loading an older config with both roles enabled.
        if data.get("allow_remote_control") and data.get("enable_remote_broadcast"):
            data["enable_remote_broadcast"] = False

        # Discard obsolete module flags from earlier releases.
        for key in ("star_citizen_enabled", "opentrack_enabled", "tobii_enabled", "tobii_gaze_enabled"):
            data.pop(key, None)

        self._data = data
        return True

    def _get_data(self, field, default_value=None):
        """gets a value field either from local or global depending where it's defined"""

        # pull from local data first
        if field in self._data:
            return self._data.get(field, default_value)
        return default_value

    def _set_data(self, field, value):
        """save the value to the config file"""
        if field not in self._data or self._data[field] != value:
            self._data[field] = value
            self.save()

    def reload_profile(self):
        import gremlin.util

        if QtWidgets.QApplication.instance():
            gremlin.util.InvokeUiMethod(self._reload_profile_ui)  # ensure on UI thread
        else:
            self._reload_profile_ui()

    def _reload_profile_ui(self):
        """Loads the profile's configuration file's content."""
        if self._last_profile_reload is not None and time.time() - self._last_profile_reload < 1:
            return

        fname = self._profile_config_fname
        if not fname:
            return  # nothing to load

        previous_profile_data = self._profile_data if isinstance(self._profile_data, dict) else {}
        self._profile_data = previous_profile_data.copy()

        # Attempt to load the configuration file if this fails set
        # default empty values while preserving a backup of the broken file.
        data = previous_profile_data.copy()
        try:
            lock1 = filelock.FileLock(f"{fname}.lock")
            with lock1:
                if os.path.isfile(fname) and os.path.getsize(fname):
                    with open(fname, "r", encoding="utf-8") as hdl:
                        try:
                            data = json.load(hdl)
                        except ValueError as e:
                            syslog.warning(f"CONFIG: invalid JSON in profile config {fname}: {e}")
                            self._archive_broken_config(fname, "invalid JSON while reloading profile config")
                            data = previous_profile_data.copy()
                        except Exception as err:
                            syslog.warning(f"CONFIG: unable to read profile config {fname}: {err}")
                            self._archive_broken_config(fname, "read error while reloading profile config")
                            data = previous_profile_data.copy()
                        finally:
                            hdl.close()
        except (filelock.Timeout, OSError, PermissionError, RuntimeError) as err:
            syslog.warning(f"CONFIG: profile config lock/read failed for {fname}: {err}")
            data = previous_profile_data.copy()

        if isinstance(data, dict):
            self._profile_data = data

        # Keep in-memory cache only. Re-saving here used to rewrite the sidecar and
        # drop keys that other subsystems own (e.g. streamdeck_pages).
        self._last_profile_reload = time.time()

    def save(self, fname: str | None = None, save_profile: bool = False):
        import gremlin.event_handler
        import gremlin.util

        with self._save_request_lock:
            deferred = self._started and fname is None and not save_profile
            if deferred:
                # Record the request before queuing work on the UI thread so
                # stop() can flush it even after the event loop has exited.
                self._pending_save = True

        if deferred:
            self._save_requested.emit()
        elif QtWidgets.QApplication.instance():
            gremlin.util.InvokeUiMethod(self._save_ui, fname, save_profile)
        else:
            self._save_ui(fname, save_profile)

        # tell UI of config changes

        el = gremlin.event_handler.EventListener()
        el.config_option_changed.emit()

    @QtCore.Slot()
    def _schedule_save_ui(self):
        if self._save_timer is not None:
            self._save_timer.start()

    @QtCore.Slot()
    def _flush_pending_save_ui(self):
        with self._save_request_lock:
            if not self._pending_save:
                return
            self._pending_save = False

        if not self._save_ui():
            with self._save_request_lock:
                self._pending_save = True

    def getTemporaryFile(self, ext=None, dir=None):
        """gets a temporary file - the temporary file location is in the user folder"""
        import tempfile as _tempfile

        data_path = dir if dir else self.data_path()
        user_profile = os.path.join(data_path, "temp")
        try:
            # A leftover FILE named "temp" causes WinError 183 on makedirs.
            if os.path.isfile(user_profile):
                try:
                    safeReplace(user_profile, user_profile + ".bak_file")
                except OSError:
                    try:
                        os.unlink(user_profile)
                    except OSError:
                        user_profile = os.path.join(_tempfile.gettempdir(), "JoystickGremlinEx_temp")
            os.makedirs(user_profile, exist_ok=True)
            if not os.path.isdir(user_profile):
                raise OSError(f"temp path is not a directory: {user_profile}")
        except OSError as ex:
            syslog.warning(f"CONFIG: profile temp folder unavailable ({ex}); using system temp")
            user_profile = os.path.join(_tempfile.gettempdir(), "JoystickGremlinEx_temp")
            os.makedirs(user_profile, exist_ok=True)

        tmp_file = os.path.join(user_profile, gremlin.util.get_guid())
        if ext:
            if not ext.startswith("."):
                tmp_file += "."
            tmp_file += ext
        return tmp_file

    def _archive_broken_config(self, fname: str, reason: str = "invalid JSON"):
        """Move a broken config aside so the active config file is not destroyed."""
        if not fname or not os.path.isfile(fname):
            return

        folder, filename = os.path.split(fname)
        stem, ext = os.path.splitext(filename)
        backup = os.path.join(folder, f"{stem}.corrupt{ext}")
        counter = 1
        while os.path.exists(backup):
            backup = os.path.join(folder, f"{stem}.corrupt.{counter}{ext}")
            counter += 1

        try:
            safeReplace(fname, backup)
            syslog.warning(f"CONFIG: archived broken config file {fname} to {backup} ({reason})")
        except OSError:
            try:
                shutil.copy2(fname, backup)
                os.unlink(fname)
                syslog.warning(f"CONFIG: copied broken config file {fname} to {backup} ({reason})")
            except Exception as ex:
                syslog.error(f"CONFIG: could not archive broken config {fname}: {ex}")

    def _write_json_atomic(
        self,
        fname: str,
        payload: dict,
        max_retries: int = 5,
        initial_delay: float = 0.05,
    ) -> bool:
        """Write JSON atomically on Windows, handling process locks and permission delays."""
        fname_abs = os.path.abspath(fname)
        target_dir = os.path.dirname(fname_abs)

        # 1. Create temp file in target dir (guarantees same NTFS volume for os.replace)
        tmp = self.getTemporaryFile(".json", dir=target_dir)

        try:
            # 2. Write data and commit file contents to disk
            with open(tmp, "w", encoding="utf-8") as hdl:
                json.dump(payload, hdl, sort_keys=True, indent=4)
                hdl.flush()
                os.fsync(hdl.fileno())

            # 3. Clear Read-Only attribute on destination file if it exists
            if os.path.exists(fname_abs):
                try:
                    os.chmod(fname_abs, 0o666)
                except OSError:
                    pass

            # 4. Atomic Replace with retry loop for Windows file locking
            delay = initial_delay
            for attempt in range(max_retries):
                try:
                    safeReplace(tmp, fname_abs)  # @IgnoreException
                    return True
                except PermissionError as ex:
                    # Catch WinError 5 (Access Denied) or WinError 32 (Sharing Violation)
                    winerror = getattr(ex, "winerror", None)
                    if winerror in (5, 32) and attempt < max_retries - 1:
                        time.sleep(delay)
                        delay *= 2
                    else:
                        raise
                except OSError as ex:
                    if getattr(ex, "winerror", None) in (5, 32) and attempt < max_retries - 1:
                        time.sleep(delay)
                        delay *= 2
                    else:
                        raise ex

            return False

        except Exception as ex:
            syslog.error(f"CONFIG: unable to write atomically to {fname_abs}: {ex}")
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            # Replace is denied while another process holds the file open; try an in-place write
            try:
                with open(fname_abs, "w", encoding="utf-8") as hdl:
                    json.dump(payload, hdl, sort_keys=True, indent=4)
                return True
            except Exception as ex2:
                syslog.error(f"CONFIG: direct write to {fname_abs} failed: {ex2}")
            return False

    def _save_ui(self, fname: str | None = None, save_profile: bool = False):
        """Write the version-specific configuration and report whether it persisted."""
        if not self._lock.acquire(blocking=False):
            return False

        saved = False
        try:
            self.ensureProfilePath()
            if not fname:
                fname = self.get_config()
            saved = self._write_json_atomic(fname, self._data)
            if saved:
                self.saveVersion()
        except Exception as ex:
            syslog.error(f"CONFIG: unable to save file: {fname}")
            syslog.error(ex)
        finally:
            self._lock.release()

        if save_profile:
            self._save_profile_settings_ui()
        return saved

    def save_profile_settings(self):
        """Saves the profile specific configuration file."""
        import gremlin.util

        if QtWidgets.QApplication.instance():
            if gremlin.util.is_ui_thread():
                self._save_profile_settings_ui()
            else:
                gremlin.util.InvokeUiMethod(self._save_profile_settings_ui)  # ensure on UI thread
        else:
            self._save_profile_settings_ui()

    @staticmethod
    def _streamdeck_pages_custom_count(pages) -> int:
        """How many non-generic Stream Deck page labels a sidecar blob holds."""
        if not isinstance(pages, dict):
            return 0
        count = 0
        for meta in pages.values():
            if not isinstance(meta, dict):
                continue
            names = meta.get("names") or {}
            if not isinstance(names, dict):
                continue
            for pk, pv in names.items():
                if pv and str(pv) != f"Page {pk}":
                    count += 1
        return count

    # Sidecar keys owned by other modules (Profile._setConfig / overlay / Stream Deck).
    # Configuration.reload_profile() loads the whole JSON into _profile_data; a later
    # save_profile() must not push those stale blobs back over a newer on-disk value.
    _PROFILE_SIDECAR_FOREIGN_KEYS = ("obs_overlay", "last_plugin_selection")

    def _save_profile_settings_ui(self):
        """saves to the profile specific config file"""
        if not self._lock.acquire(blocking=False):
            # ignore concurrent save requests (technically not necessary due to UI thread placement)
            return
        try:
            fname = self._profile_config_fname
            if not fname:
                return

            pending_profile_data = self._profile_data if isinstance(self._profile_data, dict) else {}

            # Merge with on-disk sidecar. _profile_data often only holds last_input /
            # selection fields; a blind overwrite previously deleted unrelated keys
            # such as streamdeck_pages (page names) and wiped them on every tab click.
            merged = {}
            if os.path.isfile(fname) and os.path.getsize(fname):
                try:
                    with open(fname, "r", encoding="utf-8") as hdl:
                        loaded = json.load(hdl)
                    if isinstance(loaded, dict):
                        merged = loaded
                except Exception as err:
                    syslog.warning(f"CONFIG: could not merge profile sidecar before save: {err}")

            disk_pages = merged.get("streamdeck_pages") if isinstance(merged, dict) else None
            disk_foreign = {key: merged[key] for key in self._PROFILE_SIDECAR_FOREIGN_KEYS if isinstance(merged, dict) and key in merged}

            # Apply pending in-memory profile changes (e.g. last_input/selection_map)
            # on top of on-disk data before writing — never foreign module payloads.
            if pending_profile_data:
                pending = {key: value for key, value in pending_profile_data.items() if key not in self._PROFILE_SIDECAR_FOREIGN_KEYS}
                merged.update(pending)

            # Restore foreign keys captured from disk before update(). Without this,
            # a stale obs_overlay loaded at profile open clobbered layouts the
            # overlay module had just written (label/counter/style edits looked saved
            # then vanished after restart).
            for key, value in disk_foreign.items():
                merged[key] = value

            # Critical: after a version-folder port / empty load, _profile_data can
            # carry streamdeck_pages={} and update() would clobber rich on-disk names.
            mem_pages = merged.get("streamdeck_pages")
            disk_custom = self._streamdeck_pages_custom_count(disk_pages)
            mem_custom = self._streamdeck_pages_custom_count(mem_pages)
            if disk_custom > 0 and mem_custom < disk_custom:
                merged["streamdeck_pages"] = disk_pages
                syslog.info(f"CONFIG: preserved on-disk streamdeck_pages (disk_custom={disk_custom}, memory_custom={mem_custom})")

            # Re-read foreign keys immediately before write so an overlay/Stream Deck
            # save that landed during this merge is not rolled back.
            if os.path.isfile(fname) and os.path.getsize(fname):
                try:
                    with open(fname, "r", encoding="utf-8") as hdl:
                        latest = json.load(hdl)
                    if isinstance(latest, dict):
                        for key in self._PROFILE_SIDECAR_FOREIGN_KEYS:
                            if key in latest:
                                merged[key] = latest[key]
                        latest_pages = latest.get("streamdeck_pages")
                        latest_custom = self._streamdeck_pages_custom_count(latest_pages)
                        mem_custom = self._streamdeck_pages_custom_count(merged.get("streamdeck_pages"))
                        if latest_custom > mem_custom:
                            merged["streamdeck_pages"] = latest_pages
                except Exception as err:
                    syslog.warning(f"CONFIG: could not refresh foreign sidecar keys before save: {err}")

            self._profile_data = merged

            try:
                tmp = gremlin.util.getTemporaryFile(".json")
                lock1 = filelock.FileLock(f"{tmp}.lock")
                lock2 = filelock.FileLock(f"{fname}.lock")
                with lock1:
                    with open(tmp, "w", encoding="utf-8") as hdl:
                        encoder = json.JSONEncoder(sort_keys=True, indent=4)
                        hdl.write(encoder.encode(merged))
                        hdl.flush()
                        os.fsync(hdl.fileno())
                    with lock2:
                        safeReplace(tmp, fname)
            except (filelock.Timeout, OSError, PermissionError, RuntimeError) as ex:
                syslog.warning(f"CONFIG: could not save profile config {fname} due to lock/write error: {ex}")
                if os.path.exists(tmp):
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
            except Exception as ex:
                syslog.error(f"CONFIG: unable to save profile: {fname}")
                syslog.error(ex)
        finally:
            self._lock.release()

    @property
    def is_debug(self):
        return self._is_debug

    def set_last_runtime_mode(self, profile_path, mode_name):
        """Stores the last active mode of the given profile.

        :param profile_path profile path for which to store the mode
        :param mode_name name of the active mode
        """
        if profile_path is None or mode_name is None:
            return

        profile_path = os.path.normpath(profile_path).casefold()
        item = self._get_data("last_mode", None)
        if not item:
            self._data["last_mode"] = {}
        self._data["last_mode"][profile_path] = mode_name
        # syslog = logging.getLogger("system")
        verbose = gremlin.config.Configuration().verbose_mode_mode
        if verbose:
            syslog.info(f"CONFIG: storing last runtime profile mode: [{mode_name}] for profile [{os.path.basename(profile_path)}]")
        self.save()

    def get_last_runtime_mode(self, profile_path):
        """Returns the last active mode of the given profile.

        :param profile_path profile path for which to return the mode
        :return name of the mode if present, None otherwise
        """
        profile_path = os.path.normpath(profile_path).casefold()
        item = self._get_data("last_mode", None)
        if not item:
            return None
        if profile_path in item:
            return item[profile_path]
        return None

    def set_last_edit_mode(self, profile_path, mode_name):
        """Stores the last active mode of the given profile.

        :param profile_path profile path for which to store the mode
        :param mode_name name of the active mode
        """
        if profile_path is None or mode_name is None:
            return

        profile_path = os.path.normpath(profile_path).casefold()
        item = self._get_data("last_edit_mode", None)
        if not item:
            self._data["last_edit_mode"] = {}
        self._data["last_edit_mode"][profile_path] = mode_name
        self.save()

    def get_last_edit_mode(self, profile_path):
        """Returns the last active mode of the given profile.

        :param profile_path profile path for which to return the mode
        :return name of the mode if present, None otherwise
        """

        profile_path = os.path.normpath(profile_path).casefold()
        item = self._get_data("last_edit_mode", None)
        if not item:
            return None
        if profile_path in item:
            return item[profile_path]
        return None

    def set_profile_last_runtime_mode(self, mode_name):
        """sets the profile's last used mode"""
        fname = self.last_profile
        if fname:
            self.set_last_runtime_mode(fname, mode_name)

    def get_profile_last_runtime_mode(self):
        """gets the save last used profile mode"""
        fname = self.last_profile
        if fname:
            return self.get_last_runtime_mode(fname)
        return None

    def set_profile_last_edit_mode(self, mode_name):
        """sets the profile's last used mode"""
        fname = self.last_profile
        if fname:
            self.set_last_edit_mode(fname, mode_name)

    def get_profile_last_edit_mode(self):
        """gets the save last used profile mode"""
        fname = self.last_profile
        if fname:
            return self.get_last_edit_mode(fname)
        return None

    @property
    def initial_load_mode_tts(self):
        """if set, JGEX outputs a verbal readout of the current mode on profile load"""
        return self._get_data("initial_load_mode_tts", True)

    @initial_load_mode_tts.setter
    def initial_load_mode_tts(self, value):
        self._set_data("initial_load_mode_tts", value)

    @property
    def initial_load_rate_tts(self):
        """default TTS playback rate"""
        return self._get_data("initial_load_rate_tts", 100)

    @initial_load_rate_tts.setter
    def initial_load_rate_tts(self, value):
        self._set_data("initial_load_rate_tts", value)

    @property
    def tts_suppress_enabled(self) -> bool:
        return self._get_data("tts_suppress_enabled", True)

    @tts_suppress_enabled.setter
    def tts_suppress_enabled(self, value: bool):
        self._set_data("tts_suppress_enabled", value)

    @property
    def tts_suppress_cooldown(self) -> float:
        # cooldown milliseconds to suppress duplicate TTS playback
        return self._get_data("tts_suppress_cooldown", 5.0)

    @tts_suppress_cooldown.setter
    def tts_suppress_cooldown(self, value: float):
        # cooldown milliseconds
        self._set_data("tts_suppress_cooldown", value)

    @property
    def initial_volume_tts(self):
        """default TTS volume"""
        return self._get_data("initial_volume_tts", 80)

    @initial_volume_tts.setter
    def initial_volume_tts(self, value):
        self._set_data("initial_volume_tts", value)

    @property
    def tts_enabled(self) -> bool:
        return self._get_data("tts_enabled", True)

    @tts_enabled.setter
    def tts_enabled(self, value: bool):
        self._set_data("tts_enabled", value)

    @property
    def tts_mode_switch_enabled(self) -> bool:
        return self._get_data("tts_mode_switch_enabled", False)  # change in m77 default is to not speak mode changes by default

    @tts_mode_switch_enabled.setter
    def tts_mode_switch_enabled(self, value: bool):
        self._set_data("tts_mode_switch_enabled", value)

    @property
    def tts_suppress_duplicate(self) -> bool:
        return self._get_data("tts_suppress_duplicate", False)  # off by default

    @tts_suppress_duplicate.setter
    def tts_suppress_duplicate(self, value: bool):
        self._set_data("tts_suppress_duplicate", value)

    @property
    def runtime_ui_update(self):
        """if set, JGEX will update the UI when a profile is activated"""
        return self._get_data("runtime_ui_update", False)

    @runtime_ui_update.setter
    def runtime_ui_update(self, value):
        self._set_data("runtime_ui_update", value)

    @property
    def reset_mode_on_process_activate(self):
        """if set, the mode is reset when the process is reactivated to the default mode"""
        return self._get_data("reset_mode_on_process_activate", False)

    @reset_mode_on_process_activate.setter
    def reset_mode_on_process_activate(self, value):
        self._set_data("reset_mode_on_process_activate", value)

    @property
    def custom_colors(self) -> list[int]:
        """custom color palette shared by the color pickers, as RGB integers"""
        data = self._get_data("custom_colors", [])
        return [int(rgb) for rgb in data] if data else []

    @custom_colors.setter
    def custom_colors(self, value: list[int]):
        self._set_data("custom_colors", [int(rgb) for rgb in value])

    def set_calibration(self, dev_id, limits):
        """Sets the calibration data for all axes of a device.

        :param dev_id the id of the device
        :param limits the calibration data for each of the axes
        """
        identifier = str(dev_id)
        if identifier in self._data["calibration"]:
            del self._data["calibration"][identifier]
        self._data["calibration"][identifier] = {}

        for i, limit in enumerate(limits):
            if limit[2] - limit[0] == 0:
                continue
            axis_name = f"axis_{i + 1}"
            self._data["calibration"][identifier][axis_name] = [
                limit[0],
                limit[1],
                limit[2],
            ]
        self.save()

    def get_calibration(self, dev_id, axis_id):
        """Returns the calibration data for the desired axis.

        :param dev_id the id of the device
        :param axis_id the id of the desired axis
        :return the calibration data for the desired axis
        """
        identifier = str(dev_id)
        axis_name = f"axis_{axis_id}"
        calibration_data = self._get_data("calibration", {})
        if identifier not in calibration_data:
            return [-32768, 0, 32767]
        if axis_name not in calibration_data[identifier]:
            return [-32768, 0, 32767]

        return calibration_data[identifier][axis_name]

    @property
    def last_options_tab(self):
        """index of the last option tab selected"""
        key = "last_options_tab"
        if key in self._data:
            index = self._data[key]
        else:
            index = 0
        return index

    @last_options_tab.setter
    def last_options_tab(self, value):
        self._data["last_options_tab"] = value
        self.save()

    def get_executable_list(self):
        """Returns a list of all executables with associated profiles.

        :return list of executable paths
        """
        return sorted(self._data["profiles"].keys(), key=lambda x: x.lower())

    def remove_profile(self, exec_path):
        """Removes the executable from the configuration.

        :param exec_path the path to the executable to remove
        """
        if self._has_profile(exec_path):
            del self._data["profiles"][exec_path]
            self.save()

    def get_profile(self, exec_path):
        """Returns the path to the profile associated with the given executable.

        :param exec_path the path to the executable for which to
            return the profile
        :return profile associated with the given executable
        """
        return self._data["profiles"].get(exec_path, None)

    def get_profile_with_regex(self, exec_path):
        """Returns the path to the profile associated with the given executable.

        This considers all path entries that do not resolve to an actual file
        in the system as a regular expression. Regular expressions will be
        searched in order after true files have been checked.

        :param exec_path the path to the executable for which to
            return the profile
        :return profile associated with the given executable
        """
        # Handle the normal case where the path matches directly
        profile_path = self.get_profile(exec_path)
        if profile_path is not None:
            syslog.info(f"Found exact match for {exec_path}, returning {profile_path}")
            return profile_path

        # Handle non files by treating them as regular expressions, returning
        # the first successful match.
        for key, value in sorted(self._data["profiles"].items(), key=lambda x: x[0].lower()):
            # Ignore valid files
            if os.path.exists(key):
                continue

            # Treat key as regular expression and attempt to match it to the
            # provided executable path
            if re.search(key, exec_path) is not None:
                syslog.info(f"Found regex match in {key} for {exec_path}, returning {value}")
                return value

    def set_profile(self, exec_path, profile_path):
        """Stores the executable and profile combination.

        :param exec_path the path to the executable
        :param profile_path the path to the associated profile
        """
        self._data["profiles"][exec_path] = profile_path
        self.save()

    def set_start_mode(self, profile_path, mode_name):
        """Stores the last active mode of the given profile.

        :param profile_path profile path for which to store the mode
        :param mode_name name of the active mode
        """
        if profile_path is None or mode_name is None:
            return
        self._data["start_mode"][profile_path] = mode_name
        self.save()

    def get_start_mode(self, profile_path):
        """Returns the last active mode of the given profile.

        :param profile_path profile path for which to return the mode
        :return name of the mode if present, None otherwise
        """
        return self._data["start_mode"].get(profile_path, None)

    def _has_profile(self, exec_path):
        """Returns whether or not a profile exists for a given executable.

        :param exec_path the path to the executable
        :return True if a profile exists, False otherwise
        """
        return exec_path in self._data["profiles"]

    @property
    def last_profile(self):
        """Returns the last used profile.

        :return path to the most recently used profile
        """
        return self._get_data("last_profile", None)

    @last_profile.setter
    def last_profile(self, value):
        """Sets the last used profile.

        :param value path to the most recently used profile
        """
        self._data["last_profile"] = value

        # Update recent profiles
        if value is not None:
            value = os.path.normpath(value.casefold())  # normalize the profile path
            current = self.recent_profiles
            if value in current:
                current.remove(value)

            data = deque(maxlen=21)
            data.extend(current)

            # add the current item as the last item
            data.appendleft(value)

            # trim
            while len(data) > 20:
                data.pop()

            # normalize and remove duplicates
            current = []
            while data:
                current.append(os.path.normpath(data.popleft().casefold()))

            self._data["recent_profiles"] = current
        self.save()

    @property
    def recent_profiles(self):
        """Returns a list of recently used profiles.

        :return list of recently used profiles
        """
        return self._get_data("recent_profiles", [])

    @property
    def autoload_profiles(self):
        """Returns whether or not to automatically load profiles.

        This enables / disables the process based profile autoloading.

        :return True if auto profile loading is active, False otherwise
        """
        return self._get_data("autoload_profiles", False)

    @autoload_profiles.setter
    def autoload_profiles(self, value):
        """Sets whether or not to automatically load profiles.

        This enables / disables the process based profile autoloading.

        :param value Flag indicating whether or not to enable / disable the
            feature
        """
        if isinstance(value, bool):
            self._data["autoload_profiles"] = value
            self.save()
            el = gremlin.event_handler.EventListener()
            el.process_monitor_changed.emit()  # tell the UI the parameter changed

    @property
    def startup_autoload_profiles(self) -> bool:
        return self._startup_options.get("autoload_profiles", self.autoload_profiles)

    @startup_autoload_profiles.setter
    def startup_autoload_profiles(self, value: bool | None):
        self._set_startup_option("autoload_profiles", value)

    @property
    def autoload_last_profile(self) -> bool:
        return self._get_data("autoload_last_profile", True)

    @autoload_last_profile.setter
    def autoload_last_profile(self, value: bool):
        if isinstance(value, bool):
            self._set_data("autoload_last_profile", value)

    @property
    def startup_autoload_last_profile(self) -> bool:
        return self._startup_options.get("autoload_last_profile", self.autoload_last_profile)

    @startup_autoload_last_profile.setter
    def startup_autoload_last_profile(self, value: bool | None):
        self._set_startup_option("autoload_last_profile", value)

    @property
    def run_on_start(self):
        """Returns whether or not the profile should auto-run on start.

        :return True if the profile auto-runs on start, False otherwise
        """
        return self._get_data("run_on_start", False)

    @run_on_start.setter
    def run_on_start(self, value):
        """Sets whether or not the profile should auto-run on start.

        :param value Flag indicating whether or not to enable / disable the
            feature
        """
        if isinstance(value, bool):
            self._data["run_on_start"] = value
            self.save()

    @property
    def startup_run_on_start(self) -> bool:
        return self._startup_options.get("run_on_start", self.run_on_start)

    @startup_run_on_start.setter
    def startup_run_on_start(self, value: bool | None):
        self._set_startup_option("run_on_start", value)

    @property
    def keep_profile_active_on_focus_loss(self):
        return self._get_data("keep_active_on_focus_loss", True)

    @keep_profile_active_on_focus_loss.setter
    def keep_profile_active_on_focus_loss(self, value):
        self._data["keep_active_on_focus_loss"] = value
        self.save()

    @property
    def keep_last_autoload(self):
        """Returns whether or not to keep last autoloaded profile active when it would otherwise
        be automatically disabled.

        This setting prevents unloading an autoloaded profile when not changing to another one.

        :return True if last profile keeping is active, False otherwise
        """
        return self._get_data("keep_last_autoload", False)

    @keep_last_autoload.setter
    def keep_last_autoload(self, value):
        """Sets whether or not to keep last autoloaded profile active when it would otherwise
        be automatically disabled.

        This setting prevents unloading an autoloaded profile when not changing to another one.

        :param value Flag indicating whether or not to enable / disable the
            feature
        """
        assert isinstance(value, bool)
        self._data["keep_last_autoload"] = value
        self.save()

    @property
    def restore_profile_mode_on_start(self):
        """determines if a profile mode, if it exists is restored when the profile is activated"""
        return self._get_data("restore_mode_on_start", False)

    @restore_profile_mode_on_start.setter
    def restore_profile_mode_on_start(self, value):
        self._set_data("restore_mode_on_start", value)

    @property
    def highlight_autoswitch(self):
        """true if in design mode and tab switching is allowed on input detect change"""
        return self._get_data("highlight_switch", True)

    @highlight_autoswitch.setter
    def highlight_autoswitch(self, value):

        if value != self.highlight_autoswitch:
            self._set_data("highlight_switch", value)

    @property
    def highlight_input_axis(self):
        """Returns whether or not to highlight inputs for an axis

        This enables / disables the feature where using a physical input
        automatically selects it in the UI.

        :return True if the feature is enabled, False otherwise
        """
        return self._get_data("highlight_input_axis", False)

    @highlight_input_axis.setter
    def highlight_input_axis(self, value):
        """Sets whether or not to highlight inputs for an axis

        This enables / disables the feature where using a physical input
        automatically selects it in the UI.

        :param value Flag indicating whether or not to enable / disable the
            feature
        """
        if value != self.highlight_input_axis:
            self._data["highlight_input_axis"] = value
            self.save()
            # indicate axis highlighting was changed
            self.changed.emit("highlight_input_axis", value)

    @property
    def highlight_input_buttons(self):
        """Returns whether or not to highlight inputs for a button

        This enables / disables the feature where using a physical input
        automatically selects it in the UI.

        :return True if the feature is enabled, False otherwise
        """
        return self._get_data("highlight_input_buttons", True)

    @highlight_input_buttons.setter
    def highlight_input_buttons(self, value):
        """Sets whether or not to highlight inputs for a button

        This enables / disables the feature where using a physical input
        automatically selects it in the UI.

        :param value Flag indicating whether or not to enable / disable the
            feature
        """
        if value != self.highlight_input_buttons:
            self._data["highlight_input_buttons"] = value
            self.save()
            self.changed.emit("highlight_input_buttons", value)

    @property
    def highlight_hat_center(self) -> bool:
        """Select the center position button when a hat returns to neutral."""
        return self._get_data("highlight_hat_center", False)

    @highlight_hat_center.setter
    def highlight_hat_center(self, value: bool):
        if value != self.highlight_hat_center:
            self._set_data("highlight_hat_center", value)
            self.changed.emit("highlight_hat_center", value)

    @property
    def highlight_enabled(self):
        """Returns whether or not highlighting swaps device tabs.

        This enables / disables the feature where using a physical input
        automatically swaps to the correct device tab.

        :return True if the feature is enabled, False otherwise
        """
        return self._get_data("highlight_device", True)

    @highlight_enabled.setter
    def highlight_enabled(self, value) -> bool:
        """Sets whether or not to swap device tabs to highlight inputs.

        This enables / disables the feature where using a physical input
        automatically swaps to the correct device tab.

        :param value Flag indicating whether or not to enable / disable the
            feature
        """
        if value != self.highlight_enabled:
            self._data["highlight_device"] = value
            self.save()
            self.changed.emit("highlight_device", value)

    @property
    def highlight_hotkey_autoswitch(self):
        """when enabled - pressing the control or shift hotkeys to toggle axis / button highlight also allows tab switch"""
        return self._get_data("highlight_hotkey_autoswitch", False)

    @highlight_hotkey_autoswitch.setter
    def highlight_hotkey_autoswitch(self, value: bool):
        self._set_data("highlight_hotkey_autoswitch", value)

    @property
    def enable_remote_control(self):
        """enables or disables remote control from another gremlin instance on the network"""
        return self._get_data("allow_remote_control", False)

    @enable_remote_control.setter
    def enable_remote_control(self, value):
        self._set_remote_role("allow_remote_control", "enable_remote_broadcast", value)

    @property
    def remote_control_firewall_all_hosts(self) -> bool:
        """returns whether remote control is allowed from all hosts"""
        return self._get_data("remote_control_firewall_all_hosts", True)

    @remote_control_firewall_all_hosts.setter
    def remote_control_firewall_all_hosts(self, value: bool):
        self._set_data("remote_control_firewall_all_hosts", value)

    def apply_remote_control_firewall_settings(self, port: int, host: str | None):
        """Save the rule scope and remote endpoint together."""
        all_hosts = host is None
        if self.remote_control_firewall_all_hosts == all_hosts and self.server_port == port and (all_hosts or self.broadcast_host_ip == host):
            return
        self._data.update(server_port=port, remote_control_firewall_all_hosts=all_hosts)
        if host is not None:
            self._data["broadcast_host_ip"] = host
        self.save()

    @property
    def enable_remote_broadcast(self):
        """enables gremlin to broadcast control changes over UDP multicast"""
        return self._get_data("enable_remote_broadcast", False)

    @enable_remote_broadcast.setter
    def enable_remote_broadcast(self, value):
        """remote broadcast master switch enable"""
        self._set_remote_role("enable_remote_broadcast", "allow_remote_control", value)

    def _set_remote_role(self, role, other_role, enabled):
        if not isinstance(enabled, bool):
            return
        if enabled and self._get_data(other_role, False):
            # Publish the role switch in one save so the listener sees a continuous remote session.
            self._data.update({role: True, other_role: False})
            self.save()
        elif enabled != self._get_data(role, False):
            self._set_data(role, enabled)

    @property
    def custom_host_name(self) -> str:
        """custom host name for the host"""
        return self._get_data("custom_host_name", None)

    @custom_host_name.setter
    def custom_host_name(self, value: str):
        self._set_data("custom_host_name", value)

    def remoteEnabled(self) -> bool:
        return self.enable_remote_broadcast or self.enable_remote_control

    @property
    def enable_broadcast_speech(self):
        """speech on broadcast change mode enable"""
        return self._get_data("enable_broadcast_speech", True)

    @enable_broadcast_speech.setter
    def enable_broadcast_speech(self, value):

        if self.enable_broadcast_speech != value:
            self._data["enable_broadcast_speech"] = value
            self.save()

    @property
    def server_port(self):
        """port number to use for the gremlin server"""
        return self._get_data("server_port", 6012)

    @server_port.setter
    def server_port(self, value):
        if isinstance(value, float) or isinstance(value, str) and value.isnumeric():
            value = int(value)

        if isinstance(value, int):
            self._set_data("server_port", value)

    @property
    def remote_video_enabled(self) -> bool:
        """Client: send screen/app video return feed to the master."""
        return bool(self._get_data("remote_video_enabled", False))

    @remote_video_enabled.setter
    def remote_video_enabled(self, value: bool):
        self._set_data("remote_video_enabled", bool(value))

    @property
    def remote_video_port(self) -> int:
        return int(self._get_data("remote_video_port", 6013) or 6013)

    @remote_video_port.setter
    def remote_video_port(self, value):
        try:
            port = int(value)
        except TypeError, ValueError:
            return
        if 4096 <= port <= 65535:
            self._set_data("remote_video_port", port)

    @property
    def remote_video_source(self) -> str:
        value = str(self._get_data("remote_video_source", "screen") or "screen").casefold()
        return "window" if value in ("window", "app", "application") else "screen"

    @remote_video_source.setter
    def remote_video_source(self, value):
        key = str(value or "screen").casefold()
        self._set_data("remote_video_source", "window" if key in ("window", "app", "application") else "screen")

    @property
    def remote_video_monitor_index(self) -> int:
        try:
            return max(0, int(self._get_data("remote_video_monitor_index", 0) or 0))
        except TypeError, ValueError:
            return 0

    @remote_video_monitor_index.setter
    def remote_video_monitor_index(self, value):
        try:
            self._set_data("remote_video_monitor_index", max(0, int(value)))
        except TypeError, ValueError:
            pass

    @property
    def remote_video_window_title(self) -> str:
        return str(self._get_data("remote_video_window_title", "") or "")

    @remote_video_window_title.setter
    def remote_video_window_title(self, value):
        self._set_data("remote_video_window_title", str(value or ""))

    @property
    def remote_video_max_width(self) -> int:
        try:
            return max(320, min(3840, int(self._get_data("remote_video_max_width", 960) or 960)))
        except TypeError, ValueError:
            return 960

    @remote_video_max_width.setter
    def remote_video_max_width(self, value):
        try:
            self._set_data("remote_video_max_width", max(320, min(3840, int(value))))
        except TypeError, ValueError:
            pass

    @property
    def remote_video_fps(self) -> int:
        try:
            return max(1, min(30, int(self._get_data("remote_video_fps", 12) or 12)))
        except TypeError, ValueError:
            return 12

    @remote_video_fps.setter
    def remote_video_fps(self, value):
        try:
            self._set_data("remote_video_fps", max(1, min(30, int(value))))
        except TypeError, ValueError:
            pass

    @property
    def remote_video_quality(self) -> int:
        """JPEG quality 1–100 (also used as quality hint for future codecs)."""
        try:
            return max(1, min(100, int(self._get_data("remote_video_quality", 55) or 55)))
        except TypeError, ValueError:
            return 55

    @remote_video_quality.setter
    def remote_video_quality(self, value):
        try:
            self._set_data("remote_video_quality", max(1, min(100, int(value))))
        except TypeError, ValueError:
            pass

    @property
    def remote_video_encoder(self) -> str:
        value = str(self._get_data("remote_video_encoder", "auto") or "auto").casefold()
        if value in ("jpeg", "jpg", "mjpeg"):
            return "jpeg"
        if value in ("h264", "nvenc", "amf", "qsv"):
            return value
        return "auto"

    @remote_video_encoder.setter
    def remote_video_encoder(self, value):
        key = str(value or "auto").casefold()
        if key in ("jpeg", "jpg", "mjpeg"):
            key = "jpeg"
        elif key not in ("auto", "h264", "nvenc", "amf", "qsv"):
            key = "auto"
        self._set_data("remote_video_encoder", key)

    @property
    def broadcast_host_ip(self):
        """host for the broadcast server"""
        return self._get_data("broadcast_host_ip", "127.0.0.1")

    @broadcast_host_ip.setter
    def broadcast_host_ip(self, value: str):
        self._set_data("broadcast_host_ip", value)

    @property
    def broadcast_bind_all_ips(self):
        """true if bound to all IPs (default)"""
        return self._get_data("broadcast_bind_all_ips", True)

    @broadcast_bind_all_ips.setter
    def broadcast_bind_all_ips(self, value: bool):
        self._set_data("broadcast_bind_all_ips", value)

    @property
    def master(self) -> bool:
        return self._get_data("master", False)

    @master.setter
    def master(self, value: bool):
        self._set_data("master", value)

    @property
    def mode_change_message(self) -> bool:
        """Returns whether or not to show a windows notification on mode change.

        :return True if the feature is enabled, False otherwise
        """
        return self._get_data("mode_change_message", False)

    @mode_change_message.setter
    def mode_change_message(self, value):
        """Sets whether or not to show a windows notification on mode change.

        :param value True to enable the feature, False to disable
        """
        self._data["mode_change_message"] = bool(value)
        self.save()

    @property
    def activate_on_launch(self):
        """Returns whether or not to activate the profile on launch.

        :return True if the profile is to be activate on launch, False otherwise
        """
        return self._get_data("activate_on_launch", False)

    @activate_on_launch.setter
    def activate_on_launch(self, value):
        """Sets whether or not to activate the profile on launch.

        :param value aactivate profile on launch if True, or not if False
        """
        self._data["activate_on_launch"] = bool(value)
        self.save()

    @property
    def activate_on_process_focus(self):
        """Returns whether or not to activate the profile on process focus."""
        return self._get_data("activate_on_process_focus", False)

    @activate_on_process_focus.setter
    def activate_on_process_focus(self, value):
        """Sets whether or not to activate the profile on launch."""
        self._data["activate_on_process_focus"] = bool(value)
        self.save()
        el = gremlin.event_handler.EventListener()
        el.process_monitor_changed.emit()  # tell the UI the process options changed

    @property
    def close_to_tray(self):
        """Returns whether or not to minimze the application when closing it.

        :return True if closing minimizes to tray, False otherwise
        """
        return self._get_data("close_to_tray", False)

    @close_to_tray.setter
    def close_to_tray(self, value):
        """Sets whether or not to minimize to tray instead of closing.

        :param value minimize to tray if True, close if False
        """
        self._data["close_to_tray"] = bool(value)
        self.save()

    @property
    def start_minimized(self):
        """Returns whether or not to start Gremlin minimized.

        :return True if starting minimized, False otherwise
        """
        return self._get_data("start_minimized", False)

    @start_minimized.setter
    def start_minimized(self, value):
        """Sets whether or not to start Gremlin minimized.

        :param value start minimized if True and normal if False
        """
        self._data["start_minimized"] = bool(value)
        self.save()

    @property
    def startup_start_minimized(self) -> bool:
        return self._startup_options.get("start_minimized", self.start_minimized)

    @startup_start_minimized.setter
    def startup_start_minimized(self, value: bool | None):
        self._set_startup_option("start_minimized", value)

    @property
    def default_action(self):
        """Returns the default action to show in action drop downs.

        :return default action to show in action selection drop downs
        """
        return self._get_data("default_action", "Vjoy Remap")

    @default_action.setter
    def default_action(self, value):
        """Sets the default action to show in action drop downs.

        :param value the name of the default action to show
        """
        self._data["default_action"] = str(value)
        self.save()

    @property
    def last_action(self):
        """Returns the default action to show in action drop downs.

        :return default action to show in action selection drop downs
        """
        return self._get_data("last_action", Configuration().default_action)

    @last_action.setter
    def last_action(self, value):
        """Sets the default action to show in action drop downs.

        :param value the name of the default action to show
        """
        self._data["last_action"] = str(value)
        self.save()

    @property
    def last_container(self):
        """Returns the last container to show in container drop downs."""
        return self._get_data("last_container", "basic")

    @last_container.setter
    def last_container(self, value):
        """Sets the last container to show in container drop downs.

        :param value the name of the default container to show
        """
        self._data["last_container"] = str(value)
        self.save()

    @property
    def template_catalog_filters(self):
        return self._get_data("template_catalog_filters", {})

    @template_catalog_filters.setter
    def template_catalog_filters(self, value):
        self._set_data("template_catalog_filters", value)

    @property
    def last_template_target_application(self):
        return self._get_data("last_template_target_application", "")

    @last_template_target_application.setter
    def last_template_target_application(self, value):
        self._data["last_template_target_application"] = value
        self.save()

    @property
    def macro_axis_polling_rate(self):
        """Returns the polling rate to use when recording axis macro actions.

        :return polling rate to use when recording a macro with axis inputs
        """
        return self._get_data("macro_axis_polling_rate", 0.1)

    @macro_axis_polling_rate.setter
    def macro_axis_polling_rate(self, value):
        self._data["macro_axis_polling_rate"] = value
        self.save()

    @property
    def macro_key_delay(self) -> int:
        return self._get_data("macro_key_delay", 250)

    @macro_key_delay.setter
    def macro_key_delay(self, value: int):
        self._data["macro_key_delay"] = value
        self.save()

    @property
    def macro_axis_minimum_change_rate(self):
        """Returns the minimum change in value required to record an axis event.

        :return minimum axis change required
        """
        return self._get_data("macro_axis_minimum_change_rate", 0.005)

    @macro_axis_minimum_change_rate.setter
    def macro_axis_minimum_change_rate(self, value):
        self._data["macro_axis_minimum_change_rate"] = value
        self.save()

    @property
    def macro_record_axis(self):
        return self._get_data("macro_record_axis", False)

    @macro_record_axis.setter
    def macro_record_axis(self, value):
        self._data["macro_record_axis"] = bool(value)
        self.save()

    @property
    def macro_record_button(self):
        return self._get_data("macro_record_button", True)

    @macro_record_button.setter
    def macro_record_button(self, value):
        self._data["macro_record_button"] = bool(value)
        self.save()

    @property
    def macro_record_hat(self):
        return self._get_data("macro_record_hat", True)

    @macro_record_hat.setter
    def macro_record_hat(self, value):
        self._data["macro_record_hat"] = bool(value)
        self.save()

    @property
    def macro_record_keyboard(self):
        return self._get_data("macro_record_keyboard", True)

    @macro_record_keyboard.setter
    def macro_record_keyboard(self, value):
        self._data["macro_record_keyboard"] = bool(value)
        self.save()

    @property
    def macro_record_mouse(self):
        return self._get_data("macro_record_mouse", False)

    @macro_record_mouse.setter
    def macro_record_mouse(self, value):
        self._data["macro_record_mouse"] = bool(value)
        self.save()

    @property
    def window_size(self):
        """Returns the size of the main Gremlin window.

        :return size of the main Gremlin window
        """
        return self._get_data("window_size", None)

    @window_size.setter
    def window_size(self, value):
        """Sets the size of the main Gremlin window.

        :param value the size of the main Gremlin window
        """
        self._data["window_size"] = value
        self.save()

    @property
    def window_location(self):
        """Returns the position of the main Gremlin window.

        :return position of the main Gremlin window
        """
        return self._get_data("window_location", None)

    @window_location.setter
    def window_location(self, value):
        """Sets the position of the main Gremlin window.

        :param value the position of the main Gremlin window
        """
        self._data["window_location"] = value
        self.save()

    @property
    def persist_clipboard(self):
        """true if clipboard data is persisted from one session to the next"""
        return self._get_data("persist_clipboard", False)

    @persist_clipboard.setter
    def persist_clipboard(self, value):
        self._data["persist_clipboard"] = value
        self.save()

        if not value:
            # remove from disk any old data
            from gremlin.clipboard import Clipboard

            clipboard = Clipboard()
            clipboard.clear_persisted()

    @property
    def verbose(self):
        """determines loging level"""
        if __debug__:
            return True
        value = self._get_data("verbose", VerboseMode.NotSet)
        if value is None:
            # not set - set other defaults
            self._data["verbose_mode"] = VerboseMode.NotSet
            self._data["verbose"] = False
            return False
        return value

    @verbose.setter
    def verbose(self, value):
        if self._data.get("verbose") != value:
            self._set_data("verbose", value)
            self.changed.emit("verbose", value)

    @property
    def verbose_mode(self):
        """sub logging level"""
        if "verbose_mode" not in self._data:
            self._data["verbose_mode"] = VerboseMode.NotSet
            self.save()
        return VerboseMode(self._data["verbose_mode"])

    def setVerboseMode(self, value):
        """sets the verbose mode to a value"""
        self.verbose_mode = value

    def is_verbose_mode(self, mode):
        value = self.verbose_mode
        result = mode in value
        return result

    @verbose_mode.setter
    def verbose_mode(self, value):
        if self._data.get("verbose_mode") != value:
            self._set_data("verbose_mode", value)
            self.changed.emit("verbose_mode", value)

    def verbose_set_mode(self, mode, enabled):
        """enables the specified verbose mode"""
        if "verbose_mode" not in self._data:
            self._data["verbose_mode"] = 0  # none
        value = self._data["verbose_mode"]
        if enabled:
            value |= mode
        else:
            value = value & ~mode
        self.verbose_mode = value

    def dumpVerboseModes(self):
        """dumps the current verbose modes to the log"""
        import gremlin.util

        modes = self.verbose_mode
        enabled_modes = []

        for mode in VerboseMode:
            if mode == VerboseMode.NotSet or mode == VerboseMode.All:
                continue
            if mode in modes:
                enabled_modes.append(mode.name)

        if not enabled_modes:
            syslog.info(f"Verbose mode details: {gremlin.util.ansiText('No sub modes enabled.', 'red')}")
            return

        syslog.info("Verbose mode details:")
        for mode_name in enabled_modes:
            syslog.info(f"\t{gremlin.util.ansiText(mode_name, 'green')}")

    @property
    def verbose_mode_inputitems(self):
        """true if verbose mode is in keyboard mode"""
        return self.verbose and VerboseMode.InputItems in self.verbose_mode

    @property
    def verbose_mode_keyboard(self):
        """true if verbose mode is in keyboard mode"""
        # return True
        return self.verbose and VerboseMode.Keyboard in self.verbose_mode

    @property
    def verbose_mode_keyboard_extra(self):
        """true if verbose mode is in keyboard mode"""
        return self.verbose and VerboseMode.Keyboard in self.verbose_mode and VerboseMode.Extra in self.verbose_mode

    @property
    def verbose_mode_ui(self):
        return self.verbose and VerboseMode.UI in self.verbose_mode

    def verbose_mode_ui_level(self, level=0):
        """true if verbose mode is in UI mode"""
        flag = self.verbose and VerboseMode.UI in self.verbose_mode
        return flag and (
            level == 0
            or (level >= 1 and VerboseMode.L1 in self.verbose_mode)
            or (level >= 2 and VerboseMode.L2 in self.verbose_mode)
            or (level >= 3 and VerboseMode.L3 in self.verbose_mode)
        )

    @property
    def verbose_mode_vjoy(self):
        """true if verbose mode is in UI mode"""
        return self.verbose and VerboseMode.VJoy in self.verbose_mode

    @property
    def verbose_mode_curve(self):
        """true if verbose mode is in UI mode"""
        return self.verbose and VerboseMode.Curve in self.verbose_mode

    @property
    def verbose_mode_joystick(self):
        """true if verbose mode is in joystick mode"""
        return self.verbose and VerboseMode.Joystick in self.verbose_mode

    @property
    def verbose_mode_inputs(self):
        """true if verbose mode is in inputs mode"""
        return self.verbose and VerboseMode.Inputs in self.verbose_mode

    @property
    def verbose_mode_inputs_extra(self):
        """true if verbose mode is in inputs mode"""
        return self.verbose and VerboseMode.Inputs in self.verbose_mode and VerboseMode.Extra in self.verbose_mode

    @property
    def verbose_mode_mouse(self):
        """true if verbose mode is in mouse mode"""
        return self.verbose and VerboseMode.Mouse in self.verbose_mode

    @property
    def verbose_mode_mouse_input(self):
        """true if verbose mode is in mouse mode"""
        return self.verbose and VerboseMode.MouseInput in self.verbose_mode

    @property
    def verbose_mode_details(self):
        """true if verbose mode is in detail mode"""
        return self.verbose and VerboseMode.Details in self.verbose_mode

    @property
    def verbose_mode_detailed(self):
        """true if verbose mode is in detail mode"""
        return self.verbose and VerboseMode.Details in self.verbose_mode

    @property
    def verbose_mode_device(self):
        """true if verbose mode is in device mode"""
        return self.verbose and VerboseMode.Device in self.verbose_mode

    @property
    def verbose_mode_simconnect(self):
        """true if verbose mode is in simconnect mode"""
        return self.verbose and VerboseMode.SimConnect in self.verbose_mode

    @property
    def verbose_mode_condition(self):
        """true if verbose mode is in condition/execution mode"""
        return self.verbose and VerboseMode.Condition in self.verbose_mode

    @property
    def verbose_mode_execution(self):
        """true if verbose mode is in exec"""
        return self.verbose and VerboseMode.Exec in self.verbose_mode

    @property
    def verbose_mode_state(self):
        """true if verbose mode is in state mode"""
        return self.verbose and VerboseMode.State in self.verbose_mode

    @property
    def verbose_mode_exec_detailed(self):
        """true if verbose mode is in exec detailed mode"""
        return self.verbose and self.verbose_mode_exec and VerboseMode.ExecDetails in self.verbose_mode

    @property
    def verbose_mode_osc(self):
        """true if verbose mode is in OSC mode"""
        return self.verbose and VerboseMode.OSC in self.verbose_mode

    @property
    def verbose_mode_streamdeck(self):
        """true if verbose mode includes Stream Deck bridge"""
        return self.verbose and VerboseMode.StreamDeck in self.verbose_mode

    @property
    def verbose_mode_midi(self):
        """true if verbose mode is in MIDI mode"""
        return self.verbose and VerboseMode.Midi in self.verbose_mode

    @property
    def verbose_mode_process(self):
        """true if verbose mode is in process mode"""
        return self.verbose and VerboseMode.Process in self.verbose_mode

    @property
    def verbose_mode_exec(self):
        """true if verbose mode is in Exec(ute) mode"""
        return self.verbose and VerboseMode.Exec in self.verbose_mode

    @property
    def verbose_mode_plugin(self):
        """true if verbose mode is in Plugin mode"""
        return self.verbose and VerboseMode.Plugin in self.verbose_mode

    @property
    def verbose_mode_macro(self):
        """true if verbose mode is in macro mode"""
        return self.verbose and VerboseMode.Macro in self.verbose_mode

    @property
    def verbose_mode_gate(self):
        """true if verbose mode is in gated axis mode"""
        return self.verbose and VerboseMode.Gate in self.verbose_mode

    @property
    def verbose_mode_extra(self):
        return self.verbose and VerboseMode.Extra in self.verbose_mode

    @property
    def verbose_mode_outputs(self):
        """true if verbose mode is in output mode"""
        return self.verbose and VerboseMode.Outputs in self.verbose_mode

    @property
    def verbose_mode_container(self):
        """true if verbose mode is in container logic  mode"""
        return self.verbose and VerboseMode.Container in self.verbose_mode

    @property
    def verbose_mode_octavi(self):
        """true if verbose mode is in output mode"""
        return self.verbose and VerboseMode.Octavi in self.verbose_mode

    @property
    def verbose_mode_dinput(self):
        """true if verbose mode is in output mode"""
        return self.verbose and VerboseMode.dinput in self.verbose_mode

    @property
    def verbose_mode_output(self):
        return self.verbose_mode_outputs

    @property
    def verbose_mode_remote(self):
        """true if verbose mode is in output mode"""
        return self.verbose and VerboseMode.Remote in self.verbose_mode

    @property
    def verbose_mode_remote_extra(self):
        """true if extra remote verbose mode on"""
        return self.verbose and VerboseMode.Remote in self.verbose_mode and VerboseMode.Extra in self.verbose_mode

    @property
    def verbose_mode_tts(self):
        """true if verbose mode is in TTS mode"""
        return self.verbose and VerboseMode.TTS in self.verbose_mode

    @property
    def verbose_mode_sound(self):
        """true if verbose mode is in sound mode"""
        return self.verbose and VerboseMode.Sound in self.verbose_mode

    @property
    def verbose_mode_filter(self):
        """true if verbose mode is in input filter mode"""
        return self.verbose and VerboseMode.Filter in self.verbose_mode

    @property
    def verbose_mode_perf(self):
        return self.verbose and VerboseMode.Perf in self.verbose_mode

    def verbose_mode_perf_level(self, level=0):
        """true if verbose mode for performance timing"""
        flag = self.verbose and VerboseMode.Perf in self.verbose_mode
        return flag and (
            level == 0
            or level == 1
            and VerboseMode.L1 in self.verbose_mode
            or level == 2
            and VerboseMode.L2 in self.verbose_mode
            or level >= 3
            and VerboseMode.L3 in self.verbose_mode
        )

    @property
    def verbose_mode_timing(self):
        """true if verbose mode is in timing mode"""
        return self.verbose_mode_perf

    @property
    def verbose_mode_events(self):
        """true if verbose mode for performance timing"""
        return self.verbose and VerboseMode.Events in self.verbose_mode

    @property
    def verbose_mode_calib(self):
        """true if verbose mode for performance timing"""
        return self.verbose and VerboseMode.Calib in self.verbose_mode

    @property
    def verbose_mode_hooks(self):
        """true if verbose mode for performance timing"""
        return self.verbose and VerboseMode.Hooks in self.verbose_mode

    @property
    def verbose_mode_merge(self):
        """true if verbose mode is in merge mode"""
        return self.verbose and VerboseMode.Merge in self.verbose_mode

    @property
    def verbose_mode_sequence(self):
        """true if verbose mode is in sequence mode"""
        return self.verbose and VerboseMode.Sequence in self.verbose_mode

    @property
    def verbose_mode_select(self):
        """true if verbose mode is in select mode"""
        return self.verbose and VerboseMode.Select in self.verbose_mode

    @property
    def verbose_mode_switch(self):
        """true if verbose mode is in switch mode"""
        return self.verbose and VerboseMode.Switch in self.verbose_mode

    @property
    def verbose_mode_dev(self):
        return self.verbose and __debug__

    @property
    def verbose_mode_mode(self):
        """true if verbose mode is in Mode mode"""
        return self.verbose and VerboseMode.Mode in self.verbose_mode

    @property
    def verbose_mode_l1(self):
        """true if verbose mode level 3"""
        return self.verbose and VerboseMode.L1 in self.verbose_mode

    @property
    def verbose_mode_l2(self):
        """true if verbose mode level 2"""
        return self.verbose and VerboseMode.L2 in self.verbose_mode

    @property
    def verbose_mode_l3(self):
        """true if verbose mode level 3"""
        return self.verbose and VerboseMode.L3 in self.verbose_mode

    @property
    def verbose_mode_voice(self):
        """true if verbose mode for voice"""
        # return True
        return self.verbose and VerboseMode.Voice in self.verbose_mode

    @property
    def verbose_mode_maestro(self):
        """true if verbose mode for maestro"""
        # return True
        return self.verbose and VerboseMode.Maestro in self.verbose_mode

    @property
    def verbose_mode_star_citizen(self):
        """true if verbose mode for Star Citizen"""
        return self.verbose and VerboseMode.StarCitizen in self.verbose_mode

    @property
    def verbose_mode_space_mouse(self):
        """true if verbose mode for Space Mouse"""
        return self.verbose and VerboseMode.SpaceMouse in self.verbose_mode

    @property
    def verbose_mode_overlay(self):
        """true if verbose mode for overlay"""
        return self.verbose and VerboseMode.Overlay in self.verbose_mode

    @property
    def osc_input_port(self):
        """OSC listen port"""
        port = self._get_data("osc_port", 8000)
        return port

    @osc_input_port.setter
    def osc_input_port(self, value):
        self._data["osc_port"] = value
        self.save()

    @property
    def osc_output_port(self):
        """OSC listen port"""
        port = self._get_data("osc_output_port", 8001)
        return port

    @osc_output_port.setter
    def osc_output_port(self, value):
        self._data["osc_output_port"] = value
        self.save()

    @property
    def osc_host(self):
        """OSC client host (this is the IP the machine GremlinEx sends OSC data to)"""
        host = self._get_data("osc_host", "127.0.0.1")
        return host

    @osc_host.setter
    def osc_host(self, value: str):
        self._data["osc_host"] = value
        self.save()

    @property
    def osc_no_arg_autorelease(self) -> bool:
        """if set, OSC input is set to autorelease if no args are present in the packet"""
        return self._get_data("osc_no_arg_autorelease", True)

    @osc_no_arg_autorelease.setter
    def osc_no_arg_autorelease(self, value: bool):
        self._set_data("osc_no_arg_autorelease", value)

    @property
    def osc_default_autorelease_delay(self) -> float:
        """autorelease delay in seconds"""
        return self._get_data("osc_default_autorelease_delay", 0.25)

    @osc_default_autorelease_delay.setter
    def osc_default_autorelease_delay(self, value: float):
        if value >= 0:
            self._set_data("osc_default_autorelease_delay", value)

    @property
    def show_scancodes(self):
        """hide/show scan codes for keyboard related inputs"""
        return self._get_data("show_scancodes", False)

    @show_scancodes.setter
    def show_scancodes(self, value):
        self._data["show_scancodes"] = value
        self.save()

    @property
    def show_input_axis(self):
        """shows input axis values for axis inputs"""
        return self._get_data("show_input_axis", True)

    @show_input_axis.setter
    def show_input_axis(self, value):
        current = self.show_input_axis
        if current != value:
            self._set_data("show_input_axis", value)
            self.changed.emit("show_input_axis", value)

    @property
    def afcs_show_live_while_running(self):
        """Show AFCS designer live meters while a profile is active."""
        return bool(self._get_data("afcs_show_live_while_running", False))

    @afcs_show_live_while_running.setter
    def afcs_show_live_while_running(self, value):
        current = self.afcs_show_live_while_running
        if current != bool(value):
            self._set_data("afcs_show_live_while_running", bool(value))

    @property
    def afcs_snap_to_grid(self):
        """Snap AFCS designer nodes to the canvas grid while dragging."""
        return bool(self._get_data("afcs_snap_to_grid", False))

    @afcs_snap_to_grid.setter
    def afcs_snap_to_grid(self, value):
        current = self.afcs_snap_to_grid
        if current != bool(value):
            self._set_data("afcs_snap_to_grid", bool(value))

    @property
    def afcs_show_selected_segment_only(self):
        """Hide AFCS nodes that are not in the selected node's connected chain."""
        return bool(self._get_data("afcs_show_selected_segment_only", False))

    @afcs_show_selected_segment_only.setter
    def afcs_show_selected_segment_only(self, value):
        current = self.afcs_show_selected_segment_only
        if current != bool(value):
            self._set_data("afcs_show_selected_segment_only", bool(value))

    @property
    def input_viewer_disables_repeaters(self):
        return self._get_data("input_viewer_disables_repeaters", False)

    @input_viewer_disables_repeaters.setter
    def input_viewer_disables_repeaters(self, value):
        current = self.input_viewer_disables_repeaters
        if current != value:
            self._set_data("input_viewer_disables_repeaters", value)
            self.changed.emit("input_viewer_disables_repeaters", value)

    DEVICE_TAB_ROWS_LIMIT = 10

    @property
    def device_tab_max_rows(self) -> int:
        rows = self._get_data("device_tab_max_rows", 1)
        return max(1, min(rows, self.DEVICE_TAB_ROWS_LIMIT)) if type(rows) is int else 1

    @device_tab_max_rows.setter
    def device_tab_max_rows(self, rows: int):
        self._set_data("device_tab_max_rows", max(1, min(rows, self.DEVICE_TAB_ROWS_LIMIT)))

    @property
    def tab_list(self):  # -> dict[Any, TabData] | None:# -> dict[Any, TabData] | None:
        """Explicit user tab order; saved visibility layouts do not change it."""
        data = self._get_data("tab_device_order", None)
        # if data:
        #     # convert to tab data
        #     import gremlin.tabstate
        #     tab_map = {key:gremlin.tabstate.TabData.from_json(item) for key, item in data.items()}
        #     return tab_map
        return data

    @tab_list.setter
    def tab_list(self, tab_map):
        # convert the tab map to something serializable
        # data = {key:item.to_json() for key, item in tab_map.items()}
        self._data["tab_device_order"] = tab_map
        self.save()

    @property
    def input_mutes(self):
        return self._get_data("input-mutes", {})

    @input_mutes.setter
    def input_mutes(self, value):
        self._set_data("input-mutes", value)

    @property
    def device_visible_map(self) -> dict[str, bool]:
        return self._get_data("device-visibility", {})

    @device_visible_map.setter
    def device_visible_map(self, value: dict[str, bool]):
        self._set_data("device-visibility", value)

    def setDeviceVisible(self, device_guid, visible: bool):
        """change device visibility for the given device GUID"""
        device_id = gremlin.util.normalize_guid(device_guid)
        current = self.device_visible_map.get(device_id, True)
        if current != visible:
            self.device_visible_map[device_id] = visible
            self.save()

    def isDeviceVisible(self, device_guid) -> bool:
        """true if the device filter allows the device to be visible"""
        device_id = gremlin.util.normalize_guid(device_guid)
        return self.device_visible_map.get(device_id, True)

    @property
    def show_output_vjoy(self):
        """determines if VJOY output devices are displayed on the device tabs"""
        return self._get_data("show_vjoy_ouput", False)

    @show_output_vjoy.setter
    def show_output_vjoy(self, value):
        self._data["show_vjoy_output"] = value
        self.save()

    @property
    def last_plugin_folder(self):
        """last folder used for plugins"""
        return self._get_data("last_plugin_folder", None)

    @last_plugin_folder.setter
    def last_plugin_folder(self, value):
        self._data["last_plugin_folder"] = value
        self.save()

    @property
    def plugin_splitter_sizes(self) -> list[int] | None:
        """Return the remembered widths of the two Plugins tab panes."""
        sizes = self._get_data("plugin_splitter_sizes")
        if isinstance(sizes, list) and len(sizes) == 2 and all(type(size) is int and size >= 0 for size in sizes) and sum(sizes) > 0:
            return sizes
        return None

    @plugin_splitter_sizes.setter
    def plugin_splitter_sizes(self, sizes: list[int]):
        self._set_data("plugin_splitter_sizes", list(sizes))

    @property
    def plugin_configuration_visible(self) -> bool:
        return self._get_data("plugin_configuration_visible", True)

    @plugin_configuration_visible.setter
    def plugin_configuration_visible(self, visible: bool):
        self._set_data("plugin_configuration_visible", visible)

    @property
    def last_sound_folder(self):
        """last folder used for sounds"""
        return self._get_data("last_sound_folder", None)

    @last_sound_folder.setter
    def last_sound_folder(self, value):
        self._data["last_sound_folder"] = value
        self.save()

    @property
    def partial_plugin_save(self):
        """true if partial plugin configuration saving is ok = false nothing will be saved - true partial values will be saved"""
        return self._get_data("partial_plugin_init_ok", True)

    @partial_plugin_save.setter
    def partial_plugin_save(self, value):
        self._data["partial_plugin_init_ok"] = value
        self.save()

    @property
    def runtime_ui_active(self):
        """keep UI enabled at runtime"""
        return False  # disable for now as it can create conflicts
        # return self._get_data("runtime_ui_active",False)

    @runtime_ui_active.setter
    def runtime_ui_active(self, value):
        self._data["runtime_ui_active"] = value
        self.save()

    @property
    def sync_last_selection(self):
        """synchronizes the actions and container drop downs when enabled"""
        return self._get_data("sync_last_selection", True)

    @sync_last_selection.setter
    def sync_last_selection(self, value):
        self._data["sync_last_selection"] = value
        self.save()

    @property
    def last_keyboard_mapper_pulse_value(self):
        return self._get_data("last_keyboard_mapper_pulse_value", 250)

    @last_keyboard_mapper_pulse_value.setter
    def last_keyboard_mapper_pulse_value(self, value):
        self._data["last_keyboard_mapper_pulse_value"] = value
        self.save()

    @property
    def last_keyboard_mapper_interval_value(self):
        return self._get_data("last_keyboard_mapper_interval_value", 250)

    @last_keyboard_mapper_interval_value.setter
    def last_keyboard_mapper_interval_value(self, value):
        self._data["last_keyboard_mapper_interval_value"] = value
        self.save()

    @property
    def runtime_ignore_device_change(self):
        """ignore device changes at runtime"""
        return self._get_data("runtime_ignore_device_change", True)

    @runtime_ignore_device_change.setter
    def runtime_ignore_device_change(self, value):
        self._data["runtime_ignore_device_change"] = value
        self.save()

    @property
    def vigem_device_count(self):
        """count of gamepads to create for VIGEM - default is 0 (not enabled)"""
        return self._get_data("vigem_device_count", 0)

    @vigem_device_count.setter
    def vigem_device_count(self, value):
        if value < 0:
            value = 0
        elif value > 3:
            value = 3
        self._data["vigem_device_count"] = value
        self.save()

    @property
    def import_level(self):
        """import mapping expansion level 0 to 4"""
        return self._get_data("import_level", 1)

    @import_level.setter
    def import_level(self, value):
        self._data["import_level"] = value
        self.save()

    @property
    def import_window_location(self):
        """Returns the position of the import profile"""
        return self._get_data("import_window_location", None)

    @import_window_location.setter
    def import_window_location(self, value):
        """Sets the position of the import profile window"""
        self._data["import_window_location"] = value
        self.save()

    @property
    def last_device_guid(self):
        """gets the last selected device guid"""
        device_guid = self._profile_data.get("last_device_guid", None)  # try the profile specific config first
        if not device_guid:
            device_guid = self._get_data("last_device_guid", None)
        return device_guid

    @property
    def last_dinput_device_guid(self):
        """last device guid as a dinput GUID instead of a string"""
        guid = self.last_device_guid
        if guid:
            return gremlin.util.parse_guid(guid)
        return None

    @last_device_guid.setter
    def last_device_guid(self, device_guid):
        """stores the last device GUID"""
        device_guid = gremlin.util.normalize_guid(device_guid)
        self._data["last_device_guid"] = device_guid  # general config
        self._profile_data["last_device_guid"] = device_guid  # profile specific config
        self.save()
        self.save_profile_settings()

    def set_last_input(
        self,
        device_guid,
        input_type: InputType,
        input_id,
        mode=None,
    ):
        """stores the last input"""

        import gremlin.joystick_handling

        if gremlin.shared_state.is_save_input_suspended():
            # don't save while tabs are loading
            return

        el = gremlin.event_handler.EventListener()
        if el.input_selection_suspended:
            # ignore selection requests if selection is suspended
            return

        normalized_device_guid = gremlin.util.normalize_guid(device_guid)

        # Canonical key for per-device input selection cache. Prefer device_id
        # (stable profile-facing identifier), fall back to normalized guid.
        device = gremlin.joystick_handling.getDevice(device_guid)
        if device is None:
            syslog.warning(f"CONFIG: SetLastInput(): Device not found for GUID [{device_guid}]")
            return

        device_key = device.device_id if device is not None else normalized_device_guid

        data: dict = self._profile_data.get("last_input", {})
        if mode is None:
            mode = gremlin.shared_state.current_mode

        verbose = self.verbose_mode_inputs and self.verbose_mode_select

        if input_type != InputType.ModeControl and isinstance(input_id, gremlin.base_classes.AbstractInputItem):
            # convert to an ID we can use
            input_id = input_id.guid
        elif input_id is None:
            # no data is ok
            pass
        elif isinstance(input_id, (int, str)):
            pass

        elif isinstance(input_id, gremlin.keyboard.Key):
            input_id = input_id.key_id
        elif isinstance(input_id, (list, set, tuple)):
            pass
        else:
            syslog.warning(f"CONFIG: SetLastInput(): Don't know how to handle input_id [{input_id}] type: {type(input_id).__name__}")
            return

        input_type = InputType.convert(input_type)

        data[device_key] = (input_type, input_id)

        input_type_string = InputType.to_string(input_type)
        self._profile_data["last_input"] = data
        self._profile_data["last_input_device_guid"] = normalized_device_guid
        self._profile_data["last_device_guid"] = normalized_device_guid  # read first by last_device_guid; must not go stale
        self._profile_data["last_input_id"] = input_id
        self._profile_data["last_input_type"] = input_type_string
        self._profile_data["last_input_mode"] = mode

        self._data["last_device_guid"] = normalized_device_guid
        self._data["last_input_type"] = input_type_string
        self._data["last_input_id"] = input_id
        self._data["last_input_mode"] = mode

        if verbose:
            device_name = device.name
            syslog.info(f"CONFIG: SetLastInput(): {device_name} {input_type_string} {input_id}")

        if __debug__:
            syslog.info(f"CONFIG: SetLastInput(): device: [{device.name}], device_guid=[{device_guid}], input_type=[{input_type}], input_id=[{input_id}]")

        # save the config
        self.save_profile_settings()
        self.save()

    def _get_input_id(self, dinput_device_guid, input_id) -> tuple:
        """converts input ID from the storage data to the actual input ID that isn't stored in the config
        :returns:
        (input_type, save_input_id, input_id)  # input type, the save input ID is a configuration "save" value for saving data, input_id is the object

        """
        import gremlin.joystick_handling

        save_input_id = input_id
        input_type = None
        # syslog = logging.getLogger("system")
        device_name = gremlin.joystick_handling.device_name_from_guid(dinput_device_guid)
        if dinput_device_guid not in gremlin.shared_state.device_type_map:
            # input is missing
            # syslog.warning(f"Config: get last input: Unable to determine input type:  Unable to find device {dinput_device_guid} {device_name} in device map")
            return (None, None, None)

        # if input_id is None:
        #     syslog.warning(f"Config: get last input: Unable to determine input type: NULL input id")
        #     return (None, None, None)

        device_type = gremlin.shared_state.device_type_map[dinput_device_guid]
        match device_type:
            case DeviceType.Maestro | DeviceType.Joystick | DeviceType.SpaceMouse | DeviceType.VJoy:
                if isinstance(input_id, str) and input_id.isnumeric():
                    input_id = int(input_id)
                elif not isinstance(input_id, int):
                    input_id = 1

                device_info = gremlin.joystick_handling.getDevice(dinput_device_guid)
                if device_info:
                    if input_id >= 1000 and device_info.hat_button_position(input_id) is not None:
                        input_type = InputType.JoystickButton
                    elif device_info.axis_count > 0:
                        input_type = InputType.JoystickAxis
                        if input_id is None or input_id > device_info.axis_count:
                            input_id = 1
                    elif device_info.button_count > 0:
                        input_type = InputType.JoystickButton
                        if input_id is None or input_id > device_info.button_count:
                            input_id = 1
                    elif device_info.hat_count > 0:
                        input_type = InputType.JoystickHat
                        if input_id is None or input_id > device_info.hat_count:
                            input_id = 1

            case DeviceType.Keyboard | DeviceType.Midi | DeviceType.Osc | DeviceType.State:
                # grab the tab widget
                if device_type == DeviceType.Keyboard:
                    input_type = InputType.KeyboardLatched
                elif device_type == DeviceType.Midi:
                    input_type = InputType.Midi
                elif device_type == DeviceType.Osc:
                    input_type = InputType.OpenSoundControl
                elif device_type == DeviceType.State:
                    input_type = InputType.State

                widget = gremlin.shared_state.ui.getRegisteredWidget(dinput_device_guid)
                if widget:
                    if input_id is None:
                        item = widget.itemAt(0)
                        if item is not None:
                            save_input_id = item.guid
                    else:
                        count = widget.inputItemListModel.rows()
                        # found = False
                        save_input_id = input_id

                        if count:
                            item = next((item for item in widget.inputItemListModel if item.guid == input_id), None)
                            if item:
                                input_id = item
                                save_input_id = input_id.guid

            case DeviceType.ModeControl:
                save_input_id = input_id
                input_type = InputType.ModeControl
            case DeviceType.PluginDevice:
                profile = gremlin.shared_state.current_profile
                if profile is not None:
                    item = profile.find_input(dinput_device_guid, input_id) if input_id is not None else None
                    item = item or profile.first_input(dinput_device_guid)
                    if item is not None:
                        input_id = save_input_id = item.input_id
                        input_type = item.input_type
            case DeviceType.Settings | DeviceType.Plugins | DeviceType.Overlay | DeviceType.Afcs:
                input_type = InputType.NotSet
                input_id = None
                save_input_id = None
            case DeviceType.OctaviIFR1:
                save_input_id = input_id
                input_type = InputType.OctaviIfr1
            case DeviceType.Voice:
                save_input_id = input_id
                input_type = InputType.Voice

            case DeviceType.NotSet:
                # settings or other non input type page
                input_type = InputType.NotSet
                save_input_id = None
                input_id = None

            case DeviceType.StarCitizen:
                device = gremlin.joystick_handling.getDevice(dinput_device_guid)
                if device and device.button_count:
                    if isinstance(input_id, str) and input_id.isdecimal():
                        input_id = int(input_id)
                    if not isinstance(input_id, int) or not 1 <= input_id <= device.button_count:
                        input_id = 1
                    input_type = InputType.StarCitizen
                    save_input_id = input_id

            case DeviceType.Loopback:
                save_input_id = input_id
                input_type = InputType.Loopback

            case _:
                assert False, f"Config: GetInputId() Don't know how to handle device type: {device_type}  {device_name}"

        if input_type is None or input_id is None:
            # syslog.warning(f"Config: get last input: Unable to determine input type for device {dinput_device_guid} {device_name}")
            return (None, None, None)

        return (input_type, save_input_id, input_id)

    def get_last_input(self, device_guid=None, return_mode=False) -> tuple:  # (device_guid, input_type, input_id, mode)
        """gets the last input for a given device

        :param device_guid: (optional) the device to look for - if None - uses the last known device
        :returns tuple: (device_guid, input_type, input_id)

        """

        # syslog = logging.getLogger("system")
        verbose = self.verbose_mode_details

        device = gremlin.joystick_handling.getDevice(device_guid) if device_guid else None
        # special handling of settings page with no inputs
        if device and not DeviceType.hasInputs(device.device_type):
            return (device.device_guid, None, None)

        requested_device_guid = device_guid
        input_type = None

        # get the profile data
        if self._profile_data:
            data = self._profile_data.get("last_input", {})
            profile_last_device_guid = self._profile_data.get("last_input_device_guid", None)
            input_id = self._profile_data.get("last_input_id", None)
            if not profile_last_device_guid:
                profile_last_device_guid = self._profile_data.get("last_device_guid", None)
            input_type_string = self._profile_data.get("last_input_type", None)

            # Fast path only applies to global "last input" lookup.
            # For per-device lookups, keep the requested device_guid and
            # resolve via the per-device selection map below.
            if requested_device_guid is None and input_type_string:
                input_type = InputType.from_string(input_type_string)
                if data and profile_last_device_guid and input_id is not None:
                    if return_mode:
                        mode = self._profile_data.get("last_input_mode", None)
                        return (profile_last_device_guid, input_type, input_id, mode)
                    return (profile_last_device_guid, input_type, input_id)

        if device_guid is None:
            # get the last profile device guid saved to config

            device_guid = self._get_data("last_input_device_guid", None)

            input_type_string = self._data.get("last_input_type", None)
            if input_type_string:
                input_type = InputType.from_string(input_type_string)

            mode = self._data.get("last_input_mode", None)

            input_id = self._get_data("last_input_id", None)

            if device_guid is not None and input_type is not None and input_id is not None:
                if return_mode:
                    mode = self._get_data("last_input_mode", None)
                    if mode is not None:
                        return (device_guid, input_type, input_id, mode)
                else:
                    return (device_guid, input_type, input_id)

            if device_guid is None:
                if not self._profile_config_fname:
                    self.ensure_profile(gremlin.shared_state.current_profile)
                device_guid = self._profile_data.get("last_device_guid", None)

        if device_guid is None:
            if return_mode:
                return (None, None, None, None)
            return (None, None, None)

        device = gremlin.joystick_handling.getDevice(device_guid)
        if not device:
            # device not found
            if return_mode:
                return (None, None, None, None)
            return (None, None, None)

        if verbose:
            device_name = device.name

        mode = gremlin.shared_state.edit_mode  # current mode
        dinput_device_guid = device.device_guid
        device_guid = device.device_id
        normalized_dinput_device_guid = gremlin.util.normalize_guid(dinput_device_guid)
        normalized_requested_guid = gremlin.util.normalize_guid(requested_device_guid) if requested_device_guid is not None else None

        data: dict = self._profile_data.get("last_input", {})
        lookup_keys = [device_guid, normalized_dinput_device_guid]
        if normalized_requested_guid and normalized_requested_guid not in lookup_keys:
            lookup_keys.append(normalized_requested_guid)

        data_key = next((key for key in lookup_keys if key in data), None)
        if data_key is not None:
            input_type, input_id = data[data_key]

            try:
                input_type = InputType.to_enum(input_type)
            except Exception:
                syslog.error(f"CONFIG: GetLastInput(): unable to convert input type {input_type} to a known type")
                input_type = InputType.NotSet

            if (
                isinstance(input_id, str)
                and input_id.isnumeric()
                and input_type in (InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat, InputType.StarCitizen)
            ):
                input_id = int(input_id)

            if input_id is not None and isinstance(input_id, int):
                if return_mode:
                    return (device_guid, input_type, input_id, mode)
                if verbose:
                    syslog.info(f"CONFIG: GetLastInput(): {device_guid} {device_name} {input_type} {input_id}")
                return (device_guid, input_type, input_id)

            if input_id is not None:
                input_type, save_input_id, input_id = self._get_input_id(dinput_device_guid, input_id)
                if input_type is None:
                    if verbose:
                        syslog.info(f"CONFIG: GetLastInput(): nothing found for {device_guid} {device_name}")
                    if return_mode:
                        return (None, None, None, None)
                    return (None, None, None)
                if verbose:
                    syslog.info(f"CONFIG: GetLastInput(): {device_guid} {device_name} {input_type} {input_id}")

                try:
                    input_type = InputType.to_enum(input_type)
                except Exception:
                    syslog.error(f"CONFIG: GetLastInput(): unable to convert input type {input_type} to a known type")
                    input_type = InputType.NotSet
                if return_mode:
                    return (device_guid, input_type, input_id, mode)
                return (device_guid, input_type, input_id)

        # provide a suitable default for the input
        input_id = None
        if dinput_device_guid in gremlin.shared_state.device_type_map:
            input_type, save_input_id, input_id = self._get_input_id(dinput_device_guid, input_id)
            if input_type is not None and input_id is not None:
                # save the new defaults
                data[device_guid] = (input_type, save_input_id)
                self._profile_data["last_input"] = data
                self.save_profile_settings()
                if verbose:
                    syslog.info(f"CONFIG: GetLastInput(): {device_guid} {device_name} {input_type} {input_id}")

                if return_mode:
                    return (device_guid, input_type, input_id, mode)
                return (device_guid, input_type, input_id)

        if verbose:
            syslog.info(f"CONFIG: GetLastInput(): nothing found for {device_guid} {device_name}")
        if return_mode:
            return (None, None, None, None)
        return (None, None, None)

    def get_last_device_guid(self):
        """gets the last selected device in the profile"""
        device_guid = self._profile_data.get("last_device_guid", None)
        if device_guid is None:
            device_guid = self._get_data("last_device_guid", None)
        return device_guid

    def get_last_input_for_device(self, device_guid) -> tuple:  # (input_type, input_id)
        """gets the last input for the device as a tuple (input_type, input_id)"""
        data = self.get_last_input(device_guid)
        if data:
            return (data[1], data[2])

        return None

    def ensure_profile(self, profile):
        """called when a new profile is created"""

        if not profile or not profile.profile_file:
            return  # nothing to do - no profile

        if self._profile_fname == profile.profile_file:
            return  # nothing to do - same profile

        self._profile_fname = profile.profile_file
        fname = self.get_profile_config()

        self._profile_config_fname = fname
        self.reload_profile()

        # hook profile load
        if not self._profile_loaded:
            eh = gremlin.event_handler.EventListener()
            eh.profile_changed.connect(self._profile_changed_cb)
            self._profile_loaded = True

        if self._profile_fname and not os.path.isfile(self._profile_fname):
            self.save_profile_settings()

    @QtCore.Slot()
    def _profile_changed_cb(self):
        self._last_profile_reload = None
        self.reload_profile()

    @property
    def debug_ui(self):
        return self._get_data("debug_ui", False)

    @debug_ui.setter
    def debug_ui(self, value):
        self._data["debug_ui"] = value
        self.save()

    @property
    def button_grid_visible(self) -> bool:
        """default state of the button grid in vjoy remap"""
        return self._get_data("button_grid_visible", False)  # off by default

    @button_grid_visible.setter
    def button_grid_visible(self, value: bool):
        self._data["button_grid_visible"] = value
        self.save()

    @property
    def midi_enabled(self) -> bool:
        """true if MIDI support is enabled"""
        return MIDI_ENABLED and self._data.get("midi_enabled", False)  # defaults to OFF and must be explicitly enabled by the user

    @midi_enabled.setter
    def midi_enabled(self, value: bool):
        self._data["midi_enabled"] = value
        self.save()  # save the change

    @property
    def startup_midi_enabled(self) -> bool:
        value = self._startup_options.get("midi_enabled")
        return self.midi_enabled if value is None else MIDI_ENABLED and value

    @startup_midi_enabled.setter
    def startup_midi_enabled(self, value: bool | None):
        self._set_startup_option("midi_enabled", value)

    @property
    def osc_enabled(self) -> bool:
        """True if OSC support is enabled"""
        if self._osc_enabled is None:
            self._osc_enabled = self._get_data("osc_enabled", True)  # defaults to OFF and must be explicitly enabled by the user
        return OSC_ENABLED and self._osc_enabled

    @osc_enabled.setter
    def osc_enabled(self, value: bool):
        self._data["osc_enabled"] = value
        self._osc_enabled = None  # force a re-read
        self.save()  # save the change

    @property
    def startup_osc_enabled(self) -> bool:
        value = self._startup_options.get("osc_enabled")
        return self.osc_enabled if value is None else OSC_ENABLED and value

    @startup_osc_enabled.setter
    def startup_osc_enabled(self, value: bool | None):
        self._set_startup_option("osc_enabled", value)

    def setOscEnabled(self, value: bool):
        self._data["osc_enabled"] = value
        self._osc_enabled = None  # force a re-read
        self.save()  # save the change

    @property
    def afcs_enabled(self) -> bool:
        """True if AFCS support is enabled"""
        return AFCS_ENABLED and self._get_data("afcs_enabled", True)

    @afcs_enabled.setter
    def afcs_enabled(self, value: bool):
        self._set_data("afcs_enabled", value)

    @property
    def overlay_enabled(self) -> bool:
        """True if Overlay support is enabled"""
        return OVERLAY_ENABLED and self._get_data("overlay_enabled", True)

    @overlay_enabled.setter
    def overlay_enabled(self, value: bool):
        self._set_data("overlay_enabled", value)

    @property
    def startup_overlay_enabled(self) -> bool:
        value = self._startup_options.get("overlay_enabled")
        return self.overlay_enabled if value is None else OVERLAY_ENABLED and value

    @startup_overlay_enabled.setter
    def startup_overlay_enabled(self, value: bool | None):
        self._set_startup_option("overlay_enabled", value)

    @property
    def overlay_web_services_enabled(self) -> bool:
        return self._get_data("overlay_web_services_enabled", True)

    @overlay_web_services_enabled.setter
    def overlay_web_services_enabled(self, value: bool):
        self._set_data("overlay_web_services_enabled", value)

    @property
    def overlay_web_port(self) -> int:
        try:
            port = int(self._get_data("overlay_web_port", OVERLAY_WEB_DEFAULT_PORT))
        except TypeError, ValueError:
            port = OVERLAY_WEB_DEFAULT_PORT
        return max(1024, min(65534, port))

    @overlay_web_port.setter
    def overlay_web_port(self, value: int):
        self._set_data("overlay_web_port", value)

    @property
    def overlay_web_server_in_design_mode(self) -> bool:
        return self._get_data("overlay_web_server_in_design_mode", False)

    @overlay_web_server_in_design_mode.setter
    def overlay_web_server_in_design_mode(self, value: bool):
        self._set_data("overlay_web_server_in_design_mode", value)

    @property
    def streamdeck_enabled(self) -> bool:
        """True if Stream Deck plugin bridge support is enabled"""
        return STREAMDECK_ENABLED and self._get_data("streamdeck_enabled", False)  # defaults to OFF and must be explicitly enabled by the user

    @streamdeck_enabled.setter
    def streamdeck_enabled(self, value: bool):
        self._set_data("streamdeck_enabled", value)

    @property
    def startup_streamdeck_enabled(self) -> bool:
        value = self._startup_options.get("streamdeck_enabled")
        return self.streamdeck_enabled if value is None else STREAMDECK_ENABLED and value

    @startup_streamdeck_enabled.setter
    def startup_streamdeck_enabled(self, value: bool | None):
        self._set_startup_option("streamdeck_enabled", value)

    @property
    def streamdeck_bridge_port(self) -> int:
        """Localhost WebSocket port for the Stream Deck plugin bridge"""
        return self._get_data("streamdeck_bridge_port", 9020)

    @streamdeck_bridge_port.setter
    def streamdeck_bridge_port(self, value: int):
        self._set_data("streamdeck_bridge_port", int(value))

    @property
    def osc_pad_args(self) -> bool:
        """true if no arg commands should pad with a default arg value"""
        return self._get_data("osc_pad_args", True)

    @osc_pad_args.setter
    def osc_pad_args(self, value: bool):
        self._set_data("osc_pad_args", value)

    @property
    def osc_last_target_ip(self) -> str:
        return self._get_data("osc_last_target_ip", None)

    @osc_last_target_ip.setter
    def osc_last_target_ip(self, target_ip: str):
        self._set_data("osc_last_target_ip", target_ip)

    @property
    def osc_last_target_port(self) -> int:
        return self._get_data("osc_last_target_port", 0)

    @osc_last_target_port.setter
    def osc_last_target_port(self, port: int):
        self._set_data("osc_last_target_port", port)

    @property
    def telemetry_last_module(self) -> str | None:
        """Last module filter selected in a telemetry command picker."""
        return self._get_data("telemetry_last_module")

    @telemetry_last_module.setter
    def telemetry_last_module(self, module: str | None):
        self._set_data("telemetry_last_module", module)

    @property
    def mapping_rollover_mode(self):
        return self._get_data("mapping_rollover_mode", 1)

    @mapping_rollover_mode.setter
    def mapping_rollover_mode(self, mode: int):
        self._data["mapping_rollover_mode"] = mode
        self.save()

    @property
    def mapping_vjoy_id(self):
        return self._get_data("mapping_vjoy_id", 1)

    @mapping_vjoy_id.setter
    def mapping_vjoy_id(self, id: int):
        self._data["mapping_vjoy_id"] = id
        self.save()

    @property
    def convert_response_curve(self):
        return self._get_data("convert_response_curve", True)

    @convert_response_curve.setter
    def convert_response_curve(self, value: bool):
        self._data["convert_response_curve"] = value
        self.save()

    @property
    def convert_vjoy_remap(self):
        return self._get_data("convert_vjoy_remap", False)

    @convert_vjoy_remap.setter
    def convert_vjoy_remap(self, value: bool):
        self._data["convert_vjoy_remap"] = value
        self.save()

    @property
    def numlock_off(self) -> bool:
        """force numlock off - global setting"""
        return self._get_data("numlock_off", True)

    @numlock_off.setter
    def numlock_off(self, value: bool):
        self._data["numlock_off"] = value
        self.save()

    @property
    def condition_selector(self) -> str:
        """last selected condition selector"""
        return self._get_data("condition_selector", "Joystick Condition")

    @condition_selector.setter
    def condition_selector(self, value: str):
        self._data["condition_selector"] = value
        self.save()

    @property
    def experimental(self) -> bool:
        """true if internal dev mode"""
        return self._get_data("experimental", False)

    @experimental.setter
    def experimental(self, value: bool):
        self._data["experimental"] = value
        self.save()

    @property
    def show_input_enable(self) -> bool:
        return self._get_data("show_input_enable", False)

    @show_input_enable.setter
    def show_input_enable(self, value: bool):
        # override as this is not implemented yet
        return False
        self._data["show_input_enable"] = value
        self.save()

    def getWindowSize(self, key: str):
        """gets window geometry size"""
        data = self._get_data("window_geo_size", {})
        if key in data:
            return data[key]
        return None

    def setWindowSize(self, key: str, width: int, height: int):
        """sets window geometry size"""
        data = self._get_data("window_geo_size", {})
        data[key] = [width, height]
        self._data["window_geo_size"] = data
        self.save()

    def getWindowLocation(self, key: str):
        """gets window geometry location"""
        data = self._get_data("window_geo_loc", {})
        if key in data:
            return data[key]
        return None

    def setWindowLocation(self, key: str, x: int, y: int):
        """sets window geometry location"""
        data = self._get_data("window_geo_loc", {})
        data[key] = [x, y]
        self._data["window_geo_loc"] = data
        self.save()

    def clearWindowData(self):
        """resets saved window data"""
        self._data["window_geo_loc"] = {}
        self._data["window_geo_size"] = {}
        self.save()

    @property
    def backup_count(self) -> int:
        return self._get_data("backup_count", 5)

    @backup_count.setter
    def backup_count(self, value: int):
        if value < 0:
            value = 0
        elif value > 50:
            value = 50
        self._data["backup_count"] = value
        self.save()

    @property
    def start_on_f5(self) -> bool:
        return self._get_data("start_on_f5", False)

    @start_on_f5.setter
    def start_on_f5(self, value: bool):
        self._data["start_on_f5"] = value
        self.save()

    @property
    def keyboard_repeater_invert_display(self) -> bool:
        return self._get_data("keyboard_repeater_invert_display", False)

    @keyboard_repeater_invert_display.setter
    def keyboard_repeater_invert_display(self, value: bool):
        self._data["keyboard_repeater_invert_display"] = value
        self.save()

    @property
    def keyboard_repeater_capture_mouse(self) -> bool:
        return self._get_data("keyboard_repeater_capture_mouse", False)

    @keyboard_repeater_capture_mouse.setter
    def keyboard_repeater_capture_mouse(self, value: bool):
        self._data["keyboard_repeater_capture_mouse"] = value
        self.save()

    @property
    def keyboard_repeater_show(self) -> bool:
        return self._get_data("keyboard_repeater_show", True)

    @keyboard_repeater_show.setter
    def keyboard_repeater_show(self, value: bool):
        self._data["keyboard_repeater_show"] = value
        self.save()

    @property
    def theme(self) -> str:
        """Follow Windows unless a recognized theme was saved."""
        value = self._get_data("theme")
        if isinstance(value, str):
            value = value.strip().casefold()
            if value in ("light", "dark", "custom"):
                return value
        return "auto"

    @theme.setter
    def theme(self, value: str):
        if value:
            value = value.casefold()
            if value in ("auto", "light", "dark", "custom"):
                self._data["theme"] = value
                self.save()

    @property
    def has_startup_theme_override(self) -> bool:
        return "theme" in self._startup_options

    @property
    def windows_theme_prompt_versions(self) -> list[str]:
        """GEX patches that have already offered to follow Windows."""
        versions = self._get_data("windows_theme_prompt_versions")
        return list(versions) if isinstance(versions, list) else []

    @windows_theme_prompt_versions.setter
    def windows_theme_prompt_versions(self, versions: list[str]):
        self._set_data("windows_theme_prompt_versions", versions)

    @property
    def startup_theme(self) -> str:
        return self._startup_options.get("theme", self.theme)

    @startup_theme.setter
    def startup_theme(self, value: str | None):
        if value is None or value in ("auto", "light", "dark", "custom"):
            self._set_startup_option("theme", value)

    @property
    def keySize(self) -> int:
        """size of keys for the virtual keyboard"""
        return self._get_data("keySize", 1)

    @keySize.setter
    def keySize(self, value: int):
        self._data["keySize"] = value
        self.save()

    @property
    def splitJoystickRepeater(self) -> bool:
        return self._get_data("splitJoystickRepeater", False)

    @splitJoystickRepeater.setter
    def splitJoystickRepeater(self, value: bool):
        self._set_data("splitJoystickRepeater", value)

    @property
    def showJoystickRepeaterTooltip(self) -> bool:
        return self._get_data("showJoystickRepeaterTooltip", False)

    @showJoystickRepeaterTooltip.setter
    def showJoystickRepeaterTooltip(self, value: bool):
        self._set_data("showJoystickRepeaterTooltip", value)

    @property
    def hostIp(self) -> str:
        """host IP"""
        return self._get_data("host_ip", "")

    @hostIp.setter
    def hostIp(self, value: str):
        self._data["host_ip"] = value
        self.save()

    @property
    def mouse_wheel_autorelease_delay(self) -> float:
        """wheel event autorelease timeout in seconds"""
        return self._get_data("wheel_autorelease_delay", 0.5)

    @mouse_wheel_autorelease_delay.setter
    def mouse_wheel_autorelease_delay(self, value: float):
        assert value > 0
        self._data["wheel_autorelease_delay"] = value
        self.save()

    @property
    def show_container_id(self) -> bool:
        return self._get_data("show_container_id", False)

    @show_container_id.setter
    def show_container_id(self, value: bool):
        if value != self.show_container_id:
            self._data["show_container_id"] = value
            self.save()

            el = gremlin.event_handler.EventListener()
            el.show_container_id_changed.emit()

    @property
    def range_comparison_decimals(self) -> int:
        """decimals to use for range comparison comparing two floating point numbers"""
        return self._get_data("range_comparison_decimals", 3)

    @range_comparison_decimals.setter
    def range_comparison_decimals(self, value: int):
        assert value >= 0
        self._data["range_comparison_decimals"] = value
        self.save()

    def _get_key(self):
        """gets the gremlin registry entry"""
        import winreg

        software_key = winreg.OpenKeyEx(winreg.HKEY_CURRENT_USER, r"SOFTWARE\\")
        return winreg.CreateKey(software_key, "GremlinEx")

    def _set_registry(self, field, value):
        """writes a value to the windows registry for the app"""
        import winreg

        key = self._get_key()
        winreg.SetValueEx(key, field, 0, winreg.REG_SZ, str(value))
        winreg.CloseKey(key)

    def _get_registry(self, field, type_cast, default_value=None):
        """gets a value from the windows registry for the app"""
        import winreg

        import gremlin.util

        key = self._get_key()
        try:
            str_value, _type = winreg.QueryValueEx(key, field)  # @IgnoreException
            if str_value:
                if type_cast is bool:
                    value = gremlin.util.str_to_bool(str_value)
                else:
                    value = type_cast(str_value)
                return value
            return default_value
        except Exception:
            # not found
            return default_value
        finally:
            winreg.CloseKey(key)

    @property
    def enable_log_version(self) -> bool:
        value = self._get_registry("enable_log_version", bool, False)
        return value

    @enable_log_version.setter
    def enable_log_version(self, value: bool):
        self._set_registry("enable_log_version", value)

    @property
    def filter_axis_events(self) -> bool:
        """true if axis data filtering is enabled"""
        return self._get_data("filter_axis_events", False)

    @filter_axis_events.setter
    def filter_axis_events(self, value: bool):
        if value != self.filter_axis_events:
            self._data["filter_axis_events"] = value
            self.save()
            self.changed.emit("filter_axis_events", value)

    @property
    def filter_axis_threshold(self) -> float:
        """axis filter deviation threshold"""
        return self._get_data("filter_axis_threshold", 0.002)

    @filter_axis_threshold.setter
    def filter_axis_threshold(self, value: float):
        if self.filter_axis_threshold != value and value >= 0 and value <= 1.0:
            self._data["filter_axis_threshold"] = value
            self.save()
            self.changed.emit("filter_axis_threshold", value)

    @property
    def filter_auto_unhide(self) -> bool:
        """true if auto unhide is enabled for filtered axis events"""
        return self._get_data("filter_auto_unhide", True)  # defaults to enabled

    @filter_auto_unhide.setter
    def filter_auto_unhide(self, value: bool):
        if self.filter_auto_unhide != value:
            self._data["filter_auto_unhide"] = value
            self.save()
            self.changed.emit("filter_auto_unhide", value)

    @property
    def input_viewer_plugins(self) -> list[str]:
        return self._get_data("input_viewer_plugins", [])

    @input_viewer_plugins.setter
    def input_viewer_plugins(self, keys: list[str]):
        self._set_data("input_viewer_plugins", keys)

    @property
    def star_citizen_log_telemetry(self) -> bool:
        return self._get_data("star_citizen_log_telemetry", False)

    @star_citizen_log_telemetry.setter
    def star_citizen_log_telemetry(self, enabled: bool):
        self._set_data("star_citizen_log_telemetry", bool(enabled))

    @property
    def star_citizen_viewer_lines(self) -> int:
        return self._get_data("star_citizen_viewer_lines", 30)

    @star_citizen_viewer_lines.setter
    def star_citizen_viewer_lines(self, lines: int):
        self._set_data("star_citizen_viewer_lines", lines)

    @property
    def star_citizen_viewer_hide_time(self) -> bool:
        return self._get_data("star_citizen_viewer_hide_time", False)

    @star_citizen_viewer_hide_time.setter
    def star_citizen_viewer_hide_time(self, hide: bool):
        self._set_data("star_citizen_viewer_hide_time", hide)

    @property
    def star_citizen_viewer_hide_sequence(self) -> bool:
        return self._get_data("star_citizen_viewer_hide_sequence", False)

    @star_citizen_viewer_hide_sequence.setter
    def star_citizen_viewer_hide_sequence(self, hide: bool):
        self._set_data("star_citizen_viewer_hide_sequence", hide)

    @property
    def star_citizen_viewer_filters(self) -> dict[str, str]:
        return self._get_data("star_citizen_viewer_filters", {})

    @star_citizen_viewer_filters.setter
    def star_citizen_viewer_filters(self, filters: dict[str, str]):
        self._set_data("star_citizen_viewer_filters", filters)

    @property
    def input_viewer_button_size(self) -> int:
        return self._get_data("input_viewer_button_size", 16)

    @input_viewer_button_size.setter
    def input_viewer_button_size(self, value: int):
        self._data["input_viewer_button_size"] = value
        self.save()
        self.changed.emit("input_viewer_button_size", value)

    @property
    def state_visualizer_page_size(self) -> int:
        value = self._get_data("state_visualizer_page_size", 16)
        return value if isinstance(value, int) and value in STATE_VISUALIZER_PAGE_SIZES else 16

    @state_visualizer_page_size.setter
    def state_visualizer_page_size(self, value: int):
        if isinstance(value, int) and value in STATE_VISUALIZER_PAGE_SIZES:
            self._set_data("state_visualizer_page_size", value)

    @property
    def state_visualizer_rolling_updates(self) -> bool:
        return self._get_data("state_visualizer_rolling_updates", False) is True

    @state_visualizer_rolling_updates.setter
    def state_visualizer_rolling_updates(self, enabled: bool):
        self._set_data("state_visualizer_rolling_updates", enabled)

    # state device filter options

    @property
    def state_category_filter(self) -> str:
        """category filter for the state device"""
        return self._get_data("state_category_filter", None)

    @state_category_filter.setter
    def state_category_filter(self, value: str):
        self._data["state_category_filter"] = value
        self.save()

    @property
    def state_filter_enabled(self) -> bool:
        """enables state filtering in the state device"""
        return self._get_data("state_filter_enabled", False)

    @state_filter_enabled.setter
    def state_filter_enabled(self, value: bool):
        self._data["state_filter_enabled"] = value
        self.save()

    @property
    def state_filter(self) -> str:
        """state  filter for the state device"""
        return self._get_data("state_filter", None)

    @state_filter.setter
    def state_filter(self, value: str):
        self._data["state_filter"] = value
        self.save()

    # input viewer filter options for state

    @property
    def iv_state_category_filter(self) -> str:
        """category filter for the state device"""
        return self._get_data("iv_state_category_filter", None)

    @iv_state_category_filter.setter
    def iv_state_category_filter(self, value: str):
        self._data["iv_state_category_filter"] = value
        self.save()

    @property
    def iv_state_filter_enabled(self) -> bool:
        """enables state filtering in the state device"""
        return self._get_data("iv_state_filter_enabled", False)

    @iv_state_filter_enabled.setter
    def iv_state_filter_enabled(self, value: bool):
        self._data["iv_state_filter_enabled"] = value
        self.save()

    @property
    def iv_state_filter(self) -> str:
        """state  filter for the input viewer state device"""
        return self._get_data("iv_state_filter", None)

    @iv_state_filter.setter
    def iv_state_filter(self, value: str):
        self._data["iv_state_filter"] = value
        self.save()

    @property
    def state_last_search_term(self) -> str:
        """last search term for an state item"""
        return self._get_data("state_last_search_term", "")

    @state_last_search_term.setter
    def state_last_search_term(self, value: str):
        self._data["state_last_search_term"] = value
        self.save()

    @property
    def map_to_state_picker_filter(self) -> dict:
        """Most recent advanced filter in the Map to State picker."""
        value = self._get_data("map_to_state_picker_filter", {})
        return value if isinstance(value, dict) else {}

    @map_to_state_picker_filter.setter
    def map_to_state_picker_filter(self, value: dict):
        if self.map_to_state_picker_filter != value:
            self._data["map_to_state_picker_filter"] = value
            self.save()

    @property
    def osc_filter(self) -> str:
        """message filter for the osc device"""
        return self._get_data("osc_filter", None)

    @osc_filter.setter
    def osc_filter(self, value: str):
        self._data["osc_filter"] = value
        self.save()

    @property
    def osc_last_search_term(self) -> str:
        """last search term for an OSC item"""
        return self._get_data("osc_last_search_term", "")

    @osc_last_search_term.setter
    def osc_last_search_term(self, value: str):
        self._data["osc_last_search_term"] = value
        self.save()

    @property
    def osc_filter_enabled(self) -> bool:
        """enables osc filtering in the osc device"""
        return self._get_data("osc_filter_enabled", False)

    @osc_filter_enabled.setter
    def osc_filter_enabled(self, value: bool):
        self._data["osc_filter_enabled"] = value
        self.save()

    @property
    def import_prompt_enabled(self) -> bool:
        """enables import prompt dialog box on missing devices"""
        return self._get_data("import_prompt_enabled", True)

    @import_prompt_enabled.setter
    def import_prompt_enabled(self, value: bool):
        self._data["import_prompt_enabled"] = value
        self.save()

    @property
    def startup_auto_load_disabled(self) -> bool:
        return self._startup_options.get("auto_load_disabled", False)

    @startup_auto_load_disabled.setter
    def startup_auto_load_disabled(self, value: bool | None):
        self._set_startup_option("auto_load_disabled", value)

    @property
    def show_simconnect_options_on_toolbar(self) -> bool:
        return self._get_data("show_simconnect_options_on_toolbar", False)

    @show_simconnect_options_on_toolbar.setter
    def show_simconnect_options_on_toolbar(self, value: bool):
        self._set_data("show_simconnect_options_on_toolbar", value)

    @property
    def simconnect_auto_mode_lock(self) -> bool:
        return self._get_data("simconnect_auto_mode_lock", True)

    @simconnect_auto_mode_lock.setter
    def simconnect_auto_mode_lock(self, value: bool):
        self._set_data("simconnect_auto_mode_lock", value)

    @property
    def simconnect_auto_mode_select(self) -> bool:
        return self._get_data("simconnect_auto_mode_select", True)

    @simconnect_auto_mode_select.setter
    def simconnect_auto_mode_select(self, value: bool):
        self._set_data("simconnect_auto_mode_select", value)

    @property
    def simconnect_stop_profile_on_sim_stop(self) -> bool:
        return self._get_data("simconnect_stop_profile_on_sim_stop", True)

    @simconnect_stop_profile_on_sim_stop.setter
    def simconnect_stop_profile_on_sim_stop(self, value: bool):
        self._set_data("simconnect_stop_profile_on_sim_stop", value)

    @property
    def simconnect_enabled(self) -> bool:
        return SIMCONNECT_ENABLED and self._get_data("simconnect_enabled", False)

    @simconnect_enabled.setter
    def simconnect_enabled(self, value: bool):
        self._set_data("simconnect_enabled", value)

    @property
    def last_control_action(self):
        import gremlin.types

        value = self._get_data("last_control_action", gremlin.types.ControlAction.TTSAbort)
        return gremlin.types.ControlAction(value)

    @last_control_action.setter
    def last_control_action(self, value):
        self._set_data("last_control_action", value)

    @property
    def hide_default_mode(self):
        return self._get_data("hide_default_mode", False)

    @hide_default_mode.setter
    def hide_default_mode(self, value: bool):
        self._set_data("hide_default_mode", value)

    @property
    def show_parent_mode(self):
        return self._get_data("show_parent_mode", False)

    @show_parent_mode.setter
    def show_parent_mode(self, value: bool):
        self._set_data("show_parent_mode", value)

    @property
    def allow_exec_tree_container_validation_fail(self):
        return self._get_data("allow_exec_tree_container_validation_fail", True)

    @allow_exec_tree_container_validation_fail.setter
    def allow_exec_tree_container_validation_fail(self, value: bool):
        self._set_data("allow_exec_tree_container_validation_fail", value)

    @property
    def macro_last_device_id(self):
        """id of the last device selected as an input for macros"""
        return self._get_data("macro_last_device_id", "")

    @macro_last_device_id.setter
    def macro_last_device_id(self, id: str):
        self._set_data("macro_last_device_id", id)

    @property
    def macro_last_input_type(self):
        """id of the last device input type as an input for macros"""
        return self._get_data("macro_last_input_type", "")

    @macro_last_input_type.setter
    def macro_last_input_type(self, input_type):
        self._set_data("macro_last_input_type", input_type)

    @property
    def macro_last_input_id(self):
        """id of the last device input type as an input for macros"""
        return self._get_data("macro_last_input_id", "")

    @macro_last_input_id.setter
    def macro_last_input_id(self, id):
        self._set_data("macro_last_input_id", id)

    @property
    def vjoy_loopback_use_time(self):
        return self._get_data("vjoy_loopback_use_time", True)

    @vjoy_loopback_use_time.setter
    def vjoy_loopback_use_time(self, value: bool):
        self._set_data("vjoy_loopback_use_time", value)

    @property
    def vjoy_loopback_delay(self):
        return self._get_data("vjoy_loopback_delay", 250)

    @vjoy_loopback_delay.setter
    def vjoy_loopback_delay(self, value: int):
        self._set_data("vjoy_loopback_delay", value)

    @property
    def vjoy_show_disconnected(self) -> bool:
        return self._get_data("vjoy_show_disconnected", False)

    @vjoy_show_disconnected.setter
    def vjoy_show_disconnected(self, value: bool):
        self._set_data("vjoy_show_disconnected", value)

    @property
    def vjoy_failover(self) -> bool:
        """returns true if vjoy failover is enabled
        this flag is set at profile load time when no VJOY installation is detected to create fake vjoy devices as needed and use
        the failover capability to maestro devices.

        """
        return self._vjoy_failover if hasattr(self, "_vjoy_failover") else False

    @vjoy_failover.setter
    def vjoy_failover(self, value: bool):
        self._vjoy_failover = value

    @property
    def vjoy_installed(self) -> bool:
        """returns true if VJOY is installed (this is set on GEX startup and not persisted)"""
        # force off for some configurations (diagnostics mode)
        return VJOY_ENABLED and self._vjoy_installed if hasattr(self, "_vjoy_installed") else False

    @vjoy_installed.setter
    def vjoy_installed(self, value: bool):
        self._vjoy_installed = value

    @property
    def show_disconnected(self) -> bool:
        return self._get_data("show_disconnected", False)

    @show_disconnected.setter
    def show_disconnected(self, value: bool):
        self._set_data("show_disconnected", value)

    @property
    def graphviz_executable(self) -> str:
        """path to graph viz executable"""
        return self._get_data("graphviz_executable", "")

    @graphviz_executable.setter
    def graphviz_executable(self, value: str):
        self._set_data("graphviz_executable", value)

    """ report options """

    @property
    def ReportPdfEnabled(self) -> bool:
        return self._get_data("ReportPdfEnabled", True)

    @ReportPdfEnabled.setter
    def ReportPdfEnabled(self, value: bool):
        self._set_data("ReportPdfEnabled", value)

    @property
    def ReportSvgEnabled(self) -> bool:
        return self._get_data("ReportSvgEnabled", False)

    @ReportSvgEnabled.setter
    def ReportSvgEnabled(self, value: bool):
        self._set_data("ReportSvgEnabled", value)

    @property
    def ReportOpenFilesEnabled(self) -> bool:
        return self._get_data("ReportOpenFilesEnabled", True)

    @ReportOpenFilesEnabled.setter
    def ReportOpenFilesEnabled(self, value: bool):
        self._set_data("ReportOpenFilesEnabled", value)

    @property
    def ReportShowFolder(self) -> bool:
        return self._get_data("ReportShowFolder", False)

    @ReportShowFolder.setter
    def ReportShowFolder(self, value: bool):
        self._set_data("ReportShowFolder", value)

    @property
    def ReportShowProfileTree(self) -> bool:
        if not PROFILE_GRAPH_ENABLED:
            return False
        return self._get_data("ReportShowProfileTree", False)

    @ReportShowProfileTree.setter
    def ReportShowProfileTree(self, value: bool):
        self._set_data("ReportShowProfileTree", value)

    @property
    def TTSDefaultVoiceIndex(self) -> int:
        return self._get_data("TTSDefaultVoiceIndex", 0)

    @TTSDefaultVoiceIndex.setter
    def TTSDefaultVoiceIndex(self, value: int):
        self._set_data("TTSDefaultVoiceIndex", value)

    @property
    def trigger_last_device_id(self):
        """id of the last device selected as an input for triggers"""
        return self._get_data("trigger_last_device_id", "")

    @trigger_last_device_id.setter
    def trigger_last_device_id(self, id: str):
        self._set_data("trigger_last_device_id", id)

    @property
    def trigger_last_input_type(self):
        """id of the last device input type as an input for triggers"""
        return self._get_data("trigger_last_input_type", "")

    @trigger_last_input_type.setter
    def trigger_last_input_type(self, input_type):
        self._set_data("trigger_last_input_type", input_type)

    @property
    def trigger_last_input_id(self):
        """id of the last device input type as an input for triggers"""
        return self._get_data("trigger_last_input_id", 1)

    @trigger_last_input_id.setter
    def trigger_last_input_id(self, id):
        self._set_data("trigger_last_input_id", id)

    def _ensure_visual_hidden_map(self):
        if self._visuals_hidden_map is None:
            visuals = self._get_data("visuals_hide_map", None)
            if visuals is None:
                self._set_data("visuals_hide_map", {})
                visuals = {}
            self._visuals_hidden_map = visuals

    def visualHidden(self, key: str) -> bool:
        """true if the visual is marked hidden"""
        self._ensure_visual_hidden_map()
        if key in self._visuals_hidden_map:
            return self._visuals_hidden_map[key]
        return False

    def visualVisible(self, key: str) -> bool:
        """true if the visual is marked visible"""
        return not self.visualHidden(key)

    def setVisualHidden(self, key: str, value: bool):
        self._ensure_visual_hidden_map()
        self._visuals_hidden_map[key] = value
        self._set_data("visuals_hide_map", self._visuals_hidden_map)

    def resetVisualHidden(self):
        """resets all hidden visuals to visible"""
        self._set_data("visuals_hide_map", {})
        self._visuals_hidden_map = {}

    @property
    def input_viewer_combine_buttonhats(self) -> bool:
        """option to combine buttons and hats in the input viewer"""
        return self._get_data("input_viewer_combine_buttonhats", True)

    @input_viewer_combine_buttonhats.setter
    def input_viewer_combine_buttonhats(self, value: bool):
        self._set_data("input_viewer_combine_buttonhats", value)

    @property
    def input_viewer_flow_layout(self) -> bool:
        """option for the input viewer to show as a flow layout"""
        return self._get_data("input_viewer_flow_layout", False)

    @input_viewer_flow_layout.setter
    def input_viewer_flow_layout(self, value: bool):
        self._set_data("input_viewer_flow_layout", value)

    @property
    def device_filter_max_axis(self) -> int:
        return self._get_data("device_filter_max_axis", 4)

    @device_filter_max_axis.setter
    def device_filter_max_axis(self, value: int):
        self._set_data("device_filter_max_axis", value)

    @property
    def device_filter_max_button(self) -> int:
        return self._get_data("device_filter_max_button", 8)

    @device_filter_max_button.setter
    def device_filter_max_button(self, value: int):
        self._set_data("device_filter_max_button", value)

    @property
    def device_filter_max_hat(self) -> int:
        return self._get_data("device_filter_max_hat", 1)

    @device_filter_max_hat.setter
    def device_filter_max_hat(self, value: int):
        self._set_data("device_filter_max_hat", value)

    @property
    def use_dill_ema(self) -> bool:
        """Prefer native axis filtering on DILL versions that support it."""
        return self._get_data("use_dill_ema", True)

    @use_dill_ema.setter
    def use_dill_ema(self, value: bool):
        self._set_data("use_dill_ema", bool(value))

    @property
    def axis_spam_delay(self) -> float:
        """axis filter delay"""
        return self._get_data("axis_spam_delay", 1 / 1000)

    @axis_spam_delay.setter
    def axis_spam_delay(self, value: float):
        value = max(value, 0)
        self._set_data("axis_spam_delay", value)

    @property
    def axis_spam_delta(self) -> float:
        """axis filter delay"""
        return self._get_data("axis_spam_delta", 0.001)

    @axis_spam_delta.setter
    def axis_spam_delta(self, value: float):
        value = max(value, 0)
        self._set_data("axis_spam_delta", value)

    @property
    def play_sound_last_mode(self) -> PlayMode:
        """Last mode selected for Play Sound/TTS across all profiles."""
        value = self._get_data("play_sound_last_mode")
        for mode in (PlayMode.AudioFile, PlayMode.PyTTS, PlayMode.EdgeAI, PlayMode.Stop):
            if value == PlayMode.to_string(mode):
                return mode
        return PlayMode.EdgeAI

    @play_sound_last_mode.setter
    def play_sound_last_mode(self, value: PlayMode):
        self._set_data("play_sound_last_mode", PlayMode.to_string(value))

    @property
    def ai_tts_last_speaker(self) -> str:
        """pytts last speaker"""
        return self._get_data("ai_tts_last_speaker", None)

    @ai_tts_last_speaker.setter
    def ai_tts_last_speaker(self, value: str):
        self._set_data("ai_tts_last_speaker", value)

    @property
    def ai_ktts_last_speaker(self) -> str:
        """ktts last speaker"""
        return self._get_data("ai_ktts_last_speaker", None)

    @ai_ktts_last_speaker.setter
    def ai_ktts_last_speaker(self, value: str):
        self._set_data("ai_ktts_last_speaker", value)

    @property
    def ai_etts_last_speaker(self) -> str:
        """etts last speaker"""
        return self._get_data("ai_etts_last_speaker", None)

    @ai_etts_last_speaker.setter
    def ai_etts_last_speaker(self, value: str):
        self._set_data("ai_etts_last_speaker", value)

    @property
    def ai_etts_last_locale(self) -> str:
        """etts last locale"""
        return self._get_data("ai_etts_last_locale", None)

    @ai_etts_last_locale.setter
    def ai_etts_last_locale(self, value: str):
        self._set_data("ai_etts_last_locale", value)

    @property
    def ai_etts_last_gender(self) -> str:
        """etts last gender"""
        return self._get_data("ai_etts_last_gender", None)

    @ai_etts_last_gender.setter
    def ai_etts_last_gender(self, value: str):
        self._set_data("ai_etts_last_gender", value)

    @property
    def ai_tts_save_on_generate(self) -> str:
        return self._get_data("ai_tts_save_on_generate", None)

    @ai_tts_save_on_generate.setter
    def ai_tts_save_on_generate(self, value: str):
        self._set_data("ai_tts_save_on_generate", value)

    @property
    def ai_tts_use_word_filenames(self) -> str:
        return self._get_data("ai_tts_use_word_filenames", None)

    @ai_tts_use_word_filenames.setter
    def ai_tts_use_word_filenames(self, value: str):
        self._set_data("ai_tts_use_word_filenames", value)

    @property
    def tts_generate_on_load(self) -> bool:
        """attempt to generate missing audio for TTS on profile load"""
        return self._get_data("tts_generate_on_load", False)

    @tts_generate_on_load.setter
    def tts_generate_on_load(self, value: bool):
        self._set_data("tts_generate_on_load", value)

    @property
    def skip_legacy_tts_conversion(self) -> bool:
        return self._get_data("skip_legacy_tts_conversion", False)

    @skip_legacy_tts_conversion.setter
    def skip_legacy_tts_conversion(self, value: bool):
        self._set_data("skip_legacy_tts_conversion", value)

    @property
    def ai_tts_overwrite_filenames(self) -> str:
        return self._get_data("ai_tts_overwrite_filenames", None)

    @ai_tts_overwrite_filenames.setter
    def ai_tts_overwrite_filenames(self, value: str):
        self._set_data("ai_tts_overwrite_filenames", value)

    @property
    def gated_axis_display_events(self) -> bool:
        """option for the gated axis action to show or hide events"""
        return self._get_data("gated_axis_display_events", True)

    @gated_axis_display_events.setter
    def gated_axis_display_events(self, value: bool):
        self._set_data("gated_axis_display_events", value)

    @property
    def gated_axis_last_gate_condition(self):
        import gremlin.gated_handler

        value = self._get_data(
            "gated_axis_last_gate_condition",
            gremlin.gated_handler.GateConditionType.OnCross.value,
        )
        return gremlin.gated_handler.GateConditionType(value)

    @gated_axis_last_gate_condition.setter
    def gated_axis_last_gate_condition(self, condition):
        self._set_data("gated_axis_last_gate_condition", condition.value)

    @property
    def gated_axis_last_range_condition(self):
        import gremlin.gated_handler

        value = self._get_data(
            "gated_axis_last_range_condition",
            gremlin.gated_handler.GateConditionType.InRange.value,
        )
        return gremlin.gated_handler.GateConditionType(value)

    @gated_axis_last_range_condition.setter
    def gated_axis_last_range_condition(self, condition):
        self._set_data("gated_axis_last_range_condition", condition.value)

    @property
    def auto_calibrate(self) -> bool:
        """option for auto calibration in the calibrate window"""
        return self._get_data("auto_calibrate", True)

    @auto_calibrate.setter
    def auto_calibrate(self, value: bool):
        self._set_data("auto_calibrate", value)

    @property
    def log_description(self) -> bool:
        """option to have the description action log an entry to the log file"""
        return self._get_data("log_description", False)

    @log_description.setter
    def log_description(self, value: bool):
        self._set_data("log_description", value)

    @property
    def max_concurrent_macro(self) -> int:
        """max number of macros that can execute at the same time"""
        return self._get_data("max_concurrent_macro", 0)

    @max_concurrent_macro.setter
    def max_concurrent_macro(self, value: int):
        self._set_data("max_concurrent_macro", value)

    @property
    def max_concurrent_sequence(self) -> int:
        """max number of sequences that can execute at the same time"""
        return self._get_data("max_concurrent_sequence", 0)

    @max_concurrent_sequence.setter
    def max_concurrent_sequence(self, value: int):
        self._set_data("max_concurrent_sequence", value)

    @property
    def macro_mode_affinity(self) -> bool:
        """controls macro mode affinity (attaches macros to a specific mode - if off, the macro will stop when the mode is changed)"""
        return self._get_data("macro_mode_affinity", True)

    @macro_mode_affinity.setter
    def macro_mode_affinity(self, value: bool):
        self._set_data("macro_mode_affinity", value)

    @property
    def mode_change_aborts_sequence(self) -> bool:
        """true if a mode change while a macro or sequence is running can abort the macro or executing sequence - if not set the mode change is delayed until all macros/sequences are done"""
        return self._get_data("mode_change_aborts_sequence", False)

    @mode_change_aborts_sequence.setter
    def mode_change_aborts_sequence(self, value: bool):
        self._set_data("mode_change_aborts_sequence", value)

    @property
    def macro_default_pause_value(self) -> float:
        """default pause value for the macro pause"""
        return self._get_data("macro_default_pause_value", 0.250)

    @macro_default_pause_value.setter
    def macro_default_pause_value(self, value: float):
        self._set_data("macro_default_pause_value", value)

    @property
    def pause_action_default_pause_value(self) -> float:
        """default pause value for the pause action"""
        return self._get_data("pause_action_default_pause_value", 0.250)

    @pause_action_default_pause_value.setter
    def pause_action_default_pause_value(self, value: float):
        self._set_data("pause_action_default_pause_value", value)

    @property
    def dropdown_use_mouse_wheel(self) -> bool:
        """true if UI combo boxes use the mouse wheel to change values"""
        return self._get_data("dropdown_use_mouse_wheel", False)

    @dropdown_use_mouse_wheel.setter
    def dropdown_use_mouse_wheel(self, value: bool):
        self._set_data("dropdown_use_mouse_wheel", value)

    @property
    def hid_list_enabled(self) -> bool:
        """true if GEX should enumerate HID devices"""
        return self._get_data("hid_list_enabled", False)

    @hid_list_enabled.setter
    def hid_list_enabled(self, value: bool):
        self._set_data("hid_list_enabled", value)

    @property
    def ui_max_input_maps(self) -> int:
        return self._get_data("ui_max_input_maps", 20)

    @ui_max_input_maps.setter
    def ui_max_input_maps(self, value: int):
        self._set_data("ui_max_input_maps", value)

    @property
    def ui_max_input_enabled(self) -> bool:
        return self._get_data("ui_max_input_enabled", True)

    @ui_max_input_enabled.setter
    def ui_max_input_enabled(self, value: bool):
        self._set_data("ui_max_input_enabled", value)

    @property
    def last_reorder_file(self) -> str:
        """last reorder file used for device tabs"""
        fname = self._get_data("last_reorder_file", "")
        if not fname:
            # look for the order.json file
            order_fname = os.path.join(self.data_path(), "order.json")
            if os.path.isfile(order_fname):
                self._set_data("last_reorder_file", order_fname)
                fname = order_fname

        return fname

    @last_reorder_file.setter
    def last_reorder_file(self, value: str):
        self._set_data("last_reorder_file", value)

    @property
    def maestro_device_count(self) -> int:
        """returns the number of Maestro devices to create"""
        return self._get_data("maestro_device_count", 4)  # defaults to 4

    @maestro_device_count.setter
    def maestro_device_count(self, value: int):
        self._set_data("maestro_device_count", value)

    @property
    def maestro_device_map(self) -> dict | None:
        """Selected service device IDs mapped to stable zero-based Maestro slots."""
        return self._get_data("maestro_device_map", None)

    @maestro_device_map.setter
    def maestro_device_map(self, value: dict):
        self._set_data("maestro_device_map", value)

    @property
    def maestro_enabled(self) -> bool:
        """returns true if Maestro is enabled"""
        return self._get_data("maestro_enabled", GEX_MAESTRO_ENABLED)

    @maestro_enabled.setter
    def maestro_enabled(self, value: bool):
        self._set_data("maestro_enabled", value)

    @property
    def maestro_configured(self) -> bool:
        """returns true if Maestro is configured - this is not set until after the first connection attempt to Maestro"""
        return self._get_data("maestro_configured", False)

    @maestro_configured.setter
    def maestro_configured(self, value: bool):
        self._set_data("maestro_configured", value)

    @property
    def maestro_use_localhost(self) -> bool:
        """returns true if Maestro should use localhost for connection"""
        return self._get_data("maestro_use_localhost", True)  # use local host by default on initial start

    @maestro_use_localhost.setter
    def maestro_use_localhost(self, value: bool):
        self._set_data("maestro_use_localhost", value)

    @property
    def maestro_osc_host(self) -> str:
        """IPv4 address of the Maestro OSC service."""
        if self.maestro_use_localhost:
            # use localhost
            return "127.0.0.1"
        return self._get_data("maestro_osc_host", "127.0.0.1")

    @maestro_osc_host.setter
    def maestro_osc_host(self, value: str):
        self._set_data("maestro_osc_host", value)

    @property
    def maestro_osc_port(self) -> int:
        """UDP port on which the Maestro service receives commands."""
        return self._get_data("maestro_osc_port", 8010)

    @maestro_osc_port.setter
    def maestro_osc_port(self, value: int):
        self._set_data("maestro_osc_port", value)

    @property
    def maestro_osc_reply_host(self) -> str:
        """Local IPv4 interface on which to receive Maestro replies."""
        if self.maestro_use_localhost:
            # use localhost
            return "127.0.0.1"
        return self._get_data("maestro_osc_reply_host", "127.0.0.1")

    @maestro_osc_reply_host.setter
    def maestro_osc_reply_host(self, value: str):
        self._set_data("maestro_osc_reply_host", value)

    @property
    def maestro_osc_reply_port(self) -> int:
        """Local reply port; must match the service's Osc:SendPort."""
        return self._get_data("maestro_osc_reply_port", 8011)

    @maestro_osc_reply_port.setter
    def maestro_osc_reply_port(self, value: int):
        self._set_data("maestro_osc_reply_port", value)

    @property
    def maestro_dist_path(self) -> str:
        """returns the path to the Maestro distribution"""
        return self._get_data("maestro_dist_path", r"C:\HIDMaestro\dist")

    @maestro_dist_path.setter
    def maestro_dist_path(self, value: str):
        self._set_data("maestro_dist_path", value)

    @property
    def virtual_output_failover(self) -> bool:
        """returns true if virtual output failover is enabled - when set this enables a missing VJOY device to use the Maestro device as a fallback, and vice versa."""
        return self._get_data("virtual_output_failover", True)

    @virtual_output_failover.setter
    def virtual_output_failover(self, value: bool):
        self._set_data("virtual_output_failover", value)

    @property
    def last_save_path(self) -> str:
        """returns the last save path used for audio files"""
        return self._get_data("last_save_path", "")

    @last_save_path.setter
    def last_save_path(self, value: str):
        self._set_data("last_save_path", value)

    @property
    def virpil_led_executable(self) -> str:
        """returns the path to the virpil LED executable"""
        return self._get_data("virpil_led_executable", r"C:\Program Files (x86)\VPC Software Suite\tools\VPC_LED_Control.exe")

    @virpil_led_executable.setter
    def virpil_led_executable(self, value: str):
        self._set_data("virpil_led_executable", value)

    @property
    def use_v2_macro_mode(self) -> bool:
        """returns true if the v2 macro mode is enabled"""
        return self._get_data("use_v2_macro_mode", False)

    @use_v2_macro_mode.setter
    def use_v2_macro_mode(self, value: bool):
        self._set_data("use_v2_macro_mode", value)

    @property
    def voice_enabled(self) -> bool:
        """returns true if voice input is enabled"""
        return VOICE_ENABLED and self._get_data("voice_enabled", True)

    @voice_enabled.setter
    def voice_enabled(self, value: bool):
        self._set_data("voice_enabled", value)

    @property
    def startup_voice_enabled(self) -> bool:
        value = self._startup_options.get("voice_enabled")
        return self.voice_enabled if value is None else VOICE_ENABLED and value

    @startup_voice_enabled.setter
    def startup_voice_enabled(self, value: bool | None):
        self._set_startup_option("voice_enabled", value)

    @property
    def octavi_enabled(self) -> bool:
        """returns true if the Octavi device is enabled"""
        return OCTAVI_ENABLED and self._get_data("octavi_enabled", True)

    @octavi_enabled.setter
    def octavi_enabled(self, value: bool):
        self._set_data("octavi_enabled", value)

    @property
    def voice_command_release_delay(self) -> int:
        """delay in milliseconds before releasing a voice command event"""
        return self._get_data("voice_command_release_delay", 250)  # default to 250 ms

    @voice_command_release_delay.setter
    def voice_command_release_delay(self, value: int):
        self._set_data("voice_command_release_delay", value)

    @property
    def audio_blocking(self) -> bool:
        """returns true if audio blocking is enabled for play sound actions"""
        return self._get_data("audio_blocking", False)

    @audio_blocking.setter
    def audio_blocking(self, value: bool):
        self._set_data("audio_blocking", value)

    @property
    def audio_blocking_delay_ms(self) -> int:
        """returns the blocking delay in milliseconds for play sound actions"""
        return self._get_data("audio_blocking_delay_ms", 0)

    @audio_blocking_delay_ms.setter
    def audio_blocking_delay_ms(self, value: int):
        self._set_data("audio_blocking_delay_ms", value)

    @property
    def audio_trim_all(self) -> bool:
        """returns true if trimming all silence is enabled for play sound actions"""
        return self._get_data("audio_trim_all", True)

    @audio_trim_all.setter
    def audio_trim_all(self, value: bool):
        self._set_data("audio_trim_all", value)

    @property
    def audio_trim_end(self) -> bool:
        """returns true if trimming silence at the end is enabled for play sound actions"""
        return self._get_data("audio_trim_end", False)

    @audio_trim_end.setter
    def audio_trim_end(self, value: bool):
        self._set_data("audio_trim_end", value)

    @property
    def audio_silence_threshold_db(self) -> float:
        """returns the silence threshold in decibels for play sound actions"""
        return self._get_data("audio_silence_threshold_db", -55.0)

    @audio_silence_threshold_db.setter
    def audio_silence_threshold_db(self, value: float):
        self._set_data("audio_silence_threshold_db", value)

    @property
    def voice_model_name(self) -> str:
        """returns the name of the voice model"""
        # possible models: "tiny", "base", "small", "medium", "large-v3"
        return self._get_data("voice_model_name", "base")

    @voice_model_name.setter
    def voice_model_name(self, value: str):
        self._set_data("voice_model_name", value)

    @property
    def last_selected_joystick_device_id(self) -> str:
        """returns the device id of the last selected joystick"""
        return self._get_data("last_selected_joystick_device_id", "")

    @last_selected_joystick_device_id.setter
    def last_selected_joystick_device_id(self, value: str):
        self._set_data("last_selected_joystick_device_id", value)

    @property
    def last_selected_joystick_input_type(self) -> InputType:
        """returns the input type of the last selected joystick"""
        input_type = self._get_data("last_selected_joystick_input_type", "")
        if not input_type:
            device_id = self.last_selected_joystick_device_id
            if device_id:
                import gremlin.joystick_handling

                device = gremlin.joystick_handling.getDevice(device_id)
                if device:
                    if device.axis_count:
                        return InputType.JoystickAxis
                    if device.button_count:
                        return InputType.JoystickButton
                    if device.hat_count:
                        return InputType.JoystickHat
            return InputType.JoystickButton
        return InputType(input_type)

    @last_selected_joystick_input_type.setter
    def last_selected_joystick_input_type(self, value: InputType):
        self._set_data("last_selected_joystick_input_type", value)

    @property
    def last_selected_joystick_input_id(self) -> int:
        """returns the input id of the last selected joystick"""
        return self._get_data("last_selected_joystick_input_id", 1)

    @last_selected_joystick_input_id.setter
    def last_selected_joystick_input_id(self, value: int):
        self._set_data("last_selected_joystick_input_id", value)

    @property
    def last_selected_joystick_input(self) -> tuple[str, InputType, int]:
        return (
            self.last_selected_joystick_device_id,
            self.last_selected_joystick_input_type,
            self.last_selected_joystick_input_id,
        )

    @property
    def last_selected_joystick_device(self):
        """gets the last joystick device object, or None if not available"""
        device_id = self.last_selected_joystick_device_id
        if device_id:
            import gremlin.joystick_handling

            device = gremlin.joystick_handling.getDevice(device_id)
            if device:
                return device
        return None

    @property
    def device_page_size(self) -> int:
        """returns the current page size for the last selected joystick device"""
        value = self._get_data("device_page_size", 64)
        # validate value is in the range of pagination values in case it was changed
        if value not in (0, 16, 32, 64):
            value = 64
            self._set_data("device_page_size", value)
        return value

    @device_page_size.setter
    def device_page_size(self, value: int):
        self._set_data("device_page_size", value)

    @property
    def plugin_input_page_size(self) -> int:
        value = self._get_data("plugin_input_page_size", 16)
        return value if value in (0, 8, 16, 32, 64) else 16

    @plugin_input_page_size.setter
    def plugin_input_page_size(self, value: int):
        self._set_data("plugin_input_page_size", value)

    @property
    def device_label_visible(self) -> bool:
        """returns whether the device label is visible"""
        return self._get_data("device_label_visible", False)

    @device_label_visible.setter
    def device_label_visible(self, value: bool):
        self._set_data("device_label_visible", value)

    @property
    def client_name(self) -> str:
        """returns the name of the current client if configured"""
        return self._get_data("client_name", "")

    @client_name.setter
    def client_name(self, value: str):
        self._set_data("client_name", value)

    @property
    def mouse_hook_enabled(self) -> bool:
        """returns whether the mouse hook is enabled"""
        return self._get_data("mouse_hook_enabled", True)  # on by default

    @mouse_hook_enabled.setter
    def mouse_hook_enabled(self, value: bool):
        self._set_data("mouse_hook_enabled", value)

    @property
    def mouse_hook_disabled(self) -> bool:
        """returns whether the mouse hook is disabled"""
        return not self.mouse_hook_enabled

    @mouse_hook_disabled.setter
    def mouse_hook_disabled(self, value: bool):
        self.mouse_hook_enabled = not value

    @property
    def startup_mouse_hook_disabled(self) -> bool:
        value = self._startup_options.get("mouse_hook_disabled")
        return self.mouse_hook_disabled if value is None else value

    @startup_mouse_hook_disabled.setter
    def startup_mouse_hook_disabled(self, value: bool | None):
        self._set_startup_option("mouse_hook_disabled", value)

    @property
    def startup_profile_to_load(self) -> str | None:
        return self._startup_options.get("profile_to_load")

    @startup_profile_to_load.setter
    def startup_profile_to_load(self, value: str | None):
        self._set_startup_option("profile_to_load", value)

    def _set_startup_option(self, name: str, value):
        if value is None:
            self._startup_options.pop(name, None)
        else:
            self._startup_options[name] = value

    @property
    def star_citizen_telemetry_schema(self):
        value = self._get_data("star_citizen_telemetry_schema")
        return value if isinstance(value, dict) else {}

    @star_citizen_telemetry_schema.setter
    def star_citizen_telemetry_schema(self, value):
        self._set_data("star_citizen_telemetry_schema", value)

    @property
    def star_citizen_ship_names(self):
        value = self._get_data("star_citizen_ship_names")
        return value if isinstance(value, dict) else {}

    @star_citizen_ship_names.setter
    def star_citizen_ship_names(self, value):
        self._set_data("star_citizen_ship_names", value)

    @property
    def star_citizen_click_sounds(self):
        sounds = self._get_data("star_citizen_click_sounds")
        return sounds if isinstance(sounds, dict) else {}

    @star_citizen_click_sounds.setter
    def star_citizen_click_sounds(self, value):
        self._set_data("star_citizen_click_sounds", value)

    @property
    def star_citizen_display_units(self) -> dict[str, str]:
        return self._get_data("star_citizen_display_units", {})

    @star_citizen_display_units.setter
    def star_citizen_display_units(self, units: dict[str, str]):
        self._set_data("star_citizen_display_units", dict(units))

    @property
    def star_citizen_cockpit_sounds(self) -> bool:
        return self._get_data("star_citizen_cockpit_sounds", True)

    @star_citizen_cockpit_sounds.setter
    def star_citizen_cockpit_sounds(self, value: bool):
        self._set_data("star_citizen_cockpit_sounds", bool(value))

    @property
    def loopback_enabled(self) -> bool:
        return self._get_data("loopback_enabled", True)

    @loopback_enabled.setter
    def loopback_enabled(self, value: bool):
        self._set_data("loopback_enabled", value)

    @property
    def startup_loopback_enabled(self) -> bool:
        return self._startup_loopback_enabled

    @property
    def space_mouse_enabled(self) -> bool:
        return self._get_data("space_mouse_enabled", True)

    @space_mouse_enabled.setter
    def space_mouse_enabled(self, value: bool):
        self._set_data("space_mouse_enabled", value)

    @property
    def startup_space_mouse_enabled(self) -> bool:
        return self._startup_space_mouse_enabled

    @property
    def check_for_updates_enabled(self) -> bool:
        return self._get_data("check_for_updates_enabled", True)

    @check_for_updates_enabled.setter
    def check_for_updates_enabled(self, value: bool):
        self._set_data("check_for_updates_enabled", value)

    @property
    def show_plugin_inputs_as_devices(self) -> bool:
        return self._get_data("show_plugin_inputs_as_devices", True)

    @show_plugin_inputs_as_devices.setter
    def show_plugin_inputs_as_devices(self, value: bool):
        self._set_data("show_plugin_inputs_as_devices", value)

    @property
    def last_merge_path(self) -> str:
        return self._get_data("last_merge_path", None)
    @last_merge_path.setter
    def last_merge_path(self, value: str):
        self._set_data("last_merge_path", value)

    @property
    def show_bridge_nagging_message(self) -> bool:
        return self._get_data("show_bridge_nagging_message", True)

    @show_bridge_nagging_message.setter
    def show_bridge_nagging_message(self, value: bool):
        self._set_data("show_bridge_nagging_message", value)


""" END OF CONFIG PROPERTIES ---------------------------------- """


def _web_services_enabled():
    config = Configuration()
    return config.startup_overlay_enabled and config.overlay_web_services_enabled


# module conditions for internal modules defined as on/off
module_conditions.register("2224bd98-cf82-4beb-9710-000000000001", "MIDI enabled", lambda: Configuration().startup_midi_enabled)
module_conditions.register("2224bd98-cf82-4beb-9710-000000000002", "OSC enabled", lambda: Configuration().startup_osc_enabled)
module_conditions.register("2224bd98-cf82-4beb-9710-000000000003", "Stream Deck bridge enabled", lambda: Configuration().startup_streamdeck_enabled)
module_conditions.register("2224bd98-cf82-4beb-9710-000000000004", "Web Services enabled", _web_services_enabled)
module_conditions.register("2224bd98-cf82-4beb-9710-000000000005", "AFCS enabled", lambda: Configuration().afcs_enabled)
