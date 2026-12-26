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
import html
import logging
import os
import re
import shutil
import time
import uuid
from io import BytesIO

# from xml.dom import minidom
import lxml
from lxml import etree
from PySide6 import QtCore, QtWidgets

import dinput
import gremlin.config
from gremlin.template_catalog import iter_live_xml
from gremlin.types import PlayMode
from gremlin.ui.ui_common import (
    Buttons,
    MessageBox,
    QDataComboBox,
    QDataPushButton,
    QFloatLineEdit,
    getHContainer,
)
from gremlin.util import parse_bool, safe_format, safe_read

from . import error, joystick_handling

syslog = logging.getLogger("system")


def parse_profile_xml(source, parser=None, *, from_memory=False):
    """Parse profile XML from a path or serialized data, honoring its encoding."""
    try:
        if from_memory:
            return etree.ElementTree(etree.fromstring(source, parser))
        return etree.parse(source, parser)
    except etree.XMLSyntaxError as exc:
        if "Input is not proper UTF-8" not in exc.msg:
            raise

        if from_memory:
            payload = source
        else:
            with open(source, "rb") as stream:
                payload = stream.read()

        # Preserve valid UTF-8 and reinterpret only undecodable bytes as Windows-1252.
        text = payload.decode("utf-8", errors="surrogateescape")
        try:
            repaired = re.sub(
                r"[\udc80-\udcff]+",
                lambda match: match[0].encode("utf-8", errors="surrogateescape").decode("cp1252"),
                text,
            )
        except UnicodeDecodeError:
            raise exc from None

        base_url = None if from_memory else os.fsdecode(source)
        return etree.parse(BytesIO(repaired.encode("utf-8")), parser, base_url=base_url)


def mode_list(profile=None):
    """Returns a list of all modes based on the given node.

    :param node a node from a profile tree
    :return list of modes in the profile
    """
    import gremlin.base_profile

    profile: gremlin.base_profile.Profile
    if not profile:
        profile = gremlin.shared_state.current_profile
    if profile:
        mode_names = profile.mode_list()
        return mode_names
    return []


class TTSDialog(QtWidgets.QDialog):
    def __init__(self, speaker: str | None = None, tts_speed: float = 1.0, parent=None):
        super().__init__(parent=parent)

        import gremlin.ui.ui_common

        self.setWindowTitle("TTS AI generation Options")
        self.setModal(True)
        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.speaker = speaker
        if tts_speed is None:
            tts_speed = 1.0
        self.tts_speed = tts_speed

        # get a list of speakers

        self.speaker_widget = QDataComboBox(auto_adjust=True, tooltip="Selected speaker for AI voice generation.")
        self._update_speakers(initialize=True)
        self.speaker_widget.setCallback(self._handle_speaker_changed)

        refresh_speaker_widget = Buttons.getRefreshWidget(
            label=None,
            callback=self._handle_refresh_speakers,
            tooltip="Refresh available AI speakers",
        )

        self.tts_speed_widget = QFloatLineEdit(
            min_range=0.1,
            max_range=10.0,
            value=tts_speed,
            callback=self._handle_tts_speed_changed,
            tooltip="Speed rate modifier for the generated audio.\n1.0 is the normal rate.",
        )

        widgets = [
            "Speaker:",
            self.speaker_widget,
            refresh_speaker_widget,
            "TTS speed:",
            self.tts_speed_widget,
        ]

        ai_container = getHContainer(widgets, widget_only=True)
        self.main_layout.addWidget(ai_container)

        ok_button = QDataPushButton("Ok", callback=self._handle_ok)
        cancel_button = QDataPushButton("Cancel", callback=self._handle_cancel)

        widgets = ["||", ok_button, cancel_button, "||"]
        button_container = getHContainer(widgets, widget_only=True, auto_size=True)
        self.main_layout.addWidget(button_container)

    def _handle_tts_speed_changed(self, value: float):
        self.tts_speed = value

    def _handle_refresh_speakers(self):
        self._update_speakers(initialize=True)

    def _handle_ok(self, widget):
        self.accept()

    def _handle_cancel(self, widget):
        self.reject()

    def _handle_speaker_changed(self, value):
        import gremlin.config

        self.speaker = value
        gremlin.config.Configuration().ai_tts_last_speaker = value

    def _update_speakers(self, initialize=False):
        config = gremlin.config.Configuration()

        ktts = gremlin.ktts.KTTS()

        speakers = ktts.getSpeakers(initialize=initialize)
        with QtCore.QSignalBlocker(self.speaker_widget):
            self.speaker_widget.clear()
        if speakers:
            for speaker in speakers:
                self.speaker_widget.addItem(speaker, speaker)
            if self.speaker:
                speaker = self.speaker
            else:
                speaker = config.ai_tts_last_speaker
            if speaker:
                index = self.speaker_widget.findText(speaker)
                if index != -1:
                    self.speaker_widget.setCurrentIndex(index)
            else:
                speaker = self.speaker_widget.currentText()
                config.ai_tts_last_speaker = speaker
                self.speaker = speaker
        else:
            if self.action_data.speaker:
                speaker = self.action_data.speaker
                self.speaker_widget.addItem(speaker, speaker)

        self.speaker_widget.setEnabled(speakers is not None)


