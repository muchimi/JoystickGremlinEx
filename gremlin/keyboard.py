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

# Copyright (C) 2015 - 2022 Lionel Ott
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

from __future__ import annotations  # deprecated with python 3.14+

import ctypes
import enum
import logging
import threading
import time
from collections.abc import Iterable
from ctypes import wintypes

import win32api
import win32con
import win32gui
import win32process
from lxml import etree

import gremlin.sendinput

# from gremlin.base_classes import TraceableList
from gremlin.types import MouseButton
from gremlin.util import parse_bool, safe_format, safe_read

# from gremlin.singleton_decorator import SingletonDecorator

user32 = ctypes.WinDLL("user32")
syslog = logging.getLogger("system")


def _create_function(lib_name, fn_name, param_types, return_type):
    """Creates a handle to a windows dll library function.

    :param lib_name name of the library to retrieve a function handle from
    :param fn_name name of the function
    :param param_types input parameter types
    :param return_type return parameter type
    :return function handle
    """
    fn = getattr(ctypes.WinDLL(lib_name), fn_name)
    fn.argtypes = param_types
    fn.restype = return_type
    return fn


# https://msdn.microsoft.com/en-us/library/windows/desktop/ms646296(v=vs.85).aspx
_get_keyboard_layout = _create_function("user32", "GetKeyboardLayout", [wintypes.DWORD], wintypes.HKL)

# https://msdn.microsoft.com/en-us/library/windows/desktop/ms646299(v=vs.85).aspx
_get_keyboard_state = _create_function("user32", "GetKeyboardState", [ctypes.POINTER(ctypes.c_char)], wintypes.BOOL)

# https://msdn.microsoft.com/en-us/library/windows/desktop/ms646307(v=vs.85).aspx
_map_virtual_key_ex = _create_function("user32", "MapVirtualKeyExW", [ctypes.c_uint, ctypes.c_uint, wintypes.HKL], ctypes.c_uint)

# https://msdn.microsoft.com/en-us/library/windows/desktop/ms646322(v=vs.85).aspx
_to_unicode_ex = _create_function(
    "user32",
    "ToUnicodeEx",
    [ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_char), ctypes.POINTER(ctypes.c_wchar), ctypes.c_int, ctypes.c_uint, ctypes.c_void_p],
    ctypes.c_int,
)

# https://msdn.microsoft.com/en-us/library/windows/desktop/ms646332(v=vs.85).aspx
_vk_key_scan_ex = _create_function("user32", "VkKeyScanExW", [ctypes.c_wchar, wintypes.HKL], ctypes.c_short)


