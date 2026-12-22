"""Modal editor for the bindings of one Overlay/Web widget."""

from copy import deepcopy
from functools import partial

from PySide6 import QtCore, QtGui, QtWidgets

import gremlin.joystick_handling
import gremlin.util
from gremlin.ui.ui_common import (
    Buttons,
    Color,
    QDataCheckbox,
    QDataComboBox,
    QDataLineEdit,
    QDataPushButton,
    QDataTab,
    QGroupBox,
    QRememberDialog,
    QScrollableWidget,
    getHContainer,
)

from .bindings import (
    binding_description,
    binding_is_active_in_editor,
    binding_is_configured,
    overlay_button_choices,
    overlay_device_label,
    overlay_ids_equal,
    overlay_physical_devices,
    overlay_state_combo_fields,
    overlay_virtual_devices,
    overlay_virtual_key,
    populate_overlay_state_combo,
    visibility_condition_configured,
    visibility_rule_configured,
)
from .blink import widget_blink_is_armed
from .custom_button import POSITION_KEYS, POSITION_LABELS
from .gauges import CLOCK_SOURCES, default_needle
from .inspector import OverlayInspector, OverlayKeyCombinationWidget, add_message_binding_fields, button_callback
from .model import (
    AXIS_CONDITION_KINDS,
    MESSAGE_INPUT_FIELDS,
    NO_BINDING_WIDGET_TYPES,
    canonical_widget_type,
    default_binding,
    default_toggle_binding,
    default_visibility_condition,
    normalize_visibility,
    push_button_indicator,
    widget_display_name,
)
from .visibility_logic import BOOLEAN_OPERATIONS, VISIBILITY_JOIN_OPERATIONS, effective_visibility_expression

GAUGE_SOURCES = (
    ("Unbound / physical axis", "physical"),
    ("Virtual axis", "vjoy"),
    ("Fixed value", "fixed"),
    ("OSC", "osc"),
    ("Game telemetry", "telemetry"),
    ("Custom module", "custom"),
    *((label, key) for key, label in CLOCK_SOURCES.items()),
)


class WidgetBindingsDialog(QRememberDialog):
    def __init__(self, scene, item, parent=None):
        super().__init__("overlay_widget_bindings", width=960, height=680, parent=parent)
        self.setWindowTitle(f"Input bindings — {widget_display_name(item)}")
        self.setModal(True)
        layout = QtWidgets.QVBoxLayout(self)
        panel = _BindingPanel(scene, item["id"], self)
        layout.addWidget(panel, 1)
        self.finished.connect(panel._detach_scene)
        close_button = QDataPushButton("Close", parent=self, clicked=self.accept)
        layout.addWidget(getHContainer(close_button, left_stretch=True, auto_size=True, widget_only=True))


