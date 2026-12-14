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

"""Capture a foreground screenshot and expose start and save events as mappable inputs."""

import logging
from collections import deque
from datetime import datetime
from pathlib import Path
from threading import Lock, Thread
from uuid import UUID, uuid4, uuid5

from PySide6 import QtCore, QtWidgets

from gremlin.config import Configuration
from gremlin.event_handler import EventHandler
from gremlin.screenshot import foreground_window, grab_foreground_window
from gremlin.ui.ui_common import MessageBoxWarning, QDataPushButton, QInfoBox, QPathLineItem, getHContainer
from gremlin.ui.user_plugin_management import AbstractPluginModule, pluginPanelWidget
from gremlin.util import InvokeUiMethod, open_folder

syslog = logging.getLogger("system")


class ScreenshotPanel(pluginPanelWidget):
    """UI panel for configuring screenshot module options"""

    def __init__(self):
        super().__init__("Settings")
        folder = Path(Configuration().data_path()) / "screenshots"
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            syslog.warning("Could not create the default screenshot folder %s", folder, exc_info=True)
        self.default_path = str(folder)
        self.path_widget = QPathLineItem(
            header="Save folder",
            text="",
            dir_mode=True,
            button_label="Browse",
            callback_open=self._browse,
            empty_path=self.default_path,
        )
        reveal_button = QDataPushButton(
            "Reveal",
            tooltip="Open the screenshot folder in File Explorer",
            clicked=self.reveal_folder,
        )
        self.main_layout.addWidget(
            getHContainer(
                [(self.path_widget, 1), reveal_button],
                right_stretch=False,
                widget_only=True,
            )
        )

        info_box = QInfoBox("Leave the custom path blank to use the default screenshot folder '%userprofile%/screenshots'")
        self.main_layout.addWidget(info_box)

    @QtCore.Slot()
    def reveal_folder(self):
        """Create the configured folder if needed and open it in File Explorer."""
        try:
            folder = Path(self.save_path).expanduser()
            folder.mkdir(parents=True, exist_ok=True)
            open_folder(str(folder))
        except (OSError, RuntimeError) as error:
            MessageBoxWarning(
                title="Could not open the screenshot folder",
                prompt=self.save_path,
                informative_text=str(error),
                parent=self,
            )

    @property
    def save_path(self):
        return self.path_widget.text().strip() or self.default_path

    def _browse(self, widget):
        folder = Path(self.save_path).expanduser()
        while not folder.is_dir() and folder != folder.parent:
            folder = folder.parent
        selected = QtWidgets.QFileDialog.getExistingDirectory(self, "Screenshot save folder", str(folder))
        if selected:
            widget.setText(selected)

    def to_xml(self):
        """Save a custom path when the user has entered one."""
        node = super().to_xml()
        custom_path = self.path_widget.text().strip()
        if custom_path:
            node.set("save-path", custom_path)
        return node

    def from_xml(self, node, data=None, extra_data=None):
        """Leave the field blank when the profile uses the default folder."""
        super().from_xml(node, data, extra_data)
        self.path_widget.setText(node.get("save-path", ""))


class ScreenSnapShot(AbstractPluginModule):
    """Save screenshots of the focused window and map actions at capture start and after a successful save."""

    name = "ScreenSnapShot"
    version = "1.1"
    SAVED_TRIGGER = "Screenshot saved"
    START_TRIGGER = "Screenshot started"

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)

        self._capture_lock = Lock()
        self._captures = deque()
        self._worker_running = False
        # GEX shows this panel in the instance configuration and saves its XML with the profile.
        self._panel = self.registerPanelWidget("Settings", ScreenshotPanel())

        # These callbacks become selectable bindings under Configure Triggers.
        self.registerTrigger(
            "Take screenshot",
            description="Save the focused window's game area, including visible overlays, as a PNG.",
            callback=self._take_screenshot,
        )

        self.registerTrigger(
            "Reveal screenshot folder",
            description="Open the configured screenshot folder in File Explorer.",
            callback=self._reveal_screenshot_folder,
        )

        # Both inputs are mappable from the device tab and the instance settings.
        self.registerInputItem(self.START_TRIGGER, description="Fires when a screenshot capture starts.")
        self.registerInputItem(self.SAVED_TRIGGER, description="Fires after a screenshot is saved.")

    def register_conditions(self):
        """ registers a module condition for this module """
        self.registerCondition(
            str(uuid5(UUID(self.id), "gex.screenshot.enabled")),
            "Screenshot enabled",
            callback=lambda: True,
            description="This Screenshot plugin instance is loaded in the profile.",
        )

    def _reveal_screenshot_folder(self, _name):
        # Run the panel callback on the UI thread so it can show a warning dialog.
        InvokeUiMethod(self._panel.reveal_folder)
        return True

    def _take_screenshot(self, name):
        """Queue a capture and report whether the request was accepted."""
        hwnd = foreground_window()
        if not hwnd:
            return False
        session = EventHandler().plugin_session
        with self._capture_lock:
            # Keep the window and folder selected when the binding fired.
            self._captures.append((hwnd, self._panel.save_path, session))
            if not self._worker_running:
                self._worker_running = True
                try:
                    Thread(target=self._capture_pending, name="GEX screenshot", daemon=True).start()
                except Exception:
                    self._worker_running = False
                    self._captures.pop()
                    raise
        return True

    def _capture_pending(self):
        """Process queued captures in order on the worker thread."""
        while True:
            with self._capture_lock:
                if not self._captures:
                    self._worker_running = False
                    return
                hwnd, save_path, session = self._captures.popleft()
            # Drop queued work from an earlier profile run.
            if session is EventHandler().plugin_session:
                self._capture(hwnd, save_path, session)

    def _capture(self, hwnd, save_path, session):
        """Capture the window and commit the PNG before reporting success."""
        try:
            InvokeUiMethod(self._screenshot_started, session)  # trigger the start actions

            image = grab_foreground_window(hwnd)
            if image is None or image.isNull():
                raise OSError("The foreground window was unavailable, changed during capture, or returned no image")
            folder = Path(save_path).expanduser()
            folder.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
            path = folder / f"gex_{timestamp}_{uuid4().hex[:8]}.png"
            # Publish the PNG only after encoding and writing it successfully.
            file = QtCore.QSaveFile(str(path))
            if not file.open(QtCore.QIODevice.OpenModeFlag.WriteOnly):
                raise OSError(file.errorString())
            if not image.save(file, "PNG"):
                file.cancelWriting()
                raise OSError("Could not encode the screenshot as PNG")
            if not file.commit():
                raise OSError(file.errorString())
            syslog.info("ScreenSnapShot saved %s", path)
        except Exception:
            syslog.exception("ScreenSnapShot could not save to %s", save_path)
            return

        # trigger the saved actions
        InvokeUiMethod(self._screenshot_saved, session)

    def _screenshot_saved(self, session):
        # The profile can stop or restart while the worker is saving the image.
        if session is EventHandler().plugin_session:
            self.triggerInputItem(self.SAVED_TRIGGER)

    def _screenshot_started(self, session):
        # The profile can stop or restart while the worker is capturing the image.
        if session is EventHandler().plugin_session:
            self.triggerInputItem(self.START_TRIGGER)


# GEX looks for this module-level class export when loading the plugin.
plugin_class = ScreenSnapShot