class Key:
    """Represents a single key on the keyboard or mouse together with its different representations and latching (multiple keys)

    If in mouse mode, the virtual code contains the MouseButton enum value for which mouse button this key corresponds to.


    """

    def __init__(self, name=None, scan_code: int | None = None, is_extended: bool | None = None, virtual_code: int | None = None, is_mouse: bool = False):
        """Creates a new Key instance.

        :param name the name used to refer to this key
        :param scan_code the scan code set 1 value corresponding
            to this key
        :param is_extended boolean indicating if the key is an
            extended scan code or not
        :param virtual_code the virtual key code assigned to this
            key by windows
        :param is_mouse True if the key is a mouse button instead of a key - if set only the name is used
        """

        if scan_code is None:
            scan_code = 0
        if virtual_code is None:
            virtual_code = 0
        if is_extended is None:
            is_extended = False
        if is_mouse is None:
            is_mouse = False

        self._mouse_button = None
        self._lookup_name = None
        self._latched_code = ""
        self._latched_name = ""
        self._display_name = ""

        self._latched_keys = []  # gremlin.util.TriggerList(on_change=self._handle_latched_change)  # list of additional keys latched to this keystroke (such as modifiers) - DOES NOT CONTAIN THE PRIMARY KEY

        self._name = None
        self._key_id_translate = None
        self._key_id = None

        if not name:
            self._load(scan_code, is_extended, virtual_code, is_mouse)
            name = self._name

        else:
            self._key_id = (scan_code, is_extended)
            self._scan_code = scan_code
            self._is_extended = is_extended
            self._virtual_code = virtual_code

        self._lookup_name = name

        if is_mouse:
            mouse_button = scan_code - 0x1000
            if mouse_button > 0x100:
                b = mouse_button - 0x100
                match b:
                    case 1:
                        mouse_button = MouseButton.DoubleLeft
                    case 2:
                        mouse_button = MouseButton.DoubleRight
                    case 3:
                        mouse_button = MouseButton.DoubleMiddle
                    case _:
                        syslog.error(f"Don't know how to handle mouse scan code: 0x{mouse_button:x}")
                        mouse_button = MouseButton.DoubleLeft

            self._mouse_button = mouse_button
            self._lookup_name = MouseButton.to_lookup_string(mouse_button)

        self._name = name
        self._is_mouse = is_mouse

        self._update()

    @property
    def key_id(self) -> tuple:
        return self._key_id

    @property
    def key_id_translated(self) -> tuple:
        if not self._key_id_translate and self._key_id:
            self._key_id_translate, _ = KeyMap.translate(self._key_id)
        return self._key_id_translate

    @property
    def virtual_code(self):
        return self._virtual_code

    @property
    def scan_code(self):
        return self._scan_code

    @property
    def is_extended(self):
        return self._is_extended

    @property
    def is_toggle(self) -> bool:
        """true if the key is a toggle key (send keydown on keyup) like scroll lock"""
        return self.virtual_code in KeyMap._g_toggle_keys

    @property
    def is_shifted_state(self) -> bool:
        """true if the key is a shifted state key (ctrl, alt, shft)"""
        return self._virtual_code in (
            win32con.VK_LSHIFT,
            win32con.VK_RSHIFT,
            win32con.VK_RCONTROL,
            win32con.VK_LCONTROL,
            win32con.VK_LMENU,  # left alt
            win32con.VK_RMENU,  # right alt
            win32con.VK_MENU,  # left alt (default)
        )

    @property
    def weight(self) -> int:
        """sorting order weight for keys - the higher the number - the higher the precedence in a sequence"""
        if self._virtual_code in (win32con.VK_LSHIFT, win32con.VK_RSHIFT):
            return 4000
        if self._virtual_code in (win32con.VK_LCONTROL, win32con.VK_RCONTROL):
            return 2000
        if self._virtual_code in (win32con.VK_LMENU, win32con.VK_RMENU, win32con.VK_MENU):
            return 1000
        if self._virtual_code == win32con.VK_KANJI:
            return 8000

        return 1000 - self.virtual_code  # no sorting

    def index_tuple(self):
        """returns the gremlin index key for this key"""
        return self._scan_code, self._is_extended

    @property
    def is_mouse(self):
        return self._is_mouse or MouseButton.is_lookup_valid(self._lookup_name)

    def _load(self, scan_code: int, is_extended: bool, virtual_code: int, is_mouse: bool):
        self._mouse_button = None
        name = None
        if is_mouse:
            if scan_code >= 0x1000:
                # convert fake scan code to convert to a mouse button
                mouse_button = MouseButton(scan_code - 0x1000)
            else:
                # use the given name
                mouse_button = mouse_from_name(name)
            if not mouse_button:
                raise ValueError(f"Don't know how to handle mouse button name: {name}")
            scan_code = mouse_button.value + 0x1000  # makes it unique in the tuple
            virtual_code = scan_code

            self._lookup_name = MouseButton.to_lookup_string(mouse_button)

            name = MouseButton.to_string(mouse_button)
            if name and len(name) == 1:
                name = name.upper()
            self._name = name

            is_mouse = True
            self._mouse_button = mouse_button

        else:
            # regular key
            if scan_code >= 0x1000:
                scan_code = scan_code & 0xFF
                is_extended = True

            if virtual_code > 0 and scan_code == 0:
                # get scan code from VK
                scan_code, is_extended = KeyMap.find_virtual(virtual_code)

            if scan_code > 0:
                key = KeyMap.find(scan_code, is_extended)
                if key is not None:
                    self._name = key.name
                    self._lookup_name = key.lookup_name

        self._key_id = (scan_code, is_extended)
        self._scan_code = scan_code
        self._is_extended = is_extended
        self._virtual_code = virtual_code

        self._update()

    # duplicate
    def duplicate(self) -> Key:
        """' creates a copy of this key"""
        import copy

        new_key = copy.deepcopy(self)
        return new_key

    @property
    def sequence(self):
        """returns a list of (scan_code, extended) tuples for all latched keys in this sequence"""
        # include the primary key itself in the sequence
        sequence = [self.key_tuple] + [key.key_tuple for key in self._latched_keys]
        return sequence

    @property
    def callbackKey(self) -> tuple:
        """returns the key identifier used for callbacks"""
        import gremlin.input_types
        import gremlin.shared_state

        return (gremlin.shared_state.keyboard_tab_guid, gremlin.input_types.InputType.KeyboardLatched, (self._scan_code, self._is_extended), self.is_latched)

    @property
    def mouse_button(self):
        """returns a mouse button if the key is a virtual mouse button or mouse wheel"""
        return self._mouse_button

    @mouse_button.setter
    def mouse_button(self, button: MouseButton):
        """sets a mouse button"""
        scan_code = button.value + 0x1000
        self._mouse_button = button
        self._is_mouse = True
        self._scan_code = scan_code
        self._virtual_code = scan_code
        self._update()

    def _update(self):
        if self._latched_keys:
            # latched keys defined
            keys = []
            if self.name:
                keys.append(self)

            keys.extend(self._latched_keys)
            keys = set(keys)  # unique
            # order the key by modifier
            keys = sort_keys(keys)
            result = ""
            code = ""
            key_names = []
            for key in keys:
                if result:
                    result += " + "
                if code:
                    code += " + "
                result += key._name
                code += f"0x{key._scan_code:X}({key._scan_code:02}){' EX' if key._is_extended else ''}"
                key_names.append(key._name)
            self._latched_name = result

            self._display_name = " + ".join(key_names)
        else:
            # single key / primary key
            code = f"0x{self._scan_code:02X}({self._scan_code:02}){' EX' if self._is_extended else ''}"
            self._latched_name = ""
            self._display_name = self._name
        self._latched_code = code

    @property
    def name(self):
        return self._name

    @property
    def latched_name(self):
        return self._latched_name if self._latched_name else self._name

    @property
    def display_name(self):
        return self._display_name or self._name

    @property
    def latched_code(self):
        return self._latched_code

    @property
    def lookup_name(self):
        if self._lookup_name:
            return self._lookup_name
        return self._name

    @property
    def latched(self):
        """returns true if the current latch keys are pressed (runtime only)"""
        from gremlin.event_handler import EventListener

        el = EventListener()
        # assume the current key is pressed
        latched_keys = self.getKeys()
        latched = all(el.get_key_state(key) for key in latched_keys)
        return latched

    @property
    def state(self):
        """returns the pressed state of the current key"""
        from gremlin.event_handler import EventListener

        el = EventListener()
        return el.get_key_state(self)

    @property
    def data(self):
        # unique key for this key
        return self.__hash__()

    @property
    def message_key(self):
        # must be a hashable type
        return self._scan_code, self._is_extended

    @property
    def key_tuple(self):
        return self._scan_code, self._is_extended

    @staticmethod
    def _as_key_tuple(key: Key | tuple[int, bool]) -> tuple[int, bool]:
        """Return a physical key identity without using Key equality or hashing."""
        if isinstance(key, Key):
            return key.key_tuple
        scan_code, is_extended = key
        return scan_code, is_extended

    @property
    def chord_key(self) -> frozenset[tuple[int, bool]]:
        """Order-independent identity of the primary key and its latched keys.

        This is computed on demand because latched_keys is mutable. The same
        physical keys produce the same identity regardless of the primary key.
        """
        return frozenset(self._as_key_tuple(key) for key in [self, *self._latched_keys])

    def matches_pressed_keys(self, pressed_keys: Iterable[Key | tuple[int, bool]], *, exact: bool = False) -> bool:
        """Check whether every key in this chord is currently held.

        pressed_keys must contain only currently pressed keys, as Key objects
        or (scan_code, is_extended) pairs. Press order is irrelevant. Unrelated
        held keys are allowed unless exact=True. Does not modify pressed_keys.
        """
        pressed = {self._as_key_tuple(key) for key in pressed_keys}
        required = self.chord_key
        return required == pressed if exact else required.issubset(pressed)

    def matches_keypress(
        self,
        key: Key | tuple[int, bool],
        pressed_keys: Iterable[Key | tuple[int, bool]],
        *,
        exact: bool = False,
    ) -> bool:
        """Match a key-down event from ANY member of a fully held chord.

        Update pressed_keys with the incoming event BEFORE calling this method;
        remove released keys from that collection on key-up. An unrelated key
        event never matches, even when this chord is already held. This method
        is stateless: repeated key-down events match while the chord is held;
        ignore auto-repeat events in the caller if only one trigger is wanted.
        """
        if self._as_key_tuple(key) not in self.chord_key:
            return False
        return self.matches_pressed_keys(pressed_keys, exact=exact)

    @property
    def debug_name(self):
        return f"{self.name} (0x{self._scan_code:02X}/{self._scan_code}{' EX' if self._is_extended else ''}]"

    def __hash__(self):
        # computes the hash value for this key combination
        data = [(self._scan_code, self._is_extended)]
        data.extend([(key._scan_code, key._is_extended) for key in self.latched_keys])
        data = tuple(data)
        return hash(data)

    def __eq__(self, other):
        if not isinstance(other, Key):
            return False
        return self.key_tuple == other.key_tuple

    def __lt__(self, other):
        return self.name < other.name

    def __le__(self, other):
        return self.name <= other.name

    def __gt__(self, other):
        return self.name > other.name

    def __ge__(self, other):
        return self.name > other.name

    def __str__(self):
        if self.name:
            return self.name
        return ""

    @property
    def latched_keys(self):
        """list of key objects that are latched to this key (modifiers)"""
        return self._latched_keys

    @latched_keys.setter
    def latched_keys(self, keys: list[Key] | tuple[Key]):
        self._latched_keys.clear()
        # eliminate duplicate keys
        if keys:
            for key in keys:
                assert isinstance(key, Key), f"Expected a Key object, got {type(key)}"
                if key.name and key not in self._latched_keys:
                    # skip not a null key
                    self._latched_keys.append(key)
        self._update()

    def addLatchedKey(self, key: Key):
        """adds a key to the list of latched keys"""
        assert isinstance(key, Key), f"Expected a Key object, got {type(key)}"
        if key.name and key not in self._latched_keys and key != self:
            self._latched_keys.append(key)
        self._update()

    def getKeys(self) -> list[Key]:
        """returns a list of latched keys including the primary key"""
        if self.name:
            if self._latched_keys:
                # remove duplicates and sort the keys
                return list(set(sort_keys([self] + self._latched_keys)))
            return [self]
        return []

    @staticmethod
    def fromKeys(keys: list[Key] | tuple[Key]):
        """sets the latched keys from a list of Key objects"""
        latched_keys = list(set(sort_keys(keys)))
        key = latched_keys.pop() if latched_keys else None
        if key:
            key.latched_keys = latched_keys
        return key

    @property
    def is_latched(self):
        """true if this key is latched"""
        return bool(self._latched_keys)

    @property
    def is_modifier(self):
        """true if the key is a modifier"""
        return self._lookup_name in KeyMap._keyboard_modifiers

    def modifier_order(self):
        """returns the order of the modifier"""
        lookup_name = self.lookup_name
        modifiers = KeyMap._keyboard_modifiers
        if lookup_name in modifiers:
            return modifiers.index(lookup_name)
        return -1  # not found

    def key_order(self, lookup_name: str | None = None):
        """gets a unique and predictable key index for ordering a key sequence

        Modifiers will be a lower index than normal character which will be lower than special keys

        """

        if lookup_name is None:
            lookup_name = self.lookup_name
        if not lookup_name:
            return -1

        # modifiers - before anything else
        start_index = 0
        if lookup_name in KeyMap._keyboard_modifiers:
            return start_index + self.modifier_order()

        # mouse keys - before other keys but after modifiers
        start_index = 1000
        mouse_keys = KeyMap._keyboard_mouse
        if lookup_name in mouse_keys:
            value = mouse_keys.index(lookup_name)
            return start_index + value

        # special keys - after mouse keys
        start_index = 3000
        # special keys
        special_keys = KeyMap._keyboard_special
        if lookup_name in special_keys:
            value = special_keys.index(lookup_name)
            return start_index + value

        # other keys
        start_index = 2000

        if len(lookup_name) == 1:
            # single keys - use the ascii sequence
            value = ord(lookup_name)
            return start_index + value

        # no clue
        return -1

    def to_xml(self, latched_tag="key") -> etree.Element:
        """Returns an XML element representing the key."""

        comment = etree.Comment(
            f"Key: {self.name} 0x{self.virtual_code:x}/{self.virtual_code} scan code: 0x{self.scan_code:x}/{self.scan_code} extended: {self.is_extended}"
        )
        node = etree.Element("key")
        node.addprevious(comment)

        node.set("scan-code", str(self._scan_code))
        node.set("extended", str(self._is_extended))
        node.set("virtual-code", str(self._virtual_code))
        if self.is_latched:
            for latched_key in self._latched_keys:
                latched_node = etree.SubElement(node, latched_tag)
                latched_node.set("scan-code", str(latched_key._scan_code))
                latched_node.set("extended", str(latched_key._is_extended))
        return node

    def from_xml(self, node: etree.Element, latched_tag="key"):
        """Populates the key object from an XML element."""
        assert node.tag in ("key", "latched"), "Expected an XML element with tag 'key' or 'latched'"

        virtual_code = safe_read(node, "virtual-code", int, 0)
        if virtual_code > 0:
            key = KeyMap.find_virtual(virtual_code)
            scan_code = key.scan_code
            is_extended = key.is_extended
            virtual_code = key.virtual_code
        else:
            scan_code = int(node.get("scan-code", 0))
            is_extended = parse_bool(node.get("extended", ""))
            virtual_code = KeyMap.key_to_virtual(self._scan_code, self._is_extended)

        self._load(scan_code, is_extended, virtual_code, is_mouse=scan_code >= 0x1000)

        self._latched_keys = []  #  gremlin.util.TriggerList(on_change = self._handle_latched_change)
        latched_nodes = node.xpath(f".//{latched_tag}")
        for latched_node in latched_nodes:
            latched_virtual_code = safe_read(latched_node, "virtual-code", int, 0)
            if latched_virtual_code > 0:
                latched_key = KeyMap.find_virtual(latched_virtual_code)
            else:
                latched_scan_code = int(latched_node.get("scan-code", 0))
                latched_is_extended = parse_bool(latched_node.get("extended", ""))
                latched_key = Key(scan_code=latched_scan_code, is_extended=latched_is_extended)
            self._latched_keys.append(latched_key)

        self._update()

    @staticmethod
    def from_xml_latched(nodes: list[etree.Element]):
        """reads a list of XML latch nodes and derives a lached key from the individual entries"""
        latched_keys = []
        index_pairs = []
        for node in nodes:
            if node.tag != "latched-key":
                continue
            latched_virtual_code = safe_read(node, "virtual-code", int, 0)
            if latched_virtual_code > 0:
                latched_key = KeyMap.find_virtual(latched_virtual_code)
            else:
                latched_scan_code = int(node.get("scan-code", 0))
                latched_is_extended = parse_bool(node.get("extended", ""))
                latched_key = Key(scan_code=latched_scan_code, is_extended=latched_is_extended)
            latched_keys.append(latched_key)
            index_pairs.append((latched_key.key_order(), latched_key))

        # get the primary key from the latched keys list

        if latched_keys:
            # sort the latched keys based on their key order
            index_pairs.sort(key=lambda x: x[0])
            # the primary key will be on of the highest orders so we take the last one
            primary_key = latched_keys.pop()
            primary_key.latched_keys = latched_keys

            return primary_key
        return None

    def _handle_latched_change(self, action: str, data):
        """Handles changes to the latched keys list."""
        if action == "add":
            # Handle addition of a latched key
            pass
        elif action == "remove":
            # Handle removal of a latched key
            pass
        elif action == "replace":
            # Handle replacement of a latched key
            pass
        elif action == "clear":
            # Handle clearing of latched keys
            pass


    @staticmethod
    def fromXml(node: etree.Element):
        """reads a key from XML"""
        key = Key()
        key.from_xml(node)
        return key


