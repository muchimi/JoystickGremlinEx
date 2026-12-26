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

import logging

from PySide6 import QtCore, QtGui, QtWidgets

from gremlin.ui.ui_common import (
    Buttons,
    Icons,
    QEmptyWidget,
    QMultiTabBar,
    QRememberMainWindow,
    load_icon,
)

syslog = logging.getLogger("system")


class Ui_Gremlin:
    def build(self, main_window: QRememberMainWindow):

        # main content panel - holds the device tabs
        self.tab_bar_widget = QtWidgets.QWidget()
        self.tab_bar_layout = QtWidgets.QVBoxLayout(self.tab_bar_widget)
        self.tab_bar_layout.setContentsMargins(0, 0, 0, 0)
        self.tab_bar_layout.setSpacing(0)

        # holds the device widget
        self.tab_content_widget = QtWidgets.QWidget()
        self.tab_content_widget.setContentsMargins(0, 0, 0, 0)
        self.tab_content_layout = QtWidgets.QVBoxLayout(self.tab_content_widget)
        self.tab_content_layout.setContentsMargins(0, 0, 0, 0)
        self.tab_content_layout.setSpacing(0)

        self.tab_filter_widget = Buttons.getTabFilterWidget(
            callback=self._handle_tab_filter, tooltip="Device display and muting Options"
        )

        # tab header for the device selection
        self.devices_tab_header_widget = QMultiTabBar()
        self.devices_tab_header_widget.setContentsMargins(0, 0, 0, 0)
        self.devices_tab_header_widget.setMovable(True)
        self.devices_tab_header_widget.setUsesScrollButtons(True)
        self.devices_tab_header_widget.setObjectName("devices")

        tab_header_layout = QtWidgets.QHBoxLayout()
        tab_header_layout.setContentsMargins(0, 0, 0, 0)
        tab_header_layout.addWidget(self.tab_filter_widget, alignment=QtCore.Qt.AlignmentFlag.AlignTop)
        tab_header_layout.addWidget(self.devices_tab_header_widget)

        self.tab_content_layout.addLayout(tab_header_layout)

        self.device_page_widget = (
            QtWidgets.QStackedWidget()
        )  # holds the device widgets for each device - the index changes with the tab
        self.device_page_widget.setContentsMargins(0, 0, 0, 0)

        # tab_content_layout.addWidget(self.tab_container_widget)
        self.tab_content_layout.addWidget(self.device_page_widget)

        # blank input for device content
        self.device_loading_widget = QEmptyWidget(mode="wait")
        self.device_page_widget.addWidget(self.device_loading_widget)  # reserved index 0

        # bottom status bar
        self.statusbar_widget = QtWidgets.QWidget()
        self.statusbar_widget.setContentsMargins(0, 0, 0, 0)
        self.statusbar_layout = QtWidgets.QHBoxLayout(self.statusbar_widget)
        self.statusbar_layout.setContentsMargins(0, 0, 0, 0)
        self.statusbar_widget.setMaximumHeight(32)  # constrain height to bottom

        main_window.addWidget(self.tab_bar_widget)
        main_window.addWidget(self.tab_content_widget)
        main_window.addWidget(self.statusbar_widget)

        # build the menus
        self.menubar = QtWidgets.QMenuBar(main_window)
        self.menubar.setGeometry(QtCore.QRect(0, 0, 800, 21))
        self.menubar.setObjectName("menubar")
        self.menuFile = QtWidgets.QMenu(self.menubar)
        self.menuFile.setObjectName("menuFile")
        self.menuRecent = QtWidgets.QMenu(self.menuFile)
        self.menuRecent.setObjectName("menuRecent")
        self.menuTools = QtWidgets.QMenu(self.menubar)
        self.menuTools.setObjectName("menuTools")
        self.menu_Help = QtWidgets.QMenu(self.menubar)
        self.menu_Help.setObjectName("menu_Help")
        self.menuActions = QtWidgets.QMenu(self.menubar)
        self.menuActions.setObjectName("menuActions")
        main_window.setMenuBar(self.menubar)
        # self.statusbar_widget = QtWidgets.QStatusBar(main_window)
        # self.statusbar_widget.setObjectName("statusbar")
        # main_window.setStatusBar(self.statusbar_widget)
        self.toolBar = QtWidgets.QToolBar(main_window)
        self.toolBar.setObjectName("toolBar")
        main_window.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, self.toolBar)

        self.toolbar_options = QtWidgets.QToolBar(main_window)
        self.toolbar_options.setObjectName("toolbar_options")
        main_window.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, self.toolbar_options)

        self.actionSave = QtGui.QAction(main_window)
        self.actionSave.setObjectName("actionSave")
        self.actionSave.setToolTip("Save a profile")
        self.actionOpen = QtGui.QAction(main_window)
        self.actionOpen.setToolTip("Open a profile")
        self.actionOpen.setObjectName("actionOpen")
        self.actionLoadProfile = QtGui.QAction(main_window)
        self.actionLoadProfile.setObjectName("actionLoadProfile")
        # self.actionImportProfile = QtGui.QAction(main_window)
        # self.actionImportProfile.setObjectName("actionImportProfile")
        self.actionActivate = QtGui.QAction(main_window)
        self.actionActivate.setCheckable(True)
        self.actionActivate.setObjectName("actionActivate")
        self.actionActivate.setToolTip("Activate Gremlin Ex")

        self.actionBackupConfig = QtGui.QAction(main_window)
        self.actionBackupConfig.setToolTip("Backup the configuration")
        self.actionBackupConfig.setText("Config Backup")

        self.actionRestoreConfig = QtGui.QAction(main_window)
        self.actionRestoreConfig.setToolTip("Restores a configuration from backup")
        self.actionRestoreConfig.setText("Config Restore")

        self.actionToggleRemoteControl = QtGui.QAction(main_window)
        self.actionToggleRemoteControl.setCheckable(True)
        self.actionToggleRemoteControl.setToolTip("Enable or disable remote control of GremlinEx clients")
        self.actionToggleRemoteControl.setObjectName("actionToggleRemote Control")

        self.actionToggleServerControl = QtGui.QAction("Allow control by server", main_window)
        self.actionToggleServerControl.setCheckable(True)
        self.actionToggleServerControl.setToolTip("Allow a remote server to control this GremlinEx instance")
        self.actionToggleServerControl.setObjectName("actionToggleServerControl")

        self.actionNewProfile = QtGui.QAction(main_window)
        self.actionNewProfile.setObjectName("actionNewProfile")
        self.actionSaveProfile = QtGui.QAction(main_window)
        self.actionSaveProfile.setObjectName("actionSaveProfile")
        self.actionSaveProfileAs = QtGui.QAction(main_window)
        self.actionSaveProfileAs.setObjectName("actionSaveProfileAs")
        self.actionRevealProfile = QtGui.QAction(main_window)
        self.actionRevealProfile.setObjectName("actionRevealProfile")
        self.actionOpenLogFile = QtGui.QAction(main_window)
        self.actionOpenLogFile.setObjectName("actionRevealLogFile")

        self.actionOpenXmlProfile = QtGui.QAction(main_window)
        self.actionOpenXmlProfile.setObjectName("actionOpenXmlProfile")
        self.actionOpenGremlinExFolder = QtGui.QAction(main_window)
        self.actionOpenGremlinExFolder.setObjectName("actionOpenGremlinExFolder")
        self.actionOpenExamplesFolder = QtGui.QAction(main_window)
        self.actionOpenExamplesFolder.setObjectName("actionOpenExamplesFolder")

        # self.actionProfileDevices = QtGui.QAction(main_window)
        # self.actionProfileDevices.setObjectName("actionProfileDevice")

        self.actionGenerate = QtGui.QAction(main_window)
        self.actionGenerate.setObjectName("actionGenerate")
        self.actionDeviceInformation = QtGui.QAction(main_window)
        self.actionDeviceInformation.setObjectName("actionDeviceInformation")
        self.actionAbout = QtGui.QAction(main_window)
        self.actionAbout.setObjectName("actionAbout")
        self.actionCheckForUpdates = QtGui.QAction(main_window)
        self.actionCheckForUpdates.setObjectName("actionCheckForUpdates")
        self.actionManageCustomModules = QtGui.QAction(main_window)
        self.actionManageCustomModules.setObjectName("actionManageCustomModules")
        self.actionInputRepeater = QtGui.QAction(main_window)
        self.actionInputRepeater.setCheckable(True)
        self.actionInputRepeater.setObjectName("actionInputRepeater")
        # self.actionCalibration = QtGui.QAction(main_window)
        # self.actionCalibration.setObjectName("actionCalibration")
        self.actionManageModes = QtGui.QAction(main_window)
        self.actionManageModes.setObjectName("actionManageModes")
        self.actionHTMLCheatsheet = QtGui.QAction(main_window)
        self.actionHTMLCheatsheet.setObjectName("actionHTMLCheatsheet")
        self.actionHTMLCheatsheet.setEnabled(False)

        self.actionCheatsheet = QtGui.QAction(main_window)
        self.actionCheatsheet.setIcon(Icons.treeIcon())
        self.actionCheatsheet.setObjectName("actionCheatsheet")
        # self.actionPDFCheatsheet.setEnabled(False)

        # self.actionViewInput = QtGui.QAction(main_window)
        # self.actionViewInput.setObjectName("actionViewInput")
        # self.actionViewInput.setCheckable(True)
        # self.actionViewInput.setEnabled(False)

        self.actionClearManagedSound = QtGui.QAction(main_window)
        self.actionClearManagedSound.setObjectName("actionClearManagedSound")
        self.actionClearManagedSound.setToolTip("Clears all managed sound files")

        self.actionExit = QtGui.QAction(main_window)
        self.actionExit.setObjectName("actionExit")
        self.actionOptions = QtGui.QAction(main_window)
        self.actionOptions.setObjectName("actionOptions")
        self.actionCreate1to1Mapping = QtGui.QAction(main_window)
        self.actionCreate1to1Mapping.setObjectName("actionCreate1to1Mapping")
        # self.actionLogDisplay = QtGui.QAction(main_window)
        # self.actionLogDisplay.setObjectName("actionLogDisplay")
        self.actionLogEdit = QtGui.QAction(main_window)
        self.actionLogEdit.setObjectName("actionLogEdit")
        # self.actionMergeAxis = QtGui.QAction(main_window)
        # self.actionMergeAxis.setObjectName("actionMergeAxis")
        # self.actionModifyProfile = QtGui.QAction(main_window)
        # self.actionModifyProfile.setObjectName("actionModifyProfile")
        self.actionRecent = QtGui.QAction(main_window)
        self.actionRecent.setObjectName("actionRecent")
        self.actionEmpty = QtGui.QAction(main_window)
        self.actionEmpty.setObjectName("actionEmpty")
        # self.actionSwapDevices = QtGui.QAction(main_window)
        # self.actionSwapDevices.setObjectName("actionSwapDevices")
        self.actionReloadDevices = QtGui.QAction(main_window)
        self.actionReloadDevices.setObjectName("actionReloadDevices")
        icon = load_icon("mdi6.reload")
        self.actionReloadDevices.setIcon(icon)
        self.actionReloadDevices.setToolTip("Performs a fresh scan of devices and reloads them")

        self.actionReorderDevices = QtGui.QAction(main_window)
        self.actionReorderDevices.setText("Display Options...")
        self.actionReorderDevices.setObjectName("actionReorderDevices")
        self.actionReorderDevices.setToolTip("Change visibility and order of devices in the device tabs")

        self.actionInputViewer = QtGui.QAction(main_window)
        self.actionInputViewer.setObjectName("actionInputViewer")

        self.actionOverlayControl = QtGui.QAction(main_window)
        self.actionOverlayControl.setObjectName("actionOverlayControl")
        self.actionOverlayControl.setToolTip(
            "Show or hide the Overlay/Web control panel (anchors, visibility, save). Stays available while the profile is running."
        )

        self.actionConvertLegacy = QtGui.QAction(main_window)
        self.actionConvertLegacy.setText("Convert legacy actions")
        self.actionConvertLegacy.setToolTip(
            "Converts legacy Remap, Curve and Keyboard actions to their new equivalents in GremlinEx.\nReloads into a new profile."
        )
        self.actionConvertLegacy.triggered.connect(self._handle_convert_legacy)

        self.actionConvertTTS = QtGui.QAction(main_window)
        self.actionConvertTTS.setText("Convert Legacy TTS to Play Sound...")
        self.actionConvertTTS.setToolTip(
            "Converts the legacy Map to TTS actions to Play Sound actions and the updated audio engine"
        )
        self.actionConvertTTS.triggered.connect(self._handle_convert_tts)

        # self.actionGenerateTTS = QtGui.QAction(main_window)
        # self.actionGenerateTTS.setText("Generate TTS via KTTS")
        # self.actionGenerateTTS.setToolTip("Converts bulk text to TTS audio files via KTTS if available")
        # self.actionGenerateTTS.triggered.connect(self._handle_generate_tts)

        # ktts = gremlin.ktts.KTTS()
        # enabled = ktts.is_available()
        # self.actionConvertTTS.setEnabled(enabled)
        # self.actionGenerateTTS.setEnabled(False)

        self.menuRecent.addAction(self.actionEmpty)
        self.menuFile.addAction(self.actionNewProfile)
        self.menuFile.addAction(self.actionLoadProfile)
        self.actionMergeProfile = self.menuFile.addAction("Merge Profile...")
        self.menuFile.addAction(self.menuRecent.menuAction())
        self.menuFile.addAction(self.actionSaveProfile)
        self.menuFile.addAction(self.actionSaveProfileAs)
        # self.menuFile.addSeparator()

        # self.menuFile.addAction(self.actionImportProfile)

        # self.menuFile.addSeparator()
        # self.menuFile.addAction(self.actionModifyProfile)
        self.menuFile.addSeparator()
        self.menuFile.addAction(self.actionExit)

        self.menuTools.addAction(self.actionManageModes)
        self.menuTools.addAction(self.actionInputRepeater)
        self.menuTools.addAction(self.actionDeviceInformation)
        # self.menuTools.addAction(self.actionProfileDevices)
        self.menuTools.addAction(self.actionReloadDevices)
        self.menuTools.addAction(self.actionReorderDevices)

        # self.menuTools.addAction(self.actionToggleRemoteControl)

        # self.menuTools.addAction(self.actionCalibration)
        self.menuTools.addAction(self.actionInputViewer)
        self.menuTools.addAction(self.actionOverlayControl)
        main_window.add_custom_tools_menu(self.menuTools, self.actionCheatsheet)
        self.menuTools.addSeparator()
        # self.menuTools.addAction(self.actionViewInput)
        self.menuTools.addAction(self.actionClearManagedSound)
        self.menuTools.addAction(self.actionConvertLegacy)
        self.menuTools.addAction(self.actionConvertTTS)
        # self.menuTools.addAction(self.actionGenerateTTS)

        self.menuTools.addSeparator()
        self.menuTools.addAction(self.actionOptions)
        # self.menuTools.addAction(self.actionLogDisplay)
        self.menuTools.addAction(self.actionLogEdit)
        self.menu_Help.addAction(self.actionCheckForUpdates)
        self.menu_Help.addAction(self.actionAbout)

        self.menuActions.addAction(self.actionCreate1to1Mapping)
        # self.menuActions.addAction(self.actionMergeAxis)
        # self.menuActions.addAction(self.actionSwapDevices)
        self.menuActions.addSeparator()
        self.menuActions.addAction(self.actionRevealProfile)
        self.menuActions.addAction(self.actionOpenLogFile)
        self.menuActions.addAction(self.actionOpenXmlProfile)
        self.menuActions.addAction(self.actionOpenGremlinExFolder)
        self.menuActions.addAction(self.actionOpenExamplesFolder)
        self.menuActions.addSeparator()
        self.menuActions.addAction(self.actionBackupConfig)
        self.menuActions.addAction(self.actionRestoreConfig)

        self.menubar.addAction(self.menuFile.menuAction())
        self.menubar.addAction(self.menuActions.menuAction())
        self.menubar.addAction(self.menuTools.menuAction())
        self.menubar.addAction(self.menu_Help.menuAction())

        # main UI toolbar setup
        self.toolBar.addAction(self.actionSave)
        self.toolBar.addAction(self.actionOpen)
        self.toolBar.addAction(self.actionActivate)

        # separator widget
        widget = QtWidgets.QWidget()
        widget.setMinimumWidth(32)
        # self.toolBar.addWidget(QtWidgets.QLabel(" "*5))
        # self.toolbar_options.addWidget(widget)
        self.toolbar_options.addAction(self.actionToggleRemoteControl)
        self.toolbar_options.addAction(self.actionToggleServerControl)
        self.toolbar_options.addSeparator()
        self.toolbar_options.addAction(self.actionInputViewer)
        self.toolbar_options.addAction(self.actionOverlayControl)
        self.toolbar_options.addAction(self.actionOptions)

        self.actionSimconnectOptions = QtGui.QAction(main_window, text="Simconnect...")
        self.actionSimconnectOptions.setObjectName("actionSimconnectOptions")
        self.actionSimconnectOptions.setIcon(Icons.aircraftIcon())

        self.actionSimconnectOptionsToolbar = QtGui.QAction(main_window)
        self.actionSimconnectOptionsToolbar.setObjectName("actionSimconnectOptionsToolbar")
        self.actionSimconnectOptionsToolbar.setIcon(Icons.aircraftIcon())

        self.menuTools.addSeparator()
        self.menuTools.addAction(self.actionSimconnectOptions)

        self.retranslateUi(main_window)
        QtCore.QMetaObject.connectSlotsByName(main_window)

    def _handle_tab_filter(self, widget):
        import gremlin.ui.dialogs

        dialog = gremlin.ui.dialogs.DeviceDisplayDialog()
        dialog.exec()

    def _handle_convert_legacy(self):
        import gremlin.profile

        profile_converter = gremlin.profile.ProfileConverter()
        profile = gremlin.shared_state.current_profile
        profile_converter.convert_legacy(profile.profile_file)

    def _handle_convert_tts(self):
        import gremlin.event_handler
        import gremlin.ktts
        import gremlin.profile
        import gremlin.shared_state
        import gremlin.sound
        import gremlin.util

        profile = gremlin.shared_state.current_profile
        new_file = profile.convertTTSToPlaySound()
        if new_file:
            el = gremlin.event_handler.EventListener()
            el.request_profile_reload.emit(new_file, False)

    def update_toolbar(self):
        """sets / resets the toolbar based on options"""
        import gremlin.config

        visible = gremlin.config.Configuration().show_simconnect_options_on_toolbar
        if visible:
            if self.actionSimconnectOptionsToolbar not in self.toolbar_options.actions():
                self.toolbar_options.addAction(self.actionSimconnectOptionsToolbar)
        else:
            if self.actionSimconnectOptionsToolbar in self.toolbar_options.actions():
                self.toolbar_options.removeAction(self.actionSimconnectOptionsToolbar)

    def retranslateUi(self, Gremlin):
        _translate = QtCore.QCoreApplication.translate
        Gremlin.setWindowTitle(_translate("GremlinEx", "Gremlin Ex"))

        self.menuFile.setTitle(_translate("GremlinEx", "&File"))
        self.menuRecent.setTitle(_translate("GremlinEx", "Recent"))
        self.menuTools.setTitle(_translate("GremlinEx", "&Tools"))
        self.menu_Help.setTitle(_translate("GremlinEx", "&Help"))
        self.menuActions.setTitle(_translate("GremlinEx", "&Actions"))
        self.toolBar.setWindowTitle(_translate("GremlinEx", "toolBar"))
        self.actionSave.setText(_translate("GremlinEx", "Save"))
        self.actionOpen.setText(_translate("GremlinEx", "Load"))
        self.actionLoadProfile.setText(_translate("GremlinEx", "&Open Profile..."))
        # self.actionImportProfile.setText(_translate("GremlinEx", "&Import Profile..."))
        self.actionActivate.setText(_translate("GremlinEx", "Activate"))
        self.actionNewProfile.setText(_translate("GremlinEx", "&New Profile"))
        self.actionSaveProfile.setText(_translate("GremlinEx", "&Save Profile"))
        self.actionSaveProfileAs.setText(_translate("GremlinEx", "&Save Profile As"))
        self.actionRevealProfile.setText(_translate("GremlinEx", "&Reveal Profile in Explorer..."))
        self.actionOpenLogFile.setText(_translate("GremlinEx", "Open &Log file in Editor..."))
        self.actionOpenXmlProfile.setText(_translate("GremlinEx", "&Open profile XML in Editor..."))
        self.actionOpenGremlinExFolder.setText(_translate("GremlinEx", "&Open GremlinEx Folder..."))
        self.actionOpenExamplesFolder.setText(_translate("GremlinEx", "Open &Examples Folder..."))
        self.actionGenerate.setText(_translate("GremlinEx", "Generate"))
        # self.actionProfileDevices.setText(_translate("GremlinEx", "Change Visible Devices..."))
        self.actionDeviceInformation.setText(_translate("GremlinEx", "Device Information"))
        self.actionAbout.setText(_translate("GremlinEx", "&About..."))
        self.actionCheckForUpdates.setText(_translate("GremlinEx", "Check for &Updates..."))
        self.actionManageCustomModules.setText(_translate("GremlinEx", "&Manage Custom Modules"))
        self.actionInputRepeater.setText(_translate("GremlinEx", "Input Repeater"))
        self.actionReloadDevices.setText(_translate("GremlinEx", "Reload Devices"))

        # self.actionCalibration.setText(_translate("GremlinEx", "&Calibration"))
        self.actionManageModes.setText(_translate("GremlinEx", "Manage Modes"))
        self.actionHTMLCheatsheet.setText(_translate("GremlinEx", "HTML Cheatsheet"))
        self.actionCheatsheet.setText(_translate("GremlinEx", "Profile Visualization"))

        self.actionClearManagedSound.setText(_translate("GremlinEx", "Clear Managed Sound Files"))

        # self.actionViewInput.setText(_translate("GremlinEx","View Input Map"))
        self.actionExit.setText(_translate("GremlinEx", "E&xit"))
        self.actionOptions.setText(_translate("GremlinEx", "&Options"))
        self.actionCreate1to1Mapping.setText(_translate("GremlinEx", "Create 1:1 mapping..."))
        # self.actionLogDisplay.setText(_translate("GremlinEx", "&Log display"))
        self.actionLogEdit.setText(_translate("GremlinEx", "&Log display"))
        # self.actionMergeAxis.setText(_translate("GremlinEx", "&Merge Axis"))
        # self.actionModifyProfile.setText(_translate("GremlinEx", "Modify Profile"))
        self.actionRecent.setText(_translate("GremlinEx", "&Recent"))
        self.actionEmpty.setText(_translate("GremlinEx", "Empty"))
        # self.actionSwapDevices.setText(_translate("GremlinEx", "Swap Devices"))
        self.actionInputViewer.setText(_translate("GremlinEx", "Input Viewer"))
        self.actionOverlayControl.setText(_translate("GremlinEx", "Overlay/Web Control"))