class ProfileConverter:
    """Handle converting and checking profiles."""

    # Current profile version number
    # 16 = m76
    # 17 = m77
    # 18 = native Overlay/Web trigger mappings
    current_version = 19
    overlay_output_version = 18
    overlay_migration_attribute = "overlay-output-migration"

    def __init__(self):
        pass

    @staticmethod
    def convert_speech_nodes(nodes, config):
        from gremlin.sound import DEFAULT_ETTS_SPEAKER

        edge_mode = PlayMode.to_string(PlayMode.EdgeAI)
        for node in nodes:
            if node.tag == "text-to-speech":
                rate = safe_read(node, "rate", int, 100) or 100
                volume = safe_read(node, "volume", int, 50)
                node.set("volume", str(max(0, min(100, volume if volume is not None else 50))))
                node.set("text", html.escape(node.get("text", "")))
                suppress = config.tts_suppress_duplicate and not safe_read(node, "override-suppress", bool, False)
                node.set("tts-sup-dup", str(suppress))
                node.set("tts-cool-dup", str(config.tts_suppress_cooldown))
                for attribute in ("voice_id", "rate", "clear-queue", "abort", "override-suppress"):
                    node.attrib.pop(attribute, None)
                node.tag = "play-sound"
            else:
                rate = safe_read(node, "pytts_speed", int, 100) or 100
                node.attrib.pop("tts_file", None)

            node.set("mode", edge_mode)
            node.set("speaker", DEFAULT_ETTS_SPEAKER)
            # PyTTS uses 100 WPM as its baseline. Edge uses a percentage offset.
            node.set("etts_speed", str(max(50, min(300, rate)) - 100))
            node.set("etts_volume", "0")

    def offer_legacy_tts_conversion(self, filename, parent=None):
        """Offer to migrate both legacy speech actions and Play Sound in PyTTS mode."""
        config = gremlin.config.Configuration()
        if config.skip_legacy_tts_conversion:
            return

        try:
            original = os.stat(filename)
            parser = etree.XMLParser(resolve_entities=False)
            tree = parse_profile_xml(filename, parser)
        except (OSError, ValueError, etree.XMLSyntaxError):
            return  # The profile loader reports unreadable files.

        legacy_mode = PlayMode.to_string(PlayMode.PyTTS)
        nodes = tree.xpath("(//text-to-speech | //play-sound[@mode=$mode])[not(ancestor::template-snapshot)]", mode=legacy_mode)
        if not nodes:
            return

        buttons = QtWidgets.QMessageBox.StandardButton
        action_label = "action" if len(nodes) == 1 else "actions"
        choice = QtWidgets.QMessageBox.question(
            parent,
            "Convert legacy text to speech",
            f"Convert {len(nodes)} legacy text-to-speech {action_label} to Edge AI TTS?\n\n"
            "Gremlin will save a backup and update this profile to use the default Edge AI voice. "
            "Generating new speech with Edge AI requires an internet connection.",
            buttons.Yes | buttons.No,
            buttons.No,
        )
        if choice != buttons.Yes:
            return

        from gremlin.device_remap import write_profile_with_backup

        try:
            current = os.stat(filename)
            if (original.st_ino, original.st_size, original.st_mtime_ns) != (current.st_ino, current.st_size, current.st_mtime_ns):
                raise OSError("The profile changed while the conversion prompt was open.")

            self.convert_speech_nodes(nodes, config)
            backup = write_profile_with_backup(filename, tree, backup_kind="legacy-tts")
            syslog.info(f"CONVERT: converted {len(nodes)} legacy TTS {action_label}; backup saved to {backup}")
        except OSError as exc:
            syslog.exception("Unable to save the legacy TTS conversion for %s", filename)
            QtWidgets.QMessageBox.warning(parent, "Legacy text-to-speech conversion failed", str(exc))

    def is_current(self, fname, *, root=None):
        """Returns whether or not the provided profile is current.

        :param fname path to the profile to evaluate
        :param root optional root of the already parsed profile
        """
        if root is not None:
            return self._determine_version(root) == self.current_version
        if not os.path.isfile(fname):
            return True
        # file length
        if os.path.getsize(fname) == 0:
            return True
        try:
            parser = etree.XMLParser(remove_blank_text=True, remove_comments=True)
            tree = parse_profile_xml(fname, parser)
            root = tree.getroot()
        except Exception:
            # error reading file
            syslog.error(f"CONVERT: XML error reading file {fname}")
            return True

        version = self._determine_version(root)
        return version == ProfileConverter.current_version  # or version == 9

    def convert_to_ex(self, fname):
        """applies the options and converts the profile"""
        import gremlin.util

        try:
            tree = parse_profile_xml(fname)
            root = tree.getroot()

            new_root = self._convert_to_ex(root, fname)
            tree = etree.etree(new_root)
            tree.write(fname, pretty_print=True, xml_declaration=True, encoding="utf-8")
        except Exception:
            gremlin.util.message_box(f"Error converting profile: {fname}")

    def convert_profile(self, fname, *, tree=None, persist=True):
        """Converts the profile to the current version and returns its XML tree.

        :param fname path to the profile to convert
        :param tree optional parsed profile tree
        """
        if tree is None:
            tree = parse_profile_xml(fname)
        root = tree.getroot()
        old_version = self._determine_version(root)
        if old_version >= self.current_version:
            return tree

        verbose = False

        conversion_map = {
            1: self._convert_from_v1,
            2: self._convert_from_v2,
            3: self._convert_from_v3,
            4: self._convert_from_v4,
            5: self._convert_from_v5,
            6: self._convert_from_v6,
            7: self._convert_from_v7,
            8: self._convert_from_v8,
            9: None,
            10: self._convert_from_v10,
            11: self._convert_from_v11,
            12: self._convert_from_v12,
            13: self._convert_from_v13,
            14: self._convert_from_v14,
            15: self._convert_from_v15,
            16: self._convert_from_v16,
            17: self._convert_from_v17,
            18: self._convert_from_v18,
        }

        # Create a backup of the outdated profile
        if persist:
            shutil.copyfile(fname, f"{fname}.v{old_version:d}")

        # Convert the profile
        new_root = None
        converted = False
        while old_version < ProfileConverter.current_version:
            if old_version in conversion_map:
                convert = conversion_map[old_version]
                if convert:
                    if new_root is None:
                        new_root = convert(root, fname=fname)
                    else:
                        new_root = convert(new_root, fname=fname)
                    converted = True
                old_version += 1

            else:
                # syslog = logging.getLogger("system")
                syslog.warning(f"Unexpected version: {old_version} found in profile.  Some unsupported features may not have loaded correctly.")

        if converted:
            if new_root is not None:
                # Save converted version
                tree = etree.ElementTree(new_root)
                if verbose:
                    nodes = new_root.xpath("//devices/device")
                    for node in nodes:
                        syslog.info(f"Converted device: {etree.tostring(node)}")
                if persist:
                    tree.write(fname, pretty_print=True, xml_declaration=True, encoding="utf-8")
            else:
                raise error.ProfileError("Failed to convert profile")

        return tree

    def _determine_version(self, root):
        """Returns the version of the provided profile.

        :param root root node of the profile to determine the version of
        :return version of the profile
        """
        if root.tag == "devices" and int(root.get("version")) == 1:
            return 1
        elif root.tag == "profile":
            return int(root.get("version"))
        else:
            raise error.ProfileError("Invalid profile version encountered")

    def _convert_from_v1(self, root, fname=None):
        """Converts v1 profiles to v2 profiles.

        :param root the v1 profile
        :return v2 representation of the profile
        """
        new_root = etree.Element("profile")
        new_root.set("version", "2")

        # Device entries
        devices = etree.Element("devices")
        for node in root.iter("device"):
            # Modify each node to include the correct type attribute
            if node.get("name") == "keyboard" and int(node.get("windows_id")) == 0:
                node.set("type", "keyboard")
            else:
                node.set("type", "joystick")
            devices.append(node)

        new_root.append(devices)

        # Module imports
        for node in root.iter("import"):
            new_root.append(node)

        return new_root

    def _convert_from_v2(self, root, fname=None):
        """Converts v2 profiles to v3 profiles.

        :param root the v2 profile
        :return v3 representation of the profile
        """
        # Get hardware ids of the connected devices
        device_name_map = {}
        for device in joystick_handling.all_joystick_devices():
            device_name_map[device.name] = device.device_guid

        # Fix the device entries in the provided document
        new_root = copy.deepcopy(root)
        new_root.set("version", "3")
        for device in new_root.iter("device"):
            if device.get("type") == "joystick":
                if device.get("name") in device_name_map:
                    device.set("id", str(device_name_map[device.get("name")]))
                else:
                    syslog.warning(f"Device '{device.get('name')}' missing, no conversion performed, ID will be incorrect.")
        return new_root

    def _convert_from_v3(self, root, fname=None):
        """Converts v3 profiles to v4 profiles.

        The following operations are performed in this conversion:
        - embed all actions in individual BasicContainer containers
        - remove button and keyboard conditions
        - move hat and axis condition from actions to containers
        - replace double macros for keyboard remaps with the new map to
          keyboard action

        :param root the v3 profile
        :return v4 representation of the profile
        """
        import gremlin.input_item

        new_root = copy.deepcopy(root)
        new_root.set("version", "4")
        for mode in new_root.iter("mode"):
            for input_item in mode:
                # Check if macros are used to create what is now a
                # "map to keyboard" action
                press_and_release = [False, False]
                count = sum([1 for _ in input_item])
                for action in input_item:
                    if input_item.tag == "button":
                        if action.tag == "macro":
                            if "on-press" in action.keys():
                                press_and_release[0] = press_and_release[0] or parse_bool(action.get("on-press"))
                            if "on-release" in action.keys():
                                press_and_release[1] = press_and_release[1] or parse_bool(action.get("on-release"))

                # If this widget is purely a map to keyboard action then
                # replace the two macro widgets with a single one
                if count == 2 and all(press_and_release):
                    container = etree.Element("container")
                    container.set("type", "basic")

                    container.append(self._p3_extract_map_to_keyboard(input_item))
                    for action in input_item[:]:
                        input_item.remove(action)
                    input_item.append(container)

                # The item contains a variety of actions simply convert one
                # after the other
                else:
                    # Wrap each existing action into a basic container
                    containers = []
                    items_to_remove = []
                    for action in input_item:
                        container = etree.Element("container")
                        container.set("type", "basic")

                        # Move conditions to the container and remove them from
                        # the action
                        if input_item.tag == "axis":
                            copy_condition = False
                            if action.tag == "remap":
                                if "button" in action.keys() or "hat" in action.keys():
                                    copy_condition = True
                            elif gremlin.input_tem._is_curve_tag(action.tag):
                                pass
                            else:
                                copy_condition = True
                            if copy_condition:
                                cond = etree.Element("activation-condition")
                                cond.set("lower-limit", action.get("lower-limit"))
                                cond.set("upper-limit", action.get("upper-limit"))
                                container.append(cond)
                            if "lower-limit" in action.keys():
                                del action.attrib["lower-limit"]
                            if "upper-limit" in action.keys():
                                del action.attrib["upper-limit"]
                            if "is-active" in action.keys():
                                del action.attrib["is-active"]
                        elif input_item.tag == "button":
                            if "on-press" in action.keys():
                                del action.attrib["on-press"]
                            if "on-release" in action.keys():
                                del action.attrib["on-release"]
                        elif input_item.tag == "hat":
                            if "on-n" in action.keys():
                                cond = etree.Element("activation-condition")
                                keys = [
                                    ("on-n", "north"),
                                    ("on-ne", "north-east"),
                                    ("on-e", "east"),
                                    ("on-se", "south-east"),
                                    ("on-s", "south"),
                                    ("on-sw", "south-west"),
                                    ("on-w", "west"),
                                    ("on-nw", "north-west"),
                                ]
                                for names in keys:
                                    if action.get(names[0]) == "True":
                                        cond.set(names[1], "True")
                                    if names[0] in action.keys():
                                        del action.attrib[names[0]]
                                container.append(cond)

                        # Macro actions have changed, update their layout
                        if action.tag == "macro":
                            actions_node = etree.Element("actions")
                            remove_key_nodes = []
                            for key_node in action:
                                actions_node.append(key_node)
                                remove_key_nodes.append(key_node)

                            for key_node in remove_key_nodes:
                                action.remove(key_node)

                            action.append(actions_node)
                            action.append(etree.Element("properties"))

                        container.append(action)
                        containers.append(container)
                        items_to_remove.append(action)

                    for action in items_to_remove:
                        input_item.remove(action)

                    for container in containers:
                        input_item.append(container)

        return new_root

    def _convert_from_v4(self, root, fname=None):
        """Converts v4 profiles to v5 profiles.

        The following operations are performed in this conversion:
        - Place individual actions inside action_sets

        :param root the v4 profile
        :return v5 representation of the profile
        """
        new_root = copy.deepcopy(root)
        new_root.set("version", "5")
        for container in new_root.iter("container"):
            actions_to_remove = []
            action_sets = []
            for action in container:
                # Handle virtual button setups
                if action.tag == "activation-condition":
                    action.tag = "virtual-button"
                    action_sets.append(action)
                    actions_to_remove.append(action)
                # Handle actions
                else:
                    action_set = etree.Element("action-set")
                    action_set.append(action)
                    action_sets.append(action_set)
                    actions_to_remove.append(action)

            for action in actions_to_remove:
                container.remove(action)
            for action_set in action_sets:
                container.append(action_set)

        return new_root

    def _convert_from_v5(self, root, fname=None):
        """Converts v5 profiles to v6 profiles.

        The following operations are performed in this conversion:
        - Combine axis remaps and response curves into a single basic container

        :param root the v5 profile
        :return v6 representation of the profile
        """
        new_root = copy.deepcopy(root)
        new_root.set("version", "6")
        search_list = [
            ".[@type='basic']//remap[@axis]",
            ".[@type='basic']//response-curve",
            ".[@type='basic']//response-curve-ex",
            ".[@type='basic']//curve-data",
        ]
        for axis in new_root.iter("axis"):
            has_remap = False
            has_curve = False
            for container in axis:
                for exp in search_list:
                    has_remap |= container.find(exp) is not None

            # If we have both axis remap and response curve actions place them
            # all in a single basic container
            if has_remap and has_curve:
                new_container = etree.Element("container")
                new_container.set("type", "basic")
                new_actionset = etree.Element("action-set")

                # Copy all axis remaps and response curves into the new
                # action set
                containers_to_delete = []
                for container in axis:
                    remove_container = False
                    for exp in search_list:
                        for node in container.findall(exp):
                            new_actionset.append(node)
                            remove_container = True

                    if remove_container:
                        containers_to_delete.append(container)

                new_container.append(new_actionset)
                axis.append(new_container)

                # Delete containers of
                for container in containers_to_delete:
                    axis.remove(container)

        return new_root

    def _convert_from_v6(self, root, fname):
        """Convert from a V6 profile to V7.

        This conversion only requires to modify the custom module loading bit
        which requires turning the module name into the full path. This
        requires the path to the initial profile as the module has to be in
        the same subfolder.
        """
        base_path = os.path.normcase(os.path.dirname(os.path.abspath(fname)))

        root.attrib["version"] = "7"
        for module in root.findall("import/module"):
            module.attrib["name"] = os.path.normpath(f"{base_path}\\{module.attrib['name']}.py")

        return root

    def _convert_from_v7(self, root, fname=None):
        """Convert from a V7 profile to V8.

        This updates map to mouse actions to the new format.

        Parameters
        ----------
        root : etree
            Root of the XML tree being modified

        Returns
        -------
        etree
            Modified XML root element
        """
        root.attrib["version"] = "8"

        for node in root.findall(".//map-to-mouse"):
            node.set("time-to-max-speed", node.get("acceleration", "1.0"))

            axis = node.get("axis")
            direction = node.get("direction", 0)
            if axis == "x":
                direction = 90
            elif axis == "y":
                direction = 0
            node.set("direction", str(direction))
            node.set("button_id", "1")
            node.set("motion_input", "True")

        return root

    def _convert_to_ex(self, root, fname=None):
        """converts to the EX version"""

        root.attrib["version"] = "100"
        # syslog = logging.getLogger("system")

        config = gremlin.config.Configuration()
        convert_response_curve = config.convert_response_curve
        convert_vjoy_remap = config.convert_vjoy_remap

        # convert all response-curve to response-curve EX
        if convert_response_curve:
            nodes = root.xpath("//response-curve")
            nodes.extend(root.xpath("//curve-data"))
            for node in nodes:
                node.tag = "response-curve-ex"

        # convert all remap to vjoy remap if configured in options

        if convert_vjoy_remap:
            nodes = root.xpath("//remap")
            for node in nodes:
                node.tag = "vjoyremap"

        return root

    def _convert_from_noop(self, root, fname=None):
        """no op conversion"""

    def _convert_from_v8(self, root, fname=None):
        """Convert from a V8 profile to V9.

        Performs the following changes:
        - Merge axis attribut'es reworked
          - vjoy.device => vjoy.vjoy-id
          - vjoy.axis => vjoy.axis-id
          - lower/upper.id => lower/upper.device-guid
          - lower/upper.axis => lower/upper.axis-id
        - Macro attribute changes
          - macro.actions.joystick
            - device_id => device-guid
            - input_type => input-type
            - input_id => input-id
          - macro.actions.key
            - scan_code => scan-code
          - macro.actions.vjoy
            - vjoy_id => vjoy-id
            - input_type => input-type
            - input_id => input-id
        - Map to keyboard
          - map-to-keyboard.key
            - scan_code => scan-code
        - Map to mouse
          - map-to-mouse
              - motion_input => motion-input
              - button_id => button-id
        - Split axis
          - split-axis
            - device1 => device-low-vjoy-id
            - axis1 => device-low-axis
            - device2 => device-high-vjoy-id
            - axis2 => device-high-axis
        - Conditions
          - condition
            - scan_code => scan-code
            - range_low => range-low
            - range_high => range-high
            - device_name => device-name
            - device_id => removed
            - windows_id => removed
            - device-guid => added

        Parameters
        ----------
        root : etree
            Root of the XML tree being modified

        Returns
        -------
        etree
            Modified XML root element
        """
        root.attrib["version"] = "10"
        # syslog = logging.getLogger("system")

        class GUIDConverter:
            """Simplifies conversion from old device identifiers to the new
            GUID ones."""

            def __init__(self):
                """Initializes the converter by caching needed values."""
                # Map for old hardware id to new guid value
                self.hwid_to_guid = {}
                self.dev_info = {}
                for dev in joystick_handling.all_joystick_devices():
                    hwid = (dev.vendor_id << 16) + dev.product_id
                    self.hwid_to_guid[hwid] = str(dev.device_guid)
                    self.dev_info[str(dev.device_guid)] = dev
                self.vjoy_to_guid = {}
                for dev in joystick_handling.virtual_devices():
                    self.vjoy_to_guid[dev.vjoy_id] = str(dev.device_guid)

            def axis_lookup(self, device_guid, linear_id):
                """Returns the axis id for the given linear index.

                :param device_guid GUID of the device of interest
                :param linear_id linear axis index to convert into axis index
                :return axis index corresponding to the linear index
                """
                if device_guid not in self.dev_info:
                    return linear_id

                device = self.dev_info[device_guid]
                if linear_id > device.axis_count or linear_id >= len(device.axismap_list):
                    syslog.error(f"Invalid linear axis id received, {device.name} id = {linear_id}")
                    return linear_id

                return device.axismap_list[linear_id].axis_index

            def lookup(self, hardware_id, name=None):
                """Returns the GUID for the provided hardware id.

                This will create a random GUID if the device is not currently
                connected.

                :param hardware_id old style hardware id
                :param name name of the device if available
                :return GUID corresponding to the provided hardware id
                """
                try:
                    hardware_id = int(hardware_id)
                except (ValueError, TypeError):
                    syslog.warn(f"Cannot convert {hardware_id} into a valid hardware id")
                    return f"{{{uuid.uuid4()}}}"

                if hardware_id not in self.hwid_to_guid:
                    syslog.warn(f"GUID for device {'' if name is None else name} with hardware_id {hardware_id} is unknown.")
                    self.hwid_to_guid[hardware_id] = f"{{{uuid.uuid4()}}}"

                return self.hwid_to_guid[hardware_id]

            def vjoy_lookup(self, vjoy_id):
                """Returns the GUID corresponding to a specific vjoy device.

                This will create a random GUID if the device is not currently
                connected.

                :param vjoy_id vjoy id of the device
                :return GUID corresponding to the vjoy device
                """
                try:
                    vjoy_id = int(vjoy_id)
                except (ValueError, TypeError):
                    syslog.warn(f"Cannot convert {vjoy_id} into a valid vjoy id")
                    return f"{{{uuid.uuid4()}}}"

                if vjoy_id not in self.vjoy_to_guid:
                    syslog.warn(f"GUID for vjoy {vjoy_id} is unknown")
                    self.vjoy_to_guid[vjoy_id] = f"{{{uuid.uuid4()}}}"

                return self.vjoy_to_guid[vjoy_id]

        # Initialize the GUID converter
        uuid_converter = GUIDConverter()

        for entry in root.findall("devices/device"):
            if entry.attrib.get("type", None) == "keyboard":
                entry.set("device-guid", str(dinput.GUID_Keyboard))
            else:
                entry.set(
                    "device-guid",
                    uuid_converter.lookup(entry.attrib.get("id", None), entry.attrib.get("name", "")),
                )

            # Remove the now obsolete id and windows id attributes
            del entry.attrib["id"]
            del entry.attrib["windows_id"]

            for child in entry.findall("mode/axis"):
                child.set(
                    "id",
                    str(uuid_converter.axis_lookup(entry.attrib["device-guid"], int(child.attrib["id"]) - 1)),
                )

        for entry in root.findall("vjoy-devices/vjoy-device"):
            entry.set("vjoy-id", entry.attrib["id"])
            entry.set("device-guid", uuid_converter.vjoy_lookup(int(entry.attrib["id"])))
            del entry.attrib["id"]
            del entry.attrib["windows_id"]

        for entry in root.findall(".//condition"):
            replacements = [
                ("scan_code", "scan-code"),
                ("range_low", "range-low"),
                ("range_high", "range-high"),
                ("device_name", "device-name"),
            ]
            for rep in replacements:
                if rep[0] in entry.keys():
                    entry.set(rep[1], entry.attrib[rep[0]])
                    del entry.attrib[rep[0]]
            if "device_id" in entry.keys():
                entry.set(
                    "device-guid",
                    uuid_converter.lookup(entry.attrib.get("device_id", None)),
                )
                del entry.attrib["device_id"]
                del entry.attrib["windows_id"]
            if entry.attrib["input"] == "action":
                entry.set("condition-type", "action")
            elif entry.attrib["input"] == "keyboard":
                entry.set("condition-type", "keyboard")
            elif entry.attrib["input"] in ["axis", "button", "hat"]:
                entry.set("condition-type", "joystick")

        for entry in root.findall(".//macro/actions/joystick"):
            entry.set(
                "device-guid",
                uuid_converter.lookup(entry.attrib.get("device_id", None)),
            )
            entry.set("input-type", entry.attrib["input_type"])
            entry.set("input-id", entry.attrib["input_id"])
            del entry.attrib["device_id"]
            del entry.attrib["input_type"]
            del entry.attrib["input_id"]

        for entry in root.findall(".//macro/actions/key"):
            entry.set("scan-code", entry.attrib["scan_code"])
            del entry.attrib["scan_code"]

        for entry in root.findall(".//macro/actions/vjoy"):
            entry.set("vjoy-id", entry.attrib["vjoy_id"])
            entry.set("input-type", entry.attrib["input_type"])
            entry.set("input-id", entry.attrib["input_id"])
            del entry.attrib["vjoy_id"]
            del entry.attrib["input_type"]
            del entry.attrib["input_id"]

        for entry in root.findall(".//merge-axis/vjoy"):
            entry.set("vjoy-id", entry.attrib["device"])
            entry.set("axis-id", entry.attrib["axis"])
            del entry.attrib["device"]
            del entry.attrib["axis"]

        for entry in root.findall(".//merge-axis/lower"):
            entry.set("device-guid", uuid_converter.lookup(entry.attrib.get("id", None)))
            entry.set("axis-id", entry.attrib["axis"])
            del entry.attrib["id"]
            del entry.attrib["axis"]
            del entry.attrib["windows_id"]

        for entry in root.findall(".//merge-axis/upper"):
            entry.set("device-guid", uuid_converter.lookup(entry.attrib.get("id", None)))
            entry.set("axis-id", entry.attrib["axis"])
            del entry.attrib["id"]
            del entry.attrib["axis"]
            del entry.attrib["windows_id"]

        for entry in root.findall(".//map-to-keyboard/key"):
            entry.set("scan-code", entry.attrib["scan_code"])
            del entry.attrib["scan_code"]

        for entry in root.findall(".//map-to-mouse"):
            entry.set("motion-input", entry.attrib["motion_input"])
            entry.set("button-id", entry.attrib["button_id"])
            del entry.attrib["motion_input"]
            del entry.attrib["button_id"]

        for entry in root.findall(".//split-axis"):
            entry.set("device-low-vjoy-id", entry.attrib["device1"])
            entry.set("device-low-axis", entry.attrib["axis1"])
            entry.set("device-high-vjoy-id", entry.attrib["device2"])
            entry.set("device-high-axis", entry.attrib["axis2"])
            del entry.attrib["device1"]
            del entry.attrib["axis1"]
            del entry.attrib["device2"]
            del entry.attrib["axis2"]

        plugins_node = etree.Element("plugins")
        for entry in root.findall(".//import/module"):
            p_node = etree.Element("plugin")
            p_node.set("file-name", entry.attrib["name"])

            i_node = etree.Element("instance")
            i_node.set("name", "Default")

            p_node.append(i_node)
            plugins_node.append(p_node)
        root.append(plugins_node)

        for entry in root.findall("import"):
            root.remove(entry)

        return root

    def _convert_from_v10(self, root, fname=None):
        """convert from V10 - looks for profile start/stop and move to new master mode"""
        import gremlin.shared_state

        master_mode = gremlin.shared_state.master_mode

        root.attrib["version"] = "11"  # change version

        # look for mode control input nodes
        nodes = root.xpath("//device[@type='mode']")
        if nodes:
            device_node = nodes[0]

            # locate the correct mode
            nodes = device_node.xpath(f"//mode[@name='{master_mode}']")
            if nodes:
                master_node = nodes[0]
                # remove any empty profile start/stop nodes
                nodes = master_node.xpath("modecontrol[not(*) and (@id='5' or @id='6')]")
                for node in nodes:
                    master_node.remove(node)
            else:
                # create it
                master_node = lxml.etree.Element("mode", name=master_mode, system="True")
                device_node.append(master_node)

            nodes = device_node.xpath("//modecontrol[@id='5' or @id='6']")  # profile start or profile stop
            for node in nodes:
                mode_node = node.getparent()
                if mode_node != master_node:
                    # move the node to the correct parent
                    mode_node.remove(node)
                    master_node.append(node)

        return root

    def _convert_from_v11(self, root, fname=None):
        """convert from V11 - convert from state keys to state key and IDs"""
        import gremlin.ui.state_device

        id_map = {}
        state_map = {}
        map_to_state_map = {}

        root.attrib["version"] = "12"  # change version

        # calatog map to state nodes
        map_nodes = root.xpath("//map_to_state")
        for node in map_nodes:
            key = safe_read(node, "key", str, "")
            map_to_state_map[key] = node

        # root = node.getroottree().getroot()
        state_nodes = root.xpath("//profile/states/state")
        for node in state_nodes:
            id = safe_read(node, "id", str, "")
            key = safe_read(node, "key", str, "")
            if key:
                # state exists check for ID field
                if not id:
                    id = gremlin.util.getguid()
                    node.set("id", id)
                id_map[key] = id
                state_map[key] = node

        # identify any missing states (states referenced in map to state but not in states )
        missing_state_keys = [key for key in map_to_state_map if key not in state_map]

        # look for state nodes
        nodes = root.xpath("//profile/states")
        if nodes:
            state_root = nodes[0]
        else:
            # state root entry does not exist - create it
            nodes = root.xpath("//profile")
            profile_root = nodes[0]
            state_root = etree.Element("states")
            profile_root.append(state_root)

        # add missing state keys
        for key in missing_state_keys:
            state = gremlin.ui.state_device.StateInputItem(key)
            node = state.to_xml()
            state_root.append(node)
            state_map[key] = node

        # look for state entries under the states node
        for key in state_map:
            state = gremlin.ui.state_device.StateInputItem(key)
            node = state_map[key]
            state.from_xml(node)

            id = id_map[key]
            if state.id != id:
                state.setId(uuid.UUID(id))

        # look for map to state entries in the profile
        # and add the ID attribute if needed
        for node in map_nodes:
            key = safe_read(node, "key", str, "")
            id = safe_read(node, "state-id", str, "")
            if not id:
                # missing id in map to state - add it
                id = id_map[key]
                node.set("state-id", id)

        return root

    def _convert_from_v12(self, root, fname=None):
        """convert from V12 to V13 - convert master mode GUID to new format"""
        import gremlin.util

        root.attrib["version"] = "13"  # change version

        # calatog map to state nodes
        nodes = root.xpath("//mode")
        master_mode = gremlin.shared_state.master_mode
        for node in nodes:
            if "name" in node.attrib:
                name = node.get("name")
                if name == "{B3B159A0-4D06-4BD6-93F9-7583EC08B877}":
                    node.set("name", master_mode)

        # convert device GUIDs
        nodes = root.xpath("//devices/device")
        for node in nodes:
            if "device-guid" in node.attrib:
                id = node.get("device-guid")
                node.set("device_guid", gremlin.util.normalize_guid(id))

        return root

    def _convert_from_v13(self, root, fname=None):
        """convert from V13 to V14 - convert merge operation scale name changes"""
        root.attrib["version"] = "14"  # change version

        # calatog map to state nodes
        nodes = root.xpath("//merge-data")
        for node in nodes:
            if "operation" in node.attrib:
                operation = node.get("operation")
                if operation == "scalehalf":
                    node.set("operation", "scalehalfc")
                elif operation == "scalefull":
                    node.set("operation", "scalefullc")

        return root

    def _convert_from_v14(self, root, fname=None):
        """convert from V14 to V15 - ensure modes are in the Mode section due to change in how modes are read for a profile"""
        import gremlin.base_profile
        import gremlin.util

        root.attrib["version"] = "15"  # change version

        # calatog all modes in the profile
        mode_map = {}
        nodes = root.xpath("//profile/modes")

        if nodes:
            # exists already
            return root  # no changes

        # create
        mode_root = etree.Element("modes")
        root.append(mode_root)

        # add any mode in the devices
        mode_nodes = root.xpath("//device/mode")

        for node_mode in mode_nodes:
            mode_name = node_mode.get("name")
            mode_object = gremlin.base_profile.ModeNode()
            mode_object.name = mode_name
            if mode_name not in mode_map:
                if "inherit" in node_mode.attrib:
                    parent_mode_name = node_mode.get("inherit")
                    mode_object.parent_name = parent_mode_name
                mode_map[mode_name] = mode_object

        # ensure the master mode exists
        master_mode = gremlin.shared_state.master_mode
        if master_mode not in mode_map:
            mode_object = gremlin.base_profile.ModeNode()
            mode_object.name = master_mode
            mode_map[master_mode] = mode_object

        # write the update data out

        for mode_object in mode_map.values():
            mode_node = etree.Element("mode")
            mode_node.set("name", mode_object.name)
            if mode_object.parent_name:
                mode_node.set("inherit", mode_object.parent_name)
            # add the new node
            mode_root.append(mode_node)

        return root

    def _convert_from_v15(self, root, fname=None):
        """convert from V15 to V16 - convert macro button values from boolean to the new set to support toggle"""
        root.attrib["version"] = "16"  # change version

        syslog.info("PROFILE CONVERT: V16")

        # change value for button macro actions from boolean to actual action names
        nodes = root.xpath("//macro/actions/vjoy[@input-type='button']")
        for node in nodes:
            value = safe_read(node, "value", str, "")
            new_value = None
            match value.casefold():
                case "true":
                    new_value = "press"
                case "false":
                    new_value = "release"
            if new_value:
                node.set("value", new_value)

        return root

    def _convert_from_v16(self, root, fname: str | None = None):
        """convert from V16 to V17 - placeholder for any necessary changes"""
        root.attrib["version"] = "17"  # change version
        import gremlin.util
        from gremlin.ui.mode_device import ModeInputModeType

        syslog.info("PROFILE CONVERT: V17")

        # convert mode device entries to new format
        nodes = root.xpath("//devices/device/mode/modecontrol")
        for node in nodes:
            node.tag = "mode-control"
            mode_id = safe_read(node, "id", int, 0)
            mode_type = ModeInputModeType.from_value(mode_id)
            del node.attrib["id"]
            # replace with the new type
            node.set("guid", str(gremlin.util.get_guid()))
            node.set("type", ModeInputModeType.to_name(mode_type))

        return root

    def _convert_from_v17(self, root, fname=None):
        """Queue the layout migration until its referenced inputs have been loaded."""
        root.set("version", str(self.overlay_output_version))
        root.set(self.overlay_migration_attribute, "True")
        return root

    def _convert_from_v18(self, root, fname=None):
        """Move Star Citizen telemetry mappings to the delivered plugin."""
        from gremlin import delivered_plugins, shared_state

        legacy = root.xpath(
            "./devices/device[@type='star-citizen' or "
            "translate(translate(@device-guid, '{}-', ''), 'ABCDEF', 'abcdef')=$guid]",
            guid=str(shared_state.star_citizen_tab_guid).strip("{}").replace("-", "").lower(),
        )
        uses_star_citizen = (
            bool(legacy)
            or bool(root.findtext("settings/star-citizen-mapping-schema"))
        )
        if not uses_star_citizen:
            uses_star_citizen = any(
                value == "star-citizen" or value.startswith("/star-citizen/")
                for node in root.iter()
                for value in node.attrib.values()
            )
        if uses_star_citizen:
            plugins = root.find("plugins")
            if plugins is None:
                plugins = etree.SubElement(root, "plugins")
            plugin = next(
                (
                    entry for entry in plugins.findall("plugin")
                    if entry.get("file-name") and
                    delivered_plugins.reference_for(entry.get("file-name")) == delivered_plugins.STAR_CITIZEN
                ),
                None,
            )
            if plugin is None:
                plugin = etree.SubElement(plugins, "plugin", {"file-name": delivered_plugins.STAR_CITIZEN})
            instance = plugin.find("instance/PLUGIN")
            if instance is None:
                entry = etree.SubElement(plugin, "instance", name="Default")
                instance = etree.SubElement(entry, "PLUGIN", name="Star Citizen", id=uuid.uuid4().hex)
            inputs = instance.find("inputs")
            if inputs is None:
                inputs = etree.SubElement(instance, "inputs")
            modes = {mode.get("name"): mode for mode in inputs.findall("mode")}
            for device in legacy:
                for mode in device.findall("mode"):
                    mode_name = html.unescape(mode.get("name", "")) or shared_state.master_mode
                    for entry in mode.findall("star-citizen"):
                        button = entry.get("id", "")
                        if not button.isdecimal() or (not len(entry) and not any(k != "id" for k in entry.attrib)):
                            continue
                        key = f"telemetry:{int(button)}"
                        if mode_name != shared_state.master_mode:
                            key += f":{mode_name}"
                        target_mode = modes.get(mode_name)
                        if target_mode is None:
                            target_mode = etree.SubElement(inputs, "mode", name=mode_name)
                            modes[mode_name] = target_mode
                        existing = next((node for node in target_mode.findall("button") if node.get("name") == key), None)
                        if existing is not None:
                            existing.extend(list(entry))
                        else:
                            entry.tag = "button"
                            entry.attrib.pop("id")
                            entry.set("name", key)
                            target_mode.append(entry)
                device.getparent().remove(device)
        root.set("version", "19")
        return root


    def run_integrity_check(self, root, fname: str):
        """performs an integrity check on the converted profile"""
        # placeholder for integrity check logic

        syslog.info("PROFILE: integrity check...")

        # check for state IDs maching map to state IDs
        key_map = {}

        changed = False

        # build a map of map to state entries by key and ID
        map_to_state_nodes = iter_live_xml(root, "map_to_state")
        for node in map_to_state_nodes:
            id = safe_read(node, "state-id", str, "")
            key = safe_read(node, "key", str, "")
            if key not in key_map:
                key_map[key] = []
            key_map[key].append((node, id))

        if key_map:
            # only process if the state has state mappings
            state_nodes = root.xpath("//states/state")
            for node in state_nodes:
                id = safe_read(node, "id", str, "")
                key = safe_read(node, "key", str, "")
                if not id:
                    syslog.warning(f"Integrity Check: Found state definition with empty ID: key: [{key}] line: [{node.sourceline}]")
                    continue
                if not key:
                    syslog.warning(f"Integrity Check: Found state definition with empty key: id: [{id}] line: [{node.sourceline}]")
                    continue

                if key in key_map:
                    for map_node, map_id in key_map[key]:
                        if map_id != id:
                            # found a matching map_to_state for this state
                            syslog.warning(
                                f"Integrity Check: Found state ID mismatch: state: [{id}] key: [{key}] map to state: [{map_id}] line: [{map_node.sourceline}]"
                            )
                            map_node.set("state-id", id)
                            changed = True

        if changed:
            # Save converted version
            try:
                syslog.info(f"Integrity Check: Saving converted profile to: {gremlin.util.toUrl(fname)}")
                tree = etree.ElementTree(root)
                tree.write(fname, pretty_print=True, xml_declaration=True, encoding="utf-8")
            except Exception as e:
                raise error.ProfileError(f"Integrity check: Failed to save converted profile: {e}")

        else:
            syslog.info("Integrity Check: pass")

        return root

    def _p3_extract_map_to_keyboard(self, input_item):
        """Converts an old macro setup to a map to keyboard action.

        Previously a certain pattern was used to achieve a keyboard press
        forwarding. With the introduction of a dedicated action for this,
        actions following this pattern are being converted.

        :param input_item the InputItem containing the old macro definitions
        :return map to keyboard node representing the old macros
        """
        node = etree.Element("map-to-keyboard")

        for action in input_item:
            assert action.tag == "macro"

            for key in action:
                if key.tag == "key":
                    key_node = etree.Element("key")
                    key_node.set("scan_code", key.get("scan_code"))
                    key_node.set("extended", key.get("extended"))
                    node.append(key_node)
            break

        return node

    @staticmethod
    def convert_action_nodes(root, convert_keyboard=True, convert_remap=True):
        keyboard_count = 0
        remap_count = 0

        if convert_keyboard:
            # convert legacy keyboard entries
            nodes = root.xpath(".//map-to-keyboard[not(ancestor::template-snapshot)]")
            for node in nodes:
                keyboard_count += 1
                node.tag = "map-to-keyboard-ex"
                key_nodes = node.xpath("./key")
                for key_node in key_nodes:
                    scan_code = safe_read(key_node, "scan-code", int, 0)
                    is_extended = safe_read(key_node, "extended", bool, False)

                    # get virtual code
                    key = gremlin.keyboard.KeyMap.find(scan_code, is_extended)
                    virtual_code = key.virtual_code

                    key_node.set("virtual-code", safe_format(virtual_code, int))
                    key_node.set("description", key.name)
                    comment = f"virtual: 0x{key.virtual_code:x}/{key.virtual_code} scan code: 0x{key.scan_code:x}/{key.scan_code} extended: {key.is_extended}"

                    node_comment = etree.Comment(comment)
                    key_node.append(node_comment)

        if convert_remap:
            # convert legacy remap entries
            nodes = root.xpath(".//remap[not(ancestor::template-snapshot)]")

            for node in nodes:
                remap_count += 1
                node.tag = "vjoyremap"

                if "axis" in node.attrib:
                    # axis convert
                    # <remap vjoy="1" axis="1" axis-type="absolute" axis-scaling="1.00000000" action_id="e63977277fdc4197b2d18b22297b6822" priority="9"/>
                    # <vjoyremap vjoy="1" axis="1" mode="VJoyAxis" exec_on_press="True" exec_on_release="False" sync-mode="0" axis-type="absolute" axis-scaling="1.00000000" axis_start_value="0.00000000" range_low="-1.00000000" range_high="1.00000000" output_range_low="-1.00000000" output_range_high="1.00000000" reverse="False" auto_release="False" ignore-release="False" target_value="0.00000000" target_relative="False" relative_value="0.20000000" use_relative_value="False" relative_pulse_delay="100" start_pressed="False" paired="False" grid_visible="False" input="1" action_id="3c52184dea784c49bfea9725a3e13501" priority="9"/>
                    node.set("mode", "vjoyaxis")

                elif "button" in node.attrib:
                    # button convert
                    # <remap vjoy="1" button="1" action_id="880ef1913b484f9f966231e8807628fe" priority="9"/>
                    # <vjoyremap vjoy="1" button="1" mode="VJoyButton" exec_on_press="True" exec_on_release="False" sync-mode="0" auto_release="False" ignore-release="False" target_value="0.00000000" target_relative="False" relative_value="0.20000000" use_relative_value="False" relative_pulse_delay="100" start_pressed="False" paired="False" grid_visible="False" input="1" action_id="0dc0634806884999aa01f7a81b5239d6" priority="9"/>
                    node.set("mode", "vjoybutton")

                node.set("exec_on_press", "True")
                node.set("exec_on_release", "False")

        return keyboard_count, remap_count

    def convert_legacy(
        self,
        fname,
        convert_keyboard: bool = True,
        convert_remap: bool = True,
        save_legacy: bool = False,
    ):
        """converts legacy actions

        remap -> vjoy remap
        keyboard -> keyboard ex
        """
        import gremlin.ui.ui_common
        import gremlin.util

        # backup
        if save_legacy:
            legacy_fname = gremlin.util.swap_ext(fname, ".xml", suffix="_legacy")
            index = 1
            while os.path.isfile(legacy_fname):
                legacy_fname = gremlin.util.swap_ext(fname, ".xml", suffix=f"_legacy_{index}")
                index += 1
            try:
                shutil.copyfile(fname, legacy_fname)
            except Exception as err:
                syslog.error(f"Unable to write converted file: {fname}")
                syslog.error(err)
                return False

        tree = parse_profile_xml(fname)
        root = tree.getroot()
        converted = False  # true if something was converted
        keyboard_count, remap_count = self.convert_action_nodes(root, convert_keyboard, convert_remap)
        converted = keyboard_count + remap_count > 0

        if not converted:
            # nothing converted, blitz the backup file
            if save_legacy:
                try:
                    os.unlink(legacy_fname)
                except Exception as err:
                    syslog.error(f"Unable to remove backup file: {legacy_fname}")
                    syslog.error(err)

            syslog.info("CONVERT: did not find any actions to convert")
            MessageBox(title="Conversion Results", prompt="No actions converted.")

        else:
            # items were converted
            if save_legacy:
                target_fname = fname
                syslog.info(f"\tSaved original profile to: {legacy_fname}")
            else:
                target_fname = gremlin.util.getTemporaryFile("xml")
            # save
            try:
                tree = etree.etree(root)
                tree.write(
                    target_fname,
                    pretty_print=True,
                    xml_declaration=True,
                    encoding="utf-8",
                )
            except Exception as err:
                syslog.error(f"Unable to write converted file: {fname}")
                syslog.error(err)
                return False
            syslog.info(f"CONVERT: converted {keyboard_count} keyboard actions and {remap_count} remap actions.")

            # output a message box
            MessageBox(
                title="Conversion Results",
                prompt=f"Converted {keyboard_count} keyboard actions and {remap_count} remap actions.",
            )

            el = gremlin.event_handler.EventListener()

            if save_legacy:
                # cleanup temporary file used to load the profile as new
                el.request_profile_reload.emit(target_fname, False)

            else:
                el.request_profile_reload.emit(target_fname, True)
                os.unlink(target_fname)

        return converted