def key_from_mousebutton(button_id):
    """maps a mouse button to a key"""
    import gremlin.types

    match button_id:
        case gremlin.types.MouseButton.Left:
            map_key = "mouse_1"
        case gremlin.types.MouseButton.Right:
            map_key = "mouse_2"
        case gremlin.types.MouseButton.Middle:
            map_key = "mouse_3"
        case gremlin.types.MouseButton.Back:
            map_key = "mouse_5"
        case gremlin.types.MouseButton.Forward:
            map_key = "mouse_4"
        case gremlin.types.MouseButton.WheelRight:
            map_key = "wheel_right"
        case gremlin.types.MouseButton.WheelLeft:
            map_key = "wheel_left"
        case gremlin.types.MouseButton.WheelUp:
            map_key = "wheel_up"
        case gremlin.types.MouseButton.WheelDown:
            map_key = "wheel_down"
        case _:
            return None  # not one we care about

    if map_key:
        return key_from_name(map_key)
    return None


def key_from_list(keys: list[Key] | Key):
    """converts a list of keys to a latched key sequence"""
    if not keys:
        return None
    primary_key = None
    key: Key
    if isinstance(keys, Key):
        return keys  # single key

    for key in keys:
        if not primary_key:
            primary_key = key.duplicate()
            continue
        primary_key.addLatchedKey(key.duplicate())

    return primary_key


def getInnerWindows(whndl, as_list: bool = True):
    """gets sub handles from a process handle"""

    def callback(hwnd, hwnds):
        if win32gui.IsWindowVisible(hwnd) and win32gui.IsWindowEnabled(hwnd):
            hwnds[win32gui.GetClassName(hwnd)] = hwnd
        return True

    hwnds = {}
    win32gui.EnumChildWindows(whndl, callback, hwnds)
    if as_list:
        return hwnds.values()
    return hwnds


def _set_focus(hwnd):
    """sets the focus to the specific process"""
    if win32gui.IsIconic(hwnd):
        # restore the window if minimized
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    # enable setforeground if the process is not the current foreground exploiting a windows hack to send the alt key first, then setting the focus
    # this prevents an access denied error
    # in case gremlinEx is not the current foreground application (which it most invariably isn't at runtime)
    try:
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)  # Alt key down
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)  # Alt key up
        win32gui.SetForegroundWindow(hwnd)
    except Exception as e:
        syslog.error(f"SETFOCUS: error: {e}")
        return False
    return True


def send_key_target(target_hwnd, key, flags, *, link_input=True):
    """Send a Key to a target window."""
    return send_key_codes_to_window(target_hwnd, key.virtual_code, key.scan_code, flags, link_input=link_input)


_target_key_lock = threading.RLock()


def send_key_codes_to_window(target_hwnd, virtual_code, scan_code, flags, *, link_input=False):
    """Keep temporary changes to the foreground window separate across output threads."""
    with _target_key_lock:
        return _send_key_codes_to_window(target_hwnd, virtual_code, scan_code, flags, link_input)


def _send_key_codes_to_window(target_hwnd, virtual_code, scan_code, flags, link_input):
    if not win32gui.IsWindow(target_hwnd):
        return False
    current_hwnd = win32gui.GetForegroundWindow()  # current hwnd for the process in focus
    focus_changed = False
    linked = False
    delay = 0.01
    try:
        if current_hwnd != target_hwnd:
            if _set_focus(target_hwnd):
                focus_changed = True

                retry = 10
                while win32gui.GetForegroundWindow() != target_hwnd and retry:
                    time.sleep(delay)
                    retry -= 1

                if retry == 0:
                    syslog.error("SEND KEY (target): unable to get target window focus")
                    return False

                if link_input:
                    target_tid, _ = win32process.GetWindowThreadProcessId(target_hwnd)
                    current_tid = win32api.GetCurrentThreadId()
                    if target_tid and target_tid != current_tid:
                        ok = win32process.AttachThreadInput(current_tid, target_tid, True)
                        if ok == 0:
                            code = win32api.GetLastError()
                            error_message = win32api.FormatMessage(code)
                            syslog.error(f"SEND KEY: unable to link input threads: error code: [{code}/0x{code:x}]: {error_message}")
                            return False
                        linked = True
            else:
                return False

        # send the key
        if not gremlin.sendinput.send_key(virtual_code, scan_code, flags, use_profile_target=False, native=True):
            syslog.warning("SEND KEY (target): Windows did not accept input for window 0x%x", target_hwnd)
            return False
        time.sleep(delay)
        syslog.debug("SENDKEY target 0x%x vk=%x scan=%x flags=%x", target_hwnd, virtual_code, scan_code, flags)

        return True
    finally:
        if linked:
            # remove the link
            ok = win32process.AttachThreadInput(current_tid, target_tid, False)
            if ok == 0:
                code = win32api.GetLastError()
                error_message = win32api.FormatMessage(code)
                syslog.error(f"SEND KEY: unable to unlink input threads: error code: [{code}/0x{code:x}]: {error_message}")
        if focus_changed and current_hwnd and win32gui.GetForegroundWindow() == target_hwnd:
            _set_focus(current_hwnd)