class _CustomButtonBindingFields(QtWidgets.QWidget):
    def __init__(self, parent, binding, save, scene):
        super().__init__(parent)
        self._save = save
        self._scene = scene
        self.binding = deepcopy(binding)
        choices = [
            ("None", ""), ("Virtual button", "vjoy"), ("Profile state", "state"), ("Keyboard/mouse", "keyboard"),
            ("Physical button", "physical"), ("OSC", "osc"), ("Game telemetry", "telemetry"),
            ("Custom module", "custom"), ("Condition", "condition"),
        ]
        current = binding["source"] if binding_is_configured(binding) else ""
        if current and current not in {key for _, key in choices}:
            choices.append((current.capitalize(), current))
        self._source = QDataComboBox(parent=self)
        for label, value in choices:
            self._source.addItem(label, value)
        self._source.setCurrentIndex(max(0, self._source.findData(current)))
        form = QtWidgets.QFormLayout(self)
        form.addRow("Source", self._source)
        self._fields = QtWidgets.QFormLayout()
        form.addRow(self._fields)
        self._invert = QDataCheckbox("Invert", value=binding["invert"], parent=self)
        self._invert.toggled.connect(lambda value: self._update_binding(invert=value))
        form.addRow(self._invert)
        self._source.currentIndexChanged.connect(self._change_source)
        self._load_fields()

    def _change_source(self):
        self.binding = default_toggle_binding()
        self.binding["source"] = self._source.currentData() or "physical"
        self.binding["invert"] = self._invert.isChecked()
        self._save(self.binding)
        self._load_fields()

    def _update_binding(self, **fields):
        self.binding.update(fields)
        self._save(self.binding)

    def _load_fields(self):
        while self._fields.rowCount():
            self._fields.removeRow(0)
        source = self._source.currentData()
        self._invert.setVisible(bool(source))
        if source == "state":
            state = QDataComboBox()
            populate_overlay_state_combo(state, self.binding.get("state_id"), self.binding.get("state_name"))
            state.currentIndexChanged.connect(lambda: self._update_binding(**overlay_state_combo_fields(state)))
            self._fields.addRow("State", state)
        elif source in ("osc", "telemetry", "custom"):
            add_message_binding_fields(self._fields, self, self.binding, source, self._update_binding, native=True)
        elif source == "condition":
            add_condition_input_fields(
                self._fields, self, self.binding, self._scene,
                self._update_binding,
            )
        elif source in ("physical", "vjoy"):
            self._device_fields(source)
        elif source == "keyboard":
            keys = OverlayKeyCombinationWidget(self.binding.get("keys") or [], parent=self)
            keys.overlay_keys_changed.connect(lambda value: self._update_binding(keys=value, input_type="keyboard"))
            self._fields.addRow(keys)

    def _device_fields(self, source):
        virtual = source == "vjoy"
        devices = overlay_virtual_devices("button") if virtual else overlay_physical_devices("button")
        device = QDataComboBox()
        device.addItem("None", None)
        current = overlay_virtual_key(self.binding) if virtual else self.binding.get("device_guid")
        selected = 0
        for dev in devices:
            key = gremlin.joystick_handling.virtual_device_key(dev) if virtual else str(dev.device_guid)
            device.addItem(overlay_device_label(dev), dev)
            if current == key or overlay_ids_equal(current, key):
                selected = device.count() - 1
        if current and not selected:
            device.addItem(f"{self.binding.get('device_name') or current} (unavailable)", None)
            selected = device.count() - 1
        device.setCurrentIndex(selected)
        self._fields.addRow("Device", device)
        buttons = QDataComboBox()
        self._fields.addRow("Button", buttons)

        def load_buttons():
            dev = device.currentData()
            current_id = self.binding["input_id"]
            with QtCore.QSignalBlocker(buttons):
                buttons.clear()
                buttons.addItem("None", 0)
                for index, label in overlay_button_choices(dev) if dev else ():
                    buttons.addItem(label, index)
                if current_id and buttons.findData(current_id) < 0:
                    buttons.addItem(f"Button {current_id}", current_id)
                buttons.setCurrentIndex(max(0, buttons.findData(current_id)))
            buttons.setEnabled(dev is not None)

        def change_device():
            dev = device.currentData()
            key = gremlin.joystick_handling.virtual_device_key(dev) if dev and virtual else 0
            self._update_binding(
                device_guid=str(dev.device_guid) if dev else "",
                device_name=overlay_device_label(dev) if dev else "",
                vjoy_id=key if isinstance(key, int) else 0,
                input_id=0,
            )
            load_buttons()

        device.currentIndexChanged.connect(change_device)
        buttons.currentIndexChanged.connect(lambda: self._update_binding(input_id=buttons.currentData()))
        load_buttons()



