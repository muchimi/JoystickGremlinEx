# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
# Module created by Lolo350 for GremlinEx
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

from PySide6 import QtCore, QtGui, QtWidgets

import gremlin.input_item
import gremlin.util
from gremlin.ui.ui_common import Color, QDataPushButton, QDataTab, QRememberDialog, getHContainer

from .model import ocr_rule_input_id, widget_display_name
from .overlay_input import (
    OverlayInputItem,
    ensure_overlay_input,
    find_overlay_input,
    overlay_input_has_mappings,
    remove_overlay_input,
)
from .widget_outputs import trigger_id, trigger_title, widget_output_is_mapped


class OverlayMappingDialog(QRememberDialog):
    """Edit overlay output triggers or a single OCR rule in the standard mapping editor."""

    def __init__(self, widget: dict, parent=None, *, rule: dict | None = None, triggers=()):
        super().__init__(self.__class__.__name__, width=960, height=680, parent=parent)
        self._widget = widget
        self._rule = rule if isinstance(rule, dict) else None
        self._triggers = triggers
        self._trigger = None
        self._mapping = None
        self._tabs = None

        self.setModal(True)
        self.setMinimumSize(480, 360)

        layout = QtWidgets.QVBoxLayout(self)
        if len(triggers) > 1:
            self._mapped_icon = gremlin.util.load_icon("mdi.checkbox-blank-circle", qta_color=Color().activeColor())
            self._tabs = QDataTab(parent=self)
            self._tabs.tabBar().setStyleSheet(Color().cssTab())
            self._tabs.setUsesScrollButtons(True)
            for trigger in triggers:
                page = QtWidgets.QWidget()
                QtWidgets.QVBoxLayout(page).setContentsMargins(0, 0, 0, 0)
                icon = self._mapped_icon if widget_output_is_mapped(widget, trigger) else QtGui.QIcon()
                self._tabs.addTab(page, icon, trigger.title)
            layout.addWidget(self._tabs, 1)

        self._scroll = QtWidgets.QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self._scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        if self._tabs is not None:
            self._tabs.currentWidget().layout().addWidget(self._scroll)
            self._tabs.currentChanged.connect(self._change_trigger)
        else:
            layout.addWidget(self._scroll, 1)

        close_button = QDataPushButton("Close", parent=self, clicked=self.accept)
        layout.addWidget(getHContainer(close_button, left_stretch=True, auto_size=True, widget_only=True))
        self._show_mapping(triggers[0] if triggers else None)
        # Set the geometry before exec() lets Qt place the native dialog.
        self.apply_window_settings()

    def _fit_on_screen(self, screen, center=None):
        available = screen.availableGeometry()
        if center is not None and available.contains(center):
            horizontal = min(center.x() - available.left(), available.right() - center.x())
            vertical = min(center.y() - available.top(), available.bottom() - center.y())
            frame_size = QtCore.QSize(2 * horizontal + 1, 2 * vertical + 1)
            decorations = self.frameGeometry().size() - self.size()
            # Fit around the UI's center with room for the native frame and a margin.
            limit = (frame_size - decorations - QtCore.QSize(24, 24)).expandedTo(self.minimumSize())
            self.resize(self.size().boundedTo(limit))
        super()._fit_on_screen(screen, center)

    def _change_trigger(self, index):
        if not 0 <= index < len(self._triggers) or self._mapping is None:
            return
        trigger = self._triggers[index]
        if trigger is self._trigger:
            return
        self._save_trigger()
        self._tabs.widget(index).layout().addWidget(self._scroll)
        self._show_mapping(trigger)
        self._scroll.show()

    def _mapping_changed(self, data, force):
        gremlin.util.InvokeUiMethod(self._update_current_tab_icon)

    def _update_current_tab_icon(self):
        if self._mapping is not None:
            index = self._triggers.index(self._trigger)
            mapped = overlay_input_has_mappings(self._input_item) or overlay_input_has_mappings(
                find_overlay_input(self._input_item.widget_id),
            )
            self._tabs.setTabIcon(index, self._mapped_icon if mapped else QtGui.QIcon())

    def _show_mapping(self, trigger):
        widget = self._widget
        xml = ""
        input_options = {}
        if self._rule is not None:
            rule_name = str(self._rule.get("name") or self._rule.get("display_name") or "Rule")
            input_id = ocr_rule_input_id(str(widget.get("id") or ""), str(self._rule.get("id") or ""))
            title = f"OCR · {rule_name}"
            self.setWindowTitle(f"Overlay/Web · {title}")
            xml = str(self._rule.get("mapping_xml") or "")
        elif trigger is not None:
            input_id = trigger_id(widget, trigger.key)
            title = trigger_title(widget, trigger)
            input_options["input_type"] = trigger.input_type
            self.setWindowTitle(f"Output mappings — {widget_display_name(widget)}")
        else:
            title = widget_display_name(widget)
            self.setWindowTitle(f"Overlay/Web · Button · {title}")
            input_id = str(widget.get("id") or "")
            xml = str(widget.get("mapping_xml") or "")

        item = ensure_overlay_input(input_id, title, **input_options)
        if item is None:
            raise RuntimeError("Unable to create overlay mapping (no profile loaded).")
        if not isinstance(item, OverlayInputItem):
            raise TypeError("overlay mapping item is not an OverlayInputItem")
        if xml:
            from .overlay_input import apply_overlay_mapping_xml

            apply_overlay_mapping_xml(input_id, title, xml, input_type=item.getOverrideInputType())

        if self._mapping is not None:
            self._dispose_mapping()
        self._trigger = trigger
        self._input_item = item
        self._mapping = gremlin.input_item.InputItemMappingWidget(
            item,
            input_type=item.getOverrideInputType(),
            object_name=f"OverlayMapping:{item.widget_id}",
            parent=self._scroll,
        )
        self._scroll.setWidget(self._mapping)
        self._mapping.redraw(force=True)
        if self._tabs is not None:
            model = item.containers
            callback = self._mapping_changed
            model.addCallback(callback)
            self._mapping.destroyed.connect(lambda *_: model.removeCallback(callback))

    def _dispose_mapping(self):
        if self._tabs is not None:
            self._input_item.containers.removeCallback(self._mapping_changed)
        mapping = self._scroll.takeWidget()
        mapping._cleanup_ui()
        mapping.deleteLater()
        self._mapping = None

    def _save_trigger(self):
        from .overlay_input import dump_overlay_mapping_xml

        item = self._input_item
        xml = dump_overlay_mapping_xml(item)
        if not xml:
            remove_overlay_input(item.widget_id, mode=item.parent.name)
            xml = dump_overlay_mapping_xml(find_overlay_input(item.widget_id))
        mappings = self._widget.setdefault("containers", {})
        if xml or self._trigger.key in mappings:
            mappings[self._trigger.key] = xml
        if self._tabs is not None:
            index = self._triggers.index(self._trigger)
            self._tabs.setTabIcon(index, self._mapped_icon if xml else QtGui.QIcon())

    def accept(self):
        if self._trigger is not None:
            self._save_trigger()
            self._dispose_mapping()
            super().accept()
            return

        from .overlay_input import (
            apply_overlay_mapping_xml,
            dump_overlay_mapping_xml,
            write_ocr_rule_mapping_xml,
            write_widget_mapping_xml,
        )

        xml = dump_overlay_mapping_xml(self._input_item)
        if self._rule is not None:
            write_ocr_rule_mapping_xml(self._widget, self._rule, self._input_item, persist_empty=True)
            title = f"OCR · {self._rule.get('name') or self._rule.get('display_name') or 'Rule'}"
            input_id = ocr_rule_input_id(str(self._widget.get("id") or ""), str(self._rule.get("id") or ""))
        else:
            write_widget_mapping_xml(self._widget, self._input_item, persist_empty=True)
            title = widget_display_name(self._widget)
            input_id = str(self._widget.get("id") or "")
        if xml:
            apply_overlay_mapping_xml(input_id, title, xml, input_type=self._input_item.getOverrideInputType())
        self._dispose_mapping()
        super().accept()

    def reject(self):
        # The standard mapping editor applies changes as they are made.
        self.accept()

    @property
    def input_item(self) -> OverlayInputItem:
        return self._input_item