def send_key_down(key, is_local: bool, is_remote: bool, client_list=None, target_hwnd=0, extra_data: dict | None = None):
    """Sends the KEYDOWN event for a single key.

    :param key the key for which to send the KEYDOWN event
    """
    import gremlin.macro
    import gremlin.remote

    key: gremlin.keyboard.Key

    if key.is_mouse:
        # special handling of virtual keys for mouse buttons
        dbl_click = "_d_" in key.lookup_name
        gremlin.macro._send_mouse_button(key.mouse_button, True, is_local, is_remote, dbl_click=dbl_click, client_list=client_list)
        return

    flags = win32con.KEYEVENTF_EXTENDEDKEY if key.is_extended else 0
    config = gremlin.config.Configuration()
    verbose = config.verbose_mode_outputs or config.verbose_mode_keyboard
    verbose_extra = verbose and config.verbose_mode_extra

    if is_local:
        if verbose:
            syslog.info(f"OUTPUT: (local) keydown {key.debug_name}")
        process_name = extra_data["process_name"] if extra_data and "process_name" in extra_data else None
        if target_hwnd == 0 and process_name:
            target_hwnd = win32gui.FindWindow(process_name)  # find the process handle, 0 if not found
        if target_hwnd:
            focus_method = extra_data["focus_method"] if extra_data and "focus_method" in extra_data else True
            if focus_method:
                if send_key_target(target_hwnd, key, flags) and verbose:
                    syslog.info(f"SENDKEY DOWN (target hwnd 0x{target_hwnd:x}) vk: [{key.virtual_code:x}] scancode: [{key.scan_code}] flags: [{flags:x}]")

            else:
                # POST method

                # Keyup Bits: (Transition=0, Previous=0, Extended=0, Scancode=0x1E, Repeat=1)
                lparam = 0x00000001 | key.scan_code << 16  # Scan code, repeat=1
                if key.is_extended:
                    lparam |= 0x01000000  # Extended code if required
                hwnd_list = getInnerWindows(target_hwnd)
                # hwnd_list.append(hwnd)
                if verbose:
                    syslog.info(
                        f"\tSENDKEY DN via MESSAGE POST: hwnd: 0x{target_hwnd:x} message: [0x{win32con.WM_KEYUP:x}] vk: [0x{key.virtual_code:x}] lparam: [0x{lparam:x}]"
                    )
                win32gui.PostMessage(target_hwnd, win32con.WM_KEYDOWN, key.virtual_code, lparam)
                for sub_hwnd in hwnd_list:  # must send to specific process subhandles for POST method
                    win32gui.PostMessage(sub_hwnd, win32con.WM_KEYDOWN, key.virtual_code, lparam)
                    if verbose_extra:
                        syslog.info(f"\t[0x{sub_hwnd:x}]")

        else:
            # direct send
            gremlin.sendinput.send_key(key.virtual_code, key.scan_code, flags)
            if verbose_extra:
                syslog.info(f"SENDKEY DOWN vk: [{key.virtual_code:x}] scancode: [{key.scan_code}] flags: [{flags:x}]")
            # win32api.keybd_event(key.virtual_code, key.scan_code, flags, 0) # keybd_event is deprecated by win32
    if is_remote:
        if verbose:
            syslog.info(f"OUTPUT: (remote) keydown {key.debug_name}")
        gremlin.remote.remote_client.send_key(key.virtual_code, key.scan_code, flags, client_list, extra_data=extra_data)


def send_key_up(key, is_local: bool, is_remote: bool, client_list=None, target_hwnd: int = 0, extra_data: dict | None = None):
    """Sends the KEYUP event for a single key.

    :param key the key for which to send the KEYUP event
    """

    import gremlin.macro

    key: gremlin.keyboard.Key
    config = gremlin.config.Configuration()
    verbose = config.verbose_mode_outputs or config.verbose_mode_keyboard
    verbose_extra = verbose and config.verbose_mode_extra

    if key.is_mouse:
        # special handling of virtual keys for mouse buttons
        gremlin.macro._send_mouse_button(key.mouse_button, False, is_local, is_remote, client_list=client_list)
        return

    flags = win32con.KEYEVENTF_EXTENDEDKEY if key.is_extended else 0
    flags |= win32con.KEYEVENTF_KEYUP

    if is_local:
        if verbose:
            syslog.info(f"OUTPUT: (local) keyup {key.debug_name}")
        process_name = extra_data["process_name"] if extra_data and "process_name" in extra_data else None
        if target_hwnd == 0 and process_name:
            target_hwnd = win32gui.FindWindow(process_name)  # find the process handle, 0 if not found
        if target_hwnd:
            focus_method = extra_data["focus_method"] if extra_data and "focus_method" in extra_data else True

            if focus_method:
                if send_key_target(target_hwnd, key, flags) and verbose:
                    syslog.info(f"SENDKEY UP (target hwnd 0x{target_hwnd:x}) vk: [{key.virtual_code:x}] scancode: [{key.scan_code}] flags: [{flags:x}]")
            else:
                # POST method
                # Keydown Bits: (Transition=1, Previous=1, Extended=0, Scancode=0x1E, Repeat=1)
                lparam = 0x00000001 | key.scan_code << 16  # Scan code, repeat=1
                lparam |= 0xC0000000  # key up
                if key.is_extended:
                    lparam |= 0x01000000  # Extended code if required
                hwnd_list = getInnerWindows(target_hwnd)  # must send to specific process subhandles for POST method
                # hwnd_list.append(hwnd)
                if verbose:
                    syslog.info(
                        f"\tSENDKEY UP via MESSAGE POST: hwnd: {target_hwnd:x} message: [{win32con.WM_KEYUP:x}] vk: [{key.virtual_code:x}] lparam: [{lparam:x}]"
                    )
                win32gui.PostMessage(target_hwnd, win32con.WM_KEYUP, key.virtual_code, lparam)
                for sub_hwnd in hwnd_list:
                    win32gui.PostMessage(sub_hwnd, win32con.WM_KEYUP, key.virtual_code, lparam)
                    if verbose_extra:
                        syslog.info(f"\t[{sub_hwnd:x}]")
        else:
            # direct send
            gremlin.sendinput.send_key(key.virtual_code, key.scan_code, flags)
            if verbose_extra:
                syslog.info(f"SENDKEY UP vk: [{key.virtual_code:x}] scancode: [{key.scan_code}] flags: [{flags:x}]")
            # win32api.keybd_event(key.virtual_code, key.scan_code, flags, 0) # keybd_event is deprecated by win32
    if is_remote:
        if verbose:
            syslog.info(f"OUTPUT: (remote) keyup {key.debug_name}")
        gremlin.remote.remote_client.send_key(key.virtual_code, key.scan_code, flags, client_list, extra_data=extra_data)


def mouse_from_name(name):
    """validates if this is a special mouse key - returns None if it is not"""
    from gremlin.types import MouseButton

    mouse_button = None
    name = name.lower()
    if name in ("mouse_1", "mouse_left", MouseButton.to_string(MouseButton.Left).lower()):
        mouse_button = MouseButton.Left
    elif name in ("mouse_2", "mouse_right", MouseButton.to_string(MouseButton.Right).lower()):
        mouse_button = MouseButton.Right
    elif name in ("mouse_3", "mouse_middle", MouseButton.to_string(MouseButton.Middle).lower()):
        mouse_button = MouseButton.Middle
    elif name in ("mouse_4", "mouse_forward", MouseButton.to_string(MouseButton.Forward).lower()):
        mouse_button = MouseButton.Forward
    elif name in ("mouse_5", "mouse_back", MouseButton.to_string(MouseButton.Back).lower()):
        mouse_button = MouseButton.Back
    elif name in ("mouse_up", "wheel_up", MouseButton.to_string(MouseButton.WheelUp).lower()):
        mouse_button = MouseButton.WheelUp
    elif name in ("mouse_down", "wheel_down", MouseButton.to_string(MouseButton.WheelDown).lower()):
        mouse_button = MouseButton.WheelDown
    elif name in ("mouse_wleft", "wheel_left", MouseButton.to_string(MouseButton.WheelLeft).lower()):
        mouse_button = MouseButton.WheelLeft
    elif name in ("mouse_wright", "wheel_right", MouseButton.to_string(MouseButton.WheelRight).lower()):
        mouse_button = MouseButton.WheelRight
    return mouse_button


def key_from_name(name, validate=False) -> Key:
    """Returns the key corresponding to the provided name.

    If no key exists with the provided name None is returned.

    :param name the name of the key to return
    :return Key instance or None
    """
    global g_scan_code_to_key, g_name_to_key
    from gremlin import error

    # see if it's a mouse key
    mouse_button = mouse_from_name(name)
    if mouse_button:
        key_name = MouseButton.to_string(mouse_button)
        scan_code = 0x1000 + mouse_button.value
        is_extended = False
        key = Key(key_name, scan_code, is_extended, 0, is_mouse=True)
        return key

    # Attempt to located the key in our database and return it if successful
    key_name = name.casefold().replace(" ", "")

    key = KeyMap.find_by_name(key_name)
    if key is not None:
        return key

    # Attempt to create the key to store and return if successful
    key = KeyMap.unicode_to_key(name)
    if key is None:
        if validate:
            # skip error reporting on validation
            return None

        syslog.warning(f'Invalid key name specified "{name}"')
        raise error.KeyboardError(f"Invalid key specified, {name}")
    else:
        KeyMap.register(key)
        return key