class _BindingPanel(OverlayInspector):
    """Use the inspector's field builders in a scrollable dialog tab."""

    def __init__(self, scene, widget_id, parent):
        self._widget_id = widget_id
        self._selected_tab = None
        self._tab_pages = {}
        self._binding_controls = {}
        self._binding_action_rows = {}
        self._pending_bindings = set()
        self._mapped_icon = gremlin.util.load_icon("mdi.checkbox-blank-circle", qta_color=Color().activeColor())
        super().__init__(scene, parent, show_section_toolbar=False)
        self.layout().setContentsMargins(0, 0, 0, 0)
        self._scroll.setFrameShape(QtWidgets.QFrame.NoFrame)

    def _inspected_widgets(self):
        item = self.scene.widget_by_id(self._widget_id)
        return [item] if item is not None else []

    def _build_canvas(self):
        self.setEnabled(False)

    def _section(self, title, collapsible=None):
        content = QtWidgets.QWidget(self._tabs)
        form = QtWidgets.QFormLayout(content)
        self._groups.append((title, content, form))
        return form

    def _input_configuration_section(self, title):
        group = QGroupBox(title, parent=self._configuration)
        self._configuration.layout().addWidget(group)
        return QtWidgets.QFormLayout(group)

    def _place_input_remove(self, configuration, form, label, button):
        configuration.addRow(label, button)

    _condition_operation_label = "Combine visibility inputs"

    def _build_visibility_operation(self, form, item, visibility, expression):
        operations = QDataComboBox()
        for join, operation in VISIBILITY_JOIN_OPERATIONS.items():
            operations.addItem(operation, join)
        operations.addItem("Custom expression", "custom")
        operations.setCurrentIndex(operations.findData("custom" if visibility["expression"].strip() else visibility["join"]))
        expression.setEnabled(operations.currentData() == "custom")

        def changed():
            join = operations.currentData()
            if join == "custom":
                current = self.scene.widget_by_id(item["id"])
                expression.setText(effective_visibility_expression(self._visibility_for(current)))
                expression.setEnabled(True)
                expression.setFocus()
                return
            expression.clear()
            expression.setEnabled(False)
            self.scene.push_undo()
            self._set_visibility(item["id"], join=join, expression="", rebuild=True)

        operations.currentIndexChanged.connect(changed)
        form.addRow(self._condition_operation_label, operations)

    def _build_led_input_operation(self, form, item, slot):
        operations = QDataComboBox()
        operations.addItems(BOOLEAN_OPERATIONS)
        operations.setCurrentText((item["style"].get("led_input_operations") or {}).get(slot, "OR"))

        def changed(operation):
            current = self.scene.widget_by_id(item["id"])
            if current is not None:
                rules = dict(current["style"].get("led_input_operations") or {})
                rules[slot] = operation
                self.scene.push_undo()
                self._style(item["id"], led_input_operations=rules)

        operations.currentTextChanged.connect(changed)
        form.addRow("Combine inputs", operations)

    def _add_tab(self, key, title, content):
        page = QScrollableWidget(content, parent=self._tabs)
        page.layout().setContentsMargins(0, 0, 0, 0)
        self._tabs.addTab(page, title)
        self._tab_pages[key] = page

    def _build_widget(self, item):
        self._tab_pages.clear()
        self._binding_controls.clear()
        self._binding_action_rows.clear()
        self._groups = []
        self._tabs = QDataTab(parent=self._host)
        self._tabs.tabBar().setStyleSheet(Color().cssTab())
        self._tabs.setUsesScrollButtons(True)
        self._form.addWidget(self._tabs, 1)
        self._configuration = QtWidgets.QWidget()
        configuration_layout = QtWidgets.QVBoxLayout(self._configuration)
        configuration_layout.setContentsMargins(0, 0, 0, 0)
        self._add_tab(("configuration",), "Configuration", self._configuration)

        self._build_input_tabs(item)

        for title, content, form in self._groups:
            if form.rowCount():
                self._add_tab(("settings", title), title, content)
            else:
                content.deleteLater()
        self._update_settings_icons(item)
        page = self._tab_pages.get(self._selected_tab)
        if page is not None:
            self._tabs.setCurrentWidget(page)
        self._select_tab(self._tabs.currentIndex())
        self._tabs.currentChanged.connect(self._select_tab)

    def _build_input_tabs(self, item):
        widget_type = canonical_widget_type(item["type"])
        if widget_type == "sys_stats":
            self._build_stat_datasets(item)
        elif widget_type in ("axis_graph", "axis_bars"):
            self._build_graph_datasets(item)
        elif widget_type == "led":
            self._build_led_inputs(item)
        elif widget_type == "input_display":
            self._build_keypad_binding(item)
        elif widget_type == "custom_button":
            self._build_custom_button_feedback(item)
        elif widget_type == "custom_gauge":
            self._build_gauge_bindings(item)
        elif widget_type not in NO_BINDING_WIDGET_TYPES:
            self._build_binding(item)
            if widget_type == "ocr":
                self._build_ocr_rules(item)

        self._build_channel(item, "enabled_binding", "Enabled input")
        self._build_channel(item, "visibility_binding", "Visibility input")
        if push_button_indicator(item) == "annunciator":
            editor = self._build_channel(item, "flash_binding", "Flash enabled input")
            hint = QtWidgets.QLabel("Turn on Blinking. This input allows flashing only while active. "
                                    "Leave all triggers unchecked to flash whenever the input is active.")
            hint.setWordWrap(True)
            editor.insertRow(0, hint)
        self._build_visibility(item, master=False)
        self._build_blink(item)

    def _select_tab(self, index):
        page = self._tabs.widget(index)
        self._selected_tab = next((key for key, tab in self._tab_pages.items() if tab is page), None)

    def _set_tab_icon(self, key, active):
        page = self._tab_pages.get(key)
        if page is not None:
            self._tabs.setTabIcon(self._tabs.indexOf(page), self._mapped_icon if active else QtGui.QIcon())

    def _update_settings_icons(self, item):
        self._set_tab_icon(("configuration",), visibility_rule_configured(item))
        self._set_tab_icon(("settings", "Blinking"), widget_blink_is_armed(item))
        for condition in self._visibility_for(item)["conditions"]:
            self._set_tab_icon(("visibility", condition["id"]), visibility_condition_configured(condition))
        if canonical_widget_type(item["type"]) == "sys_stats":
            for entry in self._stats_for(item):
                binding = {**entry, "source": entry["stat"]} if entry["stat"] in ("custom", "telemetry") else None
                self._set_tab_icon(("stat", entry["id"]), binding_is_configured(binding))

    def _maybe_rebuild(self):
        super()._maybe_rebuild()
        if not self._building and self._is_alive() and gremlin.util.is_ui_thread():
            item = self.scene.widget_by_id(self._widget_id)
            if item is not None:
                self._update_settings_icons(item)

    @staticmethod
    def _saved_binding(binding):
        saved = binding.get("disabled_binding")
        return saved if isinstance(saved, dict) else binding

    def _binding_editor(self, key, title, binding, set_used, *, clear=None):
        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        use_binding = QDataCheckbox(
            "Use this binding", parent=content,
            tooltip="Assign an input to use it, or uncheck to keep a saved assignment inactive.",
        )
        action_row, action_layout = getHContainer([use_binding], parent=content)
        layout.addWidget(action_row)
        fields = QtWidgets.QWidget(content)
        form = QtWidgets.QFormLayout(fields)
        self._binding_action_rows[form] = action_layout
        if clear is not None:
            self._place_binding_action(form, Buttons.getClearWidget(
                callback=button_callback(self._clear_binding, key, clear),
            ))
        form.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(fields)
        self._add_tab(key, title, content)
        self._binding_controls[key] = use_binding, fields, binding
        self._update_binding_tab(key, binding)
        use_binding.toggled.connect(partial(self._toggle_binding, key, set_used))
        return form

    def _place_binding_action(self, form, button):
        actions = self._binding_action_rows[form]
        actions.insertWidget(actions.count() - 1, button)

    def _clear_binding(self, key, clear):
        self._pending_bindings.discard(key)
        self.scene.push_undo()
        clear()

    def _toggle_binding(self, key, set_used, used):
        _, _, binding = self._binding_controls[key]
        if used and not binding_is_active_in_editor(self._saved_binding(binding)):
            self._pending_bindings.add(key)
        else:
            self._pending_bindings.discard(key)
        if binding_is_active_in_editor(binding) or isinstance(binding.get("disabled_binding"), dict):
            set_used(used)
        else:
            self._update_binding_tab(key, binding)

    def _update_binding_tab(self, key, binding):
        page = self._tab_pages.get(key)
        if page is None:
            return
        active = binding_is_active_in_editor(binding)
        disabled = isinstance(binding.get("disabled_binding"), dict)
        if active or disabled:
            self._pending_bindings.discard(key)
        use_binding, fields, _ = self._binding_controls[key]
        self._binding_controls[key] = use_binding, fields, binding
        with QtCore.QSignalBlocker(use_binding):
            use_binding.setChecked(active or key in self._pending_bindings)
        # Unassigned inputs can be configured directly. Disabled assignments stay read-only.
        fields.setEnabled(not disabled)

        index = self._tabs.indexOf(page)
        self._set_tab_icon(key, active)
        self._tabs.setTabToolTip(index, self._binding_title(self._tabs.tabText(index), self._saved_binding(binding)))

    @staticmethod
    def _with_usage(binding, used):
        if used:
            return {**_BindingPanel._saved_binding(binding), "disabled_binding": None}
        saved = {key: value for key, value in binding.items() if key != "disabled_binding"}
        empty = {
            **dict.fromkeys(saved, ""), **default_binding(), "input_type": binding.get("input_type") or "button",
            "disabled_binding": saved,
        }
        return empty

    @staticmethod
    def _binding_title(title, binding):
        return f"{title} · {binding_description(binding)}"

    def _build_channel(self, item, channel, title, *args, form=None, **kwargs):
        key = (item["id"], channel)
        binding = self._channel_binding(item, channel)
        # LED slots use Remove in Configuration and still need Clear in their tab.
        kwargs.pop("show_clear", None)
        editor = self._binding_editor(
            key, title or "Input", binding, partial(self._set_channel_used, *key),
            clear=partial(self._clear_channel, *key),
        )
        super()._build_channel(
            item, channel, "", *args, form=editor, binding_override=self._saved_binding(binding), show_clear=False, **kwargs,
        )
        return editor

    def _set_channel_used(self, widget_id, channel, used):
        binding = self._current_binding(widget_id, channel)
        if binding is not None and used == isinstance(binding.get("disabled_binding"), dict):
            self.scene.push_undo()
            self._bind(widget_id, channel, **self._with_usage(binding, used))
            self.rebuild()

    def _visibility_condition_box(self, item, condition, *, configuration=None):
        box = super()._visibility_condition_box(item, condition, configuration=configuration)
        if condition["kind"] not in ("physical", "vjoy", *AXIS_CONDITION_KINDS):
            reset = default_visibility_condition(condition["kind"])
            for field in ("id", "letter", "when"):
                del reset[field]
            reset.update(dict.fromkeys(MESSAGE_INPUT_FIELDS, ""))
            clear = partial(self._set_visibility_condition, item["id"], condition["id"], rebuild=True, **reset)
            box.layout().insertRow(0, Buttons.getClearWidget(
                callback=button_callback(self._clear_binding, ("visibility", condition["id"]), clear),
            ))
        self._add_tab(("visibility", condition["id"]), f"Condition {condition['letter']}", box)

    def _stat_entry_box(self, item, entry, index, *, configuration=None):
        box = super()._stat_entry_box(item, entry, index, configuration=configuration)
        if entry["stat"] in ("custom", "telemetry"):
            field = "custom_name" if entry["stat"] == "custom" else "telemetry_address"
            clear = partial(self._set_stat_entry, item["id"], entry["id"], rebuild=True, **{field: ""})
            box.layout().insertRow(0, Buttons.getClearWidget(
                callback=button_callback(self._clear_binding, ("stat", entry["id"]), clear),
            ))
        self._add_tab(("stat", entry["id"]), f"Stat {index + 1}", box)

    def _graph_series_box(self, item, series, index, *, configuration=None):
        key = ("dataset", series["id"])

        def set_used(used):
            current = self.scene.widget_by_id(item["id"])
            if current is None:
                return
            entry = next((row for row in self._series_for(current) if row["id"] == series["id"]), None)
            if entry is None:
                return
            fields = {*default_binding(), *MESSAGE_INPUT_FIELDS, "custom_name", "disabled_binding"}
            binding = {name: entry[name] for name in fields if name in entry}
            binding["input_type"] = "axis"
            self.scene.push_undo()
            self._set_graph_series(item["id"], series["id"], rebuild=True, **self._with_usage(binding, used))

        form = self._binding_editor(key, f"Dataset {index + 1}", {**series, "input_type": "axis"}, set_used)
        display = {**series, **self._saved_binding(series)}
        form.addRow(super()._graph_series_box(item, display, index, binding_actions=form, configuration=configuration))

    def _set_graph_series(self, widget_id, series_id, rebuild=False, **fields):
        super()._set_graph_series(widget_id, series_id, rebuild=rebuild, **fields)
        item = self.scene.widget_by_id(widget_id)
        if item is not None and (key := ("dataset", series_id)) in self._tab_pages:
            series = next((row for row in self._series_for(item) if row["id"] == series_id), None)
            if series is not None:
                self._update_binding_tab(key, {**series, "input_type": "axis"})

    def _build_keypad_binding(self, item):
        def set_used(used):
            current = self.scene.widget_by_id(item["id"])
            if current is None:
                return
            keys = current["style"].get("disabled_input_display_keys") if used else current["keys"]
            self.scene.push_undo()
            self.scene.apply_widget_update(
                item["id"], keys=keys if used else [],
                style={"disabled_input_display_keys": None if used else keys},
            )
            self.rebuild()

        saved = item["style"].get("disabled_input_display_keys")
        binding = {"source": "keyboard", "keys": item["keys"]}
        if isinstance(saved, list):
            binding["disabled_binding"] = {"source": "keyboard", "keys": saved}
        def clear():
            self.scene.apply_widget_update(
                item["id"], keys=[], style={"input_preset": "custom", "disabled_input_display_keys": None},
            )
            self.rebuild()

        self._binding_editor(("keypad",), "Keyboard and mouse", binding, set_used, clear=clear)
        form = self._input_configuration_section("Keyboard and mouse")
        form.parentWidget().setEnabled(not isinstance(saved, list))
        self._build_input_display_keys({**item, "keys": self._saved_binding(binding)["keys"]}, form=form)

    def _build_gauge_bindings(self, item):
        for index, needle in enumerate(item["style"]["gauge"]["needles"]):
            self._build_channel(
                item, f"needle.{index}", needle["name"], force_type="axis",
                source_options=GAUGE_SOURCES, native=True, show_invert=False,
            )

    def _build_custom_button_feedback(self, item):
        design = item["style"]["button_design"]
        for position in POSITION_KEYS[design["count"]]:
            self._custom_button_feedback(item, position, design["positions"][position]["feedback"])

    def _custom_button_feedback(self, item, position, binding):
        key = (position, "feedback")

        def save(value):
            current = self.scene.widget_by_id(item["id"])
            if current is None:
                return
            design = deepcopy(current["style"]["button_design"])
            design["positions"][position]["feedback"] = value
            self.scene.apply_widget_update(item["id"], style={"button_design": design})
            self._update_binding_tab(key, value)

        def set_used(used):
            current = self.scene.widget_by_id(item["id"])
            if current is not None:
                current_binding = current["style"]["button_design"]["positions"][position]["feedback"]
                self.scene.push_undo()
                save(self._with_usage(current_binding, used))
                self.rebuild()

        def clear():
            save(default_toggle_binding())
            self.rebuild()

        editor_form = self._binding_editor(key, f"{POSITION_LABELS[position]} feedback", binding, set_used, clear=clear)
        editor_form.addRow(_CustomButtonBindingFields(editor_form.parentWidget(), self._saved_binding(binding), save, self.scene))

    def _channel_binding(self, item, channel):
        if channel.startswith("needle."):
            index = int(channel.split(".", 1)[1])
            return item["style"]["gauge"]["needles"][index]["binding"]
        return super()._channel_binding(item, channel)

    def _bind(self, widget_id, channel="binding", rebuild=False, **fields):
        if self._building:
            return
        if channel.startswith("needle."):
            self._bind_needle(widget_id, int(channel.split(".", 1)[1]), fields)
            if rebuild:
                self.rebuild()
        else:
            super()._bind(widget_id, channel, rebuild=rebuild, **fields)
        binding = self._current_binding(widget_id, channel)
        if binding is not None:
            self._update_binding_tab((widget_id, channel), binding)

    def _current_binding(self, widget_id, channel):
        item = self.scene.widget_by_id(self._widget_id)
        if item is None:
            return None
        if widget_id.startswith("stat:"):
            stat_id = widget_id.rsplit(":", 1)[-1]
            stat = next((row for row in item["stats"] if row["id"] == stat_id), {})
            return stat.get(channel)
        return self._channel_binding(item, channel)

    def _bind_needle(self, widget_id, index, fields):
        item = self.scene.widget_by_id(widget_id)
        if item is None:
            return
        gauge = deepcopy(item["style"]["gauge"])
        if index >= len(gauge["needles"]):
            return
        needle = gauge["needles"][index]
        binding = needle["binding"]
        before = binding["source"]
        after = fields.get("source", before)
        if before != after and "disabled_binding" not in fields:
            if after in CLOCK_SOURCES:
                needle.update(input_min=0, input_max=12 if after == "clock_hour" else 60)
                if gauge["layout"] == "dial":
                    needle.update(angle_min=0, angle_max=360)
            elif after in ("physical", "vjoy") and before not in ("physical", "vjoy"):
                needle.update(input_min=-1, input_max=1)
            if {before, after} == {"physical", "vjoy"}:
                binding.update(device_guid="", device_name="", vjoy_id=0, input_id=0)
        binding.update(fields)
        self.scene.apply_widget_update(widget_id, style={"gauge": gauge})

    def _clear_channel(self, widget_id, channel):
        if not channel.startswith("needle."):
            super()._clear_channel(widget_id, channel)
            return
        item = self.scene.widget_by_id(widget_id)
        if item is None:
            return
        gauge = deepcopy(item["style"]["gauge"])
        index = int(channel.split(".", 1)[1])
        gauge["needles"][index]["binding"] = default_needle(index)["binding"]
        self.scene.apply_widget_update(widget_id, style={"gauge": gauge})
        self.rebuild()