class ProfileModifier:
    """Modifies profile contents and provides overview information."""

    def __init__(self, profile):
        """Creates a modifier for a specific profile.

        :param profile the profile to be modified
        """
        self.profile = profile

    def device_information_list(self):
        """Returns the list of device information present in the profile.

        :return list of devices used in the profile and information about them
        """
        import gremlin.input_item

        device_guids = []
        device_names = {}
        for guid, dev in self.profile.devices.items():
            device_guids.append(guid)
            device_names[guid] = dev.name
        for cond in self.all_conditions():
            if isinstance(cond, gremlin.input_item.BaseJoystickCondition):
                device_guids.append(cond.device_guid)
                device_names[cond.device_guid] = cond.device_name
        for entry in self.profile.merge_axes:
            for key in ["lower", "upper"]:
                device_guids.append(entry[key]["device_guid"])

        device_info = []
        for device_guid in set(device_guids):
            device_info.append(
                gremlin.base_profile.ProfileDeviceInformation(
                    device_guid,
                    device_names.get(device_guid, "Unknown"),
                    self.container_count(device_guid),
                    self.condition_count(device_guid),
                    self.merge_axis_count(device_guid),
                )
            )

        return device_info

    def container_count(self, device_guid):
        """Returns the number of containers associated with a device.

        :param device_guid GUID of the target device
        :return number of containers associated with the given device
        """
        count = 0
        for dev_guid, device in self.profile.devices.items():
            if dev_guid == device_guid:
                for mode in device.modes.values():
                    for input_items in mode.config.values():
                        for input_item in input_items.values():
                            count += len(input_item.containers)
        return count

    def condition_count(self, device_guid):
        """Returns the number of conditions associated with a device.

        :param device_guid GUID of the target device
        :return number of conditions associated with the given device
        """
        from gremlin.input_item import BaseJoystickCondition

        count = 0
        for cond in self.all_conditions():
            if isinstance(cond, BaseJoystickCondition) and cond.device_guid == device_guid:
                count += 1
        return count

    def merge_axis_count(self, device_guid):
        """Returns the number of merge axes associated with a device.

        :param device_guid GUID of the target device
        :return number of merge axes associated with the given device
        """
        count = 0
        for entry in self.profile.merge_axes:
            for key in ["lower", "upper"]:
                if entry[key]["device_guid"] == device_guid:
                    count += 1
        return count

    def change_device_guid(self, source_guid, target_guid):
        """Performs actions necessary to move all data from source to target.

        Moves all profile content from a given source device to the desired
        target device.

        :param source_guid identifier of the source device
        :param target_guid identifier of the target device
        """

        if source_guid == target_guid:
            syslog.warning("Swap devices: Source and target device are identical")
            return

        self.change_device_actions(source_guid, target_guid)
        self.change_conditions(source_guid, target_guid)
        self.change_merge_axis(source_guid, target_guid)

    def change_device_actions(self, source_guid, target_guid):
        """Moves actions from the source device to the target device.

        :param source_guid identifier of the source device
        :param target_guid identifier of the target device
        """
        source_dev = self._get_device(source_guid)
        target_dev = self._get_device(target_guid)

        # Can't move anything from a non-existent source device
        if source_dev is None:
            syslog.warning("Swap devices: Specified a source device that doesn't exist")
            return

        # Retrieve target device information structure to get its name and
        # properly initialize modes if needed
        target_hardware_device = None
        for dev in joystick_handling.all_joystick_devices():
            if dev.device_guid == target_guid:
                target_hardware_device = dev

        # If there is no target device configuration present we can rename
        # the source device configuration into the target device and avoid
        # copying and deleting things.
        if target_dev is None:
            if target_hardware_device is None:
                syslog.warning("Swap devices: Empty target device configuration found")
                return
            source_dev.device_guid = target_guid
            source_dev.name = target_hardware_device.name
            return

        # Ensure modes present in the source device exist in the target device
        for mode_name in source_dev.modes:
            target_dev.ensure_mode_exists(mode_name)

        # Move container entries from source to target as long as there is a
        # matching input item available
        for mode in source_dev.modes.values():
            target_mode = target_dev.modes[mode.name]
            for input_items in mode.config.values():
                for input_item in input_items.values():
                    input_type = input_item.input_type
                    input_id = input_item.input_id

                    if input_id not in target_mode.config[input_type]:
                        syslog.warning("Swap devices: Source input id not present in target device")
                        continue

                    # Move containers from source to target input item
                    target_input_item = target_mode.config[input_type][input_id]

                    for container in input_item.containers:
                        container.parent = target_input_item
                        target_mode.config[input_type][input_id].containers.append(container)

                    # Remove all containers from the source device
                    input_item.containers.clear()

        # Remove the device entry completely
        del self.profile.devices[source_guid]

    def change_conditions(self, source_guid, target_guid):
        """Modifies conditions to use the target device instead of the
        source device.

        :param source_guid identifier of the source device
        :param target_guid identifier of the target device
        """
        # TODO: Does not ensure conditions are valid, i.e. missing inputs
        import gremlin.input_item

        target_hardware_device = None
        for dev in joystick_handling.all_joystick_devices():
            if dev.device_guid == target_guid:
                target_hardware_device = dev

        for condition in self.all_conditions():
            if isinstance(condition, gremlin.input_item.BaseJoystickCondition):
                if condition.device_guid == source_guid:
                    condition.device_guid = target_guid
                    condition.device_name = target_hardware_device.name

    def change_merge_axis(self, source_guid, target_guid):
        """Modifies merge axis entries to use the target device instead of the
        source device.

        :param source_id identifier of the source device
        :param target_id identifier of the target device
        """
        # TODO: Does not ensure assignments are valid, i.e. missing axis
        for entry in self.profile.merge_axes:
            for key in ["lower", "upper"]:
                if entry[key]["device_guid"] == source_guid:
                    entry[key]["device_guid"] = target_guid

    def device_names(self):
        """Returns a mapping from hardware ids to device names.

        :return mapping of hardware ids to device names
        """
        import gremlin.input_item

        name_map = {}
        for device in self.profile.devices.values():
            name_map[device.device_guid] = device.name
        for cond in self.all_conditions():
            if isinstance(cond, gremlin.input_item.BaseJoystickCondition):
                name_map[cond.device_guid] = cond.device_name
        return name_map

    def all_conditions(self):
        """Returns a list of all conditions.

        :return list of all conditions
        """
        all_conditions = []
        for device in self.profile.devices.values():
            for mode in device.modes.values():
                for input_items in mode.config.values():
                    for input_item in input_items.values():
                        for container in input_item.containers:
                            if container.activation_condition is not None:
                                all_conditions.extend(container.activation_condition.conditions)
        return all_conditions

    def _get_device(self, device_guid):
        """Returns the device corresponding to a given identifier.

        :return device_guid matching the identifier if present
        """
        for dev_guid, device in self.profile.devices.items():
            if dev_guid == device_guid:
                return device
        return None


def parse_guid(value):
    # parses a GUID
    from gremlin.util import parse_guid

    return parse_guid(value)