def sort_keys(keys):
    """sorts a list of keys so the keys are in a predictable order"""
    key: Key
    sequence = []
    for key in keys:
        if key:
            index = key.key_order()
            sequence.append((key, index))

    sequence.sort(key=lambda x: x[1])
    keys_list = [pair[0] for pair in sequence]
    return keys_list


def key_name_from_code(scan_code, is_extended):
    """gets the key name"""

    if scan_code >= 0x1000:
        scan_code -= 0x1000
        return MouseButton.to_string(scan_code)

    # Attempt to located the key in our database and return it if successful
    key = KeyMap.find(scan_code, is_extended)
    if key:
        return key.name

    # Attempt to create the key to store and return if successful

    virtual_code = KeyMap.scan_code_to_virtual_code(scan_code, is_extended)
    name = KeyMap.virtual_input_to_unicode(virtual_code)
    return name


def key_from_code(scan_code, is_extended):
    """Returns the key corresponding to the provided scan code.

    If no key exists with the provided scan code None is returned.

    :param scan_code the scan code of the desired key
    :param is_extended flag indicating if the key is extended
    :return Key instance or None
    """

    import copy

    if scan_code >= 0x1000:
        # mouse special code
        key = Key(scan_code=scan_code, is_mouse=True)
        return key

    # Attempt to located the key in our database and return it if successful
    key = KeyMap.find(scan_code, is_extended)
    if key is not None:
        return copy.deepcopy(key)

    # Attempt to create the key to store and return if successful
    virtual_code = KeyMap.scan_code_to_virtual_code(scan_code, is_extended)
    name = KeyMap.virtual_input_to_unicode(virtual_code)

    if virtual_code == 0xFF or name is None:
        syslog.warning(f"Invalid scan code specified ({scan_code} (0x{scan_code:x}), {is_extended})")
        # raise error.KeyboardError(
        #     f"Invalid scan code specified ({scan_code}, {is_extended})"
        # )
        return None
    else:
        key = Key(name, scan_code, is_extended, virtual_code)
        KeyMap.register(key)
        return key


class scan_codes(enum.IntEnum):
    """windows scan codes lookup"""

    sc_escape = 0x01
    sc_1 = 0x02
    sc_2 = 0x03
    sc_3 = 0x04
    sc_4 = 0x05
    sc_5 = 0x06
    sc_6 = 0x07
    sc_7 = 0x08
    sc_8 = 0x09
    sc_9 = 0x0A
    sc_0 = 0x0B
    sc_minus = 0x0C
    sc_equals = 0x0D
    sc_backspace = 0x0E
    sc_tab = 0x0F
    sc_q = 0x10
    sc_w = 0x11
    sc_e = 0x12
    sc_r = 0x13
    sc_t = 0x14
    sc_y = 0x15
    sc_u = 0x16
    sc_i = 0x17
    sc_o = 0x18
    sc_p = 0x19
    sc_bracketLeft = 0x1A
    sc_bracketRight = 0x1B
    sc_enter = 0x1C
    sc_controlLeft = 0x1D
    sc_a = 0x1E
    sc_s = 0x1F
    sc_d = 0x20
    sc_f = 0x21
    sc_g = 0x22
    sc_h = 0x23
    sc_j = 0x24
    sc_k = 0x25
    sc_l = 0x26
    sc_semicolon = 0x27
    sc_apostrophe = 0x28
    sc_grave = 0x29
    sc_shiftLeft = 0x2A
    sc_backslash = 0x2B
    sc_z = 0x2C
    sc_x = 0x2D
    sc_c = 0x2E
    sc_v = 0x2F
    sc_b = 0x30
    sc_n = 0x31
    sc_m = 0x32
    sc_comma = 0x33
    sc_preiod = 0x34
    sc_slash = 0x35
    sc_shiftRight = 0x36
    sc_numpad_multiply = 0x37
    sc_altLeft = 0x38
    sc_space = 0x39
    sc_capsLock = 0x3A
    sc_f1 = 0x3B
    sc_f2 = 0x3C
    sc_f3 = 0x3D
    sc_f4 = 0x3E
    sc_f5 = 0x3F
    sc_f6 = 0x40
    sc_f7 = 0x41
    sc_f8 = 0x42
    sc_f9 = 0x43
    sc_f10 = 0x44
    sc_numLock = 0x45
    sc_scrollLock = 0x46
    sc_numpad_7 = 0x47
    sc_numpad_8 = 0x48
    sc_numpad_9 = 0x49
    sc_numpad_minus = 0x4A
    sc_numpad_4 = 0x4B
    sc_numpad_5 = 0x4C
    sc_numpad_6 = 0x4D
    sc_numpad_plus = 0x4E
    sc_numpad_1 = 0x4F
    sc_numpad_2 = 0x50
    sc_numpad_3 = 0x51
    sc_numpad_0 = 0x52
    sc_numpad_period = 0x53
    sc_alt_printScreen = 0x54  # Alt + print screen. MapVirtualKeyEx( VK_SNAPSHOT MAPVK_VK_TO_VSC_EX 0 ) returns scancode 0x54. */
    sc_bracketAngle = 0x56  # Key between the left shift and Z. */
    sc_f11 = 0x57
    sc_f12 = 0x58
    sc_oem_1 = 0x5A  # VK_OEM_WSCTRL */
    sc_oem_2 = 0x5B  # VK_OEM_FINISH */
    sc_oem_3 = 0x5C  # VK_OEM_JUMP */
    sc_eraseEOF = 0x5D
    sc_oem_4 = 0x5E  # VK_OEM_BACKTAB */
    sc_oem_5 = 0x5F  # VK_OEM_AUTO */
    sc_zoom = 0x62
    sc_help = 0x63
    sc_f13 = 0x64
    sc_f14 = 0x65
    sc_f15 = 0x66
    sc_f16 = 0x67
    sc_f17 = 0x68
    sc_f18 = 0x69
    sc_f19 = 0x6A
    sc_f20 = 0x6B
    sc_f21 = 0x6C
    sc_f22 = 0x6D
    sc_f23 = 0x6E
    sc_oem_6 = 0x6F  # VK_OEM_PA3 */
    sc_katakana = 0x70
    sc_oem_7 = 0x71  # VK_OEM_RESET */
    sc_f24 = 0x76
    sc_sbcschar = 0x77
    sc_convert = 0x79
    sc_nonconvert = 0x7B  # VK_OEM_PA1 */

    sc_media_previous = 0xE010
    sc_media_next = 0xE019
    sc_numpad_enter = 0xE01C
    sc_controlRight = 0xE01D
    sc_volume_mute = 0xE020
    sc_launch_app2 = 0xE021
    sc_media_play = 0xE022
    sc_media_stop = 0xE024
    sc_volume_down = 0xE02E
    sc_volume_up = 0xE030
    sc_browser_home = 0xE032
    sc_numpad_divide = 0xE035
    sc_printScreen = 0xE037
    #
    # sc_printScreen:
    # - make: 0xE02A 0xE037
    # - break: 0xE0B7 0xE0AA
    # - MapVirtualKeyEx( VK_SNAPSHOT MAPVK_VK_TO_VSC_EX 0 ) returns scancode 0x54;
    # - There is no VK_KEYDOWN with VK_SNAPSHOT.

    sc_altRight = 0xE038
    sc_cancel = 0xE046  # CTRL + Pause */
    sc_home = 0xE047
    sc_arrowUp = 0xE048
    sc_pageUp = 0xE049
    sc_arrowLeft = 0xE04B
    sc_arrowRight = 0xE04D
    sc_end = 0xE04F
    sc_arrowDown = 0xE050
    sc_pageDown = 0xE051
    sc_insert = 0xE052
    sc_delete = 0xE053
    sc_metaLeft = 0xE05B
    sc_metaRight = 0xE05C
    sc_application = 0xE05D
    sc_power = 0xE05E
    sc_sleep = 0xE05F
    sc_wake = 0xE063
    sc_browser_search = 0xE065
    sc_browser_favorites = 0xE066
    sc_browser_refresh = 0xE067
    sc_browser_stop = 0xE068
    sc_browser_forward = 0xE069
    sc_browser_back = 0xE06A
    sc_launch_app1 = 0xE06B
    sc_launch_email = 0xE06C
    sc_launch_media = 0xE06D

    sc_pause = 0xE11D45

    # sc_pause:
    # - make: 0xE11D 45 0xE19D C5
    # - make in raw input: 0xE11D 0x45
    # - break: none
    # - No repeat when you hold the key down
    # - There are no break so I don't know how the key down/up is expected to work. Raw input sends "keydown" and "keyup" messages and it appears that the keyup message is sent directly after the keydown message (you can't hold the key down) so depending on when GetMessage or PeekMessage will return messages you may get both a keydown and keyup message "at the same time". If you use VK messages most of the time you only get keydown messages but some times you get keyup messages too.
    # - when pressed at the same time as one or both control keys generates a 0xE046 (sc_cancel) and the string for that scancode is "break".


