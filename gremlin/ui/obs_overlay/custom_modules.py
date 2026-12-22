"""Load approved page modules and keep their widget changes in the live layout."""

import copy
import logging
import sys
from pathlib import Path
from uuid import uuid4

from PySide6 import QtCore

import gremlin.config
from gremlin.overlay_api import _registered_callbacks
from gremlin.telemetry import TelemetryHub

from .qt_guard import on_ui

log = logging.getLogger("system")
_CONFIG_KEY = "overlay_trusted_module_paths"


def module_path(path):
    return Path(path).expanduser().resolve()


def approve_module(path):
    resolved = module_path(path)
    if resolved.suffix.casefold() != ".py" or not resolved.is_file():
        raise ValueError("Choose an existing Python (.py) file.")
    configuration = gremlin.config.Configuration()
    approved = configuration._get_data(_CONFIG_KEY, [])
    if not isinstance(approved, list):
        approved = []
    if str(resolved) not in approved:
        configuration._set_data(_CONFIG_KEY, [*approved, str(resolved)])
    return str(resolved)


def _find(items, name, kind):
    for item in items:
        if item["id"] == name:
            return item
    key = str(name).strip().casefold()
    matches = [item for item in items if str(item.get("name") or item.get("label") or "").casefold() == key]
    if len(matches) != 1:
        raise LookupError(f"{kind} {name!r} is missing or ambiguous. Use a unique name or ID.")
    return matches[0]


class Widget:
    def __init__(self, runtime, item, page_id):
        self._runtime = runtime
        self.id = item["id"]
        self._page_id = page_id

    def update(self, *, style=None, **fields):
        """Change the live widget's properties or replace a state binding."""
        from .model import WIDGET_STATE_BINDINGS, normalize_toggle_binding

        if set(fields) - {"label", "visible", "x", "y", "w", "h", "rotation", *WIDGET_STATE_BINDINGS}:
            raise ValueError("Supported properties are label, visible, x, y, w, h, rotation, style, "
                             "enabled_binding, visibility_binding, and flash_binding.")
        for key in WIDGET_STATE_BINDINGS:
            if key in fields:
                if fields[key] is not None and not isinstance(fields[key], dict):
                    raise TypeError(f"{key} must be a dictionary or None.")
                fields[key] = normalize_toggle_binding(fields[key])
        self._runtime.update_widget(self._page_id, self.id, fields, style or {})

    @property
    def enabled_binding(self):
        """Return a copy of the live enabled binding."""
        return self._state_binding("enabled_binding")

    @property
    def visibility_binding(self):
        """Return a copy of the live visibility binding."""
        return self._state_binding("visibility_binding")

    @property
    def flash_binding(self):
        """Return a copy of the annunciator's flash enable input."""
        return self._state_binding("flash_binding")

    def _state_binding(self, key):
        from .model import normalize_toggle_binding

        item = self._runtime.widget(self._page_id, self.id)
        binding = dict(item.get(key) or {})
        binding.pop("_overlay_module_values", None)
        return copy.deepcopy(normalize_toggle_binding(binding))

    @property
    def enabled(self):
        from .bindings import widget_is_enabled

        return widget_is_enabled(self._runtime.widget(self._page_id, self.id))

    @property
    def visible(self):
        from .bindings import widget_is_live_visible

        return widget_is_live_visible(self._runtime.widget(self._page_id, self.id))

    def show(self):
        self.update(visible=True)

    def hide(self):
        self.update(visible=False)

    def link_to(self, page):
        """Set the Web page this button opens in the browser."""
        from .model import BUTTON_WIDGET_TYPES, is_websocket_mode

        item = self._runtime.widget(self._page_id, self.id)
        if item["type"] not in BUTTON_WIDGET_TYPES:
            raise ValueError("Only buttons can link to another Web page.")
        target = _find(self._runtime.scene.pages, page, "Page")
        if target["id"] == self._page_id or not is_websocket_mode(target["canvas"]):
            raise ValueError("Choose a different Web page as the link target.")
        self.update(style={"web_target_page_id": target["id"]})

    def set_range(self, minimum, maximum, *, needle=0):
        """Adjust the displayed range, and the selected needle's input range on a custom gauge."""
        item = self._runtime.widget(self._page_id, self.id)
        minimum, maximum = float(minimum), float(maximum)
        if not 0 < maximum - minimum < float("inf"):
            raise ValueError("The maximum must be greater than the minimum and both must be finite.")
        if item["type"] == "custom_gauge":
            gauge = copy.deepcopy(item["style"]["gauge"])
            gauge.update(scale_min=minimum, scale_max=maximum)
            gauge["needles"][needle].update(input_min=minimum, input_max=maximum)
            self.update(style={"gauge": gauge})
        elif item["type"].endswith("_tape"):
            self.update(style={"tape_min": minimum, "tape_max": maximum})
        else:
            self.update(style={"value_min": minimum, "value_max": maximum, "range_auto": False})