def add_condition_input_fields(form, parent, binding, scene, save):
    def edit():
        from lxml import etree

        from container_plugins.basic import BasicContainer
        from gremlin import base_profile, joystick_handling, shared_state
        from gremlin.input_item import ConditionTracker, ConditionView

        from .condition_input import import_legacy_condition, load_conditions
        from .overlay_input import OverlayInputItem, ensure_overlay_device

        rule = normalize_visibility(binding.get("condition_rule"))
        xml = binding.get("condition_xml")
        guid = ensure_overlay_device()
        device = base_profile.ProfileDeviceNode(shared_state.current_profile)
        device.device = joystick_handling.getDevice(guid)
        mode = base_profile.ProfileModeNode(shared_state.edit_mode, parent=device)
        # The shared editor needs a condition owner. Keep it out of the active profile.
        item = OverlayInputItem(mode, guid)
        item.widget_id = gremlin.util.get_guid()
        item.title = "Condition input"
        container = BasicContainer(item)
        container.activation_condition.condition_lookup.pop("action", None)
        if xml:
            try:
                conditions = load_conditions(xml, target=container)
            except (ValueError, TypeError, AssertionError, etree.XMLSyntaxError):
                QtWidgets.QMessageBox.warning(parent.window(), "Condition input", "The saved GEX conditions could not be read.")
                return
        else:
            conditions = [import_legacy_condition(row, container) for row in rule["conditions"]]
            if any(condition is None for condition in conditions):
                QtWidgets.QMessageBox.information(
                    parent.window(), "Condition input",
                    "This binding contains an older overlay-specific test. It will keep working. "
                    "Use Clear to replace it with GEX conditions.",
                )
                return
        for condition in conditions:
            container.conditions.add(condition)

        dialog = QRememberDialog("overlay_condition_input", width=820, height=620, parent=parent.window())
        dialog.setWindowTitle("Condition input")
        dialog.setModal(True)
        layout = QtWidgets.QVBoxLayout(dialog)
        options = QtWidgets.QFormLayout()
        options_box = QGroupBox("Combine conditions", parent=dialog)
        options_box.setLayout(options)
        operation = QDataComboBox(parent=options_box)
        for join, label in VISIBILITY_JOIN_OPERATIONS.items():
            operation.addItem(label, join)
        operation.setCurrentIndex(operation.findData(rule["join"]))
        expression = QDataLineEdit(rule["expression"], parent=options_box)
        expression.setPlaceholderText("Optional, e.g. A AND (B OR C)")
        expression.setToolTip("Conditions are named A, B, C and so on in the order shown below. An expression replaces the selected operation.")
        options.addRow("Operation", operation)
        options.addRow("Custom expression", expression)
        layout.addWidget(options_box)
        view = ConditionView(container, parent=dialog, exclude=("Action",), show_rule=False)
        view.redraw()
        layout.addWidget(QScrollableWidget(view, parent=dialog), 1)
        def accept():
            if any(not condition.is_valid() for condition in container.conditions):
                QtWidgets.QMessageBox.information(dialog, "Condition input", "Complete or remove the unassigned conditions before saving.")
                return
            dialog.accept()

        save_button = QDataPushButton("Save", parent=dialog, clicked=accept)
        cancel_button = QDataPushButton("Cancel", parent=dialog, clicked=dialog.reject)
        layout.addWidget(getHContainer([save_button, cancel_button], left_stretch=True, right_stretch=False, widget_only=True, auto_size=True))
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            new_rule = {"join": operation.currentData(), "expression": expression.text().strip()}
            saved = container.activation_condition.to_xml()
            saved.attrib.pop("condition_id", None)
            new_xml = etree.tostring(saved, encoding="unicode")
            if new_xml != xml or new_rule != {"join": rule["join"], "expression": rule["expression"]}:
                scene.push_undo()
                save(condition_rule=new_rule, condition_xml=new_xml)
        tracker = ConditionTracker()
        for condition in tracker.getInputItemConditions(item, shared_state.edit_mode) or ():
            tracker.unregisterCondition(condition)
        view._cleanup_ui()
        dialog.deleteLater()

    button = QDataPushButton("Edit conditions…", parent=parent, clicked=edit)
    form.addRow(button)