class KeyMap:
    _g_virtual_code_to_key = {}  # map of keyboard virtual codes to the key
    _g_scan_code_to_key = {}  # map of (scancode, extended) to the key
    _key_map = {}

    @staticmethod
    def register(key: Key):
        assert key.lookup_name
        if key.name in KeyMap._key_map:
            return  # already registered (by special mapping)

        if key.virtual_code > 0:
            if key.virtual_code not in KeyMap._g_virtual_code_to_key:
                KeyMap._g_virtual_code_to_key[key.virtual_code] = key

        index = (key.scan_code, key.is_extended)
        if index not in KeyMap._g_scan_code_to_key.keys():
            KeyMap._g_scan_code_to_key[index] = key
            if key.name:
                name = key.lookup_name.lower().replace(" ", "")
                if name:
                    KeyMap._key_map[name] = key

    @staticmethod
    def find(scan_code, is_extended):
        """does a key lookup by scan code and extended key status"""
        lookup = (scan_code, is_extended)
        if lookup in KeyMap._g_map:
            return KeyMap._g_map[lookup].duplicate()
        if lookup not in KeyMap._g_scan_code_to_key.keys():
            # see if we can add it
            key = KeyMap.get_key(scan_code, is_extended)
            if key:
                KeyMap._g_scan_code_to_key[lookup] = key
                return key.duplicate()
            return None
        key = KeyMap._g_scan_code_to_key.get((scan_code, is_extended), None)
        if key:
            return key.duplicate()
        return None

    @staticmethod
    def icon(key: Key):
        """gets an icon for the given key if the key has one"""
        data = None
        if key.is_mouse:
            data = "mdi.mouse"
        else:
            lookup_name = key.lookup_name
            if lookup_name in KeyMap._g_icon_map:
                data = KeyMap._g_icon_map[lookup_name]
        if data:
            if isinstance(data, str):
                return gremlin.util.load_icon(data)
            icon_name, icon_color = data
            return gremlin.util.load_icon(icon_name, icon_color)
        return None

    @staticmethod
    def find_virtual(virtual_code):
        if virtual_code in KeyMap._g_virtual_code_to_key:
            return KeyMap._g_virtual_code_to_key[virtual_code].duplicate()
        return None

    @staticmethod
    def find_by_name(name):
        name = name.replace(" ", "").lower()
        if name in KeyMap._g_translate_names:
            name = KeyMap._g_translate_names[name]
        if name in KeyMap._key_map:
            return KeyMap._key_map[name].duplicate()
        return None

    @staticmethod
    def from_event(event):
        """returns a key based on a keyboard event"""
        try:
            if event:
                scan_code = event.identifier[0]
                extended = event.identifier[1]
                key = KeyMap.find(scan_code, extended)
                if not key and event.virtual_code > 0:
                    key = KeyMap.find_virtual(event.virtual_code)
                if key is None:
                    syslog.error(f"KEY: Don't know how to handle event: 0x{scan_code:02X} ({scan_code}) extended: {extended}")
                return key
        except Exception as ex:
            syslog.error(f"KEY: error: invalid event: {ex}")
        syslog.error("KEY: invalid event")
        return None

    @staticmethod
    def from_message_key(scan_code, is_extended):
        """returns a key from the message key (used in pickle ops)"""

        key = KeyMap.find(scan_code, is_extended)
        if key is None:
            syslog.error(f"KEY: Don't know how to message_key: 0x{scan_code:02X} ({scan_code}) extended: {is_extended}")
        return key

    @staticmethod
    def scan_code_to_virtual_code(scan_code, is_extended):
        """Returns the virtual code corresponding to the given scan code.

        :param scan_code scan code value to translate
        :param is_extended whether or not the scan code is extended
        :return virtual code corresponding to the given scan code

        https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-mapvirtualkeyexw

        """

        if scan_code:
            value = scan_code
            if is_extended:
                value = 0xE0 << 8 | scan_code

            virtual_code = _map_virtual_key_ex(value, 3, _get_keyboard_layout(0))
            return virtual_code
        return None

    @staticmethod
    def virtual_code_to_scan_code(virtual_code):
        scan_code = _map_virtual_key_ex(virtual_code, 4, _get_keyboard_layout(0))
        return scan_code

    @staticmethod
    def virtual_input_to_unicode(virtual_code, scan_code=0):
        """Returns the unicode character corresponding to a given virtual code.

        :param virtual_code virtual code for which to return a unicode character
        :return unicode character corresponding to the given virtual code
        """

        if not virtual_code:
            return None

        keyboard_layout = _get_keyboard_layout(0)
        output_buffer = ctypes.create_unicode_buffer(8)
        state_buffer = ctypes.create_string_buffer(256)

        # Translate three times to get around dead keys showing up in funny ways
        # as the translation takes them into account for future keys
        for _ in range(5):
            state = _to_unicode_ex(virtual_code, scan_code, state_buffer, output_buffer, 8, 0, keyboard_layout)
            if state > 0:
                break

        if state == 0:
            # resolve manually
            name = None
            for p_name, p_scan_code, p_extended, p_virtual_code in KeyMap._g_name_map.values():
                if scan_code == p_scan_code and virtual_code == p_virtual_code:
                    name = p_name
                    break

            if not name:
                name = f"Key 0x{scan_code:02X}({scan_code:02}) VK {virtual_code:X}))"
            return name
        return output_buffer.value.upper()

    @staticmethod
    def get_key(scan_code, is_extended):
        virtual_code = KeyMap.scan_code_to_virtual_code(scan_code, is_extended)
        if virtual_code != 0:
            name = KeyMap.virtual_input_to_unicode(virtual_code, scan_code)
            return Key(name, scan_code, is_extended, virtual_code)
        return None

    @staticmethod
    def get_media_keys() -> list:
        """gets the media keys"""
        lookup_names = [name for name in KeyMap._g_name_map.keys() if name.startswith("media")]
        keys = [KeyMap.find_by_name(name) for name in lookup_names]
        return keys

    @staticmethod
    def get_mouse_keys() -> list:
        """gets the mouse keys"""
        keys = []
        for button in MouseButton:
            if button in (MouseButton.NotSet, MouseButton.Wheel, MouseButton.HWheel):
                # not user selectable buttons
                continue
            lookup_name = MouseButton.to_lookup_string(button)
            key = KeyMap.find_by_name(lookup_name)
            keys.append(key)
        return keys

    @staticmethod
    def get_name(key: Key):
        """gets a translated or short name for a key"""
        short_name = key.name
        if key.is_mouse:
            short_name = MouseButton.to_short_name(key.mouse_button)
        return short_name

    @staticmethod
    def get_description(key: Key, extended=False) -> str:
        """gets a description for the key, if extended, includes hex codes"""
        if key._is_mouse:
            return key.name
        if extended:
            # mouse keys don't have extended data because they have no scan codes
            return key.debug_name
        name = key.lookup_name
        if name in KeyMap._key_description_lookup:
            return KeyMap._key_description_lookup[name]
        return key.name

    _key_description_lookup = {
        "mouse_1": "Left Button (1)",
        "mouse_2": "Right Button (2)",
        "mouse_3": "Middle Button (3)",
        "mouse_4": "Forward Button (4)",
        "mouse_5": "Back Button (5)",
        "wheel_up": "Mouse Wheel Up",
        "wheel_down": "Mouse Wheel Down",
        "wheel_left": "Mouse Wheel Left",
        "wheel_right": "Mouse Wheel Right",
        "mouse_d_1": "Left Dclick (1)",
        "mouse_d_2": "Right Dclick (2)",
        "mouse_d_3": "Middle Dclick (3)",
        "mediaprevtrack": "Previous Track",
        "mediaplay": "Play",
        "medianexttrack": "Next Track",
        "mediavolmute": "Volume Mute Toggle",
        "mediavolup": "Volume Increase",
        "mediavoldn": "Volume Decrease",
    }

    @staticmethod
    def unicode_to_key(character):
        """Returns a Key instance corresponding to the given character.

        :param character the character for which to generate a Key instance
        :return Key instance for the given character, or None if an error occurred
        """
        if len(character) != 1:
            return None

        virtual_code = _vk_key_scan_ex(character, _get_keyboard_layout(0)) & 0x00FF
        if virtual_code == 0xFF:
            return None

        code_value = _map_virtual_key_ex(virtual_code, 4, _get_keyboard_layout(0))
        scan_code = code_value & 0xFF
        is_extended = False
        if code_value << 8 & 0xE0 or code_value << 8 & 0xE1:
            is_extended = True
        return Key(character, scan_code, is_extended, virtual_code)

    @staticmethod
    def get_latched_key(keys):
        """derives a single latched key from a set of keys"""

        modifier_map = {}
        modifiers = KeyMap._keyboard_modifiers
        for key_name in modifiers:
            modifier_map[key_name] = []

        # primary keys
        primary_keys = []
        modifier_keys = []
        data = []
        # create output - place modifiers up front
        for key in keys:
            item = (key.scan_code, key.is_extended)
            lookup_name = key.lookup_name
            if lookup_name in modifiers:
                modifier_map[lookup_name].append(item)
                modifier_keys.append(key)
            else:
                data.append(item)
                primary_keys.append(key)

        # latched key - pick one
        if primary_keys:
            return_key = primary_keys[0]
        elif modifier_keys:
            return_key = modifier_keys[0]
        else:
            return_key = None

        if return_key:
            latched = list(set(keys))  # remove any duplicates
            latched.remove(return_key)  # remove self
            return_key.latched_keys = latched

        return return_key

    @staticmethod
    def translate(keyid) -> tuple:
        """translates a key id and returns a list of equivalent keys
        this is to map similar keys together
        :param keyid (scan_code, is_extended)
        :returns ((scan_code, is_extended), virtual_code)
        """
        # flip the extended bit to force numlock OFF for numeric keypad so we always get the numeric keys
        scan_code, is_extended = keyid
        vk = KeyMap.scan_code_to_virtual_code(scan_code, is_extended)
        if keyid in KeyMap._g_translate_map.keys():
            result = KeyMap._g_translate_map[keyid]
            if not isinstance(result[0], tuple):
                return ((scan_code, is_extended), vk)
            return result

        return (keyid, vk)

    @staticmethod
    def translate_lookup(key_tuple) -> tuple:
        """translates a key id and returns a list of equivalent keys
        this is to map similar keys together
        :param keyid (scan_code, is_extended)
        :returns (scan_code, is_extended)
        """
        # flip the extended bit to force numlock OFF for numeric keypad so we always get the numeric keys
        if key_tuple in KeyMap._g_map:
            return key_tuple
        if key_tuple in KeyMap._g_translate_map:
            key_trans, _ = KeyMap._g_translate_map[key_tuple]
            return key_trans
        return key_tuple

    @staticmethod
    def reverse_translate(key_tuple) -> tuple:
        if not KeyMap._g_reverse_translate_map:
            for key_id, data in KeyMap._g_translate_map.items():
                t_key, vk = data
                KeyMap._g_reverse_translate_map[t_key] = key_id

        if key_tuple in KeyMap._g_reverse_translate_map:
            return KeyMap._g_reverse_translate_map[key_tuple]

        return None

    @staticmethod
    def vk_lookup(key_tuple):
        """gets a virtual key from (scancode, extended)"""
        scan_code, is_extended = key_tuple
        vk = KeyMap.scan_code_to_virtual_code(scan_code, is_extended)
        return vk

    @staticmethod
    def keyid_tostring(keyid):
        scan_code, is_extended = keyid
        if isinstance(scan_code, tuple):
            # source is (scan_code, extended), virtual_code
            scan_code, is_extended = scan_code
        return f"({scan_code} 0x{scan_code:X}, {is_extended})"

    @staticmethod
    def get_vk_keyboard_state(virtual_code):
        """get the hardware keyboard state by virtual key"""
        return (user32.GetAsyncKeyState(virtual_code) & 1) != 0  # true if the key is pressed

    @staticmethod
    def get_keyboard_state(scan_code, is_extended):
        """gets the hardware keyboard state by scan code"""
        virtual_code = KeyMap.scan_code_to_virtual_code(scan_code, is_extended)
        return KeyMap.get_vk_keyboard_state(virtual_code)

    @staticmethod
    def numlock_state():
        """gets the state of the numlock key"""
        return KeyMap.get_vk_keyboard_state(win32con.VK_NUMLOCK)

    @staticmethod
    def set_numlock_state(value):
        state = KeyMap.numlock_state()
        if state != value:
            KeyMap.toggle_numlock()

    @staticmethod
    def toggle_numlock():
        import gremlin.sendinput

        # key down
        flags = win32con.KEYEVENTF_EXTENDEDKEY
        gremlin.sendinput.send_key(win32con.VK_NUMLOCK, 0x45, flags, use_profile_target=False)

        # key up
        flags |= win32con.KEYEVENTF_KEYUP
        gremlin.sendinput.send_key(win32con.VK_NUMLOCK, 0x45, flags, use_profile_target=False)

    # holds the number pad scan codes
    _g_numpad_codes = (
        win32con.VK_NUMPAD0,
        win32con.VK_NUMPAD1,
        win32con.VK_NUMPAD2,
        win32con.VK_NUMPAD3,
        win32con.VK_NUMPAD4,
        win32con.VK_NUMPAD5,
        win32con.VK_NUMPAD6,
        win32con.VK_NUMPAD7,
        win32con.VK_NUMPAD8,
        win32con.VK_NUMPAD9,
    )

    _g_translate_map = {
        (0x52, True): ((0x52, False), win32con.VK_NUMPAD0),  # make all numpad keys report as numpad
        (0x4F, True): ((0x4F, False), win32con.VK_NUMPAD1),
        (0x50, True): ((0x50, True), win32con.VK_DOWN),  # down arrow
        (0x51, True): ((0x51, False), win32con.VK_NUMPAD3),
        (0x4B, True): ((0x4B, True), win32con.VK_LEFT),  # left arrow
        (0x4C, True): ((0x4C, False), win32con.VK_NUMPAD5),
        (0x4D, True): ((0x4D, True), win32con.VK_RIGHT),  # right arrow
        (0x47, True): ((0x47, False), win32con.VK_NUMPAD7),
        (0x48, True): ((0x48, True), win32con.VK_UP),  # up arrow
        (0x49, True): ((0x49, False), win32con.VK_NUMPAD9),
        (0x52, False): ((0x52, False), win32con.VK_NUMPAD0),
        (0x4F, False): ((0x4F, False), win32con.VK_NUMPAD1),
        (0x50, False): ((0x50, False), win32con.VK_NUMPAD2),
        (0x51, False): ((0x51, False), win32con.VK_NUMPAD3),
        (0x4B, False): ((0x4B, False), win32con.VK_NUMPAD4),
        (0x4C, False): ((0x4C, False), win32con.VK_NUMPAD5),
        (0x4D, False): ((0x4D, False), win32con.VK_NUMPAD6),
        (0x47, False): ((0x47, False), win32con.VK_NUMPAD7),
        (0x48, False): ((0x48, False), win32con.VK_NUMPAD8),
        (0x49, False): ((0x49, False), win32con.VK_NUMPAD9),
        (0x37, True): ((0x37, True), win32con.VK_SNAPSHOT),
        (0x36, True): ((0x36, False), win32con.VK_RSHIFT),  # combine rshift and rshift 2
    }

    _g_reverse_translate_map = {}

    _g_map = {}

    _g_name_map = {
        # Function keys  (name, scancode, extended, virtual code)
        "f1": ("F1", 0x3B, False, win32con.VK_F1),
        "f2": ("F2", 0x3C, False, win32con.VK_F2),
        "f3": ("F3", 0x3D, False, win32con.VK_F3),
        "f4": ("F4", 0x3E, False, win32con.VK_F4),
        "f5": ("F5", 0x3F, False, win32con.VK_F5),
        "f6": ("F6", 0x40, False, win32con.VK_F6),
        "f7": ("F7", 0x41, False, win32con.VK_F7),
        "f8": ("F8", 0x42, False, win32con.VK_F8),
        "f9": ("F9", 0x43, False, win32con.VK_F9),
        "f10": ("F10", 0x44, False, win32con.VK_F10),
        "f11": ("F11", 0x57, False, win32con.VK_F11),
        "f12": ("F12", 0x58, False, win32con.VK_F12),
        "f13": ("F13", 0x64, False, win32con.VK_F13),
        "f14": ("F14", 0x65, False, win32con.VK_F14),
        "f15": ("F15", 0x66, False, win32con.VK_F15),
        "f16": ("F16", 0x67, False, win32con.VK_F16),
        "f17": ("F17", 0x68, False, win32con.VK_F17),
        "f18": ("F18", 0x69, False, win32con.VK_F18),
        "f19": ("F19", 0x6A, False, win32con.VK_F19),
        "f20": ("F20", 0x6B, False, win32con.VK_F20),
        "f21": ("F21", 0x6C, False, win32con.VK_F21),
        "f22": ("F22", 0x6D, False, win32con.VK_F22),
        "f23": ("F23", 0x6E, False, win32con.VK_F23),
        "f24": ("F24", 0x76, False, win32con.VK_F24),
        # Control keys
        "printscreen": ("Print Screen", 0x37, True, win32con.VK_SNAPSHOT),
        "scrolllock": ("Scroll Lock", 0x46, False, win32con.VK_SCROLL),
        "pause": ("Pause", 0x45, False, win32con.VK_PAUSE),
        # 6 control block
        "insert": ("Insert", 0x52, True, win32con.VK_INSERT),
        "home": ("Home", 0x47, True, win32con.VK_HOME),
        "pageup": ("PageUp", 0x49, True, win32con.VK_PRIOR),
        "delete": ("Delete", 0x53, True, win32con.VK_DELETE),
        "end": ("End", 0x4F, True, win32con.VK_END),
        "pagedown": ("PageDown", 0x51, True, win32con.VK_NEXT),
        # Arrow keys
        "up": ("Up", 0x48, True, win32con.VK_UP),
        "left": ("Left", 0x4B, True, win32con.VK_LEFT),
        "down": ("Down", 0x50, True, win32con.VK_DOWN),
        "right": ("Right", 0x4D, True, win32con.VK_RIGHT),
        # Numpad
        "numlock": ("NumLock", 0x45, True, win32con.VK_NUMLOCK),
        "npdivide": ("Numpad / (FSlash)", 0x35, True, win32con.VK_DIVIDE),
        "npmultiply": ("Numpad *", 0x37, False, win32con.VK_MULTIPLY),
        "npminus": ("Numpad -", 0x4A, False, win32con.VK_SUBTRACT),
        "npplus": ("Numpad +", 0x4E, False, win32con.VK_ADD),
        "npenter": ("Numpad Enter", 0x1C, True, win32con.VK_SEPARATOR),
        "npdelete": ("Numpad Delete", 0x53, False, win32con.VK_DECIMAL),
        "np0": ("Numpad 0", 0x52, False, win32con.VK_NUMPAD0),
        "np1": ("Numpad 1", 0x4F, False, win32con.VK_NUMPAD1),
        "np2": ("Numpad 2", 0x50, False, win32con.VK_NUMPAD2),
        "np3": ("Numpad 3", 0x51, False, win32con.VK_NUMPAD3),
        "np4": ("Numpad 4", 0x4B, False, win32con.VK_NUMPAD4),
        "np5": ("Numpad 5", 0x4C, False, win32con.VK_NUMPAD5),
        "np6": ("Numpad 6", 0x4D, False, win32con.VK_NUMPAD6),
        "np7": ("Numpad 7", 0x47, False, win32con.VK_NUMPAD7),
        "np8": ("Numpad 8", 0x48, False, win32con.VK_NUMPAD8),
        "np9": ("Numpad 9", 0x49, False, win32con.VK_NUMPAD9),
        # Misc keys
        "backspace": ("Backspace", 0x0E, False, win32con.VK_BACK),
        "space": ("Space", 0x39, False, win32con.VK_SPACE),
        "tab": ("Tab", 0x0F, False, win32con.VK_TAB),
        "capslock": ("CapsLock", 0x3A, False, win32con.VK_CAPITAL),
        "leftshift": ("Left Shift", 0x2A, False, win32con.VK_LSHIFT),
        "leftcontrol": ("Left Control", 0x1D, False, win32con.VK_LCONTROL),
        "leftwin": ("Left Win", 0x5B, True, win32con.VK_LWIN),
        "leftalt": ("Left Alt", 0x38, False, win32con.VK_LMENU),
        # Right shift key appears to exist in both extended and
        # non-extended version
        "rightshift": ("Right Shift", 0x36, True, win32con.VK_RSHIFT),
        "rightshift2": ("Right Shift", 0x2A, True, win32con.VK_RSHIFT),
        # "rightshift2": ("Right Shift", 0x36, True, win32con.VK_RSHIFT),
        "rightcontrol": ("Right Control", 0x1D, True, win32con.VK_RCONTROL),
        "rightwin": ("Right Win", 0x5C, True, win32con.VK_RWIN),
        "rightalt": ("Right Alt", 0x38, True, win32con.VK_RMENU),
        "rightalt2": ("Right Alt", 0x1D, True, win32con.VK_RMENU),
        "apps": ("Apps", 0x5D, True, win32con.VK_APPS),
        "enter": ("Enter", 0x1C, False, win32con.VK_RETURN),
        "esc": ("Esc", 0x01, False, win32con.VK_ESCAPE),
        "\\": ("\\", 0x2B, False, 0xDC),
        "mediaprevtrack": ("Prev Track", 0x23, True, win32con.VK_MEDIA_PREV_TRACK),
        # "mediaplay": ("Play", 0x22, True, win32con.VK_PLAY),
        "mediapause": ("Play/Pause", 0x22, True, win32con.VK_MEDIA_PLAY_PAUSE),
        "medianexttrack": ("Next Track", 0x21, True, win32con.VK_MEDIA_NEXT_TRACK),
        "mediavolmute": ("Mute", 0x20, True, win32con.VK_VOLUME_MUTE),
        "mediavolup": ("Volume Up", 0x30, True, win32con.VK_VOLUME_UP),
        "mediavoldn": ("Volume Down", 0x1E, True, win32con.VK_VOLUME_DOWN),
    }

    # equivalent keys names
    _g_translate_names = {"rightalt2": "rightalt"}

    # icons to use for a key, (lookup_name, (icon, icon_color))
    _g_icon_map = {
        "medianexttrack": "mdi.skip-next",
        "mediaprevtrack": "mdi.skip-previous",
        "mediavolmute": "mdi.volume-mute",
        "mediavolup": "mdi.volume-plus",
        "mediavoldn": "mdi.volume-minus",
        "mediaplay": "ei.play-alt",
        "mediapause": "ei.pause-alt",
        "mouse_1": "mdi.mouse",
        "mouse_2": "mdi.mouse",
        "mouse_3": "mdi.mouse",
        "mouse_d_1": "mdi.mouse",
        "mouse_d_2": "mdi.mouse",
        "mouse_d_3": "mdi.mouse",
        "mouse_4": "mdi.mouse",
        "mouse_5": "mdi.mouse",
        "wheel_up": "mdi.mouse",
        "wheel_down": "mdi.mouse",
        "wheel_left": "mdi.mouse",
        "wheel_right": "mdi.mouse",
    }

    # list of toggle keys (virtual codes)
    _g_toggle_keys = [win32con.VK_SCROLL]

    _keyboard_special = list(_g_name_map.keys())
    _keyboard_modifiers = ["leftshift", "leftcontrol", "leftalt", "rightshift", "rightshift2", "rightcontrol", "rightalt", "rightalt2", "leftwin", "rightwin"]

    # list of mouse keys
    _keyboard_mouse = [
        "mouse_1",
        "mouse_2",
        "mouse_3",
        "mouse_d_1",
        "mouse_d_2",
        "mouse_d_3",
        "mouse_4",
        "mouse_5",
        "wheel_up",
        "wheel_down",
        "wheel_left",
        "wheel_right",
    ]