class Page:
    def __init__(self, runtime, page):
        self._runtime = runtime
        self.id = page["id"]
        self.name = page["name"]

    def widget(self, name):
        page = self._runtime.scene.page_by_id(self.id)
        if page is None:
            raise LookupError(f"Page {self.name!r} is no longer available.")
        return Widget(self._runtime, _find(page["widgets"], name, "Widget"), self.id)


class Context:
    def __init__(self, runtime, page):
        self._runtime = runtime
        self.page = Page(runtime, page)

    def find_page(self, name):
        return Page(self._runtime, _find(self._runtime.scene.pages, name, "Page"))

    def publish(self, name, value):
        """Publish a number, string, boolean, or None to a Custom module binding on this page."""
        name = str(name).strip()
        if not name or value is not None and not isinstance(value, (bool, int, float, str)):
            raise ValueError("Publish a named number, string, boolean, or None.")
        if self._runtime.active:
            self._runtime.values[self.page.id][name] = value


class OverlayModuleRuntime(QtCore.QObject):
    def __init__(self, scene):
        super().__init__(scene)
        self.scene = scene
        self.active = False
        self.values = {}
        self.status = {}
        self._loaded = []
        self._telemetry = {}
        self._input = []
        self._lamp_colors = {}
        self._clicks = {}
        self._changes = {}
        self._projected = {}
        self._patches = {}
        self._generation = 0

    def start(self):
        self.stop()
        self.status.clear()
        self.active = True
        selected_pages = [page for page in self.scene.pages if page["canvas"].get("custom_module_path")]
        self.values = {page["id"]: {} for page in selected_pages}
        for page in selected_pages:
            self._load(page)
        for address, handlers in self._telemetry.items():
            args = TelemetryHub().latest(address)
            if args is not None:
                self._dispatch(handlers, *args)
        if self._telemetry:
            events = TelemetryHub.events()
            events.message_received.connect(self._on_telemetry, QtCore.Qt.ConnectionType.QueuedConnection)
        if self._input:
            from gremlin.event_handler import EventListener

            events = EventListener()
            events.joystick_event.connect(self._on_input)
            events.keyboard_event.connect(self._on_input)
        widget_ids = {item["id"] for page in selected_pages for item in page["widgets"]}
        if widget_ids:
            self.scene.module_widgets_changed.emit(widget_ids)

    def _load(self, page):
        from gremlin.user_plugin import load_module

        page_id = page["id"]
        name = f"_gex_overlay_{uuid4().hex}"
        try:
            path = module_path(page["canvas"]["custom_module_path"])
            approved = gremlin.config.Configuration()._get_data(_CONFIG_KEY, [])
            if not path.is_file() or path.suffix.casefold() != ".py":
                raise ValueError(f"Python file is missing: {path}")
            if not isinstance(approved, list) or str(path) not in approved:
                raise ValueError("Choose the Python file in the page’s Canvas inspector to approve it on this PC.")
            module = load_module(name, str(path))
            self._loaded.append(name)
            context = Context(self, page)
            self.status[page_id] = f"Loaded {path.name}"
            starts = []
            for function in vars(module).values():
                if not callable(function) or getattr(function, "__module__", None) != name:
                    continue
                for kind, filters in _registered_callbacks(function):
                    handler = (context, function)
                    if kind == "start":
                        starts.append(handler)
                    elif kind == "telemetry":
                        self._telemetry.setdefault(filters[0], []).append(handler)
                    elif kind == "input":
                        self._input.append((filters, handler))
                    elif kind == "annunciator_color":
                        from .model import annunciator_button_mode

                        lamps = [w for w in page["widgets"] if annunciator_button_mode(w)]
                        try:
                            target = _find(lamps, filters[0], "Annunciator")
                        except LookupError as error:
                            self.status[page_id] = str(error)
                            log.warning("Overlay/Web lamp handler on %s: %s", page["name"], error)
                        else:
                            self._lamp_colors[page_id, target["id"]] = self._lamp_callback(context, function)
                    elif kind in ("widget_click", "widget_change"):
                        from .model import BUTTON_WIDGET_TYPES

                        is_click = kind == "widget_click"
                        types = BUTTON_WIDGET_TYPES if is_click else ("axis_fader", "rocker_2way")
                        controls = [widget for widget in page["widgets"] if widget["type"] in types]
                        try:
                            target = _find(controls, filters[0], "Button" if is_click else "Fader or rocker")
                        except LookupError as error:
                            self.status[page_id] = str(error)
                            log.warning("Overlay/Web control handler on %s: %s", page["name"], error)
                        else:
                            handlers = self._clicks if is_click else self._changes
                            handlers.setdefault((page_id, target["id"]), []).append(handler)
            self._dispatch(starts)
        except (Exception, SystemExit) as error:
            sys.modules.pop(name, None)
            self.status[page_id] = str(error)
            log.exception("Could not load Overlay/Web module for %s", page["name"])

    def stop(self):
        if not self.active:
            return
        self.active = False
        self._generation += 1
        if self._telemetry:
            TelemetryHub.events().message_received.disconnect(self._on_telemetry)
        if self._input:
            from gremlin.event_handler import EventListener

            events = EventListener()
            events.joystick_event.disconnect(self._on_input)
            events.keyboard_event.disconnect(self._on_input)
        for name in self._loaded:
            sys.modules.pop(name, None)
        changed = set(self._projected) | self._patches.keys()
        self._loaded.clear()
        self._telemetry.clear()
        self._input.clear()
        self._lamp_colors.clear()
        self._clicks.clear()
        self._changes.clear()
        self.values.clear()
        self._projected.clear()
        self._patches.clear()
        if changed:
            self.scene.module_widgets_changed.emit(changed)

    @QtCore.Slot(str, object)
    def _on_telemetry(self, address, args):
        if self.active:
            self._dispatch(self._telemetry.get(address, ()), *args)

    def _on_input(self, event):
        kind = event.event_type.name.casefold()
        handlers = [
            handler for (guid, input_type, identifier), handler in self._input
            if (guid is None or str(guid).strip("{}").casefold() == str(event.device_guid).strip("{}").casefold())
            and (input_type is None or str(getattr(input_type, "name", input_type)).casefold() == kind)
            and (identifier is None or identifier == event.identifier)
        ]
        if handlers:
            on_ui(self, self._dispatch_input, self._generation, handlers, event)

    def _dispatch_input(self, generation, handlers, event):
        if self.active and generation == self._generation:
            self._dispatch(handlers, event)

    def click_widget(self, page_id, widget_id):
        if self.active:
            self._dispatch(self._clicks.get((page_id, widget_id), ()))

    def change_widget(self, page_id, widget_id, value):
        if self.active:
            self._dispatch(self._changes.get((page_id, widget_id), ()), value)

    def _dispatch(self, handlers, *args):
        for context, function in handlers:
            try:
                function(context, *args)
            except (Exception, SystemExit) as error:
                message = f"{function.__name__}: {error}"
                if self.status.get(context.page.id) != message:
                    self.status[context.page.id] = message
                    log.exception("Overlay/Web module callback failed on %s", context.page.name)

    def _lamp_callback(self, context, function):
        from PySide6.QtGui import QColor

        def color(state, pressed):
            if not self.active:
                return None
            try:
                result = function(context, state, pressed)
                if result is None:
                    return None
                if isinstance(result, str) and QColor.isValidColorName(result):
                    return QColor(result).name()
                raise ValueError("Return a color such as #ffbb22 or None.")
            except (Exception, SystemExit) as error:
                message = f"{function.__name__}: {error}"
                if self.status.get(context.page.id) != message:
                    self.status[context.page.id] = message
                    log.exception("Overlay/Web lamp callback failed on %s", context.page.name)
                return None

        return color

    def project(self, item, page_id):
        if item is None or not self.active:
            return item
        if item["id"] in self._projected:
            return self._projected[item["id"]]
        from .bindings import _iter_widget_references

        values = self.values.get(page_id)
        patch = self._patches.get(item["id"])
        custom = values is not None and any(self._is_custom(ref) for ref in _iter_widget_references(item))
        clickable = (page_id, item["id"]) in self._clicks
        value_control = (page_id, item["id"]) in self._changes
        lamp_color = self._lamp_colors.get((page_id, item["id"]))
        if patch is None and not custom and not clickable and not value_control and not lamp_color:
            return item
        projected = dict(item)
        if patch is not None:
            fields, style = patch
            projected.update(fields)
            projected["style"] = {**item["style"], **style}
        if values is not None:
            projected = copy.deepcopy(projected)
            self._attach_values(projected, values)
        if lamp_color:
            projected["_module_lamp_color"] = lamp_color
        if clickable:
            projected["_module_clickable"] = True
        if value_control:
            projected["_module_value_control"] = True
        self._projected[item["id"]] = projected
        return projected

    def widget(self, page_id, widget_id):
        item = self.scene.widget_by_id(widget_id, page_id)
        if item is None or not self.active:
            raise LookupError(f"Widget {widget_id!r} is no longer active.")
        return self.project(item, page_id)

    def update_widget(self, page_id, widget_id, fields, style):
        item = self.widget(page_id, widget_id)
        if item["type"] == "custom_gauge" and "gauge" in style:
            style = {**style, "gauge": {**item["style"]["gauge"], **style["gauge"]}}
        if "visible" in fields:
            fields["_module_visible"] = bool(fields["visible"])
        if all(item.get(key) == val for key, val in fields.items()) and all(
            item["style"].get(key) == val for key, val in style.items()
        ):
            return
        old_fields, old_style = self._patches.get(widget_id, ({}, {}))
        self._patches[widget_id] = ({**old_fields, **copy.deepcopy(fields)}, {**old_style, **copy.deepcopy(style)})
        self._projected.pop(widget_id, None)
        self.scene.module_widgets_changed.emit({widget_id})

    def invalidate_layout(self):
        self._projected.clear()

    @staticmethod
    def _is_custom(ref):
        return ref.get("source") == "custom" or ref.get("stat") == "custom"

    def _attach_values(self, item, values):
        from .bindings import _iter_widget_references

        for ref in _iter_widget_references(item):
            if self._is_custom(ref):
                ref["_overlay_module_values"] = values
