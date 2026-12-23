"""Rebuild the Overlay Widget Showcase from the designer's live palette."""

from collections import Counter
import os
import sys
from math import ceil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# On Windows the offscreen platform can substitute empty glyphs for system fonts.
if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtWidgets

from gremlin import shared_state  # Initialize Gremlin before importing the designer.
from gremlin.ui.obs_overlay.designer import PALETTE_GROUPS, WIDGET_PRESETS, WIDGET_TITLES
from gremlin.ui.obs_overlay.palette_preview import palette_preview
from gremlin.ui.obs_overlay.model import new_widget
from gremlin.ui.obs_overlay.widgets import paint_widget

GALLERIES = {
    "controls": ("Buttons", "Encoders"),
    "aircraft": ("Aircraft",),
    "hardware": ("Cockpit",),
    "svg-controls": ("SVG controls",),
    "svg-annunciators": ("SVG annunciators",),
    "svg-knobs": ("SVG aircraft knobs",),
    "axes": ("Single axis", "Double axis", "3 Axis"),
    "meters": ("Meters",),
    "cockpit": ("Special",),
    "web": ("Web components",),
    "other": ("Other",),
}


def title(key):
    return WIDGET_PRESETS[key][0] if key in WIDGET_PRESETS else WIDGET_TITLES[key]


def render(path, groups):
    count = sum(len(keys) for _, keys in groups)
    columns = 3 if count == 9 else 4
    width = columns * 196 + 24
    height = 16 + sum(46 + ceil(len(keys) / columns) * 164 for _, keys in groups)
    image = QtGui.QImage(width * 2, height * 2, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor("#101822"))
    painter = QtGui.QPainter(image)
    try:
        painter.scale(2, 2)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        y = 12
        for group, keys in groups:
            font = QtGui.QFont("Segoe UI")
            font.setPixelSize(17)
            font.setWeight(QtGui.QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QtGui.QColor("#7fd8d1"))
            painter.drawText(22, y + 22, group)
            left = 38 + painter.fontMetrics().horizontalAdvance(group)
            painter.setPen(QtGui.QColor("#344758"))
            painter.drawLine(left, y + 16, width - 22, y + 16)
            y += 36
            font.setPixelSize(14)
            painter.setFont(font)
            painter.setPen(QtGui.QColor("#eff5fa"))
            for index, key in enumerate(keys):
                row, col = divmod(index, columns)
                x = 22 + 196 * col
                top = y + row * 164
                preview = palette_preview(key)
                if preview.isNull():
                    raise ValueError(f"Empty preview for {key}")
                painter.drawImage(QtCore.QRect(x, top, 176, 112), preview)
                rect = QtCore.QRect(x - 5, top + 4 + 112, 186, 42)
                flags = QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop | QtCore.Qt.TextWordWrap
                label = title(key)
                for size in (14, 13, 12):
                    font.setPixelSize(size)
                    painter.setFont(font)
                    bounds = painter.boundingRect(rect, flags, label)
                    if bounds.width() <= rect.width() and bounds.height() <= rect.height():
                        break
                else:
                    raise ValueError(f"Caption exceeds its cell: {label}")
                painter.drawText(rect, flags, label)
            y += ceil(len(keys) / columns) * 164 + 10
    finally:
        painter.end()
    if not image.save(str(path)):
        raise OSError(f"Cannot save {path}")


def render_examples(name):
    """Draw configured widgets at sample positions using the live overlay renderer."""
    heights = {"faders": 336, "readouts": 230, "backplates": 204}
    image = QtGui.QImage(1616, heights[name] * 2, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor("#101822"))
    painter = QtGui.QPainter(image)
    painter.scale(2, 2)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

    def caption(x, y, label, heading=False):
        font = QtGui.QFont("Segoe UI")
        font.setPixelSize(17 if heading else 15)
        font.setWeight(QtGui.QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QtGui.QColor("#7fd8d1" if heading else "#eff5fa"))
        painter.drawText(QtCore.QRectF(x - 125, y, 250, 26), QtCore.Qt.AlignCenter, label)

    def draw(kind, x, y, w, h, value=None, **style):
        item = new_widget(kind, x, y)
        item.update(w=w, h=h)
        item["style"].update(style)
        paint_widget(painter, item, value, draw_shadow=False)

    try:
        if name == "faders":
            caption(197, 12, "Vertical", True)
            caption(592, 12, "Horizontal", True)
            for i, (label, width, steps, thumb, fill, position) in enumerate([
                ("Slim", 22, 12, 10, "#1a9c99", 0.28),
                ("Standard", 40, 8, 0, "#cb6029", -0.30),
                ("Wide", 64, 5, 38, "#347aca", 0.60),
            ]):
                style = dict(fill="#25364a", fill_bar=fill, fill_on="#f4f7fa", grid="#101822",
                             border="#52677e", radio_steps=steps, indicator_size=thumb)
                x, y = 77 + i * 120, 90 + i * 88
                draw("axis_fader", x - width / 2, 56, width, 222, position, orientation="vertical", **style)
                caption(x, 290, label)
                draw("axis_fader", 416, y - width / 2, 352, width, position, orientation="horizontal", **style)
        elif name == "readouts":
            for i, (label, color, ticks, width, position) in enumerate([
                ("Radial · 25%", "#62daca", 5, 9, -0.5),
                ("Radial · 75%", "#ff985c", 13, 20, 0.5),
                ("Encoder · 16 sectors", "#68bcff", 16, 34, 0.2),
            ]):
                x = 140 + i * 264
                draw("axis_radial" if i < 2 else "axis_encoder", x - 80, 19, 160, 160, position,
                     track="#34465b", fill="#34465b", fill_on=color, fill_bar=color, grid="#101822",
                     border="#101822", radio_steps=ticks, needle_width=width)
                caption(x, 187, label)
        else:
            for i, (key, corner) in enumerate([
                ("cockpit_panel", "Raised screws"),
                ("airbus_recessed_panel", "A320 recessed screws"),
                ("brushed_metal_panel", "Flush screws"),
            ]):
                x = 140 + i * 264
                draw(key, x - 119, 16, 238, 114)
                caption(x, 139, title(key), True)
                caption(x, 165, corner)
    finally:
        painter.end()
    path = ROOT / "docs/assets" / f"overlay-examples-{name}.png"
    if not image.save(str(path)):
        raise OSError(f"Cannot save {path}")


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    palette = dict(PALETTE_GROUPS)
    if sorted(group for groups in GALLERIES.values() for group in groups) != sorted(palette):
        raise ValueError("Update GALLERIES to match the current designer groups")
    page = (ROOT / "docs/overlay_widget_showcase.md").read_text(encoding="utf-8")
    labels = Counter(title(key) for keys in palette.values() for key in keys)
    rows = Counter(line.split("|")[1].strip() for line in page.splitlines() if line.startswith("| "))
    if missing := labels - rows:
        raise ValueError(f"Missing showcase rows: {missing}")
    for name in GALLERIES:
        if f"(assets/overlay-widgets-{name}.png)" not in page:
            raise ValueError(f"Missing gallery link for {name}")
    if not QtGui.QFontMetrics(QtGui.QFont("Segoe UI")).inFont("A"):
        raise RuntimeError("Qt could not load a font for the gallery captions")
    for name in ("faders", "readouts", "backplates"):
        render_examples(name)
    for name, groups in GALLERIES.items():
        path = ROOT / "docs/assets" / f"overlay-widgets-{name}.png"
        render(path, [(group, palette[group]) for group in groups])
        print(name, sum(len(palette[group]) for group in groups))


if __name__ == "__main__":
    main()