# populate special mouse keys
for mouse_button in MouseButton:
    # double click adds 0x100 to the code
    # mouse codes add 0x1000 to the code

    code = mouse_button.value
    scan_code = 0x1000 + code  # button code
    is_extended = False
    name = MouseButton.to_string(mouse_button)
    lookup_name = MouseButton.to_lookup_string(mouse_button)
    key = Key(name, scan_code, is_extended, 0, True)
    key._lookup_name = lookup_name
    KeyMap.register(key)


# Populate the scan code based lookup table
for name_, data in KeyMap._g_name_map.items():
    if name_ in KeyMap._g_translate_names:
        # skip equivalents
        continue
    key = Key(*data)
    key._lookup_name = name_
    KeyMap._g_map[(data[1], data[2])] = key
    KeyMap.register(key)

# register regular scan codes
for enum_code_value in scan_codes:
    code_value = enum_code_value.value
    scan_code = code_value & 0xFF
    is_extended = False
    if code_value << 8 & 0xE0 or code_value << 8 & 0xE1:
        is_extended = True
    if (scan_code, is_extended) not in KeyMap._g_scan_code_to_key:
        virtual_code = KeyMap.scan_code_to_virtual_code(scan_code, is_extended)
        if virtual_code > 0:
            # only store keys that have a virtual key code
            name = KeyMap.virtual_input_to_unicode(virtual_code, scan_code)
            key = Key(name, scan_code, is_extended, virtual_code)
            KeyMap.register(key)
        else:
            name = enum_code_value.name
            key = Key(name, scan_code, is_extended, 0)
            KeyMap.register(key)
