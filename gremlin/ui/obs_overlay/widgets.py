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

import logging
import math
import os
from typing import Any

from PySide6 import QtCore, QtGui

from .custom_button import paint_custom_button
from .gauges import GaugeReading, paint_gauge
from .model import (
    DEFAULT_ANNUNCIATOR_LENS,
    AIRBUS_ROTARY_TYPES,
    BOEING_ROTARY_TYPES,
    DEFAULT_WEB_BACKGROUND,
    GPS_BUTTON_COLOR_PRESETS,
    LED_COLOR_PRESETS,
    LED_DEFAULT_COLORS,
    OUTER_ROTARY_SELECTORS,
    PUSH_BUTTON_TRANSITION,
    ROCKER_WIDGET_TYPES,
    ROTARY_DETENT,
    SELECTOR_KNOB_TYPES,
    SQUARE_BUTTON_TYPES,
    THUMBWHEEL_TYPES,
    is_onscreen_mode,
    is_websocket_mode,
    led_is_vertical,
    led_lamp_slots,
    normalize_paddle_direction,
    normalize_switch_appearance,
    push_button_indicator,
    selector_labels,
    switch_2way_cardinal_slots,
    switch_2way_cardinal_to_value,
    switch_2way_value_to_cardinal,
    switch_positions,
    tape_scale,
)
from .segments import (
    format_segment_value,
    paint_segment_cells,
    segment_count,
    segment_decimals,
    segment_min_digits,
)
from .shapes import button_uses_shape_path, normalize_shape_kind, shape_path, uses_shape_geometry

syslog = logging.getLogger("system")


def qcolor(value, default="#ffffff") -> QtGui.QColor:
    """Parse a solid color. Gradient dicts resolve to their first stop (or default)."""
    if isinstance(value, QtGui.QColor):
        return value if value.isValid() else QtGui.QColor(default)
    if isinstance(value, dict):
        # Overlay gradients are stored as {"type":"gradient", "stops":[{"color":...}, ...]}.
        if str(value.get("type") or "").casefold() == "gradient":
            stops = value.get("stops")
            if isinstance(stops, list):
                for stop in stops:
                    if isinstance(stop, dict) and stop.get("color"):
                        value = stop.get("color")
                        break
                else:
                    value = default
            else:
                value = default
        else:
            value = default
    try:
        color = QtGui.QColor(value if value not in (None, "") else default)
    except TypeError, ValueError:
        color = QtGui.QColor()
    if not color.isValid():
        color = QtGui.QColor(default)
        if not color.isValid():
            color = QtGui.QColor("#ffffff")
    return color


def chroma_fill_color(canvas: dict[str, Any] | None) -> QtGui.QColor:
    return qcolor((canvas or {}).get("chroma_color"), "#00FF00")


def canvas_fill_color(canvas: dict[str, Any]) -> QtGui.QColor:
    if is_websocket_mode(canvas):
        color = qcolor(canvas.get("web_background_color"), DEFAULT_WEB_BACKGROUND)
        return QtGui.QColor.fromRgb(color.rgb())
    return chroma_fill_color(canvas)


def live_window_is_layered(canvas: dict[str, Any] | None, designer: bool = False) -> bool:
    """True when the live overlay must composite onto the desktop (not a black fill)."""
    if designer:
        return False
    if is_onscreen_mode(canvas):
        return True
    return canvas_fill_color(canvas or {}).alpha() < 255


def _font_scale(item: dict[str, Any] | None) -> float:
    if not item:
        return 1.0
    style = item.get("style") or {}
    if not style.get("auto_scale_font"):
        return 1.0
    base = float(style.get("font_scale_base") or 0)
    if base <= 1:
        base = 100.0
    current = min(float(item.get("w") or 1), float(item.get("h") or 1))
    return max(0.35, min(6.0, current / base))


def _scaled_font_px(style: dict[str, Any], key: str, item: dict[str, Any] | None, default: int = 11) -> int:
    size = style.get(key)
    if size is None and (key.startswith("axis_") or key.startswith("caption_")):
        base = style.get("font_size")
        if key.startswith("caption_") and base is not None:
            # Legacy overlays: captions were drawn at ~42% of the value font.
            size = max(8, int(round(float(base) * 0.42)))
        else:
            size = base
    px = float(size if size is not None else default)
    return max(6, int(round(px * _font_scale(item))))


def effective_font_size(item: dict[str, Any] | None, key: str = "font_size", default: int = 11) -> int:
    """Pixel size actually drawn, including auto-scale."""
    style = (item or {}).get("style") or {}
    return _scaled_font_px(style, key, item, default)


def _make_font(
    family: str | None, size, bold: bool, italic: bool = False, underline: bool = False, strike: bool = False
) -> QtGui.QFont:
    font = QtGui.QFont()
    font.setFamily(family or "Segoe UI")
    font.setPixelSize(max(6, int(size or 11)))
    font.setBold(bool(bold))
    font.setItalic(bool(italic))
    font.setUnderline(bool(underline))
    font.setStrikeOut(bool(strike))
    font.setStyleStrategy(QtGui.QFont.PreferAntialias)
    return font


def _font_flag(style: dict[str, Any], name: str, prefix: str = "", default=False):
    key = f"{prefix}{name}" if prefix else name
    if key in style:
        return style.get(key, default)
    return style.get(name, default)


def _font(style: dict[str, Any], item: dict[str, Any] | None = None, prefix: str = "") -> QtGui.QFont:
    size_key = f"{prefix}font_size" if prefix else "font_size"
    family = style.get(f"{prefix}font_family") if prefix else style.get("font_family")
    if prefix:
        family = family or style.get("font_family")
    return _make_font(
        family,
        _scaled_font_px(style, size_key, item),
        _font_flag(style, "font_bold", prefix, True),
        _font_flag(style, "font_italic", prefix, False),
        _font_flag(style, "font_underline", prefix, False),
        _font_flag(style, "font_strike", prefix, False),
    )


def _axis_label_font(style: dict[str, Any], item: dict[str, Any] | None = None) -> QtGui.QFont:
    return _font(style, item, prefix="axis_label_")


def _painter_is_designer(painter: QtGui.QPainter | None) -> bool:
    """True when painting the Overlay tab canvas (not the live overlay window)."""
    try:
        device = painter.device() if painter is not None else None
    except Exception:
        return False
    return bool(getattr(device, "interactive", False))


def _outline_pen(
    border,
    width,
    fill_color: QtGui.QColor,
    default_border="#2c3a52",
    designer: bool = False,
) -> QtGui.QPen:
    """Pen for a shape. Designer-only ghost when fill and border are both transparent."""
    try:
        w = float(width)
    except TypeError, ValueError:
        w = 2.0
    border_c = qcolor(border, default_border)
    if border_c.alpha() <= 0:
        if designer and fill_color.alpha() <= 0:
            ghost = QtGui.QPen(QtGui.QColor("#ffffff"))
            ghost.setWidthF(max(1.0, w))
            ghost.setStyle(QtCore.Qt.DashLine)
            ghost.setJoinStyle(QtCore.Qt.RoundJoin)
            ghost.setCapStyle(QtCore.Qt.RoundCap)
            return ghost
        return QtGui.QPen(QtCore.Qt.NoPen)
    if fill_color.alpha() <= 0:
        return _pen(border_c, max(1.0, w) if designer else w)
    return _pen(border, w)


def set_fill_and_outline(
    painter: QtGui.QPainter,
    fill,
    border,
    width,
    default_fill="#121826",
    default_border="#2c3a52",
    rect=None,
):
    from .gradient import gradient_preview_color, is_gradient, paint_value_brush

    if is_gradient(fill):
        target = QtCore.QRectF(rect) if rect is not None else QtCore.QRectF(painter.clipBoundingRect())
        if target.isEmpty():
            target = QtCore.QRectF(0, 0, 100, 100)
        painter.setBrush(paint_value_brush(fill, target, default_fill))
        fill_c = qcolor(gradient_preview_color(fill), default_fill)
    else:
        fill_c = qcolor(fill, default_fill)
        painter.setBrush(QtCore.Qt.NoBrush if fill_c.alpha() <= 0 else QtGui.QBrush(fill_c))
    painter.setPen(
        _outline_pen(
            border,
            width,
            fill_c,
            default_border,
            designer=_painter_is_designer(painter),
        )
    )


def _shadow_offset_xy(angle_deg: float, distance: float) -> tuple[float, float]:
    """0° = right, 90° = up (screen Y is down)."""
    rad = math.radians(float(angle_deg) % 360.0)
    dist = max(0.0, float(distance))
    return dist * math.cos(rad), -dist * math.sin(rad)


def resolve_font_shadow(style: dict[str, Any] | None, prefix: str = "") -> dict[str, Any]:
    """Normalize font shadow style; migrates legacy dx/dy into angle/distance."""
    style = style or {}
    on = bool(_font_flag(style, "font_shadow", prefix, False))
    color = qcolor(_font_flag(style, "font_shadow_color", prefix, "#80000000"), "#80000000")
    angle_raw = _font_flag(style, "font_shadow_angle", prefix, None)
    distance_raw = _font_flag(style, "font_shadow_distance", prefix, None)
    try:
        dx_legacy = float(_font_flag(style, "font_shadow_dx", prefix, 2) or 0)
    except TypeError, ValueError:
        dx_legacy = 2.0
    try:
        dy_legacy = float(_font_flag(style, "font_shadow_dy", prefix, 2) or 0)
    except TypeError, ValueError:
        dy_legacy = 2.0

    if angle_raw is None or distance_raw is None:
        distance = math.hypot(dx_legacy, dy_legacy)
        angle = (math.degrees(math.atan2(-dy_legacy, dx_legacy)) % 360.0) if distance > 1e-6 else 135.0
    else:
        try:
            angle = float(angle_raw) % 360.0
        except TypeError, ValueError:
            angle = 135.0
        try:
            distance = max(0.0, float(distance_raw))
        except TypeError, ValueError:
            distance = 3.0

    try:
        spread = max(0.0, min(100.0, float(_font_flag(style, "font_shadow_spread", prefix, 0) or 0)))
    except TypeError, ValueError:
        spread = 0.0
    try:
        size = max(0.0, float(_font_flag(style, "font_shadow_size", prefix, 0) or 0))
    except TypeError, ValueError:
        size = 0.0

    dx, dy = _shadow_offset_xy(angle, distance)
    # Dirty-rect padding: offset + blur (spread expansion is capped in the painter).
    expand = min(size * (spread / 100.0), size, 24.0)
    return {
        "on": on,
        "color": color,
        "angle": angle,
        "distance": distance,
        "spread": spread,
        "size": size,
        "dx": dx,
        "dy": dy,
        "extent": distance + min(size, 48.0) + expand,
    }


def _draw_text_at(painter: QtGui.QPainter, text: str, rect, point, flags: int, ox: float, oy: float):
    if rect is not None:
        painter.drawText(rect.translated(ox, oy), flags, text)
    elif point is not None:
        painter.drawText(point + QtCore.QPointF(ox, oy), text)


def _expand_path(path: QtGui.QPainterPath, expand: float) -> QtGui.QPainterPath:
    """Grow a filled path outward (round join) for shadow spread."""
    if expand <= 0.25 or path.isEmpty():
        return QtGui.QPainterPath(path)
    stroker = QtGui.QPainterPathStroker()
    stroker.setWidth(float(expand) * 2.0)
    stroker.setJoinStyle(QtCore.Qt.RoundJoin)
    stroker.setCapStyle(QtCore.Qt.RoundCap)
    return path.united(stroker.createStroke(path))


def _paint_font_shadow(
    painter: QtGui.QPainter,
    text: str,
    font: QtGui.QFont,
    shadow: dict[str, Any],
    rect,
    point,
    flags: int,
    path: QtGui.QPainterPath | None = None,
):
    """Drop shadow.

    Size = blur radius (px). Spread = modest silhouette growth before blur
    (0–100% of Size, capped). Softness is approximated by faint offset stamps —
    never by scaling the shape up (that created a huge black slab).
    """
    if not shadow.get("on"):
        return
    dx = float(shadow.get("dx") or 0)
    dy = float(shadow.get("dy") or 0)
    blur = max(0.0, float(shadow.get("size") or 0))
    spread = max(0.0, min(100.0, float(shadow.get("spread") or 0)))
    # Keep spread from exploding into a giant opaque pad behind the widget.
    expand = min(blur * (spread / 100.0), max(0.0, blur), 24.0)
    soft = min(blur, 48.0)
    base = QtGui.QColor(shadow.get("color") or "#80000000")
    if base.alpha() <= 0:
        return

    def _fill_text(color: QtGui.QColor, ox: float, oy: float):
        painter.setPen(color)
        _draw_text_at(painter, text, rect, point, flags, ox, oy)

    if path is not None:
        shape = _expand_path(path, expand)
        painter.save()
        painter.setPen(QtCore.Qt.NoPen)
        if soft < 0.5:
            stamp = QtGui.QPainterPath(shape)
            stamp.translate(dx, dy)
            painter.fillPath(stamp, base)
            painter.restore()
            return
        # Compose soft stamps once, blit thereafter (live + designer).
        br = shape.boundingRect()
        pad = int(math.ceil(soft)) + 2
        iw = max(1, int(math.ceil(br.width())) + pad * 2)
        ih = max(1, int(math.ceil(br.height())) + pad * 2)
        # Quantize geometry so tiny float noise does not thrash the cache.
        cache_key = (
            "pathsoft",
            round(br.x(), 1),
            round(br.y(), 1),
            round(br.width(), 1),
            round(br.height(), 1),
            round(soft, 2),
            round(expand, 2),
            base.rgba(),
            pad,
            shape.elementCount(),
        )
        soft_pm = _widget_shadow_cache.get(cache_key)
        if soft_pm is None or soft_pm.isNull():
            buffer = QtGui.QImage(iw, ih, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
            buffer.fill(QtCore.Qt.transparent)
            layer = QtGui.QPainter(buffer)
            layer.setRenderHint(QtGui.QPainter.Antialiasing, False)
            layer.setPen(QtCore.Qt.NoPen)
            ox0 = -br.x() + pad
            oy0 = -br.y() + pad
            layers = max(3, min(8, int(math.ceil(soft * 0.5)) + 2))
            ring = max(8, min(14, 6 + layers))
            for layer_i in range(layers, 0, -1):
                t = layer_i / float(layers)
                radius = soft * t
                falloff = math.exp(-3.2 * t * t)
                sample = QtGui.QColor(base)
                sample.setAlphaF(min(0.12, base.alphaF() * falloff * (0.55 / layers)))
                for i in range(ring):
                    a = (2.0 * math.pi * i) / ring
                    stamp = QtGui.QPainterPath(shape)
                    stamp.translate(ox0 + radius * math.cos(a), oy0 + radius * math.sin(a))
                    layer.fillPath(stamp, sample)
            core = QtGui.QPainterPath(shape)
            core.translate(ox0, oy0)
            core_color = QtGui.QColor(base)
            core_color.setAlphaF(min(0.55, base.alphaF() * 0.75))
            layer.fillPath(core, core_color)
            layer.end()
            soft_pm = QtGui.QPixmap.fromImage(buffer)
            if len(_widget_shadow_cache) > 64:
                _widget_shadow_cache.clear()
            _widget_shadow_cache[cache_key] = soft_pm
        painter.drawPixmap(QtCore.QPointF(br.x() + dx - pad, br.y() + dy - pad), soft_pm)
        painter.restore()
        return

    # Text (no path): same offset-stamp approach.
    if soft < 0.5 and expand < 0.5:
        _fill_text(base, dx, dy)
        return
    # Text shadows are cheap enough; keep a lighter stamp set only while live.
    if _live_fast_paint:
        layers = max(2, min(3, int(math.ceil(soft * 0.25)) + 1))
        ring = max(4, min(6, 3 + layers))
    else:
        layers = max(3, min(8, int(math.ceil(soft * 0.5)) + 2))
        ring = max(8, min(14, 6 + layers))
    for layer in range(layers, 0, -1):
        t = layer / float(layers)
        radius = soft * t + expand * 0.25
        falloff = math.exp(-3.2 * t * t)
        sample = QtGui.QColor(base)
        sample.setAlphaF(min(0.14, base.alphaF() * falloff * (0.6 / layers)))
        for i in range(ring):
            a = (2.0 * math.pi * i) / ring
            _fill_text(sample, dx + radius * math.cos(a), dy + radius * math.sin(a))
    core = QtGui.QColor(base)
    core.setAlphaF(min(0.7, base.alphaF() * 0.85))
    _fill_text(core, dx, dy)


def _multiline_text_size(font: QtGui.QFont, text: str) -> tuple[float, float, list[float]]:
    """Return (block_width, block_height, per-line widths) for hard-broken text."""
    lines = str(text).split("\n") or [""]
    metrics = QtGui.QFontMetricsF(font)
    widths = [float(metrics.horizontalAdvance(line)) for line in lines]
    line_h = float(metrics.lineSpacing())
    return (max(widths) if widths else 0.0, line_h * max(1, len(lines)), widths)


def _multiline_text_path(
    font: QtGui.QFont,
    text: str,
    rect: QtCore.QRectF | None,
    point: QtCore.QPointF | None,
) -> QtGui.QPainterPath:
    """Vector outline for multiline text (addText does not honor \\n)."""
    lines = str(text).split("\n") or [""]
    metrics = QtGui.QFontMetricsF(font)
    line_h = float(metrics.lineSpacing())
    widths = [float(metrics.horizontalAdvance(line)) for line in lines]
    block_w = max(widths) if widths else 0.0
    block_h = line_h * len(lines)
    if rect is not None:
        left = rect.center().x() - block_w / 2.0
        top = rect.center().y() - block_h / 2.0
        base0 = top + metrics.ascent()
    else:
        origin = point if point is not None else QtCore.QPointF(0.0, 0.0)
        left = origin.x() - block_w / 2.0
        base0 = origin.y() - block_h / 2.0 + metrics.ascent()
    path = QtGui.QPainterPath()
    for index, line in enumerate(lines):
        x = left + (block_w - widths[index]) / 2.0
        path.addText(QtCore.QPointF(x, base0 + index * line_h), font, line)
    return path


def _draw_text_ex(
    painter: QtGui.QPainter,
    text: str,
    target,
    font: QtGui.QFont,
    color,
    style: dict[str, Any] | None = None,
    prefix: str = "",
    flags: int | None = None,
):
    """Draw widget text with optional shadow and pixel stroke."""
    if not text:
        return
    style = style or {}
    # AlignCenter + TextWordWrap: soft-wrap long lines; hard breaks from \\n / Shift+Enter.
    flags = int(QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap if flags is None else flags)
    fill = qcolor(color, "#f4efe4")
    shadow = resolve_font_shadow(style, prefix)
    try:
        stroke_w = float(_font_flag(style, "font_stroke_width", prefix, 0) or 0)
    except TypeError, ValueError:
        stroke_w = 0.0
    stroke_color = qcolor(_font_flag(style, "font_stroke_color", prefix, "#000000"), "#000000")
    painter.save()
    painter.setFont(font)
    rect = target if isinstance(target, QtCore.QRectF) else None
    point = target if isinstance(target, QtCore.QPointF) else None
    if stroke_w > 0:
        path = _multiline_text_path(font, text, rect, point)
        _paint_font_shadow(painter, text, font, shadow, rect, point, flags, path=path)
        painter.strokePath(path, _pen(stroke_color, stroke_w))
        painter.fillPath(path, fill)
    else:
        _paint_font_shadow(painter, text, font, shadow, rect, point, flags, path=None)
        painter.setPen(fill)
        if rect is not None:
            painter.drawText(rect, flags, text)
        elif point is not None:
            painter.drawText(point, text)
    painter.restore()


def fill_brush(value, default="#121826", rect=None):
    from .gradient import is_gradient, paint_value_brush

    if is_gradient(value):
        target = QtCore.QRectF(rect) if rect is not None else QtCore.QRectF(0, 0, 100, 100)
        return paint_value_brush(value, target, default)
    color = qcolor(value, default)
    if color.alpha() <= 0:
        return QtCore.Qt.NoBrush
    return color


def resolve_widget_shadow(style: dict[str, Any] | None) -> dict[str, Any]:
    """Widget body drop shadow (Appearance), same params as font shadow."""
    style = style or {}
    mapped = {
        "font_shadow": style.get("shadow"),
        "font_shadow_color": style.get("shadow_color"),
        "font_shadow_angle": style.get("shadow_angle"),
        "font_shadow_distance": style.get("shadow_distance"),
        "font_shadow_spread": style.get("shadow_spread"),
        "font_shadow_size": style.get("shadow_size"),
        "font_shadow_dx": style.get("shadow_dx"),
        "font_shadow_dy": style.get("shadow_dy"),
    }
    return resolve_font_shadow(mapped, "")


def widget_body_path(item: dict[str, Any]) -> QtGui.QPainterPath:
    """Approximate filled body used for widget drop shadows."""
    rect = widget_rect(item)
    style = item.get("style") or {}
    path = QtGui.QPainterPath()
    wtype = str(item.get("type") or "")
    try:
        radius = max(0.0, float(style.get("corner_radius") or 0))
    except TypeError, ValueError:
        radius = 0.0
    circular = wtype in {
        "axis_stick_circle",
        "axis_radial",
        "axis_dial",
        "axis_encoder",
        "hat",
        "axis_radio",
    }
    if uses_shape_geometry(item):
        try:
            shaped = shape_path(item)
            if shaped is not None and not shaped.isEmpty():
                return _clip_path_to_crop(item, shaped)
        except Exception:
            pass
    if circular or (wtype == "button" and normalize_shape_kind(style.get("shape")) in ("circle", "ellipse")):
        path.addEllipse(rect)
    elif radius > 0.05:
        path.addRoundedRect(rect, radius, radius)
    else:
        path.addRect(rect)
    return _clip_path_to_crop(item, path)


def _widget_shadow_image_path(item: dict[str, Any]) -> str:
    """File path whose alpha should mask the drop shadow (empty → geometric body)."""
    style = item.get("style") or {}
    # Prefer off/base image; any widget with a raster/SVG asset shadows that silhouette.
    for key in ("image_path", "paddle_image", "image_path_on"):
        path = str(style.get(key) or "").strip()
        if path:
            return path
    return ""


_widget_shadow_cache: dict[tuple, QtGui.QPixmap] = {}
# While True, skip drop shadows so large-group move/rotate cannot stall the UI thread.
_interaction_paint = False
# Live HUD paint: prefer cached soft-shadow blits / lighter text stamps (shadows stay on).
_live_fast_paint = False


def set_interaction_paint(enabled: bool):
    global _interaction_paint
    _interaction_paint = bool(enabled)


def interaction_paint() -> bool:
    return _interaction_paint


def set_live_fast_paint(enabled: bool):
    global _live_fast_paint
    _live_fast_paint = bool(enabled)


def live_fast_paint() -> bool:
    return _live_fast_paint


def _image_shadow_silhouette(path: str, width: int, height: int, color: QtGui.QColor) -> QtGui.QPixmap:
    """Tinted copy of *path* that keeps the image alpha (transparent where the image is)."""
    width = max(1, int(width))
    height = max(1, int(height))
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0.0
    key = (path, mtime, width, height, color.rgba(), 2)  # v2 = DestinationIn mask
    cached = _widget_shadow_cache.get(key)
    if cached is not None and not cached.isNull():
        return cached

    from .images import is_svg_path, render_svg

    buffer = QtGui.QImage(width, height, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    buffer.fill(QtCore.Qt.transparent)
    layer = QtGui.QPainter(buffer)
    layer.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    layer.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)
    local = QtCore.QRectF(0.0, 0.0, float(width), float(height))
    # Fill shadow color, then DestinationIn with the image alpha (keeps transparency).
    layer.setCompositionMode(QtGui.QPainter.CompositionMode_Source)
    layer.fillRect(local, color)
    layer.setCompositionMode(QtGui.QPainter.CompositionMode_DestinationIn)
    if is_svg_path(path):
        render_svg(layer, path, local, keep_aspect=False)
    else:
        pixmap = _widget_image_pixmap(path)
        if pixmap.isNull():
            layer.end()
            return QtGui.QPixmap()
        image = pixmap.toImage().convertToFormat(QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        scaled = QtGui.QPixmap.fromImage(image).scaled(
            QtCore.QSize(width, height),
            QtCore.Qt.AspectRatioMode.IgnoreAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        layer.drawPixmap(0, 0, scaled)
    layer.end()
    out = QtGui.QPixmap.fromImage(buffer)
    if len(_widget_shadow_cache) > 48:
        _widget_shadow_cache.clear()
    _widget_shadow_cache[key] = out
    return out


def _paint_image_drop_shadow(painter: QtGui.QPainter, item: dict[str, Any], path: str, shadow: dict[str, Any]):
    """Drop shadow masked to the image alpha; Size/Spread match geometric widget shadows."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    keep_aspect = bool(style.get("image_keep_aspect", True))
    content = _image_content_rect(path, rect, keep_aspect)
    if content is None or content.isEmpty():
        return
    dx = float(shadow.get("dx") or 0)
    dy = float(shadow.get("dy") or 0)
    blur = max(0.0, float(shadow.get("size") or 0))
    spread = max(0.0, min(100.0, float(shadow.get("spread") or 0)))
    expand = min(blur * (spread / 100.0), max(0.0, blur), 24.0)
    soft = min(blur, 48.0)
    base = QtGui.QColor(shadow.get("color") or "#80000000")
    if base.alpha() <= 0:
        return
    width = max(1, int(math.ceil(content.width())))
    height = max(1, int(math.ceil(content.height())))
    # Opaque RGB silhouette; stamp strength comes from painter opacity × base alpha.
    tint = QtGui.QColor(base)
    tint.setAlpha(255)
    silhouette = _image_shadow_silhouette(path, width, height, tint)
    if silhouette.isNull():
        return
    origin = content.topLeft()
    widget_op = _opacity(style)
    base_a = max(0.0, min(1.0, base.alphaF()))

    painter.save()
    painter.setOpacity(widget_op)
    if soft < 0.5:
        pad = expand
        painter.setOpacity(widget_op * base_a)
        if pad <= 0.05:
            painter.drawPixmap(QtCore.QPointF(origin.x() + dx, origin.y() + dy), silhouette)
        else:
            painter.drawPixmap(
                QtCore.QRectF(origin.x() + dx - pad, origin.y() + dy - pad, width + pad * 2.0, height + pad * 2.0),
                silhouette,
                QtCore.QRectF(0, 0, width, height),
            )
        painter.restore()
        return

    # Compose soft stamps once into a pixmap, then blit — keeps live shadows without
    # re-running dozens of stamps every frame (that was starving vJoy).
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0.0
    pad = int(math.ceil(soft + expand)) + 2
    cache_key = ("imgsoft", path, mtime, width, height, round(soft, 2), round(expand, 2), base.rgba(), pad)
    soft_pm = _widget_shadow_cache.get(cache_key)
    if soft_pm is None or soft_pm.isNull():
        pw = width + pad * 2
        ph = height + pad * 2
        buffer = QtGui.QImage(pw, ph, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        buffer.fill(QtCore.Qt.transparent)
        layer = QtGui.QPainter(buffer)
        layer.setRenderHint(QtGui.QPainter.Antialiasing, False)

        def _stamp_buf(alpha: float, ox: float, oy: float, grow: float = 0.0):
            layer.setOpacity(max(0.0, min(1.0, alpha)))
            if grow <= 0.05:
                layer.drawPixmap(QtCore.QPointF(pad + ox, pad + oy), silhouette)
                return
            layer.drawPixmap(
                QtCore.QRectF(pad + ox - grow, pad + oy - grow, width + grow * 2.0, height + grow * 2.0),
                silhouette,
                QtCore.QRectF(0, 0, width, height),
            )

        layers = max(3, min(6, int(math.ceil(soft * 0.4)) + 2))
        ring = max(6, min(10, 4 + layers))
        for layer_i in range(layers, 0, -1):
            t = layer_i / float(layers)
            radius = soft * t
            falloff = math.exp(-3.2 * t * t)
            sample_a = min(0.12, base_a * falloff * (0.55 / layers))
            for i in range(ring):
                a = (2.0 * math.pi * i) / ring
                _stamp_buf(sample_a, radius * math.cos(a), radius * math.sin(a), expand)
        _stamp_buf(min(0.55, base_a * 0.75), 0.0, 0.0, expand)
        layer.end()
        soft_pm = QtGui.QPixmap.fromImage(buffer)
        if len(_widget_shadow_cache) > 64:
            _widget_shadow_cache.clear()
        _widget_shadow_cache[cache_key] = soft_pm

    painter.drawPixmap(QtCore.QPointF(origin.x() + dx - pad, origin.y() + dy - pad), soft_pm)
    painter.restore()


def paint_widget_drop_shadow(painter: QtGui.QPainter, item: dict[str, Any]):
    shadow = resolve_widget_shadow(item.get("style"))
    if not shadow.get("on"):
        return
    # Drag/rotate of large groups must not pay for soft-shadow stamps on the UI thread.
    if _interaction_paint:
        return
    image_path = "" if crop_is_active(item) else _widget_shadow_image_path(item)
    if image_path:
        from .images import is_svg_path, svg_renderer

        usable = (is_svg_path(image_path) and svg_renderer(image_path) is not None) or (
            not is_svg_path(image_path) and not _widget_image_pixmap(image_path).isNull()
        )
        if usable:
            _paint_image_drop_shadow(painter, item, image_path, shadow)
            return
        # Asset configured but unloadable — never fall back to a solid rectangle slab.
        return
    path = widget_body_path(item)
    if path.isEmpty():
        return
    painter.save()
    painter.setOpacity(_opacity(item.get("style") or {}))
    _paint_font_shadow(painter, "", QtGui.QFont(), shadow, None, None, int(QtCore.Qt.AlignCenter), path=path)
    painter.restore()


def _border_w(style: dict[str, Any] | None, default: float = 2.0) -> float:
    """Border width in px. 0 is valid (no stroke); missing falls back to *default*."""
    if not border_is_enabled(style):
        return 0.0
    value = (style or {}).get("border_width")
    if value is None or value == "":
        return float(default)
    try:
        return max(0.0, float(value))
    except TypeError, ValueError:
        return float(default)


def border_is_enabled(style: dict[str, Any] | None) -> bool:
    """True when the widget should stroke a border. Missing key keeps legacy width behavior."""
    if not style:
        return True
    if "border_enabled" in style:
        return bool(style.get("border_enabled"))
    try:
        return float(style.get("border_width") or 0) > 0
    except TypeError, ValueError:
        return True


def _pen(color, width=1.0) -> QtGui.QPen:
    try:
        w = float(width)
    except TypeError, ValueError:
        w = 1.0
    if w <= 0:
        return QtGui.QPen(QtCore.Qt.NoPen)
    pen_color = qcolor(color)
    if pen_color.alpha() <= 0:
        return QtGui.QPen(QtCore.Qt.NoPen)
    pen = QtGui.QPen(pen_color)
    pen.setWidthF(w)
    pen.setJoinStyle(QtCore.Qt.RoundJoin)
    pen.setCapStyle(QtCore.Qt.RoundCap)
    return pen


def _clamp(value: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


def _opacity(style: dict[str, Any]) -> float:
    try:
        value = style.get("opacity")
        if value is None:
            return 1.0
        return max(0.0, min(1.0, float(value)))
    except TypeError, ValueError:
        return 1.0


def _deadzone(value: float, style: dict) -> float:
    zone = float(style.get("deadzone") or 0.0)
    if zone > 0 and abs(value) < zone:
        return 0.0
    return value


def _xyz(value) -> tuple[float, float, float]:
    if isinstance(value, (tuple, list)) and len(value) >= 3:
        return _clamp(float(value[0])), _clamp(float(value[1])), _clamp(float(value[2]))
    x, y = _xy(value)
    return x, y, 0.0


def _ternary_contrib(value: float) -> float:
    """Map a centered axis (-1…1) onto a corner contribution (0…1). -1→0, 0→0.5, +1→1."""
    try:
        return max(0.0, min(1.0, (float(value) + 1.0) * 0.5))
    except TypeError, ValueError:
        return 0.0


def _ternary_to_axis(share: float) -> float:
    """Map a corner contribution (0…1) back onto a centered axis (-1…1)."""
    try:
        return _clamp(float(share) * 2.0 - 1.0)
    except TypeError, ValueError:
        return -1.0


def _ternary_values(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Contributions after -1…1→0…1. Keep ≥0 and sum ≤ 1 so the indicator stays inside."""
    sx, sy, sz = _ternary_contrib(x), _ternary_contrib(y), _ternary_contrib(z)
    total = sx + sy + sz
    if total > 1.0:
        sx, sy, sz = sx / total, sy / total, sz / total
    return sx, sy, sz


def _clamp_barycentric(a: float, b: float, c: float) -> tuple[float, float, float]:
    a = max(0.0, float(a))
    b = max(0.0, float(b))
    c = max(0.0, float(c))
    total = a + b + c
    if total <= 1e-9:
        third = 1.0 / 3.0
        return third, third, third
    return a / total, b / total, c / total


def _ternary_triangle(item: dict[str, Any]) -> tuple[QtCore.QPointF, QtCore.QPointF, QtCore.QPointF]:
    """Top / left / right corners of the power triangle inside the widget."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    inner = _inner_rect(rect, style)
    margin = max(8.0, min(inner.width(), inner.height()) * 0.08)
    avail_w = max(48.0, inner.width() - margin * 2)
    avail_h = max(48.0, inner.height() - margin * 2)
    side = min(avail_w, avail_h * 2.0 / math.sqrt(3.0))
    height = side * math.sqrt(3.0) / 2.0
    cx = inner.center().x()
    mid_y = inner.center().y()
    top = QtCore.QPointF(cx, mid_y - height * 2.0 / 3.0)
    left = QtCore.QPointF(cx - side / 2.0, mid_y + height / 3.0)
    right = QtCore.QPointF(cx + side / 2.0, mid_y + height / 3.0)
    return top, left, right


def _ternary_centroid(top: QtCore.QPointF, left: QtCore.QPointF, right: QtCore.QPointF) -> QtCore.QPointF:
    return QtCore.QPointF((top.x() + left.x() + right.x()) / 3.0, (top.y() + left.y() + right.y()) / 3.0)


def _point_to_barycentric(
    point: QtCore.QPointF,
    top: QtCore.QPointF,
    left: QtCore.QPointF,
    right: QtCore.QPointF,
) -> tuple[float, float, float]:
    """Triangle barycentric weights for top / left / right. Outside points are clamped in."""
    den = (left.y() - right.y()) * (top.x() - right.x()) + (right.x() - left.x()) * (top.y() - right.y())
    if abs(den) <= 1e-9:
        third = 1.0 / 3.0
        return third, third, third
    a = ((left.y() - right.y()) * (point.x() - right.x()) + (right.x() - left.x()) * (point.y() - right.y())) / den
    b = ((right.y() - top.y()) * (point.x() - right.x()) + (top.x() - right.x()) * (point.y() - right.y())) / den
    c = 1.0 - a - b
    return _clamp_barycentric(a, b, c)


def _point_to_ternary_values(
    point: QtCore.QPointF,
    top: QtCore.QPointF,
    left: QtCore.QPointF,
    right: QtCore.QPointF,
) -> tuple[float, float, float]:
    """Map a point in the triangle to centered axis values (-1…1)."""
    a, b, c = _point_to_barycentric(point, top, left, right)
    m = min(a, b, c)
    return _ternary_to_axis(a - m), _ternary_to_axis(b - m), _ternary_to_axis(c - m)


def _ternary_point(
    top: QtCore.QPointF,
    left: QtCore.QPointF,
    right: QtCore.QPointF,
    x: float,
    y: float,
    z: float,
) -> QtCore.QPointF:
    """Centered axes (-1…1) map to 0…1 contributions; the indicator stays inside the triangle."""
    sx, sy, sz = _ternary_values(x, y, z)
    centroid = _ternary_centroid(top, left, right)
    return QtCore.QPointF(
        centroid.x() + sx * (top.x() - centroid.x()) + sy * (left.x() - centroid.x()) + sz * (right.x() - centroid.x()),
        centroid.y() + sx * (top.y() - centroid.y()) + sy * (left.y() - centroid.y()) + sz * (right.y() - centroid.y()),
    )


def _xy(value) -> tuple[float, float]:
    if isinstance(value, (tuple, list)) and len(value) >= 2:
        return _clamp(float(value[0])), _clamp(float(value[1]))
    if isinstance(value, (int, float)):
        return _clamp(float(value)), 0.0
    return 0.0, 0.0


def _axis(value) -> float:
    if isinstance(value, (tuple, list)):
        return _clamp(float(value[0] if value else 0.0))
    if isinstance(value, (int, float)):
        return _clamp(float(value))
    return 0.0


def _pressed(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return abs(value) > 0.5
    if isinstance(value, (tuple, list)) and value:
        return any(abs(float(v)) > 0.15 for v in value)
    return False


def widget_rect(item: dict[str, Any]) -> QtCore.QRectF:
    return QtCore.QRectF(item["x"], item["y"], item["w"], item["h"])


_CROP_SETTINGS = ("GremlinEx (GEX)", "Overlay")
_CROP_EDIT_KEY = "crop_edit"
_CROP_MIN_VISIBLE = 8


def clamp_crop(width, height, left, top, right, bottom, minimum: int = _CROP_MIN_VISIBLE):
    """Keep a crop inset inside the widget and leave at least *minimum* pixels visible."""

    def _n(value) -> int:
        try:
            return max(0, int(round(float(value or 0))))
        except TypeError, ValueError:
            return 0

    left, top, right, bottom = _n(left), _n(top), _n(right), _n(bottom)
    try:
        width = max(minimum, int(round(float(width or minimum))))
    except TypeError, ValueError:
        width = minimum
    try:
        height = max(minimum, int(round(float(height or minimum))))
    except TypeError, ValueError:
        height = minimum
    if left + right > width - minimum:
        extra = left + right - (width - minimum)
        take = min(right, extra)
        right -= take
        left = max(0, left - (extra - take))
    if top + bottom > height - minimum:
        extra = top + bottom - (height - minimum)
        take = min(bottom, extra)
        bottom -= take
        top = max(0, top - (extra - take))
    return left, top, right, bottom


def crop_insets(item: dict[str, Any] | None) -> tuple[int, int, int, int]:
    raw = (item or {}).get("crop") if isinstance(item, dict) else None
    if not isinstance(raw, dict):
        raw = {}
    return clamp_crop(
        (item or {}).get("w") if isinstance(item, dict) else _CROP_MIN_VISIBLE,
        (item or {}).get("h") if isinstance(item, dict) else _CROP_MIN_VISIBLE,
        raw.get("l"),
        raw.get("t"),
        raw.get("r"),
        raw.get("b"),
    )


def crop_is_active(item: dict[str, Any] | None) -> bool:
    return any(crop_insets(item))


def cropped_rect(item: dict[str, Any]) -> QtCore.QRectF:
    rect = widget_rect(item)
    left, top, right, bottom = crop_insets(item)
    return rect.adjusted(float(left), float(top), float(-right), float(-bottom))


def crop_edit_uses_handles() -> bool:
    raw = str(QtCore.QSettings(*_CROP_SETTINGS).value(_CROP_EDIT_KEY, "sliders") or "sliders").casefold()
    return raw == "handles"


def set_crop_edit_mode(mode: str):
    QtCore.QSettings(*_CROP_SETTINGS).setValue(
        _CROP_EDIT_KEY,
        "handles" if str(mode or "").casefold() == "handles" else "sliders",
    )


def _clip_path_to_crop(item: dict[str, Any], path: QtGui.QPainterPath) -> QtGui.QPainterPath:
    if path.isEmpty() or not crop_is_active(item):
        return path
    clip = QtGui.QPainterPath()
    clip.addRect(cropped_rect(item))
    return path.intersected(clip)


def normalize_rotation(value) -> float:
    try:
        angle = float(value or 0.0)
    except TypeError, ValueError:
        return 0.0
    angle = (angle + 180.0) % 360.0 - 180.0
    if abs(angle) < 1e-9:
        return 0.0
    return angle


def widget_rotation_deg(item: dict[str, Any] | None) -> float:
    if not item:
        return 0.0
    return normalize_rotation(item.get("rotation"))


def widget_center(item: dict[str, Any]) -> QtCore.QPointF:
    return widget_rect(item).center()


def rotate_point_around(x: float, y: float, cx: float, cy: float, degrees: float) -> tuple[float, float]:
    """Rotate (x, y) around (cx, cy) by *degrees* using QPainter's clockwise convention."""
    if abs(degrees) < 1e-9:
        return float(x), float(y)
    rad = math.radians(float(degrees))
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    dx = float(x) - float(cx)
    dy = float(y) - float(cy)
    # Same 2D matrix as QTransform.rotate (clockwise on screen y-down coords).
    return cx + cos_a * dx - sin_a * dy, cy + sin_a * dx + cos_a * dy


def apply_group_rotation_delta(
    items: list[dict[str, Any]],
    start_geoms: dict[str, dict[str, float]],
    pivot_x: float,
    pivot_y: float,
    delta_deg: float,
):
    """Orbit widget centers around a shared pivot and add *delta_deg* to each rotation.

    ``start_geoms`` maps widget id → ``{x, y, w, h, rotation}`` captured before the gesture.
    """
    for item in items:
        wid = str(item.get("id") or "")
        geom = start_geoms.get(wid)
        if not geom:
            continue
        w = max(1.0, float(geom.get("w") or item.get("w") or 1))
        h = max(1.0, float(geom.get("h") or item.get("h") or 1))
        ox = float(geom.get("x") or 0.0) + w * 0.5
        oy = float(geom.get("y") or 0.0) + h * 0.5
        nx, ny = rotate_point_around(ox, oy, pivot_x, pivot_y, delta_deg)
        item["x"] = int(round(nx - w * 0.5))
        item["y"] = int(round(ny - h * 0.5))
        item["rotation"] = normalize_rotation(float(geom.get("rotation") or 0.0) + float(delta_deg))


def widget_transform(item: dict[str, Any]) -> QtGui.QTransform:
    angle = widget_rotation_deg(item)
    center = widget_center(item)
    transform = QtGui.QTransform()
    transform.translate(center.x(), center.y())
    transform.rotate(angle)
    transform.translate(-center.x(), -center.y())
    return transform


def scene_to_widget_local(item: dict[str, Any], x: float, y: float) -> QtCore.QPointF:
    if abs(widget_rotation_deg(item)) < 0.001:
        return QtCore.QPointF(x, y)
    inverted, ok = widget_transform(item).inverted()
    if not ok:
        return QtCore.QPointF(x, y)
    return inverted.map(QtCore.QPointF(x, y))


def widget_local_to_scene(item: dict[str, Any], x: float, y: float) -> QtCore.QPointF:
    if abs(widget_rotation_deg(item)) < 0.001:
        return QtCore.QPointF(x, y)
    return widget_transform(item).map(QtCore.QPointF(x, y))


def widget_contains_point(item: dict[str, Any], x: float, y: float, *, cropped: bool = True) -> bool:
    point = scene_to_widget_local(item, x, y)
    use_crop = cropped and crop_is_active(item)
    if uses_shape_geometry(item):
        path = shape_path(item)
        if use_crop:
            path = _clip_path_to_crop(item, path)
        if path.contains(point):
            return True
        stroker = QtGui.QPainterPathStroker()
        border = _border_w(item.get("style"))
        stroker.setWidth(max(8.0, border + 6.0))
        return stroker.createStroke(path).contains(point)
    rect = cropped_rect(item) if use_crop else widget_rect(item)
    if item.get("style", {}).get("annunciator_round") and push_button_indicator(item) == "annunciator":
        face = _square_button_rect(item)
        return rect.contains(point) and QtCore.QLineF(face.center(), point).length() <= face.width() / 2
    if cropped and item.get("type") in SQUARE_BUTTON_TYPES:
        rect = rect.intersected(_square_button_rect(item))
    if cropped and item.get("type") in ("dual_shaft_knob", *AIRBUS_ROTARY_TYPES, *BOEING_ROTARY_TYPES):
        angle, radius = knob_pointer(item, x, y)
        if knob_hot_zone(item, radius, angle) is None:
            return False
    return rect.contains(point)


def _paint_cropped_body(painter: QtGui.QPainter, item: dict[str, Any], value, fn):
    """Draw *fn* at full size, then copy only the cropped rectangle onto *painter*."""
    full = widget_rect(item)
    crop = cropped_rect(item)
    if crop.width() < 1.0 or crop.height() < 1.0:
        return
    width = max(1, int(math.ceil(full.width())))
    height = max(1, int(math.ceil(full.height())))
    buffer = QtGui.QPixmap(width, height)
    buffer.fill(QtCore.Qt.transparent)
    buffer_painter = QtGui.QPainter(buffer)
    try:
        buffer_painter.setRenderHints(painter.renderHints())
        buffer_painter.translate(-full.left(), -full.top())
        fn(buffer_painter, item, value)
    finally:
        if buffer_painter.isActive():
            buffer_painter.end()
    source = QtCore.QRectF(
        crop.left() - full.left(),
        crop.top() - full.top(),
        crop.width(),
        crop.height(),
    )
    painter.drawPixmap(crop, buffer, source)


def _paint_crop_border(painter: QtGui.QPainter, item: dict[str, Any], rect: QtCore.QRectF):
    """Stroke the visible crop. The widget's own border sits on the full box and is clipped away."""
    style = item.get("style") or {}
    width = _border_w(style)
    if width <= 0:
        return
    radius = min(_corner_radius(style), rect.width() * 0.5, rect.height() * 0.5)
    painter.save()
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.setPen(_pen(style.get("border"), width))
    if radius > 0.05:
        painter.drawRoundedRect(rect, radius, radius)
    else:
        painter.drawRect(rect)
    painter.restore()


def widget_rotated_bounds(item: dict[str, Any]) -> QtCore.QRectF:
    rect = widget_rect(item)
    if abs(widget_rotation_deg(item)) < 0.001:
        return rect
    return widget_transform(item).mapRect(rect)


def widget_alignment_bounds(item: dict[str, Any]) -> QtCore.QRectF:
    """Axis-aligned bounds of the visible crop, used by snap lines."""
    rect = cropped_rect(item)
    if abs(widget_rotation_deg(item)) < 0.001:
        return rect
    return widget_transform(item).mapRect(rect)


def apply_widget_rotation(painter: QtGui.QPainter, item: dict[str, Any]):
    angle = widget_rotation_deg(item)
    if abs(angle) < 0.001:
        return
    center = widget_center(item)
    painter.translate(center)
    painter.rotate(angle)
    painter.translate(-center)


def _inner_rect(rect: QtCore.QRectF, style: dict[str, Any]) -> QtCore.QRectF:
    inset = max(0.5, _border_w(style) * 0.5)
    return rect.adjusted(inset, inset, -inset, -inset)


def _corner_radius(style: dict[str, Any], default: float = 6.0) -> float:
    try:
        value = style.get("corner_radius")
        if value is None:
            return default
        return max(0.0, float(value))
    except TypeError, ValueError:
        return default


def _clip_rounded(painter: QtGui.QPainter, rect: QtCore.QRectF, style: dict[str, Any], radius: float) -> QtCore.QRectF:
    inner = _inner_rect(rect, style)
    inset = max(0.5, _border_w(style) * 0.5)
    inner_r = max(0.0, radius - inset)
    if inner_r > 0:
        painter.setClipPath(_rounded(inner, inner_r))
    else:
        painter.setClipRect(inner)
    return inner


def _with_grid_fade(painter: QtGui.QPainter, bounds: QtCore.QRectF, style: dict[str, Any], circular: bool, draw_cb):
    if not style.get("grid_fade") or bounds.width() < 4 or bounds.height() < 4:
        draw_cb(painter)
        return
    width = max(1, int(math.ceil(bounds.width())))
    height = max(1, int(math.ceil(bounds.height())))
    pm = QtGui.QPixmap(width, height)
    pm.fill(QtCore.Qt.transparent)
    gp = QtGui.QPainter(pm)
    gp.translate(-bounds.left(), -bounds.top())
    draw_cb(gp)
    gp.setCompositionMode(QtGui.QPainter.CompositionMode_DestinationIn)
    radius = min(bounds.width(), bounds.height()) / 2.0 if circular else max(bounds.width(), bounds.height()) / 2.0
    gradient = QtGui.QRadialGradient(bounds.center(), max(1.0, radius))
    gradient.setColorAt(0.0, QtGui.QColor(0, 0, 0, 255))
    gradient.setColorAt(0.55, QtGui.QColor(0, 0, 0, 255))
    gradient.setColorAt(1.0, QtGui.QColor(0, 0, 0, 0))
    gp.fillRect(bounds, gradient)
    gp.end()
    painter.drawPixmap(bounds.topLeft(), pm)


def _draw_square_grid(painter: QtGui.QPainter, inner: QtCore.QRectF, style: dict[str, Any]):
    if not style.get("show_grid", True):
        return

    def _lines(target: QtGui.QPainter):
        target.setPen(_pen(style.get("grid"), style.get("grid_width") or 1))
        for i in range(1, 4):
            t = i / 4.0
            target.drawLine(
                QtCore.QPointF(inner.left() + inner.width() * t, inner.top()),
                QtCore.QPointF(inner.left() + inner.width() * t, inner.bottom()),
            )
            target.drawLine(
                QtCore.QPointF(inner.left(), inner.top() + inner.height() * t),
                QtCore.QPointF(inner.right(), inner.top() + inner.height() * t),
            )

    _with_grid_fade(painter, inner, style, False, _lines)


def _draw_ring_grid(painter: QtGui.QPainter, circle: QtCore.QRectF, style: dict[str, Any], rings: int):
    if not style.get("show_grid", True):
        return
    rings = max(1, int(rings))

    def _rings(target: QtGui.QPainter):
        target.setBrush(QtCore.Qt.NoBrush)
        target.setPen(_pen(style.get("grid"), style.get("grid_width") or 1))
        for i in range(1, rings + 1):
            t = i / float(rings)
            inset = (1.0 - t) * min(circle.width(), circle.height()) / 2.0
            target.drawEllipse(circle.adjusted(inset, inset, -inset, -inset))

    _with_grid_fade(painter, circle, style, True, _rings)


def _draw_crosshairs(painter: QtGui.QPainter, bounds: QtCore.QRectF, style: dict[str, Any]):
    if not style.get("show_center_line", True):
        return
    painter.setPen(_pen(style.get("crosshair"), max(1.0, float(style.get("grid_width") or 1.2))))
    painter.drawLine(
        QtCore.QPointF(bounds.center().x(), bounds.top()), QtCore.QPointF(bounds.center().x(), bounds.bottom())
    )
    painter.drawLine(
        QtCore.QPointF(bounds.left(), bounds.center().y()), QtCore.QPointF(bounds.right(), bounds.center().y())
    )


def widget_dirty_rect(item: dict[str, Any]) -> QtCore.QRect:
    """Widget bounds plus label overflow, for partial updates."""
    rect = widget_rotated_bounds(item).toAlignedRect()
    style = item.get("style") or {}
    pad = max(28, _scaled_font_px(style, "font_size", item) + 12)
    if abs(widget_rotation_deg(item)) >= 0.001:
        pad = max(pad, 36)
    extra = 0
    if _font_flag(style, "font_shadow", "", False) or _font_flag(style, "font_shadow", "axis_label_", False):
        extra = max(
            extra,
            float(resolve_font_shadow(style, "").get("extent") or 0),
            float(resolve_font_shadow(style, "axis_label_").get("extent") or 0),
        )
    if style.get("shadow"):
        extra = max(extra, float(resolve_widget_shadow(style).get("extent") or 0))
    try:
        extra = max(
            extra,
            float(_font_flag(style, "font_stroke_width", "", 0) or 0),
            float(_font_flag(style, "font_stroke_width", "axis_label_", 0) or 0),
        )
    except TypeError, ValueError:
        pass
    pad = max(pad, int(extra) + 12)
    return rect.adjusted(-pad, -pad, pad, pad)


def _label_text(item, text_override=None):
    style = item.get("style") or {}
    show_mode = bool(style.get("show_current_mode")) and item.get("type") == "label"
    if text_override is not None:
        text = text_override
    elif show_mode:
        from .bindings import current_profile_mode

        text = current_profile_mode()
    elif not style.get("show_label", True):
        return
    else:
        text = item.get("label") or ""
    if "%" in str(text):
        from .model import resolve_overlay_text

        text = resolve_overlay_text(text)
    return text


def _label_rect(rect, style):
    dx = float(style.get("label_offset_x") or 0)
    dy = float(style.get("label_offset_y") or 0)
    return rect.translated(dx, dy)


def _draw_label(
    painter: QtGui.QPainter,
    item: dict[str, Any],
    rect: QtCore.QRectF,
    color=None,
    text_override=None,
    font_prefix: str = "",
):
    style = item.get("style") or {}
    text = _label_text(item, text_override)
    if not text:
        return
    color_key = f"{font_prefix}font_color" if font_prefix else "font_color"
    painter.save()
    _draw_text_ex(
        painter,
        text,
        _label_rect(rect, style),
        _font(style, item, prefix=font_prefix),
        color or style.get(color_key) or style.get("font_color"),
        style,
        prefix=font_prefix,
    )
    painter.restore()


def _rounded(rect: QtCore.QRectF, radius: float) -> QtGui.QPainterPath:
    path = QtGui.QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def paint_shape(painter: QtGui.QPainter, item: dict[str, Any], value):
    from .gradient import is_gradient

    style = item.get("style") or {}
    rect = widget_rect(item)
    kind = normalize_shape_kind(style.get("shape_kind"))
    painter.save()
    painter.setOpacity(_opacity(style))
    fill_value = style.get("fill")
    set_fill_and_outline(painter, fill_value, style.get("border"), _border_w(style), "#101820", rect=rect)
    closed = bool(style.get("shape_closed")) if kind == "line" else True
    if kind == "line" and not closed:
        painter.setBrush(QtCore.Qt.NoBrush)
    elif not is_gradient(fill_value) and qcolor(fill_value, "#101820").alpha() <= 0:
        painter.setBrush(QtCore.Qt.NoBrush)
    painter.drawPath(shape_path(item))
    _draw_label(painter, item, rect)
    painter.restore()


_widget_image_cache: dict[str, QtGui.QPixmap] = {}
_widget_fill_cache: dict[tuple, QtGui.QImage] = {}
_reported_image_paths: set[str] = set()


def _report_unavailable_image(path: str):
    full_path = os.path.abspath(path)
    key = os.path.normcase(full_path)
    if key in _reported_image_paths:
        return
    _reported_image_paths.add(key)
    reason = "Unable to load image" if QtCore.QFileInfo(full_path).isFile() else "Image file not found"
    syslog.warning("OBS OVERLAY: %s: %s", reason, full_path)


def _paint_image_placeholder(painter: QtGui.QPainter, rect: QtCore.QRectF):
    side = min(rect.width(), rect.height(), 48.0)
    if side <= 0:
        return
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.translate(rect.center())
    painter.scale(side / 32, side / 32)
    painter.setPen(QtGui.QPen(QtGui.QColor("#aab8c7"), 1))
    painter.setBrush(QtGui.QColor("#202a35"))
    painter.drawRoundedRect(QtCore.QRectF(-14, -14, 28, 28), 5, 5)
    mark = QtGui.QPainterPath(QtCore.QPointF(-5, -6))
    mark.cubicTo(-4, -12, 7, -12, 6, -5)
    mark.cubicTo(5, -1, 0, -1, 0, 3)
    ink = QtGui.QColor("#f5f7fa")
    pen = QtGui.QPen(ink, 2.5)
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    painter.strokePath(mark, pen)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(ink)
    painter.drawEllipse(QtCore.QPointF(0, 8), 1.5, 1.5)
    painter.restore()


def _widget_image_pixmap(path: str) -> QtGui.QPixmap:
    if not path:
        return QtGui.QPixmap()
    modified = QtCore.QFileInfo(path).lastModified()
    if not modified.isValid():
        return QtGui.QPixmap()
    key = f"{path}|{modified.toMSecsSinceEpoch()}"
    pixmap = _widget_image_cache.get(key)
    if pixmap is not None and not pixmap.isNull():
        return pixmap
    from .images import pixmap_from_image_path

    pixmap = pixmap_from_image_path(path, max_edge=2048)
    if pixmap.isNull():
        return QtGui.QPixmap()
    if len(_widget_image_cache) > 24:
        _widget_image_cache.clear()
    _widget_image_cache[key] = pixmap
    return pixmap


def _fill_cache_key(fill) -> str:
    """Stable key for solid or gradient fills used by the tinted-image cache."""
    from .gradient import is_gradient, normalize_gradient

    if is_gradient(fill):
        g = normalize_gradient(fill)
        stops = tuple((round(float(s.get("pos", 0.0)), 4), str(s.get("color") or "")) for s in (g.get("stops") or []))
        return (
            f"g|{g.get('style')}|{round(float(g.get('angle') or 0.0), 2)}|"
            f"{round(float(g.get('scale') or 100.0), 2)}|"
            f"{round(float(g.get('smoothness') or 0.0), 2)}|{stops}"
        )
    return f"c|{qcolor(fill, '#00000000').name(QtGui.QColor().NameFormat.HexArgb)}"


def _image_content_rect(path: str, rect: QtCore.QRectF, keep_aspect: bool) -> QtCore.QRectF | None:
    """Fitted rect where an image path is drawn inside ``rect`` (aspect-aware)."""
    if not path or rect.isEmpty():
        return None
    from .images import fitted_content_rect, is_svg_path, svg_default_size

    if is_svg_path(path):
        size = svg_default_size(path)
        if not size:
            return QtCore.QRectF(rect)
        return fitted_content_rect(size[0], size[1], rect, keep_aspect)
    pixmap = _widget_image_pixmap(path)
    if pixmap.isNull():
        return None
    return fitted_content_rect(pixmap.width(), pixmap.height(), rect, keep_aspect)


def _draw_image_path_with_fill(
    painter: QtGui.QPainter,
    path: str,
    rect: QtCore.QRectF,
    keep_aspect: bool,
    fill=None,
    default_fill: str = "#3a1518",
) -> QtCore.QRectF | None:
    """Draw an image; optional fill is masked to the image alpha via an offscreen buffer.

    Compositing on the live painter is wrong: SourceAtop would also tint whatever was
    already under the widget (chroma / previous paint). The buffer starts transparent.
    """
    from .gradient import is_gradient
    from .images import is_svg_path, render_svg

    content = _image_content_rect(path, rect, keep_aspect)
    if content is None or content.isEmpty():
        return None
    fill_visible = fill is not None and (is_gradient(fill) or qcolor(fill, "#00000000").alpha() > 0)
    if not fill_visible:
        _draw_image_path(painter, path, rect, keep_aspect)
        return content

    width = max(1, int(math.ceil(content.width())))
    height = max(1, int(math.ceil(content.height())))
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0.0
    cache_key = (path, mtime, width, height, _fill_cache_key(fill), default_fill)
    buffer = _widget_fill_cache.get(cache_key)
    if buffer is None or buffer.isNull() or buffer.width() != width or buffer.height() != height:
        buffer = QtGui.QImage(width, height, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        buffer.fill(QtCore.Qt.transparent)
        layer = QtGui.QPainter(buffer)
        layer.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        layer.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)
        local = QtCore.QRectF(0.0, 0.0, float(width), float(height))
        if is_svg_path(path):
            render_svg(layer, path, local, keep_aspect=False)
        else:
            pixmap = _widget_image_pixmap(path)
            if pixmap.isNull():
                layer.end()
                return content
            scaled = pixmap.scaled(
                QtCore.QSize(width, height),
                QtCore.Qt.AspectRatioMode.IgnoreAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
            layer.drawPixmap(0, 0, scaled)
        # Keep image alpha; replace/tint with the fill color only on those pixels.
        layer.setCompositionMode(QtGui.QPainter.CompositionMode_SourceAtop)
        layer.setPen(QtCore.Qt.NoPen)
        layer.setBrush(fill_brush(fill, default_fill, rect=local))
        layer.drawRect(local)
        layer.end()
        if len(_widget_fill_cache) > 32:
            _widget_fill_cache.clear()
        _widget_fill_cache[cache_key] = buffer
    painter.drawImage(content.topLeft(), buffer)
    return content


def _draw_image_path(
    painter: QtGui.QPainter, path: str, rect: QtCore.QRectF, keep_aspect: bool, *, placeholder=True
) -> bool:
    """Paint a configured image and report whether the file could be rendered."""
    if not path or rect.isEmpty():
        return False
    from .images import is_svg_path, render_svg

    if is_svg_path(path):
        if render_svg(painter, path, rect, keep_aspect=keep_aspect):
            return True
    else:
        pixmap = _widget_image_pixmap(path)
        if not pixmap.isNull():
            _draw_fitted_pixmap(painter, pixmap, rect, keep_aspect)
            return True
    _report_unavailable_image(path)
    if placeholder:
        _paint_image_placeholder(painter, rect)
    return False


def _fitted_pixmap_rect(
    pixmap: QtGui.QPixmap, rect: QtCore.QRectF, keep_aspect: bool
) -> tuple[QtCore.QRectF, QtGui.QPixmap]:
    mode = QtCore.Qt.KeepAspectRatio if keep_aspect else QtCore.Qt.IgnoreAspectRatio
    scaled = pixmap.scaled(rect.size().toSize(), mode, QtCore.Qt.SmoothTransformation)
    return QtCore.QRectF(
        rect.center().x() - scaled.width() / 2.0,
        rect.center().y() - scaled.height() / 2.0,
        scaled.width(),
        scaled.height(),
    ), scaled


def _draw_fitted_pixmap(painter: QtGui.QPainter, pixmap: QtGui.QPixmap, rect: QtCore.QRectF, keep_aspect: bool):
    if pixmap.isNull():
        return
    painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
    target, scaled = _fitted_pixmap_rect(pixmap, rect, keep_aspect)
    painter.drawPixmap(target.toRect(), scaled)


def _button_outline_path(item: dict[str, Any], rect: QtCore.QRectF) -> QtGui.QPainterPath:
    if button_uses_shape_path(item):
        return shape_path(item)
    style = item.get("style") or {}
    path = QtGui.QPainterPath()
    shape = (style.get("shape") or "rounded").casefold()
    radius = float(style.get("corner_radius") or 6)
    if shape == "circle":
        side = min(rect.width(), rect.height())
        path.addEllipse(QtCore.QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side))
    elif shape == "pill":
        return _rounded(rect, rect.height() / 2)
    elif shape == "rect":
        path.addRect(rect)
    else:
        return _rounded(rect, radius)
    return path


def paint_image(painter: QtGui.QPainter, item: dict[str, Any], value):
    from .gradient import is_gradient

    style = item.get("style") or {}
    rect = widget_rect(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    fill_value = style.get("fill")
    border_w = _border_w(style, 0)
    if is_gradient(fill_value) or qcolor(fill_value, "#00000000").alpha() > 0:
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(fill_brush(fill_value, "#00000000", rect=rect))
        painter.drawRect(rect)
    path = style.get("image_path") or ""
    keep_aspect = bool(style.get("image_keep_aspect", True))
    if not path:
        painter.setPen(_pen(style.get("border"), border_w))
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawRect(rect)
        painter.setPen(qcolor(style.get("font_color"), "#f4efe4"))
        painter.drawText(rect, int(QtCore.Qt.AlignCenter), "No image")
        _draw_label(painter, item, rect)
        painter.restore()
        return
    _draw_image_path(painter, path, rect, keep_aspect)
    if border_w > 0:
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(_pen(style.get("border"), border_w))
        painter.drawRect(rect)
    _draw_label(painter, item, rect)
    painter.restore()


def paint_remote_view(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Live remote client screen/app feed (master Overlay)."""
    from gremlin.remote_video import RemoteVideoHub

    style = item.get("style") or {}
    rect = widget_rect(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    try:
        radius = max(0.0, float(style.get("corner_radius") or 0))
    except TypeError, ValueError:
        radius = 0.0
    border_w = _border_w(style)
    painter.setPen(_pen(style.get("border"), border_w))
    painter.setBrush(fill_brush(style.get("fill"), "#0a0c10", rect=rect))
    if radius > 0.05:
        painter.drawRoundedRect(rect, radius, radius)
    else:
        painter.drawRect(rect)

    try:
        client_id = int(style.get("remote_client_id") or 0)
    except TypeError, ValueError:
        client_id = 0
    hub = RemoteVideoHub()
    pixmap = hub.pixmap(client_id) if client_id else None
    if pixmap is not None and not pixmap.isNull():
        keep = bool(style.get("image_keep_aspect", True))
        mode = QtCore.Qt.KeepAspectRatio if keep else QtCore.Qt.IgnoreAspectRatio
        scaled = pixmap.scaled(rect.size().toSize(), mode, QtCore.Qt.FastTransformation)
        target = QtCore.QRectF(
            rect.center().x() - scaled.width() / 2.0,
            rect.center().y() - scaled.height() / 2.0,
            scaled.width(),
            scaled.height(),
        )
        clip = QtGui.QPainterPath()
        if radius > 0.05:
            clip.addRoundedRect(rect, radius, radius)
        else:
            clip.addRect(rect)
        painter.setClipPath(clip)
        painter.drawPixmap(target.toRect(), scaled)
        painter.setClipping(False)
    else:
        painter.setPen(qcolor(style.get("font_color"), "#8899aa"))
        msg = hub.feed_status(client_id)
        painter.drawText(rect, int(QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap), msg)
    # Don't stack the widget title over the status / live picture.
    if pixmap is not None and not pixmap.isNull():
        _draw_label(painter, item, rect)
    elif not client_id:
        _draw_label(painter, item, rect)
    painter.restore()


def paint_browser(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Placeholder under the live page. The page itself is a web view, not this paint."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    try:
        radius = max(0.0, float(style.get("corner_radius") or 0))
    except TypeError, ValueError:
        radius = 0.0
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121418", rect=rect))
    if radius > 0.05:
        painter.drawRoundedRect(rect, radius, radius)
    else:
        painter.drawRect(rect)
    url = str(style.get("url") or "").strip()
    painter.setPen(qcolor(style.get("font_color"), "#9aa4b2"))
    painter.drawText(
        rect,
        int(QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap),
        url or "Enter a URL",
    )
    painter.restore()


def paint_efb(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Placeholder under the live EFB surface."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    try:
        radius = max(0.0, float(style.get("corner_radius") or 0))
    except TypeError, ValueError:
        radius = 0.0
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121418", rect=rect))
    if radius > 0.05:
        painter.drawRoundedRect(rect, radius, radius)
    else:
        painter.drawRect(rect)
    root = str(style.get("efb_root") or "").strip()
    painter.setPen(qcolor(style.get("font_color"), "#9aa4b2"))
    painter.drawText(
        rect,
        int(QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap),
        root or "SC EFB — set install folder in the inspector",
    )
    painter.restore()


def paint_application(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Live capture of a local running application window."""
    from .app_view import ApplicationViewTracker

    style = item.get("style") or {}
    rect = widget_rect(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    try:
        radius = max(0.0, float(style.get("corner_radius") or 0))
    except TypeError, ValueError:
        radius = 0.0
    border_w = _border_w(style)
    painter.setPen(_pen(style.get("border"), border_w))
    painter.setBrush(fill_brush(style.get("fill"), "#0a0c10", rect=rect))
    if radius > 0.05:
        painter.drawRoundedRect(rect, radius, radius)
    else:
        painter.drawRect(rect)

    tracker = ApplicationViewTracker()
    pixmap = tracker.pixmap(item)
    if pixmap is not None and not pixmap.isNull():
        keep = bool(style.get("image_keep_aspect", True))
        clip = QtGui.QPainterPath()
        if radius > 0.05:
            clip.addRoundedRect(rect, radius, radius)
        else:
            clip.addRect(rect)
        painter.setClipPath(clip)
        _draw_fitted_pixmap(painter, pixmap, rect, keep)
        painter.setClipping(False)
        _draw_label(painter, item, rect)
    else:
        painter.setPen(qcolor(style.get("font_color"), "#8899aa"))
        msg = tracker.status(item) or "Select a running application"
        painter.drawText(rect, int(QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap), msg)
        if not (style.get("window_title") or style.get("window_exe") or style.get("launch_path")):
            _draw_label(painter, item, rect)
    painter.restore()


def _ocr_border_pen(style: dict[str, Any], rect: QtCore.QRectF, *, armed: bool) -> QtGui.QPen:
    """Border pen for OCR widgets (solid / dashed / dotted; no fill)."""
    from .model import normalize_ocr_border_style, ocr_border_is_enabled

    if not ocr_border_is_enabled(style, armed=armed):
        return QtGui.QPen(QtCore.Qt.NoPen)

    width_key = "border_width_on" if armed else "border_width"
    try:
        width = float(style.get(width_key) if style.get(width_key) is not None else style.get("border_width") or 2.0)
    except TypeError, ValueError:
        width = 2.0
    width = max(0.5, width)
    color = style.get("border_on" if armed else "border") or ("#6ecf8e" if armed else "#3a6ea5")
    pen = _pen(color, width)
    if pen.style() == QtCore.Qt.NoPen:
        return pen

    kind = normalize_ocr_border_style(
        style.get("border_style_on" if armed else "border_style") or style.get("border_style")
    )
    if kind == "solid":
        pen.setStyle(QtCore.Qt.SolidLine)
        return pen

    size_key = "border_dash_size_on" if armed else "border_dash_size"
    amount_key = "border_dash_amount_on" if armed else "border_dash_amount"
    spacing_key = "border_dash_spacing_on" if armed else "border_dash_spacing"
    try:
        size = float(style.get(size_key) or 8.0)
    except TypeError, ValueError:
        size = 8.0
    try:
        spacing = float(style.get(spacing_key) or 4.0)
    except TypeError, ValueError:
        spacing = 4.0
    try:
        amount = int(style.get(amount_key) or 0)
    except TypeError, ValueError:
        amount = 0
    size = max(1.0, size)
    spacing = max(0.0, spacing)
    if amount >= 2:
        long_edge = max(float(rect.width()), float(rect.height()))
        size = max(1.0, (long_edge - (amount - 1) * spacing) / float(amount))

    pen.setStyle(QtCore.Qt.CustomDashLine)
    if kind == "dotted":
        pen.setCapStyle(QtCore.Qt.RoundCap)
        pen.setDashPattern([max(0.1, size / max(width, 0.5)), max(0.5, spacing / max(width, 0.5))])
    else:
        pen.setCapStyle(QtCore.Qt.FlatCap)
        pen.setDashPattern([max(0.5, size / max(width, 0.5)), max(0.5, spacing / max(width, 0.5))])
    return pen


def paint_ocr(painter: QtGui.QPainter, item: dict[str, Any], value):
    """OCR capture frame: border-only on the live overlay; designer adds status text."""
    from .model import normalize_ocr_region
    from .ocr_track import OcrOverlayTracker

    style = item.get("style") or {}
    rect = widget_rect(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    try:
        radius = max(0.0, float(style.get("corner_radius") or 0))
    except TypeError, ValueError:
        radius = 0.0
    tracker = OcrOverlayTracker()
    armed = tracker.armed(item)
    if isinstance(value, bool):
        armed = value
    painter.setPen(_ocr_border_pen(style, rect, armed=armed))
    painter.setBrush(QtCore.Qt.NoBrush)
    if radius > 0.05:
        painter.drawRoundedRect(rect, radius, radius)
    else:
        painter.drawRect(rect)

    if _live_fast_paint:
        painter.restore()
        return

    inner = rect.adjusted(4, 4, -4, -4)
    region = normalize_ocr_region(style.get("ocr_region"))
    status = tracker.status(item) or ("Armed" if armed else "Idle")
    last = tracker.last_text(item)
    matched = tracker.matched_names(item)
    lines = [f"OCR · {region}", status]
    if matched:
        lines.append("Hit: " + ", ".join(matched[:3]))
    elif last:
        preview = last if len(last) <= 48 else last[:45] + "…"
        lines.append(preview)
    painter.setPen(qcolor(style.get("font_color"), "#d7e3f4"))
    font = painter.font()
    try:
        font.setPointSizeF(max(8.0, float(style.get("font_size") or 12)))
    except TypeError, ValueError:
        font.setPointSize(12)
    painter.setFont(font)
    painter.drawText(
        inner.adjusted(4, 4, -4, -4),
        int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop | QtCore.Qt.TextWordWrap),
        "\n".join(lines),
    )
    _draw_label(painter, item, rect)
    painter.restore()


_streamdeck_pm_cache: dict[tuple, QtGui.QPixmap] = {}


def streamdeck_preferred_size(device_type=None) -> tuple[int, int]:
    """Bezel size that matches a Stream Deck key grid (and Plus dials)."""
    try:
        from gremlin.ui.streamdeck_device import device_grid_size, parse_streamdeck_device_type

        grid = device_grid_size(device_type)
        dtype = parse_streamdeck_device_type(device_type)
    except Exception:
        grid = None
        dtype = None
    cols, rows = grid or (5, 3)
    plus = dtype in (7, 8)
    key = 52
    gap = 6
    pad = 18
    width = pad * 2 + cols * key + (cols - 1) * gap
    height = pad * 2 + rows * key + (rows - 1) * gap
    if plus:
        height += gap + max(18, int(key * 0.42)) + gap + max(28, int(key * 0.62))
    return (int(width), int(height))


def _streamdeck_show_pressed(slot_item, held, kind: str, row, col) -> bool:
    """Match hardware paint: GEX state, otherwise a physical hold.

    Hold may be stored as r{row}c{col} or as the button id. State appearance
    ignores the hold, the same way the deck does.
    """
    try:
        from gremlin.ui.streamdeck_surface import appearance_follows_state, appearance_state_is_on

        if slot_item is not None and appearance_follows_state(slot_item):
            return appearance_state_is_on(slot_item)
    except Exception:
        pass
    if not held:
        return False
    from gremlin.ui.streamdeck_device import make_slot_key

    candidates = {make_slot_key(kind, row, col)}
    if slot_item is not None:
        for raw in (
            getattr(slot_item, "slot_key", "") or "",
            getattr(slot_item, "button_id", "") or "",
        ):
            text = str(raw or "").strip()
            if text:
                candidates.add(text)
    return any(key in held for key in candidates)


def _streamdeck_slot_pixmap(slot_item, pressed: bool, side: int, lcd: bool = False) -> QtGui.QPixmap:
    if slot_item is None:
        return QtGui.QPixmap()
    width = 200 if lcd else max(24, int(side))
    height = 100 if lcd else width
    key = (
        id(slot_item),
        bool(pressed),
        int(width),
        int(height),
        getattr(slot_item, "image_path", "") or "",
        getattr(slot_item, "image_pressed_path", "") or "",
        getattr(slot_item, "title", "") or "",
        getattr(slot_item, "title_pressed", "") or "",
        getattr(slot_item, "bg_color", "") or "",
        getattr(slot_item, "bg_color_pressed", "") or "",
    )
    cached = _streamdeck_pm_cache.get(key)
    if cached is not None and not cached.isNull():
        return cached
    pixmap = QtGui.QPixmap()
    try:
        from gremlin.ui.streamdeck_surface import compose_key_pixmap, item_needs_composite

        kind = getattr(slot_item, "kind", "") or ""
        use_lcd = lcd or kind in ("dial", "dial_press")
        if (
            item_needs_composite(slot_item, pressed=pressed)
            or (pressed and item_needs_composite(slot_item, pressed=False))
            or (use_lcd and (getattr(slot_item, "bg_color", "") or getattr(slot_item, "bg_color_pressed", "")))
        ):
            if use_lcd:
                pixmap = compose_key_pixmap(slot_item, pressed=pressed, width=200, height=100)
            else:
                pixmap = compose_key_pixmap(slot_item, size=max(72, width), pressed=pressed)
        if pixmap is None or pixmap.isNull():
            from gremlin.ui.streamdeck_surface import resolve_paint_image, resolve_paint_image_pressed

            raw = resolve_paint_image_pressed(slot_item) if pressed else resolve_paint_image(slot_item)
            if raw and str(raw).startswith("data:") and "," in str(raw):
                import base64

                data = base64.b64decode(str(raw).split(",", 1)[1])
                pixmap = QtGui.QPixmap()
                pixmap.loadFromData(data)
            else:
                path = ""
                if pressed:
                    path = getattr(slot_item, "image_pressed_path", "") or getattr(slot_item, "image_path", "") or ""
                else:
                    path = getattr(slot_item, "image_path", "") or ""
                if path:
                    pixmap = QtGui.QPixmap(path)
    except Exception:
        pixmap = QtGui.QPixmap()
    if len(_streamdeck_pm_cache) > 64:
        _streamdeck_pm_cache.clear()
    _streamdeck_pm_cache[key] = pixmap
    return pixmap


def _streamdeck_message_rect(painter: QtGui.QPainter, item: dict[str, Any], rect: QtCore.QRectF, text: str):
    style = item.get("style") or {}
    painter.setPen(qcolor(style.get("font_color"), "#f4efe4"))
    painter.drawText(rect.adjusted(8, 8, -8, -8), int(QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap), text)
    _draw_label(painter, item, rect)


def paint_streamdeck(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Draw a connected Stream Deck key grid (and Plus dials) on the overlay."""
    from .gradient import is_gradient

    style = item.get("style") or {}
    rect = widget_rect(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
    painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)

    radius = float(style.get("corner_radius") or 0)
    fill_value = style.get("fill")
    fill = qcolor(fill_value, "#1a1d22")
    has_fill = is_gradient(fill_value) or fill.alpha() > 0
    border_w = _border_w(style, 0)
    show_bezel = bool(style.get("show_bezel", True))
    if show_bezel:
        if border_w > 0:
            painter.setPen(_pen(style.get("border"), border_w))
        else:
            painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(fill_brush(fill_value, "#1a1d22", rect=rect) if has_fill else QtCore.Qt.NoBrush)
        if radius > 0:
            painter.drawRoundedRect(rect, radius, radius)
        else:
            painter.drawRect(rect)
        if radius > 0:
            clip = QtGui.QPainterPath()
            clip.addRoundedRect(rect, radius, radius)
            painter.setClipPath(clip)
    elif has_fill:
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(fill_brush(fill_value, "#1a1d22", rect=rect))
        painter.drawRect(rect)

    try:
        from gremlin.ui.streamdeck_device import (
            StreamDeckBridge,
            device_grid_size,
            friendly_streamdeck_name,
            is_streamdeck_designer_supported,
            normalize_page,
            parse_streamdeck_device_type,
        )

        bridge = StreamDeckBridge()
        device_id = bridge.resolve_overlay_device_id(str(style.get("streamdeck_device_id") or ""))
        info = bridge.devices.get(device_id, {}) if device_id else {}
        dtype = parse_streamdeck_device_type(info.get("type")) if info else None
        if not device_id:
            _streamdeck_message_rect(
                painter,
                item,
                rect,
                "No Stream Deck connected" if not bridge.plugin_is_connected else "Select a Stream Deck",
            )
            painter.restore()
            return
        if device_id not in bridge.devices:
            label = friendly_streamdeck_name("", None, device_id)
            _streamdeck_message_rect(painter, item, rect, f"Waiting for {label}")
            painter.restore()
            return
        if not is_streamdeck_designer_supported(dtype):
            label = friendly_streamdeck_name(info.get("name"), info.get("type"), device_id)
            _streamdeck_message_rect(painter, item, rect, f"{label}\nnot supported")
            painter.restore()
            return

        grid = device_grid_size(dtype) or (5, 3)
        cols, rows = int(grid[0]), int(grid[1])
        plus = dtype in (7, 8)
        follow = bool(style.get("streamdeck_follow_page", True))
        page = bridge.get_active_page(device_id) if follow else normalize_page(style.get("streamdeck_page") or 1)
        slots = bridge.overlay_slots(device_id, page)
        held = bridge.held_slot_keys(device_id)

        pad = 10.0 if show_bezel else 2.0
        inner = rect.adjusted(pad, pad, -pad, -pad)
        lcd_frac = 0.42
        dial_frac = 0.62
        units = float(rows) + (lcd_frac + dial_frac if plus else 0.0)
        gap = max(2.0, min(inner.width() / max(1, cols * 10), inner.height() / max(1, units * 10)))
        extra_gaps = 2.0 if plus else 0.0
        key = min(
            (inner.width() - gap * max(0, cols - 1)) / max(1, cols),
            (inner.height() - gap * (max(0, rows - 1) + extra_gaps)) / max(0.5, units),
        )
        lcd_h = key * lcd_frac if plus else 0.0
        dial_h = key * dial_frac if plus else 0.0
        keys_h = rows * key + max(0, rows - 1) * gap
        grid_w = cols * key + max(0, cols - 1) * gap
        grid_h = keys_h + ((2.0 * gap + lcd_h + dial_h) if plus else 0.0)
        ox = inner.center().x() - grid_w / 2.0
        oy = inner.center().y() - grid_h / 2.0
        key_r = max(2.0, min(8.0, key * 0.12))
        empty_fill = qcolor("#111318")
        empty_pen = QtGui.QPen(qcolor("#2a3038"), 1)

        def _key_rect(row: int, col: int) -> QtCore.QRectF:
            return QtCore.QRectF(ox + col * (key + gap), oy + row * (key + gap), key, key)

        for row in range(rows):
            for col in range(cols):
                cell = _key_rect(row, col)
                slot_item = slots.get(("button", row, col))
                pressed = _streamdeck_show_pressed(slot_item, held, "button", row, col)
                pixmap = _streamdeck_slot_pixmap(slot_item, pressed, max(24, int(key)))
                if pixmap.isNull():
                    painter.setPen(empty_pen)
                    painter.setBrush(empty_fill)
                    painter.drawRoundedRect(cell, key_r, key_r)
                else:
                    path = QtGui.QPainterPath()
                    path.addRoundedRect(cell, key_r, key_r)
                    painter.save()
                    painter.setClipPath(path)
                    scaled = pixmap.scaled(
                        cell.size().toSize(), QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation
                    )
                    painter.drawPixmap(cell.toRect(), scaled)
                    painter.restore()
                    if pressed:
                        painter.setPen(QtCore.Qt.NoPen)
                        painter.setBrush(QtGui.QColor(255, 255, 255, 36))
                        painter.drawRoundedRect(cell, key_r, key_r)

        if plus:
            lcd_y = oy + keys_h + gap
            dial_y = lcd_y + lcd_h + gap
            lcd_w = key * 0.92
            for col in range(min(4, cols)):
                cx = ox + col * (key + gap) + key / 2.0
                lcd = QtCore.QRectF(cx - lcd_w / 2.0, lcd_y, lcd_w, lcd_h)
                slot_item = slots.get(("dial_press", 0, col))
                pressed = _streamdeck_show_pressed(slot_item, held, "dial_press", 0, col)
                pixmap = _streamdeck_slot_pixmap(slot_item, pressed, max(24, int(key)), lcd=True)
                painter.setPen(empty_pen)
                painter.setBrush(empty_fill)
                painter.drawRoundedRect(lcd, 3, 3)
                if not pixmap.isNull():
                    scaled = pixmap.scaled(
                        lcd.size().toSize(), QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation
                    )
                    painter.drawPixmap(lcd.toRect(), scaled)
                dial_r = min(key, dial_h) * 0.42
                center = QtCore.QPointF(cx, dial_y + dial_h / 2.0)
                painter.setPen(empty_pen)
                painter.setBrush(qcolor("#2a2f36") if not pressed else qcolor("#4a5560"))
                painter.drawEllipse(center, dial_r, dial_r)
                painter.setBrush(qcolor("#111318"))
                painter.drawEllipse(center, dial_r * 0.38, dial_r * 0.38)
    except Exception:
        _streamdeck_message_rect(painter, item, rect, "Stream Deck unavailable")
        painter.restore()
        return

    _draw_label(painter, item, rect)
    painter.restore()


def paint_panel(painter: QtGui.QPainter, item: dict[str, Any], value):
    paint_shape(painter, item, value)


def paint_label(painter: QtGui.QPainter, item: dict[str, Any], value):
    from .gradient import is_gradient

    style = item.get("style") or {}
    rect = widget_rect(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    fill_value = style.get("fill")
    fill = qcolor(fill_value if not is_gradient(fill_value) else "#ffffffff", "#00000000")
    border_w = _border_w(style, 0)
    if is_gradient(fill_value) or fill.alpha() > 0 or border_w > 0 or fill.alpha() <= 0:
        set_fill_and_outline(painter, fill_value, style.get("border"), border_w, "#00000000", rect=rect)
        radius = float(style.get("corner_radius") or 0)
        if radius > 0:
            painter.drawRoundedRect(rect, radius, radius)
        else:
            painter.drawRect(rect)
    _draw_label(painter, item, rect, text_override=value if isinstance(value, str) else None)
    painter.restore()


def _paint_laser_cut_label(painter, item, plate, short_side, lit, light, metal):
    style = item["style"]
    face = _rounded(plate, short_side * 0.065)
    _paint_brushed_surface(painter, face, plate, metal.lighter(157))
    text = _label_text(item)
    if not text:
        return

    margin = short_side * 0.07
    label = _label_rect(plate.adjusted(margin, 0, -margin, 0), style)
    cut = _multiline_text_path(_font(style, item), text, label, None)
    lip = max(0.4, short_side * 0.016)
    painter.save()
    painter.setClipPath(face, QtCore.Qt.ClipOperation.IntersectClip)
    painter.fillPath(cut.translated(0, lip), qcolor("#538ba2b3"))
    painter.strokePath(cut, _pen("#87050a0e", lip))
    if lit:
        painter.fillPath(cut, _hardware_gradient(cut.boundingRect(), [
            (0.0, light.darker(122)), (0.42, light.lighter(160)), (1.0, light),
        ]))
    else:
        painter.fillPath(cut, qcolor("#05090e"))
    painter.restore()


def paint_backlit_label(painter: QtGui.QPainter, item: dict[str, Any], value):
    style = item["style"]
    rect = widget_rect(item)
    short_side = min(rect.width(), rect.height())
    if short_side <= 0:
        return

    lit = bool(style.get("backlight_default", True)) if value is None else _pressed(value)
    light = qcolor(style.get("fill_on"), LED_COLOR_PRESETS["Amber"])
    lens_color = qcolor(style.get("fill"), "#111820")
    radius = short_side * 0.14
    inset = short_side * 0.115
    lens = rect.adjusted(inset, inset, -inset, -inset)
    lens_path = _rounded(lens, radius * 0.58)

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    _paint_hardware_bezel(painter, rect, radius)
    if style.get("backlight_style") == "laser":
        _paint_laser_cut_label(painter, item, lens, short_side, lit, light, lens_color)
        painter.restore()
        return
    painter.setBrush(lens_color)
    painter.drawPath(lens_path)
    if lit:
        glow = QtGui.QRadialGradient(QtCore.QPointF(0.5, 0.43), 0.72)
        glow.setCoordinateMode(QtGui.QGradient.CoordinateMode.ObjectMode)
        middle = QtGui.QColor(light)
        middle.setAlphaF(light.alphaF() * 0.64)
        edge = QtGui.QColor(light)
        edge.setAlphaF(light.alphaF() * 0.17)
        glow.setStops([(0.0, middle), (0.52, light.darker(188)), (1.0, edge)])
        painter.setBrush(glow)
        painter.drawPath(lens_path)

    shine = lens.adjusted(0, 0, 0, -lens.height() * 0.54)
    painter.setBrush(_hardware_gradient(shine, [(0, qcolor("#28ffffff")), (1, qcolor("#00ffffff"))]))
    painter.drawRoundedRect(shine, radius * 0.58, radius * 0.58)
    text_color = qcolor(style.get("font_color"), "#f4efe4")
    if not lit:
        text_color = text_color.darker(178)
    _draw_label(painter, item, lens.adjusted(inset, 0, -inset, 0), color=text_color)
    painter.restore()


def paint_segment_display(painter: QtGui.QPainter, item: dict[str, Any], value, *, cell_count=None):
    """Allow fixed panel graphics to supply a count beyond the overlay editor's limit."""
    style = item["style"]
    rect = widget_rect(item)
    side = min(rect.width(), rect.height())
    if side <= 0:
        return
    radius = side * 0.10
    bezel = side * 0.075
    screen = rect.adjusted(bezel, bezel, -bezel, -bezel)
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    _paint_hardware_bezel(painter, rect, radius)
    painter.setBrush(qcolor(style.get("fill"), "#09100f"))
    painter.drawRoundedRect(screen, radius * 0.53, radius * 0.53)
    if value is not None:
        margin = side * 0.092
        masks = value if style.get("segment_bitmask") and isinstance(value, (list, tuple)) else None
        paint_segment_cells(
            painter, screen.adjusted(margin, margin, -margin, -margin),
            text="" if masks is not None else format_segment_value(value, segment_decimals(style), segment_min_digits(style)),
            count=cell_count or segment_count(style), fourteen=style.get("segment_layout") != "7" and masks is None,
            color=qcolor(style.get("fill_on"), LED_COLOR_PRESETS["Green"]), masks=masks,
        )
    painter.restore()


def _paint_led_lamp(painter: QtGui.QPainter, center: QtCore.QPointF, color: QtGui.QColor, lit: bool, bezel: bool, modern=False):
    def disc(radius: float, brush):
        painter.setBrush(brush)
        painter.drawEllipse(center, radius, radius)

    def tint(strength: float, highlight: float = 0) -> QtGui.QColor:
        return QtGui.QColor.fromRgbF(
            *(min(1.0, component * strength + highlight) for component in color.getRgbF()[:3])
        )

    if bezel and modern:
        surround = QtCore.QRectF(center.x() - 0.47, center.y() - 0.47, 0.94, 0.94)
        path = QtGui.QPainterPath()
        path.addEllipse(surround)
        _paint_brushed_surface(painter, path, surround, qcolor("#9ba3ab"))
        disc(0.39, qcolor("#232a30"))
        disc(0.35, qcolor("#090e13"))
    elif bezel:
        metal = QtGui.QLinearGradient(center.x(), center.y() - 0.44, center.x(), center.y() + 0.44)
        metal.setStops([
            (0.0, qcolor("#87939a")), (0.15, qcolor("#363f45")), (0.43, qcolor("#13191e")),
            (0.8, qcolor("#20292e")), (1.0, qcolor("#626d72")),
        ])
        disc(0.48, qcolor("#0c1013"))
        disc(0.45, metal)
        disc(0.37, qcolor("#080b0e"))
        # Small etched alignment marks on the retaining ring.
        painter.setPen(_pen("#76858b", 0.012))
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            painter.drawLine(center + QtCore.QPointF(dx * 0.398, dy * 0.398),
                             center + QtCore.QPointF(dx * 0.432, dy * 0.432))
        painter.setPen(QtCore.Qt.PenStyle.NoPen)

    radius = 0.325
    if lit and not modern:
        glow = QtGui.QRadialGradient(center, 0.49)
        edge = QtGui.QColor(color)
        edge.setAlpha(80)
        transparent = QtGui.QColor(edge)
        transparent.setAlpha(0)
        glow.setStops([(0, edge), (0.58, edge), (1, transparent)])
        disc(0.49, glow)

    focal = center + QtCore.QPointF(-radius * 0.19, -radius * 0.26)
    lens = QtGui.QRadialGradient(center, radius, focal)
    if lit:
        lens.setStops([(0, tint(0.83, 0.42)), (0.38, tint(1.0, 0.12)),
                       (0.75, tint(0.89)), (1, tint(0.40))])
    else:
        lens.setStops([(0, tint(0.32, 0.11)), (0.42, tint(0.26, 0.04)),
                       (0.78, tint(0.19, 0.02)), (1, tint(0.075, 0.01))])
    disc(radius, lens)

    reflection = QtGui.QRadialGradient(focal, radius * 0.61)
    reflection.setColorAt(0, QtGui.QColor(255, 255, 255, 60 if modern else 125 if lit else 78))
    reflection.setColorAt(1, QtGui.QColor(255, 255, 255, 0))
    painter.setBrush(reflection)
    painter.drawEllipse(focal, radius * 0.60, radius * 0.33)


def _paint_airbus_gear_indicator(painter, rect, style, unlocked, downlocked):
    width = min(rect.width(), rect.height())
    if width <= 0:
        return
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(painter.opacity() * _opacity(style))
    frame = rect.adjusted(1, 1, -1, -1)
    painter.setPen(_pen("#66727a", max(1, width * 0.025)))
    painter.setBrush(qcolor("#0d1318"))
    painter.drawRoundedRect(frame, width * 0.06, width * 0.06)
    margin = width * 0.11
    light_height = max(0, (rect.height() - 3 * margin) / 2)
    light = QtCore.QRectF(rect.left() + margin, rect.top() + margin, rect.width() - 2 * margin, light_height)
    red = qcolor(style.get("led_left_color"), "#ff5454")
    green = qcolor(style.get("led_right_color"), "#6eee83")
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(red.darker(300) if unlocked else qcolor("#211a1c"))
    painter.drawRoundedRect(light, width * 0.032, width * 0.032)
    font = QtGui.QFont(painter.font())
    font.setPixelSize(max(1, round(min(width * 0.24, light_height * 0.70))))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(red.lighter(145) if unlocked else red.darker(275))
    painter.drawText(light, QtCore.Qt.AlignmentFlag.AlignCenter, "UNLK")

    light.translate(0, light_height + margin)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(green.darker(400) if downlocked else qcolor("#17211d"))
    painter.drawRoundedRect(light, width * 0.032, width * 0.032)
    center = light.center()
    radius = min(width * 0.25, light_height * 0.42)
    painter.setBrush(green if downlocked else green.darker(315))
    painter.drawPolygon(QtGui.QPolygonF([
        QtCore.QPointF(center.x() - radius, center.y() - radius * 0.76),
        QtCore.QPointF(center.x() + radius, center.y() - radius * 0.76),
        QtCore.QPointF(center.x(), center.y() + radius),
    ]))


def paint_led(painter: QtGui.QPainter, item: dict[str, Any], value):
    rect = widget_rect(item)
    style = item["style"]
    if style.get("airbus_gear_indicator"):
        unlocked, downlocked = value if isinstance(value, tuple) and len(value) == 2 else (False, False)
        _paint_airbus_gear_indicator(painter, rect, style, unlocked, downlocked)
        return
    slots = led_lamp_slots(style)
    vertical = led_is_vertical(style)
    width, height = rect.width(), rect.height()
    along, across = (height, width) if vertical else (width, height)
    size = min(across, along / len(slots))
    if size <= 0:
        return
    levels = value if isinstance(value, tuple) and len(value) == len(slots) else (False,) * len(slots)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(painter.opacity() * _opacity(style))
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.translate(rect.center())
    painter.scale(size, size)
    for index, (slot, lit) in enumerate(zip(slots, levels)):
        offset = index - (len(slots) - 1) / 2
        center = QtCore.QPointF(0, offset) if vertical else QtCore.QPointF(offset, 0)
        color = qcolor(style.get(f"led_{slot}_color"), LED_COLOR_PRESETS[LED_DEFAULT_COLORS[slot]])
        _paint_led_lamp(painter, center, color, lit, bool(style.get("led_bezel", True)),
                        style.get("hardware_style") == "modern")


def paint_hud_tape(painter: QtGui.QPainter, item: dict[str, Any], value):
    rect = widget_rect(item).adjusted(1, 1, -1, -1)
    if rect.isEmpty():
        return
    style = item["style"]
    heading = item["type"] == "heading_tape"
    low, high, span, step = tape_scale(item["type"], style)
    vertical = style["orientation"] == "vertical"
    center = rect.center()
    length = rect.height() if vertical else rect.width()
    breadth = rect.width() if vertical else rect.height()
    tape_length = length * 0.9
    painter.setClipRect(rect, QtCore.Qt.ClipOperation.IntersectClip)
    painter.setOpacity(painter.opacity() * _opacity(style))
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(_pen(style["border"]) if style.get("border_enabled", True) else QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(qcolor(style["fill"]))
    painter.drawRoundedRect(rect, 3, 3)

    font = painter.font()
    font_size = max(1, min(int(style["tape_font_size"]), int(breadth * 0.32)))
    font.setPixelSize(font_size)
    painter.setFont(font)
    ticks = style["tape_show_ticks"]
    labels = style["tape_show_labels"]
    if value is not None and (ticks or labels):
        major_every = max(1, min(100, int(style["tape_major_every"])))
        tick_length = min(float(style["tape_tick_length"]), breadth * 0.28)
        tick_width = max(0.25, min(12, float(style["tape_tick_width"])))
        start, end = value - span / 2, value + span / 2
        # Keep dense settings within the available pixels and preserve major ticks.
        stride = max(1, math.ceil(span / step / max(1, min(240, int(tape_length / 3)))))
        if stride > 1:
            stride = math.ceil(stride / major_every) * major_every
        cycles = range(math.floor(start / 360), math.floor(end / 360) + 1) if heading else (0,)
        last_label = -math.inf
        for cycle in cycles:
            shift = cycle * 360
            tick_low = max(start - shift, 0 if heading else low)
            tick_high = min(end - shift, math.nextafter(360, 0) if heading else high)
            first = math.ceil(tick_low / (step * stride)) * stride
            last = math.floor(tick_high / step)
            for index in range(first, last + 1, stride):
                number = index * step
                offset = (number + shift - value) / span * tape_length
                position = center.y() - offset if vertical else center.x() + offset
                major = index % major_every == 0
                size = tick_length if major else tick_length * 0.55
                edge = rect.right() - 5 if vertical else rect.top() + 5
                if ticks:
                    painter.setPen(_pen(style["tape_tick_color"], tick_width))
                    if vertical:
                        painter.drawLine(QtCore.QLineF(edge - size, position, edge, position))
                    else:
                        painter.drawLine(QtCore.QLineF(position, edge, position, edge + size))
                if labels and major:
                    cardinal = {0: "N", 90: "E", 180: "S", 270: "W"}.get(number) if heading else None
                    text = cardinal or f"{number:g}"
                    label_width = painter.fontMetrics().horizontalAdvance(text) + 6
                    label_spacing = font_size + 2 if vertical else label_width
                    if abs(offset - last_label) < label_spacing:
                        continue
                    last_label = offset
                    painter.setPen(qcolor(style["font_color"]))
                    if vertical:
                        label_rect = QtCore.QRectF(rect.left() + 3, position - font_size, breadth - tick_length - 12, font_size * 2)
                        align = QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter
                    else:
                        label_rect = QtCore.QRectF(position - label_width / 2, edge + tick_length + 2, label_width, font_size * 1.5)
                        align = QtCore.Qt.AlignmentFlag.AlignCenter
                    painter.drawText(label_rect, align, text)

    # The scale scrolls past a fixed index and current-value window.
    marker = qcolor(style["tape_marker_color"])
    painter.setPen(_pen(marker, 1.4))
    if vertical:
        painter.drawLine(QtCore.QLineF(rect.right() - 14, center.y(), rect.right(), center.y()))
    else:
        painter.drawLine(QtCore.QLineF(center.x(), rect.top(), center.x(), rect.top() + 13))
    units = str(style["tape_units"])
    text = "—"
    if value is not None:
        number = f"{round(value, 1) % 360:05.1f}" if heading else f"{value:.2f}".rstrip("0").rstrip(".")
        text = f"{number}{units}" if units == "°" else f"{number} {units}".rstrip()
    font.setBold(True)
    painter.setFont(font)
    width = min(rect.width() - 2, painter.fontMetrics().horizontalAdvance(text) + 14)
    height = min(rect.height() - 2, painter.fontMetrics().height() + 5)
    if width <= 0 or height <= 0:
        return
    y = center.y() if vertical else rect.bottom() - height / 2 - 3
    box = QtCore.QRectF(center.x() - width / 2, y - height / 2, width, height)
    panel = qcolor(style["fill"])
    if panel.alpha() < 192:
        panel = QtGui.QColor("#101d25")
    painter.setBrush(panel)
    painter.drawRoundedRect(box, 2, 2)
    painter.setPen(marker)
    painter.drawText(box, QtCore.Qt.AlignmentFlag.AlignCenter, text)


def paint_button(painter: QtGui.QPainter, item: dict[str, Any], value):
    from .images import is_svg_path, svg_renderer

    style = item.get("style") or {}
    rect = widget_rect(item)
    on = _pressed(value)
    fill = style.get("fill_on") if on else style.get("fill")
    border = style.get("border_on") if on else style.get("border")
    off_path = str(style.get("image_path") or "")
    on_path = str(style.get("image_path_on") or "")
    # Keep showing the off image when pressed unless a dedicated on image is set.
    image_path = on_path if (on and on_path) else off_path
    keep_aspect = bool(style.get("image_keep_aspect", True))
    has_image = bool(image_path) and (
        (is_svg_path(image_path) and svg_renderer(image_path) is not None)
        or (not is_svg_path(image_path) and not _widget_image_pixmap(image_path).isNull())
    )
    use_shape = button_uses_shape_path(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    border_w = _border_w(style)
    if has_image and not use_shape:
        content = _draw_image_path_with_fill(painter, image_path, rect, keep_aspect, fill, "#3a1518")
        outline = _button_outline_path(item, content if content is not None else rect)
        if border_w > 0:
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(_pen(border, border_w))
            painter.drawPath(outline)
    else:
        outline = _button_outline_path(item, rect)
        set_fill_and_outline(painter, fill, border, border_w, "#3a1518", rect=rect)
        painter.drawPath(outline)
        if image_path:
            painter.save()
            painter.setClipPath(outline)
            _draw_image_path(painter, image_path, rect, keep_aspect)
            painter.restore()
            if border_w > 0:
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.setPen(_pen(border, border_w))
                painter.drawPath(outline)
    _draw_label(painter, item, rect)
    painter.restore()


def _hardware_gradient(rect, stops, *, vertical=True):
    end = rect.bottomLeft() if vertical else rect.topRight()
    gradient = QtGui.QLinearGradient(rect.topLeft(), end)
    gradient.setStops(stops)
    return gradient


def _paint_hardware_bezel(painter, rect, radius, vertical=True):
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(_hardware_gradient(rect, [
        (0.0, qcolor("#68737b")),
        (0.18, qcolor("#30373c")),
        (0.75, qcolor("#14191d")),
        (1.0, qcolor("#4b535b")),
    ], vertical=vertical))
    painter.drawRoundedRect(rect, radius, radius)


def _paint_brushed_surface(painter, path, rect, color):
    painter.save()
    painter.setClipPath(path, QtCore.Qt.ClipOperation.IntersectClip)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(_hardware_gradient(rect, [
        (0.0, color.lighter(155)), (0.24, color.darker(112)), (0.48, color.lighter(117)),
        (0.75, color.lighter(133)), (1.0, color.darker(142)),
    ]))
    painter.drawRect(rect)
    strokes = max(28, min(160, round(rect.height() * 0.8)))
    for index in range(1, strokes):
        dark = index % 3 != 0
        tint = QtGui.QColor(0, 0, 0, 14 + index % 4 * 4) if dark else QtGui.QColor(255, 255, 255, 32)
        y = rect.top() + rect.height() * index / strokes
        painter.setPen(_pen(tint, rect.height() / (strokes * 4.5)))
        painter.drawLine(QtCore.QPointF(rect.left(), y), QtCore.QPointF(rect.right(), y))
    painter.restore()


def _hardware_well(painter, rect, radius, modern):
    if modern:
        _paint_brushed_surface(painter, _rounded(rect, radius), rect, qcolor("#727b83"))
    else:
        _paint_hardware_bezel(painter, rect, radius)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)


def _square_button_rect(item):
    rect = widget_rect(item)
    side = min(rect.width(), rect.height())
    square = QtCore.QRectF(0, 0, side, side)
    square.moveCenter(rect.center())
    return square


def _push_button_light_color(style, light_state):
    if isinstance(light_state, str) and light_state.startswith("#"):
        return qcolor(light_state)
    if light_state == PUSH_BUTTON_TRANSITION:
        return qcolor(style.get("gps_transition_color"), LED_COLOR_PRESETS["Amber"])
    return qcolor(style.get("gps_indicator_color"), LED_COLOR_PRESETS["Green"])


def _annunciator_color(style, status, flash_phase=None):
    lens = qcolor(style.get("annunciator_lens"), DEFAULT_ANNUNCIATOR_LENS)
    current = _push_button_light_color(style, status) if status else lens
    if flash_phase is None:
        return current
    flash = qcolor(style.get("annunciator_flash_color"), current.name())
    if flash_phase:
        return flash
    # A released lamp still needs visible contrast when flashing its own lens color.
    return lens.darker(220) if flash.name() == lens.name() else lens


def _paint_push_button_face_details(painter, item, face, light_state, indicator):
    if not indicator:
        _draw_label(painter, item, face)
        return

    height = face.height()
    center = face.center()
    label_area = QtCore.QRectF(face)
    label_area.setHeight(height * 0.49)
    _draw_label(painter, item, label_area)
    light = _push_button_light_color(item["style"], light_state)
    lit = bool(light_state)
    darkest = light.darker(520)
    if indicator in ("airbus", "bar"):
        width = face.width() * (0.66 if indicator == "airbus" else 0.46)
        depth = height * (0.31 if indicator == "airbus" else 0.11)
        centers = (QtCore.QPointF(center.x(), face.top() + height * 0.72),)
        radius = depth * 0.13
    else:
        width = depth = min(face.width(), height) * 0.125
        radius = width / 2
        offsets = ((0, 0.60), (0, 0.82)) if indicator == "boeing" else ((-width, 0.72), (width, 0.72))
        centers = tuple(QtCore.QPointF(center.x() + dx, face.top() + height * y) for dx, y in offsets)

    rim = min(width, depth) * 0.18
    for point in centers:
        lens = QtCore.QRectF(0, 0, width, depth)
        lens.moveCenter(point)
        painter.setBrush(qcolor("#111519"))
        painter.drawRoundedRect(lens.adjusted(-rim, -rim, rim, rim), radius + rim, radius + rim)
        painter.setBrush(_hardware_gradient(lens, [
            (0, light.lighter(155) if lit else darkest.lighter(165)),
            (0.27, light if lit else darkest),
            (1, light.darker(145) if lit else darkest.darker(155)),
        ]))
        painter.drawRoundedRect(lens, radius, radius)


def _paint_annunciator_face(painter, item, rect, value):
    style = item["style"]
    pressed, status = value if isinstance(value, tuple) and len(value) == 2 else (False, _pressed(value))
    phase = item.get("_flash_lamp")
    tint = _annunciator_color(style, status, phase)
    if phase is not None:
        status = phase
    side = min(rect.width(), rect.height())
    if side <= 2:
        return
    circular = style.get("annunciator_round")
    if circular:
        rect = _square_button_rect(item)
    effect = style.get("annunciator_effect", "classic")
    bezel = qcolor(style.get("fill"), "#272622")
    lens = rect.adjusted(side * .075, side * .065, -side * .075, -side * .09)
    travel = side * item.get("_lamp_travel", float(bool(pressed)))
    if travel:
        lens.adjust(travel * .025, travel * .035, -travel * .025, -travel * .012)
    radius = side * .5 if circular else side * .055
    lens_radius = radius if circular else radius * .45
    painter.setOpacity(painter.opacity() * _opacity(style))
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(_hardware_gradient(rect, [(0, bezel.lighter(137)), (.3, bezel), (1, bezel.darker(210))]))
    painter.drawRoundedRect(rect, radius, radius)
    painter.setBrush(qcolor("#100e0b"))
    painter.drawRoundedRect(lens.adjusted(-1, -1, 1, 1), lens_radius, lens_radius)

    from .images import render_svg

    # The SVGs supply optical detail over a configurable tint, as on web panels.
    art = os.path.join(os.path.dirname(__file__), "web")
    painter.setBrush(tint)
    painter.drawRoundedRect(lens, lens_radius, lens_radius)
    painter.save()
    clip = QtGui.QPainterPath()
    clip.addRoundedRect(lens, lens_radius, lens_radius)
    painter.setClipPath(clip, QtCore.Qt.ClipOperation.IntersectClip)
    if effect not in ("stacked", "wide_bar", "window", "edge"):
        diffuser = {"led": "led", "diffuse": "diffuse"}.get(effect, "lit") if status else "unlit"
        render_svg(painter, os.path.join(art, f"annunciator-{diffuser}.svg"), lens, keep_aspect=False)
    if effect in ("stacked", "wide_bar", "window"):
        painter.setBrush(_hardware_gradient(lens, [(0, bezel.lighter(155)), (.46, bezel), (1, bezel.darker(150))]))
        painter.drawRoundedRect(lens, lens_radius, lens_radius)
        painter.setPen(_pen("#101317", max(.7, side * .02)))
        painter.setBrush(tint if status or phase is not None else qcolor(style.get("annunciator_lens"), "#41494f"))
        for light_rect in annunciator_windows(effect, lens):
            radius_px = light_rect.height() / 2 if effect == "stacked" else side * .02
            painter.drawRoundedRect(light_rect, radius_px, radius_px)
    if effect == "edge":
        inset = side * .055
        face = lens.adjusted(inset, inset, -inset, -inset)
        painter.setBrush(_hardware_gradient(face, [(0, bezel.lighter(153)), (.46, bezel), (1, bezel.darker(155))]))
        painter.drawRoundedRect(face, lens_radius, lens_radius)
    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    painter.setPen(_pen("#45ffffff" if status else "#30ffffff", max(.5, side * .016)))
    painter.drawRoundedRect(lens.adjusted(.55, .55, -.55, -.55), lens_radius, lens_radius)

    # Screen printing sits below the clear cap, as in the browser renderer.
    paint_annunciator_legend(painter, item, lens)
    if effect in ("stacked", "wide_bar", "window", "edge") or circular:
        painter.setOpacity(painter.opacity() * (.4 if circular else .3))
    render_svg(painter, os.path.join(art, "annunciator-cover.svg"), lens, keep_aspect=False)
    painter.restore()


def annunciator_windows(effect, lens):
    """Indicator apertures shared by the Qt preview and browser SVG."""
    w, h = lens.width(), lens.height()
    if effect == "stacked":
        width = height = min(w, h) * .132
        levels = (.63, .84)
    elif effect == "wide_bar":
        width, height, levels = w * .68, h * .104, (.80,)
    elif effect == "window":
        width, height, levels = w * .43, h * .18, (.73,)
    else:
        return []
    return [QtCore.QRectF(lens.center().x() - width / 2, lens.top() + h * y - height / 2, width, height)
            for y in levels]


def paint_annunciator_legend(painter, item, lens, *, outlines=False):
    style = item["style"]
    side = min(widget_rect(item).width(), widget_rect(item).height())
    text = _label_text(item) if style.get("show_label", True) else ""
    pad = (.13 if style.get("annunciator_round") else 0) + (.045 if style.get("annunciator_effect") == "edge" else 0)
    dx, dy = side * (.055 + pad), side * (.04 + pad)
    text_rect = lens.adjusted(dx, dy, -dx, -dy)
    if windows := annunciator_windows(style.get("annunciator_effect"), lens):
        text_rect.setBottom(windows[0].top() - .035 * side)
    if path := style.get("image_path"):
        icon_rect = QtCore.QRectF(text_rect)
        if text and style.get("annunciator_icon_position") == "left":
            metrics = QtGui.QFontMetricsF(_font(style, item))
            width = max(metrics.horizontalAdvance(line) for line in text.splitlines())
            size = min(text_rect.height() * .65, text_rect.width() * .30)
            gap = size * .20
            pair_width = min(text_rect.width(), size + gap + width + 4)
            left = text_rect.center().x() - pair_width / 2
            icon_rect = QtCore.QRectF(left, text_rect.center().y() - size / 2, size, size)
            text_rect.setLeft(icon_rect.right() + gap)
            text_rect.setRight(left + pair_width)
        elif text:
            icon_rect.setHeight(text_rect.height() * .55)
            text_rect.setTop(icon_rect.bottom() + side * .025)
        painter.save()
        opacity = style.get("annunciator_icon_opacity", 1)
        if isinstance(opacity, (float, int)) and 0 <= opacity <= 1:
            painter.setOpacity(painter.opacity() * opacity)
        # Some key artwork includes transparent margins above and below the icon.
        zoom = style.get("annunciator_icon_scale", 1)
        if isinstance(zoom, (float, int)) and 1 < zoom <= 3:
            center = icon_rect.center()
            painter.translate(center)
            painter.scale(zoom, zoom)
            painter.translate(-center)
        _draw_image_path(painter, path, icon_rect, True)
        painter.restore()
    if text:
        font = _font(style, item)
        metrics = QtGui.QFontMetricsF(font)
        lines = text.splitlines()
        width = max(metrics.horizontalAdvance(line) for line in lines)
        height = len(lines) * metrics.lineSpacing()
        scale = min(1.0, text_rect.width() / max(1, width), text_rect.height() / max(1, height))
        if scale < 1:
            font.setPixelSize(max(1, int(font.pixelSize() * scale)))
        if outlines:
            metrics = QtGui.QFontMetricsF(font)
            path = QtGui.QPainterPath()
            baseline = text_rect.center().y() - (len(lines) - 1) * metrics.lineSpacing() / 2 + metrics.capHeight() / 2
            for line in lines:
                path.addText(text_rect.center().x() - metrics.horizontalAdvance(line) / 2, baseline, font, line)
                baseline += metrics.lineSpacing()
            painter.fillPath(path, qcolor(style.get("font_color"), "#181712"))
            return
        painter.setFont(font)
        painter.setPen(qcolor(style.get("font_color"), "#181712"))
        painter.drawText(text_rect, int(QtCore.Qt.AlignmentFlag.AlignCenter), text)


def paint_push_button(painter: QtGui.QPainter, item: dict[str, Any], value):
    if push_button_indicator(item) == "annunciator":
        _paint_annunciator_face(painter, item, _square_button_rect(item), value)
        return
    style = item.get("style") or {}
    rect = _square_button_rect(item)
    side = rect.width()
    if side <= 0:
        return
    down, lit = value if isinstance(value, tuple) and len(value) == 2 else (_pressed(value), False)
    color = qcolor(style.get("fill"), "#858b93")
    inset = side * (0.16 if down else 0.12)
    face = rect.adjusted(inset, inset, -inset, -inset - side * 0.06)
    face.translate(0, side * (0.04 if down else 0))
    radius = side * 0.09

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    _hardware_well(painter, rect, radius, style.get("hardware_style") == "modern")
    cavity = rect.adjusted(side * 0.07, side * 0.07, -side * 0.07, -side * 0.07)
    painter.setBrush(qcolor("#0c1014"))
    painter.drawRoundedRect(cavity, radius * 0.7, radius * 0.7)
    if not down:
        lip = face.translated(0, side * 0.06)
        painter.setBrush(color.darker(190))
        painter.drawRoundedRect(lip, radius * 0.55, radius * 0.55)
    painter.setBrush(_hardware_gradient(face, [
        (0.0, color.darker(160) if down else color.lighter(155)),
        (0.14, color.darker(110) if down else color.lighter(126)),
        (0.52, color),
        (1.0, color.lighter(115) if down else color.darker(157)),
    ]))
    painter.drawRoundedRect(face, radius * 0.55, radius * 0.55)
    content = face.adjusted(side * 0.03, 0, -side * 0.03, 0)
    _paint_push_button_face_details(painter, item, content, lit, push_button_indicator(item))
    painter.restore()


def paint_gps_button(painter: QtGui.QPainter, item: dict[str, Any], value):
    style = item["style"]
    rect = widget_rect(item)
    if push_button_indicator(item) == "annunciator":
        _paint_annunciator_face(painter, item, rect, value)
        return
    side = min(rect.width(), rect.height())
    if side <= 0:
        return
    pressed, lit = value if isinstance(value, tuple) and len(value) == 2 else (_pressed(value), False)
    indicator = push_button_indicator(item)
    has_bezel_light = indicator in ("bar", "dots")
    color = qcolor(style.get("fill"), GPS_BUTTON_COLOR_PRESETS["Black plastic"])
    radius = side * 0.12
    inset = side * 0.10
    face = rect.adjusted(inset, inset * 0.85, -inset, -side * (0.31 if has_bezel_light else 0.18))
    if pressed:
        press_inset = side * 0.025
        face.adjust(press_inset, press_inset, -press_inset, -press_inset)
        face.translate(0, side * 0.055)

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    _hardware_well(painter, rect, radius, False)
    cavity = rect.adjusted(side * 0.045, side * 0.045, -side * 0.045, -side * 0.045)
    painter.setBrush(qcolor("#0d1013"))
    painter.drawRoundedRect(cavity, radius * 0.75, radius * 0.75)
    if not pressed:
        painter.setBrush(color.darker(190))
        painter.drawRoundedRect(face.translated(0, side * 0.065), radius * 0.55, radius * 0.55)
    painter.setBrush(_hardware_gradient(face, [
        (0.0, color.darker(156) if pressed else color.lighter(154)),
        (0.13, color.darker(112) if pressed else color.lighter(120)),
        (0.72, color),
        (1.0, color.darker(138)),
    ]))
    painter.drawRoundedRect(face, radius * 0.55, radius * 0.55)
    content = face.adjusted(side * 0.06, 0, -side * 0.06, 0)
    _paint_push_button_face_details(painter, item, content, lit, None if has_bezel_light else indicator)

    if has_bezel_light:
        lens_height = side * 0.075
        lens_width = min(rect.width() * 0.38, side * 0.94) if indicator == "bar" else lens_height
        center = QtCore.QPointF(rect.center().x(), rect.bottom() - side * 0.14)
        spacing = (0,) if indicator == "bar" else (-side * 0.13, side * 0.13)
        light = _push_button_light_color(style, lit)
        for offset in spacing:
            lens = QtCore.QRectF(0, 0, lens_width, lens_height)
            lens.moveCenter(center + QtCore.QPointF(offset, 0))
            lens_radius = lens_height * 0.5
            rim = side * 0.024
            surround = lens.adjusted(-rim, -rim, rim, rim)
            painter.setBrush(qcolor("#292e34"))
            painter.drawRoundedRect(surround, lens_radius + rim, lens_radius + rim)
            painter.setBrush(light if lit else light.darker(580))
            painter.drawRoundedRect(lens, lens_radius, lens_radius)
    painter.restore()


def paint_display_button(painter: QtGui.QPainter, item: dict[str, Any], value):
    style = item["style"]
    rect = _square_button_rect(item)
    side = rect.width()
    if side <= 0:
        return

    pressed = _pressed(value)
    bezel_radius = side * 0.17
    margin = side * 0.10
    screen = rect.adjusted(margin, margin, -margin, -margin - side * 0.045)
    if pressed:
        inset = side * 0.047
        screen = screen.adjusted(inset, inset, -inset, -inset)
        screen.translate(0, side * 0.048)
    screen_radius = side * 0.11

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(_hardware_gradient(rect, [(0, qcolor("#36404a")), (0.40, qcolor("#1c222a")), (1, qcolor("#090d12"))]))
    painter.drawRoundedRect(rect, bezel_radius, bezel_radius)
    well = rect.adjusted(side * 0.065, side * 0.065, -side * 0.065, -side * 0.065)
    painter.setBrush(qcolor("#06090d"))
    painter.drawRoundedRect(well, side * 0.13, side * 0.13)
    screen_path = _rounded(screen, screen_radius)
    color_key = "fill_on" if pressed else "fill"
    painter.setBrush(fill_brush(style.get(color_key), "#132032", rect=screen))
    painter.drawPath(screen_path)
    painter.setBrush(_hardware_gradient(screen, [
        (0.0, qcolor("#32ffffff" if not pressed else "#18ffffff")),
        (0.42, qcolor("#05ffffff")),
        (1.0, qcolor("#42020710")),
    ]))
    painter.drawPath(screen_path)
    painter.setClipPath(screen_path, QtCore.Qt.ClipOperation.IntersectClip)

    pad = side * 0.075
    content = screen.adjusted(pad, pad, -pad, -pad)
    icon_rect = QtCore.QRectF(content)
    has_label = bool(style.get("show_label", True) and item.get("label"))
    if has_label:
        icon_rect.setHeight(content.height() * 0.65)

    path = (style.get("image_path_on") if pressed else None) or style.get("image_path") or ""
    _draw_image_path(painter, path, icon_rect, True)
    if path and has_label:
        content.setTop(icon_rect.bottom())
    _draw_label(painter, item, content)
    painter.restore()


def _paint_metal_rocker_lever(painter, rect, side, pitch, vertical, color, modern, style=None):
    """Draw a machined toggle mount and a lever tilted toward the active position."""
    painter.save()
    painter.setClipPath(_rounded(rect, side * 0.09), QtCore.Qt.ClipOperation.IntersectClip)
    painter.translate(rect.center())
    painter.scale(side, side)
    center = QtCore.QPointF()
    metal = qcolor("#a5b2bb") if modern else color.lighter(180)
    metal_edge = metal.darker(245)
    highlight = metal.lighter(155)
    finish = (style or {}).get("cockpit_toggle")
    ring_color = (style or {}).get("toggle_ring_color")
    material = qcolor(style.get("toggle_cap_color"), "#e8e1cb") if finish == "plastic" else metal
    cap_width = {"wide": 1.33, "plastic": 1.54, "slim": .86}.get(finish, 1.0)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)

    shadow_center = QtCore.QPointF(0.025, 0.045)
    contact = QtGui.QRadialGradient(shadow_center, 0.36)
    contact.setStops([(0, QtGui.QColor(0, 0, 0, 205)), (0.74, QtGui.QColor(0, 0, 0, 125)),
                      (1, QtGui.QColor(0, 0, 0, 0))])
    painter.setBrush(contact)
    painter.drawEllipse(shadow_center, 0.36, 0.36)
    washer = QtCore.QRectF(-0.278, -0.278, 0.556, 0.556)
    painter.setBrush(_hardware_gradient(washer, [
        (0, highlight), (0.13, metal.lighter(118)), (0.4, metal.darker(135)),
        (0.66, metal_edge), (0.88, metal.lighter(109)), (1, metal.darker(145)),
    ]))
    painter.drawEllipse(washer)
    seat = washer.adjusted(0.019, 0.019, -0.019, -0.019)
    painter.setBrush(_hardware_gradient(seat, [(0, metal.darker(205)), (0.46, metal.darker(129)),
                                                (1, metal.lighter(120))]))
    painter.drawEllipse(seat)

    # Keep the chamfer and the six sides distinct even when the nut is only a few pixels across.
    corners = [
        QtCore.QPointF(0.235 * math.cos(index * math.tau / 6), 0.235 * math.sin(index * math.tau / 6))
        for index in range(6)
    ]
    nut = QtGui.QPolygonF(corners)
    painter.setBrush(_hardware_gradient(nut.boundingRect(), [
        (0, metal.lighter(131)), (0.36, metal.lighter(108)), (1, metal.darker(177)),
    ]))
    painter.drawPolygon(nut)
    face_tones = (176, 211, 137, 106, 81, 129)
    for index, first in enumerate(corners):
        second = corners[(index + 1) % len(corners)]
        tint = metal.darker(face_tones[index])
        bevel = QtGui.QPolygonF([first, second, second * 0.88, first * 0.88])
        painter.setBrush(_hardware_gradient(bevel.boundingRect(), [(0, tint.lighter(125)), (1, tint.darker(135))]))
        painter.drawPolygon(bevel)

    collar = QtCore.QRectF(-0.161, -0.161, 0.322, 0.322)
    painter.setBrush(_hardware_gradient(collar, [(0, highlight), (0.30, metal), (1, metal_edge)]))
    painter.drawEllipse(collar)
    bore = collar.adjusted(0.031, 0.031, -0.031, -0.031)
    painter.setBrush(_hardware_gradient(bore, [(0, qcolor("#080c10")), (0.55, metal_edge), (1, highlight)]))
    painter.drawEllipse(bore)
    if ring_color:
        ring = qcolor(ring_color, "#bd352d")
        painter.setBrush(_hardware_gradient(bore, [
            (0, ring.darker(220)), (.3, ring.darker(134)), (.72, ring.lighter(137)), (1, ring.lighter(167)),
        ]))
        painter.drawEllipse(bore)
    painter.setBrush(qcolor("#10161a"))
    painter.drawEllipse(center, 0.103, 0.103)

    # Viewed end-on in the middle detent, the handle reads as a foreshortened cylinder.
    if pitch == 0:
        cap = QtGui.QRadialGradient(QtCore.QPointF(-0.029, -0.041), 0.16)
        cap.setStops([(0, material.lighter(155)), (.32, material.lighter(122)),
                      (.75, material.darker(137)), (1, material.darker(245))])
        painter.setBrush(cap)
        radius = .088 * min(1.35, cap_width)
        painter.drawEllipse(center, radius, radius)
        painter.restore()
        return

    travel = rect.height() if vertical else rect.width()
    reach = min(0.61, travel / side * 0.32)
    tip = QtCore.QPointF(0.028, pitch * reach) if vertical else QtCore.QPointF(pitch * reach, 0.028)
    forward = tip / math.hypot(tip.x(), tip.y())
    normal = QtCore.QPointF(forward.y(), -forward.x())
    if (normal.x() if vertical else normal.y()) < 0:
        normal = -normal
    root = forward * -0.041
    shoulder = tip - forward * (.175 if finish == "plastic" else .115)
    painter.save()
    painter.translate((root + tip) * 0.5 + QtCore.QPointF(0.045, 0.059))
    painter.rotate(math.degrees(math.atan2(forward.y(), forward.x())))
    painter.scale(reach * 0.68, 0.147)
    cast_shadow = QtGui.QRadialGradient(center, 1)
    cast_shadow.setStops([(0, QtGui.QColor(0, 0, 0, 216)), (0.56, QtGui.QColor(0, 0, 0, 120)),
                          (1, QtGui.QColor(0, 0, 0, 0))])
    painter.setBrush(cast_shadow)
    painter.drawEllipse(center, 1, 1)
    painter.restore()

    shaft = QtGui.QPainterPath(root - normal * 0.073)
    shaft.quadTo(root - forward * 0.047, root + normal * 0.073)
    shaft.quadTo(root + forward * 0.114 + normal * 0.068, shoulder + normal * 0.038)
    shaft.lineTo(shoulder - normal * 0.038)
    shaft.quadTo(root + forward * 0.114 - normal * 0.068, root - normal * 0.073)
    shaft.closeSubpath()
    reflection = QtGui.QLinearGradient(root - normal * 0.074, root + normal * 0.074)
    reflection.setStops([(0, metal_edge), (0.12, metal.darker(135)), (0.28, metal.lighter(120)),
                         (0.40, highlight), (0.55, metal.lighter(101)), (0.73, metal.darker(174)),
                         (0.87, metal.darker(155)), (1, metal_edge)])
    painter.setBrush(reflection)
    painter.drawPath(shaft)

    cap_normal = normal * cap_width
    cap = QtGui.QPainterPath(shoulder - cap_normal * 0.042)
    cap.quadTo(shoulder - forward * 0.016, shoulder + cap_normal * 0.042)
    cap.cubicTo(shoulder + forward * 0.03 + cap_normal * 0.061, tip - forward * 0.015 + cap_normal * 0.066,
                tip + cap_normal * 0.062)
    cap.cubicTo(tip + forward * 0.053 + cap_normal * 0.054, tip + forward * 0.053 - cap_normal * 0.054,
                tip - cap_normal * 0.062)
    cap.cubicTo(tip - forward * 0.015 - cap_normal * 0.066, shoulder + forward * 0.03 - cap_normal * 0.061,
                shoulder - cap_normal * 0.042)
    cap.closeSubpath()
    cap_light = QtGui.QLinearGradient(tip - cap_normal * 0.065, tip + cap_normal * 0.065)
    cap_light.setStops([(0, material.darker(173)), (.24, material.lighter(115)), (.35, material.lighter(155)),
                        (.52, material.lighter(112)), (.76, material.darker(150)), (1, material.darker(245))])
    painter.setBrush(cap_light)
    painter.drawPath(cap)
    bevel_glint = QtGui.QLinearGradient(shoulder, tip + forward * 0.048)
    bevel_glint.setStops([(0, QtGui.QColor(0, 0, 0, 100)), (0.18, QtGui.QColor(0, 0, 0, 0)),
                          (0.71, QtGui.QColor(255, 255, 255, 0)), (1, QtGui.QColor(255, 255, 255, 108))])
    painter.setBrush(bevel_glint)
    painter.drawPath(cap)
    painter.restore()


def _paint_landing_gear_lever(painter, rect, style, down):
    side = min(rect.width(), rect.height() * 0.6)
    if side <= 0:
        return
    radius = side * 0.085
    stem_x = rect.left() + rect.width() * 0.37
    up_y = rect.top() + rect.height() * 0.27
    down_y = rect.top() + rect.height() * 0.73
    recess = QtCore.QRectF(stem_x - side * 0.12, up_y - side * 0.17, side * 0.24,
                           down_y - up_y + side * 0.34)
    metal = qcolor(style.get("fill"), "#ced5dc")
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    if style.get("hardware_style") == "modern":
        _hardware_well(painter, rect, radius, True)
    else:
        _paint_hardware_bezel(painter, rect, radius, True)
    painter.setPen(_pen("#5e6973", max(1, side * 0.016)))
    painter.setBrush(qcolor(style.get("border"), "#13171b"))
    painter.drawRoundedRect(recess, radius, radius)

    font = QtGui.QFont(painter.font())
    font.setBold(True)
    font.setPixelSize(max(1, round(side * 0.135)))
    painter.setFont(font)
    label_x = rect.left() + rect.width() * 0.55
    for label, y, active in (("UP", up_y, not down), ("DOWN", down_y, down)):
        painter.setPen(qcolor("#f4f6ee" if active else "#b4bec5"))
        painter.drawText(QtCore.QRectF(label_x, y - side * 0.12, rect.right() - label_x, side * 0.24),
                         QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, label)

    y = down_y if down else up_y
    hub = QtCore.QPointF(stem_x - side * 0.05, y)
    wheel_radius = side * 0.18
    painter.setPen(_pen(metal.darker(145), side * 0.11))
    painter.drawLine(QtCore.QPointF(stem_x + side * 0.09, y), hub)
    painter.setPen(_pen("#0b1015", max(1, side * 0.027)))
    painter.setBrush(qcolor("#202830"))
    painter.drawEllipse(hub, wheel_radius, wheel_radius)
    hub_radius = wheel_radius * 0.70
    cap = QtCore.QRectF(hub.x() - hub_radius, hub.y() - hub_radius, 2 * hub_radius, 2 * hub_radius)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(_hardware_gradient(cap, [(0, metal.lighter(127)), (0.55, metal), (1, metal.darker(152))]))
    painter.drawEllipse(cap)
    painter.setBrush(metal.darker(180))
    painter.drawEllipse(hub, wheel_radius * 0.19, wheel_radius * 0.19)
    painter.restore()


def paint_rocker(painter: QtGui.QPainter, item: dict[str, Any], value):
    style = item.get("style") or {}
    rect = widget_rect(item)
    if item["type"] == "rocker_2way" and style.get("aircraft_landing_gear"):
        _paint_landing_gear_lever(painter, rect, style, value == "on")
        return
    vertical = style.get("orientation") != "horizontal"
    positions = switch_positions(item["type"])
    if value not in positions:
        value = "center" if "center" in positions else positions[0]
    side = min(rect.width(), rect.height())
    if side <= 0:
        return
    pitch = 0 if value == "center" else -1 if value == positions[0] else 1
    color = qcolor(style.get("fill"), "#555b63")
    if style.get("cockpit_toggle"):
        painter.save()
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setOpacity(_opacity(style))
        _paint_metal_rocker_lever(painter, rect, side, pitch, vertical, color, True, style)
        if style.get("show_label"):
            _draw_label(painter, item, rect)
        painter.restore()
        return
    bezel = qcolor(style.get("border"), "#13171b")
    fraction = side * 0.085
    inner = rect.adjusted(fraction, fraction, -fraction, -fraction)
    inset = side * 0.15
    face = rect.adjusted(
        inset + (side * 0.05 if pitch == -1 and not vertical else 0),
        inset + (side * 0.05 if pitch == -1 and vertical else 0),
        -inset - (side * 0.05 if pitch == 1 and not vertical else 0),
        -inset - (side * 0.05 if pitch == 1 and vertical else 0),
    )
    radius = side * 0.13

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    modern = style.get("hardware_style") == "modern"
    if modern:
        _hardware_well(painter, rect, radius, True)
    else:
        _paint_hardware_bezel(painter, rect, radius, vertical)
    metal_lever = item["type"] == "metal_rocker" or style.get("airbus_light_switch")
    painter.setBrush(_hardware_gradient(inner, [(0, bezel.darker(169)), (0.29, bezel),
                                                (1, bezel.lighter(130))]) if metal_lever else bezel)
    painter.drawRoundedRect(inner, radius * 0.7, radius * 0.7)
    if metal_lever:
        _paint_metal_rocker_lever(painter, inner, side, pitch, vertical, color, modern)
        if style.get("show_label"):
            _draw_label(painter, item, rect)
        painter.restore()
        return
    if modern:
        paddle = face.adjusted(face.width() * 0.07, face.height() * 0.07, -face.width() * 0.07, -face.height() * 0.07)
        _paint_brushed_surface(painter, _rounded(paddle, radius * 0.5), paddle, color.lighter(150))
        face = paddle
    painter.setBrush(_hardware_gradient(face, [
        (0.0, color.darker(175) if pitch < 0 else color.lighter(158)),
        (0.16, color.darker(125) if pitch < 0 else color.lighter(127)),
        (0.48, color.lighter(112)),
        (0.52, color.darker(117)),
        (0.84, color.darker(125) if pitch > 0 else color.lighter(120)),
        (1.0, color.darker(175) if pitch > 0 else color.lighter(140)),
    ], vertical=vertical))
    if modern:
        painter.setOpacity(_opacity(style) * 0.42)
    painter.drawRoundedRect(face, radius * 0.55, radius * 0.55)
    painter.setOpacity(_opacity(style))

    selected = (positions.index(value) + 0.5) / len(positions)
    cx = face.center().x() if vertical else face.left() + face.width() * selected
    cy = face.top() + face.height() * selected if vertical else face.center().y()
    mark = QtCore.QRectF(cx - side * 0.13, cy - side * 0.024, side * 0.26, side * 0.048)
    if not vertical:
        mark = QtCore.QRectF(cx - side * 0.024, cy - side * 0.13, side * 0.048, side * 0.26)
    painter.setBrush(qcolor("#d8dde2"))
    painter.drawRoundedRect(mark, side * 0.02, side * 0.02)
    if style.get("show_label"):
        _draw_label(painter, item, face)
    painter.restore()


def knob_pointer(item, x, y):
    point = scene_to_widget_local(item, x, y)
    rect = widget_rect(item)
    if item.get("type") in THUMBWHEEL_TYPES:
        if item["style"].get("orientation") == "horizontal":
            travel = (point.x() - rect.left()) / max(1, rect.width())
        else:
            travel = (rect.bottom() - point.y()) / max(1, rect.height())
        return max(0.0, min(1.0, travel)) * ROTARY_DETENT * 8, abs(travel - 0.5)
    offset = point - rect.center()
    return math.degrees(math.atan2(offset.x(), -offset.y())), math.hypot(offset.x(), offset.y()) / max(1, min(rect.width(), rect.height()))


_DUAL_SHAFT_RADIUS = 0.48
_DUAL_INNER_RADIUS = 0.305
_DUAL_PUSH_RADIUS = 0.15
_AIRBUS_EDGE_RADIUS = 0.48
_AIRBUS_SELECTOR_RADIUS = 0.34
_AIRBUS_CAP_RADIUS = 0.215
_BOEING_KNOB_RADIUS = 0.48
_BOEING_BANK_RING_START = 0.32
_BOEING_BANK_MARKINGS = (-105, -52.5, 0, 52.5, 105)
_THUMBWHEEL_PRESS_FRACTION = 0.115


def knob_hot_zone(item, radius, angle=0):
    """Return the shaft or push control selected at a normalized radius."""
    widget_type = item.get("type")
    if widget_type in THUMBWHEEL_TYPES:
        if widget_type == "thumbwheel" and item["style"].get("thumbwheel_press") and radius <= _THUMBWHEEL_PRESS_FRACTION:
            return "push"
        return ""
    if widget_type in AIRBUS_ROTARY_TYPES:
        if radius > _AIRBUS_EDGE_RADIUS:
            return None
        if radius <= _AIRBUS_CAP_RADIUS:
            return "push" if not radius or abs(angle) <= 90 else "pull"
        if radius > _AIRBUS_SELECTOR_RADIUS and (selector := OUTER_ROTARY_SELECTORS.get(widget_type)):
            return selector[0 if angle < 0 else 1][0]
        return ""
    if widget_type in BOEING_ROTARY_TYPES:
        if radius > _BOEING_KNOB_RADIUS:
            return None
        if widget_type == "boeing_heading_knob" and radius > _BOEING_BANK_RING_START:
            index = min(range(len(_BOEING_BANK_MARKINGS)), key=lambda i: abs(angle - _BOEING_BANK_MARKINGS[i]))
            return OUTER_ROTARY_SELECTORS[widget_type][index][0]
        return "center" if radius < 0.12 else ""
    if widget_type != "dual_shaft_knob":
        return "push" if radius <= 0.23 else ""
    if radius > _DUAL_SHAFT_RADIUS:
        return None
    if radius <= _DUAL_PUSH_RADIUS:
        return "push"
    return "inner" if radius <= _DUAL_INNER_RADIUS else "outer"


def paint_dual_shaft_knob(painter, item, value):
    style = item["style"]
    rect = widget_rect(item)
    side = min(rect.width(), rect.height())
    if side <= 0:
        return
    outer, inner, pushed, active = value if isinstance(value, tuple) and len(value) == 4 else (0, 0, False, "")
    metal = style.get("hardware_style") == "modern"
    color = qcolor(style.get("fill"), "#34383f")
    accent = qcolor(style.get("indicator"), "#ffb969")
    center = QtCore.QPointF()

    def disc(radius, brush):
        painter.setBrush(brush)
        painter.drawEllipse(center, radius, radius)

    def ring(radius, small_radius, angle, shaft):
        surface = QtCore.QRectF(-radius, -radius, radius * 2, radius * 2)
        ring_color = qcolor(style.get(f"{shaft}_ring_color", style.get("fill")), "#34383f")
        surface_color = ring_color.lighter(240 if shaft == "inner" else 205) if metal else ring_color.lighter(117)
        disc(radius, _hardware_gradient(surface, [
            (0, surface_color.lighter(195)), (0.15, surface_color.lighter(132)),
            (0.52, surface_color), (0.83, surface_color.darker(170)), (1, surface_color.lighter(119)),
        ]))
        if style.get("knob_ridges", True):
            ridges = 28 if shaft == "outer" else 20
            for index in range(ridges):
                radians = math.radians(angle) + math.tau * index / ridges
                radial = QtCore.QPointF(math.sin(radians), -math.cos(radians))
                painter.setPen(_pen("#ad090d12", 0.015))
                painter.drawLine(radial * (small_radius + 0.028), radial * (radius - 0.012))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
        disc(small_radius, qcolor("#0a0e13"))
        if active == shaft:
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(_pen(accent, 0.012))
            painter.drawEllipse(center, radius - 0.012, radius - 0.012)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.save()
        painter.rotate(angle)
        painter.setBrush(accent if active == shaft else qcolor("#f0efe8"))
        marker = QtCore.QRectF(-0.011, -radius + 0.021, 0.022, max(0.018, (radius - small_radius) * 0.61))
        painter.drawRoundedRect(marker, 0.007, 0.007)
        painter.restore()

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    painter.translate(rect.center())
    painter.scale(side, side)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    disc(_DUAL_SHAFT_RADIUS, qcolor("#0c1117"))
    ring(_DUAL_SHAFT_RADIUS - 0.018, _DUAL_INNER_RADIUS, outer, "outer")
    ring(_DUAL_INNER_RADIUS - 0.013, _DUAL_PUSH_RADIUS + 0.008, inner, "inner")
    push_radius = _DUAL_PUSH_RADIUS * (0.83 if pushed else 0.95)
    pad = QtCore.QRectF(-push_radius, -push_radius, push_radius * 2, push_radius * 2)
    pad_color = color.darker(148) if pushed else color.lighter(163)
    disc(push_radius, _hardware_gradient(pad, [
        (0, pad_color.lighter(120)), (0.45, pad_color), (1, pad_color.darker(172)),
    ]))
    if side >= 44:
        painter.save()
        painter.scale(1 / side, 1 / side)
        font = QtGui.QFont("Segoe UI")
        font.setBold(True)
        font.setPixelSize(max(4, round(side * 0.065)))
        painter.setFont(font)
        painter.setPen(accent if pushed else qcolor("#f3f0e7"))
        painter.drawText(QtCore.QRectF(-side * 0.143, -side * 0.09, side * 0.286, side * 0.18),
                         QtCore.Qt.AlignmentFlag.AlignCenter, "PUSH")
        painter.restore()
    painter.restore()
    if style.get("show_label"):
        _draw_label(painter, item, rect.adjusted(0, rect.height() * 0.85, 0, 0))


def paint_airbus_knob(painter, item, value):
    style = item["style"]
    rect = widget_rect(item)
    side = min(rect.width(), rect.height())
    if side <= 0:
        return
    selector = OUTER_ROTARY_SELECTORS.get(item["type"], ())
    angle, pushed, pulled, position = value if isinstance(value, tuple) and len(value) == 4 else (0, False, False, "")
    color = qcolor(style.get("fill"), "#575c64")
    accent = qcolor(style.get("indicator"), "#ffbf70")
    letters = qcolor(style.get("font_color"), "#f4efe4")
    center = QtCore.QPointF()

    def disc(radius, colors):
        bounds = QtCore.QRectF(-radius, -radius, radius * 2, radius * 2)
        painter.setBrush(_hardware_gradient(bounds, colors))
        painter.drawEllipse(bounds)

    def legend(text, x, y, ink, size):
        painter.save()
        painter.scale(1 / side, 1 / side)
        font = QtGui.QFont("Segoe UI")
        font.setBold(True)
        font.setPixelSize(max(1, round(size * side)))
        painter.setFont(font)
        painter.setPen(ink)
        bounds = QtCore.QRectF((x - 0.14) * side, (y - 0.055) * side, side * 0.28, side * 0.11)
        painter.drawText(bounds, QtCore.Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    painter.translate(rect.center())
    painter.scale(side, side)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    disc(_AIRBUS_EDGE_RADIUS, [(0, qcolor("#535b63")), (0.52, qcolor("#272d34")), (1, qcolor("#0d1015"))])

    radius = (_AIRBUS_SELECTOR_RADIUS if selector else _AIRBUS_EDGE_RADIUS) - 0.006
    disc(radius, [(0, color.lighter(154)), (0.45, color), (1, color.darker(195))])
    painter.save()
    painter.rotate(angle)
    if style.get("knob_ridges", True):
        painter.setPen(_pen(color.darker(195), 0.018))
        for index in range(24):
            theta = index * math.tau / 24
            radial = QtCore.QPointF(math.sin(theta), math.cos(theta))
            painter.drawLine(radial * (radius - 0.065), radial * (radius - 0.014))
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(letters)
    painter.drawRoundedRect(QtCore.QRectF(-0.012, -radius + 0.027, 0.024, 0.056), 0.008, 0.008)
    painter.restore()

    if selector:
        for x, (slot, label) in zip((-0.242, 0.242), selector):
            selected = slot == (position or selector[0][0])
            legend(label, x, -0.335, accent if selected else letters, 0.071)
            painter.setBrush(accent if selected else color)
            painter.drawEllipse(QtCore.QPointF(math.copysign(0.398, x), 0.09), 0.013, 0.013)

    painter.setBrush(qcolor("#1b2025"))
    painter.drawEllipse(center, _AIRBUS_CAP_RADIUS + 0.008, _AIRBUS_CAP_RADIUS + 0.008)
    cap_radius = _AIRBUS_CAP_RADIUS + (0.015 if pulled else -0.018 if pushed else 0)
    cap_color = color.lighter(145 if pulled else 85 if pushed else 110)
    if style.get("hardware_style") == "modern":
        bounds = QtCore.QRectF(-cap_radius, -cap_radius, cap_radius * 2, cap_radius * 2)
        path = QtGui.QPainterPath()
        path.addEllipse(bounds)
        _paint_brushed_surface(painter, path, bounds, cap_color.lighter(137))
    else:
        disc(cap_radius, [(0, cap_color.lighter(151)), (0.48, cap_color), (1, cap_color.darker(172))])
    painter.setPen(_pen("#ac191d22", 0.012))
    painter.drawLine(QtCore.QPointF(-cap_radius * 0.77, 0), QtCore.QPointF(cap_radius * 0.77, 0))
    legend("PUSH", 0, -0.083, accent if pushed else letters, 0.082)
    legend("PULL", 0, 0.084, accent if pulled else letters, 0.082)
    painter.restore()
    if style.get("show_label"):
        _draw_label(painter, item, rect.adjusted(0, rect.height() * 0.85, 0, 0))


def paint_boeing_knob(painter, item, value):
    style = item["style"]
    rect = widget_rect(item)
    side = min(rect.width(), rect.height())
    if side <= 0:
        return
    kind = item["type"]
    angle = value[0] if isinstance(value, tuple) and value else 0
    bank_selector = OUTER_ROTARY_SELECTORS.get(kind, ())
    color = qcolor(style.get("fill"), "#747b83")
    accent = qcolor(style.get("indicator"), "#ffbf70")
    legend = qcolor(style.get("font_color"), "#f4efe4")
    radius, ridges = {
        "boeing_course_knob": (0.395, 16),
        "boeing_speed_knob": (0.367, 20),
        "boeing_heading_knob": (0.296, 18),
        "boeing_altitude_knob": (0.402, 12),
    }[kind]

    def disc(size, colors):
        bounds = QtCore.QRectF(-size, -size, 2 * size, 2 * size)
        painter.setBrush(_hardware_gradient(bounds, colors))
        painter.drawEllipse(bounds)

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    painter.translate(rect.center())
    painter.scale(side, side)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    disc(_BOEING_KNOB_RADIUS, [(0, qcolor("#657079")), (0.42, qcolor("#3d444b")), (1, qcolor("#13181d"))])
    if bank_selector:
        selected = value[3] if isinstance(value, tuple) and len(value) == 4 else bank_selector[0][0]
        painter.save()
        painter.scale(1 / side, 1 / side)
        font = QtGui.QFont("Segoe UI")
        font.setPixelSize(max(1, round(side * 0.086)))
        font.setBold(True)
        painter.setFont(font)
        for stop, (slot, text) in zip(_BOEING_BANK_MARKINGS, bank_selector):
            theta = math.radians(stop)
            center = QtCore.QPointF(math.sin(theta), -math.cos(theta)) * (0.400 * side)
            bounds = QtCore.QRectF(0, 0, side * 0.20, side * 0.10)
            bounds.moveCenter(center)
            painter.setPen(accent if slot == selected else legend)
            painter.drawText(bounds, QtCore.Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    painter.rotate(angle)
    disc(radius + 0.018, [(0, qcolor("#333b42")), (1, qcolor("#0d1117"))])
    disc(radius, [(0, color.lighter(147)), (0.48, color), (1, color.darker(213))])
    if style.get("knob_ridges", True):
        for index in range(ridges):
            theta = math.tau * index / ridges
            radial = QtCore.QPointF(math.sin(theta), math.cos(theta))
            painter.setPen(_pen(color.darker(175), 0.023))
            painter.drawLine(radial * (radius * 0.71), radial * (radius * 0.98))
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
    face_radius = radius * 0.70
    if style.get("hardware_style") == "modern":
        face = QtCore.QRectF(-face_radius, -face_radius, 2 * face_radius, 2 * face_radius)
        path = QtGui.QPainterPath()
        path.addEllipse(face)
        _paint_brushed_surface(painter, path, face, color.lighter(140))
    else:
        disc(face_radius, [(0, color.lighter(160)), (0.52, color), (1, color.darker(158))])
    painter.setBrush(legend)
    painter.drawRoundedRect(QtCore.QRectF(-0.014, -radius + 0.035, 0.028, 0.093), 0.007, 0.007)
    painter.restore()
    if style.get("show_label"):
        _draw_label(painter, item, rect.adjusted(0, rect.height() * 0.82, 0, 0))


def paint_thumbwheel(painter, item, value):
    style = item["style"]
    bounds = widget_rect(item)
    rect = QtCore.QRectF(bounds)
    side = min(rect.width(), rect.height())
    if side <= 0:
        return
    angle, pressed = value if isinstance(value, tuple) and len(value) == 2 else (0, False)
    press_enabled = item["type"] == "thumbwheel" and style.get("thumbwheel_press")
    color = qcolor(style.get("fill"), "#333940")
    radius = side * 0.14
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    if style.get("orientation") == "horizontal":
        painter.translate(bounds.center())
        painter.rotate(90)
        rect = QtCore.QRectF(-bounds.height() / 2, -bounds.width() / 2, bounds.height(), bounds.width())
    _hardware_well(painter, rect, radius, style.get("hardware_style") == "modern")
    well = rect.adjusted(side * 0.12, side * 0.13, -side * 0.12, -side * 0.13)
    painter.setBrush(qcolor("#101419"))
    painter.drawRoundedRect(well, radius * 0.72, radius * 0.72)
    wheel = well.adjusted(side * 0.085, side * 0.06, -side * 0.085, -side * 0.06)
    painter.setBrush(_hardware_gradient(wheel, [(0, color.darker(185)), (0.42, color.lighter(160)),
                                                  (0.64, color), (1, color.darker(220))]))
    track = _rounded(wheel, radius * 0.55)
    painter.drawPath(track)
    if style.get("knob_ridges", True):
        painter.save()
        painter.setClipPath(track, QtCore.Qt.ClipOperation.IntersectClip)
        pitch = wheel.height() / 8
        phase = (angle / ROTARY_DETENT / 3) % 1
        for index in range(9):
            y = wheel.top() + (index - phase) * pitch
            painter.setPen(_pen(color.darker(225), side * 0.042))
            painter.drawLine(QtCore.QPointF(wheel.left(), y), QtCore.QPointF(wheel.right(), y))
            painter.setPen(_pen(color.lighter(175), side * 0.017))
            painter.drawLine(QtCore.QPointF(wheel.left(), y + side * 0.032), QtCore.QPointF(wheel.right(), y + side * 0.032))
        painter.restore()
    if press_enabled:
        pad_height = min(wheel.height() * 0.55, rect.height() * _THUMBWHEEL_PRESS_FRACTION * 2)
        pad = QtCore.QRectF(0, 0, wheel.width() * 0.77, pad_height)
        pad.moveCenter(wheel.center())
        painter.setBrush(qcolor("#101419"))
        painter.drawRoundedRect(pad.adjusted(-2, -2, 2, 2), radius * 0.42, radius * 0.42)
        face = pad.adjusted(1, 1, -1, -1) if pressed else pad
        painter.setBrush(_hardware_gradient(face, [
            (0, qcolor("#30343a" if pressed else "#555b63")), (1, qcolor("#16191d")),
        ]))
        painter.drawRoundedRect(face, radius * 0.32, radius * 0.32)
    painter.restore()
    if press_enabled and side >= 28:
        painter.save()
        painter.setOpacity(_opacity(style))
        font = QtGui.QFont("Segoe UI")
        font.setBold(True)
        font.setPixelSize(max(6, int(side * 0.13)))
        painter.setFont(font)
        painter.setPen(qcolor("#c5cbd0" if pressed else "#f4efe4"))
        painter.drawText(bounds, QtCore.Qt.AlignmentFlag.AlignCenter, "PUSH")
        painter.restore()
    _draw_label(painter, item, bounds.adjusted(0, bounds.height() * 0.81, 0, 0) if press_enabled else bounds)


def _selector_angles(count):
    return tuple(-135 + 270 * index / (count - 1) for index in range(count))


def paint_cockpit_knob(painter, item, value):
    style = item["style"]
    rect = widget_rect(item)
    side = min(rect.width(), rect.height())
    if side <= 0:
        return
    center = rect.center()
    selector = item["type"] in SELECTOR_KNOB_TYPES
    modern = style.get("hardware_style") == "modern"
    color = qcolor(style.get("fill"), "#666a70")
    pressed = False
    if selector:
        positions = switch_positions(item)
        angles = _selector_angles(len(positions))
        angle = angles[positions.index(value)] if value in positions else angles[0]
    else:
        angle, pressed = value if isinstance(value, tuple) and len(value) == 2 else (0, False)

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    painter.translate(center)
    painter.scale(side, side)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    outer_radius = 0.36 if selector else 0.46
    rim = QtCore.QRectF(-outer_radius, -outer_radius, 2 * outer_radius, 2 * outer_radius)
    rim_path = QtGui.QPainterPath()
    rim_path.addEllipse(rim)
    if modern:
        _paint_brushed_surface(painter, rim_path, rim, qcolor("#a0a7ad"))
    else:
        painter.setBrush(_hardware_gradient(rim, [(0, qcolor("#59636b")), (0.55, qcolor("#292f35")), (1, qcolor("#151a20"))]))
        painter.drawEllipse(rim)
    painter.setBrush(qcolor("#101419"))
    painter.drawEllipse(QtCore.QPointF(), outer_radius - 0.025, outer_radius - 0.025)
    if selector:
        font = QtGui.QFont()
        font.setPixelSize(max(1, round(side * 0.073)))
        painter.save()
        painter.scale(1 / side, 1 / side)
        painter.setFont(font)
        for stop, label in zip(angles, selector_labels(style, item["type"])):
            if item["type"] == "efis_range_knob" and stop == angle:
                painter.setPen(qcolor("#ffbf70"))
            else:
                painter.setPen(qcolor(style.get("font_color"), "#f3f0e8"))
            theta = math.radians(stop)
            p = QtCore.QPointF(side * 0.435 * math.sin(theta), -side * 0.435 * math.cos(theta))
            width = max(side * 0.15, side * 0.66 / len(angles))
            text = painter.fontMetrics().elidedText(label, QtCore.Qt.TextElideMode.ElideRight, int(width))
            painter.drawText(QtCore.QRectF(p.x() - width / 2, p.y() - side * 0.055, width, side * 0.11),
                             QtCore.Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()
    painter.rotate(0 if item.get("_svg_neutral") else angle)
    radius = 0.28 if selector else 0.36 if not pressed else 0.324
    face = QtCore.QRectF(-radius, -radius, radius * 2, radius * 2)
    painter.setBrush(color.darker(185))
    painter.drawEllipse(face)
    if not selector and style.get("knob_ridges", True):
        painter.setPen(_pen(color.lighter(142), 0.014))
        for index in range(24):
            theta = index * math.tau / 24
            unit = QtCore.QPointF(math.sin(theta), math.cos(theta))
            painter.drawLine(unit * (radius * 0.81), unit * (radius * 0.98))
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        face.adjust(radius * 0.20, radius * 0.20, -radius * 0.20, -radius * 0.20)
    cap = QtGui.QPainterPath()
    cap.addEllipse(face)
    if modern:
        aluminum = color.lighter(142) if color.lightness() < 85 else color.lighter(182)
        _paint_brushed_surface(painter, cap, face, aluminum.darker(130) if pressed else aluminum)
    else:
        painter.setBrush(_hardware_gradient(face, [
            (0, color.lighter(125) if pressed else color.lighter(162)),
            (0.52, color), (1, color.darker(170)),
        ]))
        painter.drawEllipse(face)
    if selector:
        grip = QtCore.QRectF(-0.10, -0.26, 0.20, 0.45)
        painter.setBrush(_hardware_gradient(grip, [(0, color.lighter(190)), (0.5, color.lighter(126)), (1, color.darker(160))]))
        painter.drawRoundedRect(grip, 0.038, 0.038)
    painter.setBrush(qcolor("#f2eee1"))
    painter.drawRoundedRect(QtCore.QRectF(-0.018, -radius * 0.83, 0.036, 0.12), 0.012, 0.012)
    painter.restore()
    if style.get("show_label"):
        _draw_label(painter, item, rect.adjusted(0, rect.height() * 0.76, 0, 0))


def paint_recessed_panel_screw(painter, point, pocket_radius, stripe_angle, *, cross=False):
    collar_radius = pocket_radius * 0.58
    collar = QtCore.QRectF(point.x() - collar_radius, point.y() - collar_radius,
                          collar_radius * 2, collar_radius * 2)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(_hardware_gradient(collar, [
        (0, qcolor("#b0b9be")), (0.32, qcolor("#77838c")), (1, qcolor("#323c44")),
    ]))
    painter.drawEllipse(collar)
    wall = collar.adjusted(collar_radius * 0.13, collar_radius * 0.13,
                           -collar_radius * 0.13, -collar_radius * 0.13)
    painter.setBrush(_hardware_gradient(wall, [
        (0, qcolor("#10161b")), (0.55, qcolor("#303b43")), (1, qcolor("#7a868e")),
    ]))
    painter.drawEllipse(wall)
    head_radius = collar_radius * 0.66
    painter.setBrush(qcolor("#a0a8ab"))
    painter.drawEllipse(point, head_radius, head_radius)
    painter.save()
    painter.translate(point)
    painter.rotate(stripe_angle)
    painter.setPen(_pen("#454d53", head_radius * 0.27))
    painter.drawLine(QtCore.QPointF(-head_radius * 0.70, 0), QtCore.QPointF(head_radius * 0.70, 0))
    if cross:
        painter.drawLine(QtCore.QPointF(0, -head_radius * 0.70), QtCore.QPointF(0, head_radius * 0.70))
    painter.restore()


def paint_cockpit_panel(painter, item, _value):
    style = item["style"]
    rect = widget_rect(item)
    side = min(rect.width(), rect.height())
    if side <= 0:
        return
    step = min(9, side * 0.06)
    radius = min(side / 4, _corner_radius(style, 8))
    color = qcolor(style.get("fill"), "#363f47")
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setOpacity(_opacity(style))
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(color.darker(220))
    painter.drawRoundedRect(rect, radius, radius)
    face = rect.adjusted(step * 0.4, step * 0.34, -step * 0.85, -step * 1.1)
    face_path = _rounded(face, radius)
    if style.get("panel_screw_style") == "flush":
        _paint_machined_panel(painter, item, face, face_path, color)
        painter.restore()
        return
    recessed = style.get("panel_screw_style") == "recessed"
    if recessed:
        pocket_radius = min(34, side * 0.16)
        inset = pocket_radius * 0.64
        centers = face.adjusted(inset, inset, -inset, -inset)
        corners = (centers.topLeft(), centers.topRight(), centers.bottomRight(), centers.bottomLeft())
        painter.save()
        painter.setClipPath(_rounded(rect, radius), QtCore.Qt.ClipOperation.IntersectClip)
        for index, point in enumerate(corners):
            pocket = QtGui.QPainterPath()
            pocket.addEllipse(point, pocket_radius, pocket_radius)
            face_path = face_path.subtracted(pocket)
            painter.setBrush(_hardware_gradient(pocket.boundingRect(), [
                (0, color.darker(315)), (0.64, color.darker(225)), (1, color.lighter(108)),
            ]))
            painter.drawPath(pocket)
            if style.get("panel_screws", True):
                paint_recessed_panel_screw(painter, point, pocket_radius, 18 + index * 27)
        painter.restore()
    if style.get("hardware_style") == "modern":
        _paint_brushed_surface(painter, face_path, face, color)
    else:
        painter.setBrush(_hardware_gradient(face, [(0, color.lighter(145)), (0.10, color), (1, color.darker(116))]))
        painter.drawPath(face_path)
    if not recessed and style.get("panel_screws", True):
        margin = max(step * 1.6, min(18, side * 0.1))
        fasteners = face.adjusted(margin, margin, -margin, -margin)
        screw_r = min(7.5, side * 0.042)
        for index, point in enumerate((fasteners.topLeft(), fasteners.topRight(), fasteners.bottomRight(), fasteners.bottomLeft())):
            screw = QtCore.QRectF(point.x() - screw_r, point.y() - screw_r, screw_r * 2, screw_r * 2)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(qcolor("#11171d"))
            painter.drawEllipse(point, screw_r * 1.17, screw_r * 1.17)
            painter.setBrush(_hardware_gradient(screw, [(0, qcolor("#dee0dd")), (0.4, qcolor("#858b8e")), (1, qcolor("#393f45"))]))
            painter.drawEllipse(screw)
            painter.save()
            painter.translate(point)
            painter.rotate(25 + index * 27)
            painter.setPen(_pen("#272d33", screw_r * 0.29))
            painter.drawLine(QtCore.QPointF(-screw_r * 0.64, 0), QtCore.QPointF(screw_r * 0.64, 0))
            painter.restore()
    _draw_label(painter, item, face)
    painter.restore()


def _paint_machined_panel(painter, item, face, face_path, color):
    style = item["style"]
    if style.get("hardware_style") == "modern":
        _paint_brushed_surface(painter, face_path, face, color)
    else:
        painter.setBrush(_hardware_gradient(face, [(0, color.lighter(139)), (.15, color), (1, color.darker(126))]))
        painter.drawPath(face_path)
    painter.save()
    painter.setClipPath(face_path)
    edge = min(face.width(), face.height())
    fastener = min(14, edge * .066)
    centers = face.adjusted(fastener * 1.42, fastener * 1.36, -fastener * 1.42, -fastener * 1.36)
    if style.get("panel_screws", True):
        for index, point in enumerate((centers.topLeft(), centers.topRight(), centers.bottomRight(), centers.bottomLeft())):
            paint_recessed_panel_screw(painter, point, fastener * 1.45, 44 + index * 31, cross=True)

    if style.get("panel_mount_holes") or style.get("panel_mount_caps"):
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        for side in (-1, 1):
            x = face.left() + edge * .14 if side < 0 else face.right() - edge * .14
            cap_x = face.left() + face.width() * .27 if side < 0 else face.right() - face.width() * .27
            for level in (.27, .73):
                center = QtCore.QPointF(x, face.top() + face.height() * level)
                if style.get("panel_mount_holes"):
                    hole = QtCore.QRectF(0, 0, fastener * 2, fastener * 2)
                    hole.moveCenter(center)
                    painter.setBrush(_hardware_gradient(hole, [
                        (0, qcolor("#5b5a55")), (.34, qcolor("#242422")), (.72, qcolor("#a7a39a")), (1, qcolor("#5a574e")),
                    ]))
                    painter.drawEllipse(hole)
                    painter.setBrush(qcolor("#090909"))
                    painter.drawEllipse(hole.adjusted(fastener * .29, fastener * .34, -fastener * .29, -fastener * .20))
                if style.get("panel_mount_caps"):
                    cap = QtCore.QRectF(0, 0, fastener * 1.38, fastener * 1.38)
                    cap_level = .13 if level < .5 else .87
                    cap.moveCenter(QtCore.QPointF(cap_x, face.top() + face.height() * cap_level))
                    painter.setBrush(_hardware_gradient(cap, [(0, qcolor("#bcb9af")), (.55, qcolor("#797975")), (1, qcolor("#545453"))]))
                    painter.drawEllipse(cap)

    aperture = style.get("panel_aperture")
    if isinstance(aperture, (list, tuple)) and len(aperture) == 4:
        if all(type(value) in (float, int) and math.isfinite(value) and 0 <= value <= 1 for value in aperture):
            x, y, w, h = aperture
            rect = widget_rect(item)
            opening = QtCore.QRectF(rect.x() + rect.width() * x, rect.y() + rect.height() * y, rect.width() * w, rect.height() * h)
            rim = min(5, edge * .03)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(_hardware_gradient(opening, [(0, qcolor("#11100e")), (.5, qcolor("#3b3831")), (1, qcolor("#898478"))]))
            painter.drawRoundedRect(opening.adjusted(-rim, -rim, rim, rim), rim, rim)
            painter.setBrush(qcolor("#191713"))
            painter.drawRect(opening)
    _draw_label(painter, item, face)
    painter.restore()


def paint_toggle(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Two-position switch: track with solid circle/square knob (left/off, right/on)."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    on = value == "on" or (value not in ("off", "on", None, "") and _pressed(value))
    vertical = str(style.get("orientation") or "horizontal").casefold() == "vertical"
    painter.save()
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
    painter.setOpacity(_opacity(style))

    if item.get("_svg_thumb"):
        painter.setOpacity(0)
    track_fill = style.get("fill_on") if on else style.get("fill")
    border = style.get("border_on") if on else style.get("border")
    border_w = _border_w(style, 2.0)

    # Edge-to-edge like button / switch family (stroke centered on bounds).
    if rect.width() < 4 or rect.height() < 4:
        painter.restore()
        return
    max_r = min(rect.width(), rect.height()) * 0.5
    radius = min(max_r, _corner_radius(style, max_r))
    set_fill_and_outline(
        painter,
        track_fill,
        border,
        border_w,
        "#1a2230",
        default_border="#3a4a62",
        rect=rect,
    )
    if radius > 0:
        painter.drawRoundedRect(rect, radius, radius)
    else:
        painter.drawRect(rect)

    inset = max(2.0, border_w + 1.0)
    inner = rect.adjusted(inset, inset, -inset, -inset)
    kn = max(4.0, min(inner.width(), inner.height()))
    margin = max(0.0, (min(inner.width(), inner.height()) - kn) * 0.5)
    if vertical:
        cx = inner.center().x()
        cy = (inner.bottom() - margin - kn * 0.5) if on else (inner.top() + margin + kn * 0.5)
    else:
        cy = inner.center().y()
        cx = (inner.right() - margin - kn * 0.5) if on else (inner.left() + margin + kn * 0.5)

    # Solid knob — no bloom/glint. Temporarily size the shared indicator helper.
    knob_style = dict(style)
    knob_style.setdefault("indicator", "#e8eaed")
    knob_style["indicator_size"] = kn
    knob_style["show_dot_shadow"] = False
    if item.get("_svg_thumb"):
        painter.setOpacity(_opacity(style))
    if not item.get("_svg_track"):
        _indicator(painter, QtCore.QPointF(cx, cy), knob_style, glow=False)

    if style.get("show_label", False):
        _draw_label(painter, item, rect)
    painter.restore()


def _axis_label_spread(style: dict[str, Any]) -> float:
    try:
        value = style.get("axis_label_spread")
        if value is None:
            return 1.0
        return max(0.0, min(100.0, float(value))) / 100.0
    except TypeError, ValueError:
        return 1.0


def _draw_axis_label_at(
    painter: QtGui.QPainter,
    text: str,
    x: float,
    y: float,
    font: QtGui.QFont,
    style: dict[str, Any],
    item: dict[str, Any] | None = None,
):
    if not text:
        return
    block_w, block_h, _widths = _multiline_text_size(font, text)
    rect = QtCore.QRectF(x - block_w / 2.0, y - block_h / 2.0, max(1.0, block_w), max(1.0, block_h))
    _draw_text_ex(
        painter,
        text,
        rect,
        font,
        style.get("axis_label_font_color") or style.get("font_color"),
        style,
        prefix="axis_label_",
    )


def _draw_axis_labels(painter: QtGui.QPainter, item: dict[str, Any], rect: QtCore.QRectF, ends: str | None = "all"):
    style = item.get("style") or {}
    if not style.get("show_axis_labels", True):
        return
    painter.save()
    font = _axis_label_font(style, item)
    spread = _axis_label_spread(style)
    edge_pad = max(0.0, _border_w(style)) * 0.5 + 4.0
    cx = rect.center().x()
    cy = rect.center().y()
    ns = ends in (None, "all", "ns")
    ew = ends in (None, "all", "ew")

    def _reach(text: str, vertical: bool) -> float:
        block_w, block_h, _ = _multiline_text_size(font, text or "X")
        half = (block_h if vertical else block_w) / 2.0
        span = (rect.height() if vertical else rect.width()) / 2.0
        return max(0.0, span - edge_pad - half)

    if ns:
        north = style.get("axis_label_n") or ""
        south = style.get("axis_label_s") or ""
        _draw_axis_label_at(painter, north, cx, cy - spread * _reach(north, True), font, style, item)
        _draw_axis_label_at(painter, south, cx, cy + spread * _reach(south, True), font, style, item)
    if ew:
        east = style.get("axis_label_e") or ""
        west = style.get("axis_label_w") or ""
        _draw_axis_label_at(painter, west, cx - spread * _reach(west, False), cy, font, style, item)
        _draw_axis_label_at(painter, east, cx + spread * _reach(east, False), cy, font, style, item)
    painter.restore()


def _indicator(painter: QtGui.QPainter, center: QtCore.QPointF, style: dict[str, Any], glow=None):
    size = float(style.get("indicator_size") or 12)
    color = qcolor(style.get("indicator"), "#ff5a3c")
    shape = (style.get("indicator_shape") or "circle").casefold()
    if glow is None:
        glow = bool(style.get("show_dot_shadow", True))
    painter.setPen(QtCore.Qt.NoPen)
    if glow:
        glow_color = QtGui.QColor(color)
        glow_color.setAlpha(80)
        painter.setBrush(glow_color)
        extra = size * 0.45
        if shape == "square":
            painter.drawRect(
                QtCore.QRectF(
                    center.x() - size / 2 - extra / 2, center.y() - size / 2 - extra / 2, size + extra, size + extra
                )
            )
        else:
            painter.drawEllipse(center, size * 0.95, size * 0.95)
    painter.setBrush(color)
    if shape == "square":
        painter.drawRect(QtCore.QRectF(center.x() - size / 2, center.y() - size / 2, size, size))
    else:
        painter.drawEllipse(center, size / 2, size / 2)


def _draw_dot_crosshair(
    painter: QtGui.QPainter, bounds: QtCore.QRectF, cx: float, cy: float, style: dict[str, Any], circular: bool = False
):
    """Horizontal/vertical lines through the moving dot, in the dot color."""
    if not style.get("show_dot_crosshair"):
        return
    painter.setPen(_pen(style.get("indicator"), style.get("grid_width") or 1.0))
    if circular:
        origin = bounds.center()
        radius = min(bounds.width(), bounds.height()) / 2.0
        dx2 = radius * radius - (cy - origin.y()) ** 2
        dy2 = radius * radius - (cx - origin.x()) ** 2
        if dx2 > 0.5:
            dx = math.sqrt(dx2)
            painter.drawLine(QtCore.QPointF(origin.x() - dx, cy), QtCore.QPointF(origin.x() + dx, cy))
        if dy2 > 0.5:
            dy = math.sqrt(dy2)
            painter.drawLine(QtCore.QPointF(cx, origin.y() - dy), QtCore.QPointF(cx, origin.y() + dy))
        return
    painter.drawLine(QtCore.QPointF(bounds.left(), cy), QtCore.QPointF(bounds.right(), cy))
    painter.drawLine(QtCore.QPointF(cx, bounds.top()), QtCore.QPointF(cx, bounds.bottom()))


def _angle_step(style: dict[str, Any]) -> int:
    try:
        step = int(style.get("angle_step") or 0)
    except TypeError, ValueError:
        return 0
    return step if step in (15, 30, 45) else 0


def _draw_angle_lines(painter: QtGui.QPainter, center: QtCore.QPointF, radius: float, style: dict[str, Any]):
    step = _angle_step(style)
    if not step:
        return
    painter.setPen(_pen(style.get("grid"), style.get("grid_width") or 1))
    for deg in range(0, 360, step):
        angle = math.radians(deg)
        painter.drawLine(
            center, QtCore.QPointF(center.x() + math.cos(angle) * radius, center.y() + math.sin(angle) * radius)
        )


def _caption(painter: QtGui.QPainter, item: dict[str, Any], rect: QtCore.QRectF, vertical: bool):
    if not (item.get("style") or {}).get("show_label", True) or not item.get("label"):
        return
    if vertical:
        _draw_label(painter, item, QtCore.QRectF(rect.x(), rect.bottom() + 2, rect.width(), 18))
    else:
        _draw_label(painter, item, QtCore.QRectF(rect.x(), rect.y() - 18, rect.width(), 16))


def paint_axis_bar(painter: QtGui.QPainter, item: dict[str, Any], value):
    """1D pad: track + moving dot, horizontal or vertical."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    axis = _deadzone(_axis(value), style)
    if style.get("invert_display"):
        axis = -axis
    vertical = (style.get("orientation") or "vertical").casefold() != "horizontal"
    radius = _corner_radius(style, 6.0)
    painter.save()
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
    painter.setOpacity(_opacity(style))
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121826", rect=rect))
    if radius > 0:
        painter.drawPath(_rounded(rect, radius))
    else:
        painter.drawRect(rect)
    inner = _clip_rounded(painter, rect, style, radius)
    if style.get("show_grid", True):

        def _bar_grid(target: QtGui.QPainter):
            target.setPen(_pen(style.get("grid"), style.get("grid_width") or 1))
            if vertical:
                for i in range(1, 4):
                    t = i / 4.0
                    y = inner.top() + inner.height() * t
                    target.drawLine(QtCore.QPointF(inner.left(), y), QtCore.QPointF(inner.right(), y))
            else:
                for i in range(1, 4):
                    t = i / 4.0
                    x = inner.left() + inner.width() * t
                    target.drawLine(QtCore.QPointF(x, inner.top()), QtCore.QPointF(x, inner.bottom()))

        _with_grid_fade(painter, inner, style, False, _bar_grid)
    if style.get("show_center_line", True):
        painter.setPen(_pen(style.get("crosshair"), 1.2))
        if vertical:
            painter.drawLine(
                QtCore.QPointF(inner.center().x(), inner.top()), QtCore.QPointF(inner.center().x(), inner.bottom())
            )
        else:
            painter.drawLine(
                QtCore.QPointF(inner.left(), inner.center().y()), QtCore.QPointF(inner.right(), inner.center().y())
            )
    if vertical:
        t = (axis + 1.0) / 2.0
        cx = inner.center().x()
        cy = inner.bottom() - t * inner.height()
    else:
        t = (axis + 1.0) / 2.0
        cx = inner.left() + t * inner.width()
        cy = inner.center().y()
    _draw_dot_crosshair(painter, inner, cx, cy, style)
    _indicator(painter, QtCore.QPointF(cx, cy), style)
    painter.setClipping(False)
    _draw_axis_labels(painter, item, rect, ends="ns" if vertical else "ew")
    _caption(painter, item, rect, vertical)
    painter.restore()


def paint_axis_radio(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Stepped 1D selector (Touch OSC Radio)."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    axis = _deadzone(_axis(value), style)
    if style.get("invert_display"):
        axis = -axis
    steps = max(2, int(style.get("radio_steps") or 5))
    idx = int(round((axis + 1.0) / 2.0 * (steps - 1)))
    idx = max(0, min(steps - 1, idx))
    vertical = (style.get("orientation") or "horizontal").casefold() == "vertical"
    painter.save()
    painter.setOpacity(_opacity(style))
    gap = 3.0
    if vertical:
        cell_h = (rect.height() - gap * (steps - 1)) / steps
        for i in range(steps):
            cell = QtCore.QRectF(rect.x(), rect.y() + i * (cell_h + gap), rect.width(), cell_h)
            on = i == (steps - 1 - idx)
            painter.setPen(_pen(style.get("border_on") if on else style.get("border"), _border_w(style, 1.5)))
            painter.setBrush(fill_brush(style.get("fill_on") if on else style.get("fill"), "#121826", rect=cell))
            painter.drawRoundedRect(cell, 3, 3)
    else:
        cell_w = (rect.width() - gap * (steps - 1)) / steps
        for i in range(steps):
            cell = QtCore.QRectF(rect.x() + i * (cell_w + gap), rect.y(), cell_w, rect.height())
            on = i == idx
            painter.setPen(_pen(style.get("border_on") if on else style.get("border"), _border_w(style, 1.5)))
            painter.setBrush(fill_brush(style.get("fill_on") if on else style.get("fill"), "#121826", rect=cell))
            painter.drawRoundedRect(cell, 3, 3)
    _caption(painter, item, rect, vertical)
    painter.restore()


def paint_axis_fader(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Touch OSC fader: ladder track, value fill up to the thumb, sliding thumb."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    axis = _deadzone(_axis(value), style)
    if style.get("invert_display"):
        axis = -axis
    vertical = (style.get("orientation") or "vertical").casefold() != "horizontal"
    steps = max(3, int(style.get("radio_steps") or 8))
    painter.save()
    painter.setOpacity(_opacity(style))
    radius = float(style.get("corner_radius") or 4)
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill") or style.get("track"), "#121826", rect=rect))
    painter.drawRoundedRect(rect, radius, radius)
    inner = rect.adjusted(3, 3, -3, -3)
    t = (axis + 1.0) / 2.0
    painter.setClipPath(_rounded(rect, radius))
    if vertical:
        thumb_h = max(8.0, float(style.get("indicator_size") or 0) or (inner.height() / steps))
        thumb_h = min(thumb_h, inner.height() * 0.45)
        travel = max(0.0, inner.height() - thumb_h)
        y = inner.bottom() - thumb_h - t * travel
        thumb = QtCore.QRectF(inner.x(), y, inner.width(), thumb_h)
        fill_h = max(0.0, inner.bottom() - thumb.bottom())
        filled = QtCore.QRectF(inner.x(), thumb.bottom(), inner.width(), fill_h)
    else:
        thumb_w = max(8.0, float(style.get("indicator_size") or 0) or (inner.width() / steps))
        thumb_w = min(thumb_w, inner.width() * 0.45)
        travel = max(0.0, inner.width() - thumb_w)
        x = inner.left() + t * travel
        thumb = QtCore.QRectF(x, inner.y(), thumb_w, inner.height())
        filled = QtCore.QRectF(inner.x(), inner.y(), max(0.0, thumb.left() - inner.left()), inner.height())
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(fill_brush(style.get("fill_bar"), "#ff6b35", rect=filled))
    painter.drawRect(filled)
    painter.setPen(_pen(style.get("grid"), style.get("grid_width") or 1.2))
    if vertical:
        for i in range(1, steps):
            gy = inner.top() + inner.height() * (i / steps)
            painter.drawLine(QtCore.QPointF(inner.left(), gy), QtCore.QPointF(inner.right(), gy))
    else:
        for i in range(1, steps):
            gx = inner.left() + inner.width() * (i / steps)
            painter.drawLine(QtCore.QPointF(gx, inner.top()), QtCore.QPointF(gx, inner.bottom()))
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(fill_brush(style.get("fill_on") or style.get("indicator"), "#ff5a3c", rect=thumb))
    painter.drawRect(thumb)
    painter.setClipping(False)
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.drawRoundedRect(rect, radius, radius)
    _caption(painter, item, rect, vertical)
    painter.restore()


def paint_axis_radial(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Touch OSC radial: 270° arc with ticks and value fill."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    axis = _deadzone(_axis(value), style)
    if style.get("invert_display"):
        axis = -axis
    painter.save()
    painter.setOpacity(_opacity(style))
    side = min(rect.width(), rect.height())
    circle = QtCore.QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side)
    track = circle.adjusted(12, 12, -12, -12)
    width = max(8.0, float(style.get("needle_width") or 14))
    start = 225 * 16
    span = -270 * 16
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.setPen(_pen(style.get("track") or style.get("fill"), width))
    painter.drawArc(track, start, span)
    filled = int(-270 * ((axis + 1) / 2) * 16)
    painter.setPen(_pen(style.get("fill_bar") or style.get("indicator"), width))
    painter.drawArc(track, start, filled)
    border_w = _border_w(style)
    if border_w > 0:
        cx_track, cy_track = track.center().x(), track.center().y()
        track_r = min(track.width(), track.height()) / 2.0
        outer_r = track_r + width / 2.0
        inner_r_track = max(1.0, track_r - width / 2.0)
        painter.setPen(_pen(style.get("border"), border_w))
        painter.drawArc(QtCore.QRectF(cx_track - outer_r, cy_track - outer_r, outer_r * 2, outer_r * 2), start, span)
        painter.drawArc(
            QtCore.QRectF(cx_track - inner_r_track, cy_track - inner_r_track, inner_r_track * 2, inner_r_track * 2),
            start,
            span,
        )
        for deg in (225.0, -45.0):
            rad = math.radians(deg)
            c, s = math.cos(rad), math.sin(rad)
            painter.drawLine(
                QtCore.QPointF(cx_track + c * inner_r_track, cy_track - s * inner_r_track),
                QtCore.QPointF(cx_track + c * outer_r, cy_track - s * outer_r),
            )
    ticks = max(2, int(style.get("radio_steps") or 11))
    painter.setPen(_pen(style.get("grid") or style.get("border"), 1.5))
    cx, cy = circle.center().x(), circle.center().y()
    outer = side / 2 - 2
    inner_r = side / 2 - width - 10
    for i in range(ticks):
        t = i / (ticks - 1)
        angle = math.radians(225 - 270 * t)
        painter.drawLine(
            QtCore.QPointF(cx + math.cos(angle) * inner_r, cy - math.sin(angle) * inner_r),
            QtCore.QPointF(cx + math.cos(angle) * outer, cy - math.sin(angle) * outer),
        )
    _draw_label(painter, item, rect)
    painter.restore()


def _donut_slice(
    cx: float, cy: float, inner_r: float, outer_r: float, start_deg: float, span_deg: float
) -> QtGui.QPainterPath:
    path = QtGui.QPainterPath()
    outer = QtCore.QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2)
    inner = QtCore.QRectF(cx - inner_r, cy - inner_r, inner_r * 2, inner_r * 2)
    path.arcMoveTo(outer, start_deg)
    path.arcTo(outer, start_deg, span_deg)
    path.arcTo(inner, start_deg + span_deg, -span_deg)
    path.closeSubpath()
    return path


def paint_axis_encoder(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Touch OSC encoder: full donut with ticks and one moving highlighted wedge."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    axis = _deadzone(_axis(value), style)
    if style.get("invert_display"):
        axis = -axis
    ticks = max(4, int(style.get("radio_steps") or 16))
    idx = int(round((axis + 1.0) / 2.0 * (ticks - 1)))
    idx = max(0, min(ticks - 1, idx))
    painter.save()
    painter.setOpacity(_opacity(style))
    side = min(rect.width(), rect.height())
    cx, cy = rect.center().x(), rect.center().y()
    outer_r = side / 2 - 2
    ring_w = float(style.get("needle_width") or 0)
    if ring_w >= 8:
        inner_r = max(outer_r * 0.22, outer_r - ring_w)
    else:
        inner_r = outer_r * 0.48
    span = 360.0 / ticks
    dim = qcolor(style.get("fill") or style.get("track"), "#121826")
    lit = qcolor(style.get("fill_on") or style.get("indicator") or style.get("fill_bar"), "#ff5a3c")
    painter.setPen(QtCore.Qt.NoPen)
    for i in range(ticks):
        painter.setBrush(lit if i == idx else dim)
        # Qt 0° = 3 o'clock, positive CCW; start at 12 o'clock and walk clockwise.
        start = 90.0 - i * span
        painter.drawPath(_donut_slice(cx, cy, inner_r, outer_r, start, -span))
    painter.setPen(_pen(style.get("grid") or style.get("border"), style.get("grid_width") or 1.2))
    inset = 1.0
    for i in range(ticks):
        rad = math.radians(90.0 - i * span)
        c, s = math.cos(rad), math.sin(rad)
        painter.drawLine(
            QtCore.QPointF(cx + c * (inner_r + inset), cy - s * (inner_r + inset)),
            QtCore.QPointF(cx + c * (outer_r - inset), cy - s * (outer_r - inset)),
        )
    border_w = _border_w(style)
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.setPen(_pen(style.get("border"), border_w))
    painter.drawEllipse(QtCore.QPointF(cx, cy), outer_r, outer_r)
    painter.drawEllipse(QtCore.QPointF(cx, cy), inner_r, inner_r)
    _draw_label(painter, item, rect)
    painter.restore()


def _paddle_deg(value, fallback: float) -> float:
    try:
        return float(value)
    except TypeError, ValueError:
        return float(fallback)


def _paddle_axis_t(value, style: dict) -> float:
    """Map axis [-1, 1] to travel 0..1 (start→end)."""
    axis = _deadzone(_axis(value), style)
    if style.get("invert_display"):
        axis = -axis
    return max(0.0, min(1.0, (axis + 1.0) / 2.0))


def _paddle_angle_at(start_deg: float, end_deg: float, t: float, direction: str) -> float:
    """Clockwise-positive degrees from tip-up (0°). Interpolate start→end along CW or CCW."""
    start = start_deg % 360.0
    end = end_deg % 360.0
    t = max(0.0, min(1.0, float(t)))
    if normalize_paddle_direction(direction) == "ccw":
        span = (start - end) % 360.0
        return (start - span * t) % 360.0
    span = (end - start) % 360.0
    return (start + span * t) % 360.0


def _paddle_progress_along_arc(angle_deg: float, start_deg: float, end_deg: float, direction: str) -> float:
    """How far along the configured arc [0,1] a clock angle sits (clamped)."""
    start = start_deg % 360.0
    end = end_deg % 360.0
    ang = angle_deg % 360.0
    if normalize_paddle_direction(direction) == "ccw":
        span = (start - end) % 360.0
        if span < 1e-6:
            return 0.0
        along = (start - ang) % 360.0
    else:
        span = (end - start) % 360.0
        if span < 1e-6:
            return 0.0
        along = (ang - start) % 360.0
    if along > span:
        # Snap to nearer endpoint
        return 0.0 if along - span > (360.0 - along) else 1.0
    return along / span


_PADDLE_ASSET = os.path.join(os.path.dirname(__file__), "assets", "paddle.png")
_PADDLE_PM_CACHE: dict[str, QtGui.QPixmap] = {}
_PADDLE_TINT_CACHE: dict[tuple, QtGui.QPixmap] = {}


def _paddle_body_path(length: float) -> QtGui.QPainterPath:
    """Fallback vector paddle if the bundled asset is missing."""
    L = max(28.0, float(length))
    hub_r = L * 0.26

    arm = QtGui.QPainterPath()
    arm.moveTo(QtCore.QPointF(-hub_r * 0.35, -hub_r * 0.78))
    arm.cubicTo(
        QtCore.QPointF(-L * 0.18, -L * 0.42),
        QtCore.QPointF(-L * 0.12, -L * 0.72),
        QtCore.QPointF(L * 0.02, -L * 0.93),
    )
    arm.cubicTo(
        QtCore.QPointF(L * 0.08, -L * 1.00),
        QtCore.QPointF(L * 0.18, -L * 0.99),
        QtCore.QPointF(L * 0.22, -L * 0.92),
    )
    tip = QtCore.QPointF(L * 0.22, -L * 0.92)
    c1 = QtCore.QPointF(L * 0.48, -L * 0.70)
    c2 = QtCore.QPointF(L * 0.46, -L * 0.22)
    end = QtCore.QPointF(hub_r * 0.72, -hub_r * 0.55)
    serrations = 10
    prev = tip
    for i in range(1, serrations + 1):
        u = i / serrations
        u1 = 1.0 - u
        pt = QtCore.QPointF(
            u1**3 * tip.x() + 3 * u1**2 * u * c1.x() + 3 * u1 * u**2 * c2.x() + u**3 * end.x(),
            u1**3 * tip.y() + 3 * u1**2 * u * c1.y() + 3 * u1 * u**2 * c2.y() + u**3 * end.y(),
        )
        if 0 < i < serrations and i % 2 == 1 and u < 0.85:
            dx = pt.x() - prev.x()
            dy = pt.y() - prev.y()
            mag = math.hypot(dx, dy) or 1.0
            nx, ny = dy / mag, -dx / mag
            depth = L * (0.034 if u < 0.55 else 0.022)
            pt = QtCore.QPointF(pt.x() + nx * depth, pt.y() + ny * depth)
        arm.lineTo(pt)
        prev = pt
    arm.lineTo(QtCore.QPointF(hub_r * 0.15, -hub_r * 0.85))
    arm.closeSubpath()
    hub = QtGui.QPainterPath()
    hub.addEllipse(QtCore.QPointF(0.0, 0.0), hub_r, hub_r)
    return hub.united(arm)


def _paddle_pixmap(style: dict) -> QtGui.QPixmap | None:
    raw = str(style.get("paddle_image") or "").strip()
    path = raw or (_PADDLE_ASSET if os.path.isfile(_PADDLE_ASSET) else "")
    if not path:
        return None
    cached = _PADDLE_PM_CACHE.get(path)
    if cached is not None and not cached.isNull():
        return cached
    from .images import pixmap_from_image_path

    pm = pixmap_from_image_path(path, max_edge=1024)
    if pm.isNull():
        if raw:
            _report_unavailable_image(raw)
        return None
    _PADDLE_PM_CACHE[path] = pm
    return pm


def _tint_paddle_pixmap(pm: QtGui.QPixmap, body: QtGui.QColor, size: int) -> QtGui.QPixmap:
    """Scale + colorize a white/alpha paddle silhouette (cached)."""
    key = (id(pm), body.rgba(), int(size))
    hit = _PADDLE_TINT_CACHE.get(key)
    if hit is not None and not hit.isNull():
        return hit
    scaled = pm.scaled(int(size), int(size), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
    out = QtGui.QPixmap(scaled.size())
    out.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(out)
    painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
    painter.drawPixmap(0, 0, scaled)
    painter.setCompositionMode(QtGui.QPainter.CompositionMode_SourceIn)
    painter.fillRect(out.rect(), body)
    painter.end()
    if len(_PADDLE_TINT_CACHE) > 64:
        _PADDLE_TINT_CACHE.clear()
    _PADDLE_TINT_CACHE[key] = out
    return out


def paint_axis_paddle(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Single-axis paddle: rotates from start° to end° (CW or CCW); off at start, on when moved."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    t = _paddle_axis_t(value, style)
    start_deg = _paddle_deg(style.get("paddle_start_deg"), 0.0)
    end_deg = _paddle_deg(style.get("paddle_end_deg"), 70.0)
    direction = normalize_paddle_direction(style.get("paddle_direction"))
    angle = _paddle_angle_at(start_deg, end_deg, t, direction)
    is_on = t > 0.02

    painter.save()
    painter.setOpacity(_opacity(style))
    side = min(rect.width(), rect.height())
    cx, cy = rect.center().x(), rect.center().y()
    length = side * 0.44

    body = qcolor(style.get("fill_on") if is_on else style.get("fill"), "#6a6f78" if not is_on else "#c4c8d0")
    pin = qcolor(style.get("indicator"), "#2a2e36")
    border_w = max(0.0, _border_w(style))
    user_image = bool(str(style.get("paddle_image") or "").strip())
    source = _paddle_pixmap(style) if user_image or not item.get("_svg_neutral") else None

    painter.save()
    painter.translate(cx, cy)
    # 0° = tip up; positive degrees rotate clockwise (matches QPainter).
    painter.rotate(0 if item.get("_svg_neutral") else angle)

    if source is not None:
        target = max(16, int(side * 0.95))
        if user_image:
            pm = source.scaled(target, target, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        else:
            pm = _tint_paddle_pixmap(source, body, target)
        painter.drawPixmap(int(-pm.width() / 2), int(-pm.height() / 2), pm)
        if not user_image:
            pin_r = max(2.0, side * 0.028)
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(pin)
            painter.drawEllipse(QtCore.QPointF(0, 0), pin_r, pin_r)
    elif user_image:
        _paint_image_placeholder(painter, QtCore.QRectF(-side / 2, -side / 2, side, side))
    else:
        path = _paddle_body_path(length)
        painter.setPen(_pen(style.get("border"), border_w if border_w > 0 else 1.4))
        painter.setBrush(body)
        painter.drawPath(path)
        hub_r = length * 0.26
        pin_r = max(2.0, hub_r * 0.28)
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(_pen(style.get("border"), max(1.0, border_w * 0.85)))
        painter.drawEllipse(QtCore.QPointF(0, 0), pin_r * 1.65, pin_r * 1.65)
        painter.setBrush(pin)
        painter.setPen(QtCore.Qt.NoPen)
        painter.drawEllipse(QtCore.QPointF(0, 0), pin_r, pin_r)
    painter.restore()

    _draw_label(painter, item, rect)
    painter.restore()


def paint_axis_dial(painter: QtGui.QPainter, item: dict[str, Any], value):
    paint_axis_radial(painter, item, value)


def paint_axis_stick_square(painter: QtGui.QPainter, item: dict[str, Any], value):
    style = item.get("style") or {}
    rect = widget_rect(item)
    x, y = _xy(value)
    x, y = _deadzone(x, style), _deadzone(y, style)
    painter.save()
    painter.setOpacity(_opacity(style))
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121826", rect=rect))
    try:
        radius = max(0.0, float(style.get("corner_radius")))
    except TypeError, ValueError:
        radius = 6.0
    painter.drawRoundedRect(rect, radius, radius)
    inner = _inner_rect(rect, style)
    inset = max(0.5, _border_w(style) * 0.5)
    clip = QtGui.QPainterPath()
    clip.addRoundedRect(inner, max(0.0, radius - inset), max(0.0, radius - inset))
    painter.setClipPath(clip)
    _draw_square_grid(painter, inner, style)
    _draw_crosshairs(painter, inner, style)
    cx = inner.center().x() + x * (inner.width() / 2)
    cy = inner.center().y() + y * (inner.height() / 2)
    _draw_dot_crosshair(painter, inner, cx, cy, style)
    _indicator(painter, QtCore.QPointF(cx, cy), style)
    painter.setClipping(False)
    _draw_axis_labels(painter, item, rect)
    _draw_label(painter, item, rect)
    painter.restore()


def paint_axis_stick_circle(painter: QtGui.QPainter, item: dict[str, Any], value):
    style = item.get("style") or {}
    rect = widget_rect(item)
    x, y = _xy(value)
    x, y = _deadzone(x, style), _deadzone(y, style)
    painter.save()
    painter.setOpacity(_opacity(style))
    side = min(rect.width(), rect.height())
    circle = QtCore.QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side)
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121826", rect=rect))
    painter.drawEllipse(circle)
    radius = min(circle.width(), circle.height()) / 2.0
    _draw_angle_lines(painter, circle.center(), radius, style)
    _draw_ring_grid(painter, circle, style, int(style.get("ring_count") or 2))
    _draw_crosshairs(painter, circle, style)
    cx = circle.center().x() + x * radius
    cy = circle.center().y() + y * radius
    _draw_dot_crosshair(painter, circle, cx, cy, style, circular=True)
    _indicator(painter, QtCore.QPointF(cx, cy), style)
    _draw_axis_labels(painter, item, rect)
    _draw_label(painter, item, rect)
    painter.restore()


def paint_axis_crosshair(painter: QtGui.QPainter, item: dict[str, Any], value):
    style = item.get("style") or {}
    rect = widget_rect(item)
    x, y = _xy(value)
    x, y = _deadzone(x, style), _deadzone(y, style)
    painter.save()
    painter.setOpacity(_opacity(style))
    side = min(rect.width(), rect.height())
    circle = QtCore.QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side)
    painter.setPen(_pen(style.get("border"), _border_w(style, 1.5)))
    painter.setBrush(fill_brush(style.get("fill"), "#0a1220", rect=circle))
    painter.drawEllipse(circle)
    radius = min(circle.width(), circle.height()) / 2.0
    _draw_angle_lines(painter, circle.center(), radius, style)
    _draw_ring_grid(painter, circle, style, int(style.get("ring_count") or 3))
    _draw_crosshairs(painter, circle, style)
    origin = circle.center()
    travel = max(8.0, radius - 2)
    cx = origin.x() + x * travel
    cy = origin.y() + y * travel
    _draw_dot_crosshair(painter, circle, cx, cy, style, circular=True)
    dist = math.hypot(cx - origin.x(), cy - origin.y())
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.setPen(_pen(style.get("indicator"), max(1.5, float(style.get("needle_width") or 2))))
    if dist > 2:
        painter.drawEllipse(origin, dist, dist)
    painter.drawLine(origin, QtCore.QPointF(cx, cy))
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(qcolor(style.get("indicator"), "#ff5a3c"))
    painter.drawEllipse(origin, 2.5, 2.5)
    _indicator(painter, QtCore.QPointF(cx, cy), style)
    _draw_label(painter, item, rect)
    painter.restore()


def _hat_plus(painter: QtGui.QPainter, cx: float, cy: float, arm: float, thickness: float):
    painter.drawRoundedRect(QtCore.QRectF(cx - thickness / 2, cy - arm * 2, thickness, arm * 4), 4, 4)
    painter.drawRoundedRect(QtCore.QRectF(cx - arm * 2, cy - thickness / 2, arm * 4, thickness), 4, 4)


def _draw_vector_arrow(painter: QtGui.QPainter, origin: QtCore.QPointF, tip: QtCore.QPointF, style: dict[str, Any]):
    color = qcolor(style.get("indicator") or style.get("needle"), "#ff5a3c")
    try:
        width = max(1.5, float(style.get("needle_width") or 4.0))
    except TypeError, ValueError:
        width = 4.0
    dx = tip.x() - origin.x()
    dy = tip.y() - origin.y()
    length = math.hypot(dx, dy)
    painter.setPen(_pen(color, width))
    painter.setBrush(color)
    if length < 3.0:
        painter.setPen(QtCore.Qt.NoPen)
        painter.drawEllipse(origin, width * 1.2, width * 1.2)
        return
    painter.drawLine(origin, tip)
    ux, uy = dx / length, dy / length
    head = max(8.0, width * 3.2)
    left = QtCore.QPointF(tip.x() - ux * head + -uy * head * 0.45, tip.y() - uy * head + ux * head * 0.45)
    right = QtCore.QPointF(tip.x() - ux * head + uy * head * 0.45, tip.y() - uy * head + -ux * head * 0.45)
    painter.setPen(QtCore.Qt.NoPen)
    painter.drawPolygon(QtGui.QPolygonF([tip, left, right]))


def _draw_mouse_icon(painter: QtGui.QPainter, center: QtCore.QPointF, nx: float, ny: float, style: dict[str, Any]):
    """Top-down mouse silhouette; faces the movement direction."""
    try:
        size = max(14.0, float(style.get("indicator_size") or 28.0))
    except TypeError, ValueError:
        size = 28.0
    color = qcolor(style.get("indicator"), "#ff5a3c")
    fill = QtGui.QColor(color)
    fill.setAlpha(max(180, fill.alpha()))
    body = QtGui.QPainterPath()
    hw = size * 0.38
    hh = size * 0.55
    body.addRoundedRect(QtCore.QRectF(-hw, -hh, hw * 2, hh * 2), hw * 0.9, hw * 0.9)
    seam = QtGui.QPainterPath()
    seam.moveTo(0, -hh * 0.15)
    seam.lineTo(0, hh * 0.35)
    wheel = QtGui.QPainterPath()
    wheel.addRoundedRect(QtCore.QRectF(-hw * 0.18, -hh * 0.12, hw * 0.36, hh * 0.28), 2.0, 2.0)
    angle = math.degrees(math.atan2(nx, -ny)) if (abs(nx) > 0.02 or abs(ny) > 0.02) else 0.0
    painter.save()
    painter.translate(center)
    painter.rotate(angle)
    if bool(style.get("show_dot_shadow", True)):
        glow = QtGui.QColor(color)
        glow.setAlpha(70)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QtCore.QPointF(0, hh * 0.15), hw * 1.15, hh * 0.55)
    painter.setPen(_pen(color.darker(125), 1.4))
    painter.setBrush(fill)
    painter.drawPath(body)
    painter.setPen(_pen(color.lighter(130), 1.2))
    painter.drawPath(seam)
    painter.setBrush(fill)
    painter.drawPath(wheel)
    painter.restore()


def paint_axis_mouse(painter: QtGui.QPainter, item: dict[str, Any], value):
    from .mouse_track import normalize_mouse_mode

    style = item.get("style") or {}
    rect = widget_rect(item)
    x, y = _xy(value)
    painter.save()
    painter.setOpacity(_opacity(style))
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121826", rect=rect))
    radius = _corner_radius(style)
    painter.drawRoundedRect(rect, radius, radius)
    inner = _inner_rect(rect, style)
    inset = max(0.5, _border_w(style) * 0.5)
    clip = QtGui.QPainterPath()
    clip.addRoundedRect(inner, max(0.0, radius - inset), max(0.0, radius - inset))
    painter.setClipPath(clip)
    _draw_square_grid(painter, inner, style)
    _draw_crosshairs(painter, inner, style)
    cx = inner.center().x()
    cy = inner.center().y()
    origin = QtCore.QPointF(cx, cy)
    px = cx + x * (inner.width() / 2.0)
    py = cy + y * (inner.height() / 2.0)
    tip = QtCore.QPointF(px, py)
    if normalize_mouse_mode(style.get("mouse_mode")) == "standard":
        _draw_mouse_icon(painter, tip, x, y, style)
    else:
        _draw_vector_arrow(painter, origin, tip, style)
    painter.setClipping(False)
    _draw_label(painter, item, rect)
    painter.restore()


def _format_graph_tick(value: float, unit: str) -> str:
    if abs(value) >= 100:
        text = f"{value:.0f}"
    elif abs(value) >= 10:
        text = f"{value:.1f}"
    else:
        text = f"{value:g}"
    return f"{text}{unit}" if unit else text


_BAR_UNSET = object()


def paint_history(painter: QtGui.QPainter, item: dict[str, Any], value):
    from statistics import linear_regression

    from .graph_track import HistoryReading, graph_unit

    reading = value if isinstance(value, HistoryReading) else HistoryReading()
    style = item["style"]
    rect = widget_rect(item)
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
    painter.setOpacity(_opacity(style))
    set_fill_and_outline(painter, style.get("fill"), style.get("border"), _border_w(style), "#121826", rect=rect)
    radius = _corner_radius(style, 6.0)
    painter.drawRoundedRect(rect, radius, radius)
    inner = _clip_rounded(painter, rect, style, radius).adjusted(8, 5, -8, -5)
    if inner.isEmpty():
        return

    font = _font(style, item)
    metrics = QtGui.QFontMetrics(font)
    title = (_label_text(item) or "").replace("\n", " ")
    current = f"{reading.current:.4g}{graph_unit(style)}" if reading.current is not None else "n/a"
    value_width = min(inner.width(), metrics.horizontalAdvance(current) + 2)
    header_h = min(inner.height(), metrics.height() + 2)
    painter.setFont(font)
    painter.setPen(qcolor(style.get("font_color"), "#f4efe4"))
    painter.drawText(
        QtCore.QRectF(inner.right() - value_width, inner.top(), value_width, header_h),
        int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter),
        metrics.elidedText(current, QtCore.Qt.ElideRight, int(value_width)),
    )
    title_width = int(inner.width() - value_width - 8)
    if title_width > 0 and title:
        painter.drawText(
            QtCore.QRectF(inner.left(), inner.top(), title_width, header_h),
            int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter),
            metrics.elidedText(title, QtCore.Qt.ElideRight, title_width),
        )

    plot = inner.adjusted(2, header_h + 4, -2, -3)
    samples = [(index, sample) for index, sample in enumerate(reading.samples) if sample is not None]
    if plot.isEmpty() or not samples:
        return
    lo = min(sample for _, sample in samples)
    hi = max(sample for _, sample in samples)
    scale = max(abs(lo), abs(hi), 1.0)
    low, high = lo / scale, hi / scale
    last = len(reading.samples) - 1

    def point_at(index, scaled):
        x = plot.left() + plot.width() * index / last if last else plot.right()
        fraction = (high - scaled) / (high - low) if high > low else 0.5
        return QtCore.QPointF(x, plot.top() + fraction * plot.height())

    color = qcolor(style.get("indicator"), "#6ce5cf")
    painter.setBrush(QtCore.Qt.NoBrush)
    if style.get("history_trend") and len(samples) >= 2:
        indices, readings = zip(*samples)
        slope, intercept = linear_regression(indices, [sample / scale for sample in readings])
        trend = QtGui.QColor(color)
        trend.setAlphaF(0.55)
        painter.setPen(QtGui.QPen(trend, 1.0, QtCore.Qt.DashLine))
        painter.save()
        painter.setClipRect(plot, QtCore.Qt.IntersectClip)
        first, end = indices[0], indices[-1]
        painter.drawLine(point_at(first, slope * first + intercept), point_at(end, slope * end + intercept))
        painter.restore()

    path = QtGui.QPainterPath()
    previous = -2
    painter.setPen(_pen(color, 1.75))
    for index, sample in samples:
        point = point_at(index, sample / scale)
        if index == previous + 1:
            path.lineTo(point)
        else:
            path.moveTo(point)
            painter.drawPoint(point)
        previous = index
    painter.drawPath(path)
    if previous == last:
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(point, 2.5, 2.5)


def paint_axis_graph(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Scrolling time plot of one or more physical / virtual axes."""
    from .graph_track import GraphOverlayTracker, graph_period_s, graph_series_label, graph_unit, graph_value_range

    style = item.get("style") or {}
    rect = widget_rect(item)
    radius = _corner_radius(style, 6.0)
    painter.save()
    painter.setRenderHint(QtGui.QPainter.Antialiasing, False)
    painter.setOpacity(_opacity(style))
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121826", rect=rect))
    if radius > 0:
        painter.drawPath(_rounded(rect, radius))
    else:
        painter.drawRect(rect)
    inner = _clip_rounded(painter, rect, style, radius)
    vmin, vmax = graph_value_range(style)
    unit = graph_unit(style)
    period = graph_period_s(style)
    font = _font(style, item)
    metrics = QtGui.QFontMetrics(font)
    ticks = (vmax, (vmin + vmax) / 2.0, vmin)
    tick_w = max(metrics.horizontalAdvance(_format_graph_tick(v, unit)) for v in ticks) + 8
    legend_h = 0.0
    series = [s for s in (item.get("series") or []) if isinstance(s, dict)]
    if style.get("show_legend", True) and series:
        legend_h = metrics.height() + 8
    plot = inner.adjusted(tick_w, 6, -8, -(legend_h + 6) if legend_h else -6)
    if plot.width() < 8 or plot.height() < 8:
        _draw_label(painter, item, rect)
        painter.restore()
        return

    grid_color = style.get("grid") or "#2a3a55"
    if style.get("show_grid", True):
        painter.setPen(QtGui.QPen(qcolor(grid_color), float(style.get("grid_width") or 1), QtCore.Qt.DashLine))
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            y = plot.top() + plot.height() * t
            painter.drawLine(QtCore.QPointF(plot.left(), y), QtCore.QPointF(plot.right(), y))
        seconds = max(1, int(round(period)))
        for i in range(1, seconds + 1):
            x = plot.right() - (i / period) * plot.width()
            if x <= plot.left():
                continue
            painter.drawLine(QtCore.QPointF(x, plot.top()), QtCore.QPointF(x, plot.bottom()))

    painter.setPen(qcolor(style.get("font_color"), "#f4efe4"))
    painter.setFont(font)
    for t, val in ((0.0, vmax), (0.5, (vmin + vmax) / 2.0), (1.0, vmin)):
        y = plot.top() + plot.height() * t
        label_rect = QtCore.QRectF(inner.left() + 2, y - metrics.height() / 2.0, tick_w - 4, metrics.height())
        painter.drawText(label_rect, int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter), _format_graph_tick(val, unit))

    import time as _time

    now_mono = _time.monotonic()
    tracker = GraphOverlayTracker()
    widget_id = str(item.get("id") or "")
    span = max(0.001, vmax - vmin)
    for series_item in series:
        hist = tracker.history(widget_id, str(series_item.get("id") or ""))
        if len(hist) < 2:
            if len(hist) == 1:
                hist = [hist[0], hist[0]]
            else:
                continue
        path = QtGui.QPainterPath()
        started = False
        for ts, sample in hist:
            nx = plot.left() + ((ts - (now_mono - period)) / period) * plot.width()
            ny = plot.top() + ((vmax - sample) / span) * plot.height()
            nx = max(plot.left() - 2, min(plot.right() + 2, nx))
            ny = max(plot.top() - 2, min(plot.bottom() + 2, ny))
            if not started:
                path.moveTo(nx, ny)
                started = True
            else:
                path.lineTo(nx, ny)
        if not started:
            continue
        pen = _pen(series_item.get("color") or "#e41a1c", 2.0)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawPath(path)

    if legend_h:
        lx = plot.left()
        ly = plot.bottom() + 4
        for series_item in series:
            text = graph_series_label(series_item)
            width = metrics.horizontalAdvance(text) + 14
            if lx + width > inner.right():
                break
            painter.setPen(qcolor(series_item.get("color") or "#e41a1c"))
            painter.setFont(font)
            painter.drawText(
                QtCore.QRectF(lx, ly, width, legend_h - 2), int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter), text
            )
            lx += width + 8

    painter.setClipping(False)
    _draw_label(painter, item, rect)
    painter.restore()


def paint_axis_bars(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Grouped moving bars for one or more physical / virtual axes."""
    from .bindings import binding_is_configured, read_axis
    from .graph_track import graph_series_label
    from .model import axis_display_percent, bars_value_range, series_is_centered

    style = item.get("style") or {}
    rect = widget_rect(item)
    radius = _corner_radius(style, 6.0)
    painter.save()
    painter.setRenderHint(QtGui.QPainter.Antialiasing, False)
    painter.setOpacity(_opacity(style))
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121826", rect=rect))
    if radius > 0:
        painter.drawPath(_rounded(rect, radius))
    else:
        painter.drawRect(rect)
    inner = _clip_rounded(painter, rect, style, radius)
    vmin, vmax = bars_value_range(item)
    span = max(0.001, vmax - vmin)
    unit = str(style.get("unit") or "%")
    font = _font(style, item)
    metrics = QtGui.QFontMetrics(font)
    ticks = (vmax, (vmin + vmax) / 2.0, vmin)
    tick_w = max(metrics.horizontalAdvance(_format_graph_tick(v, unit)) for v in ticks) + 8
    series = [s for s in (item.get("series") or []) if isinstance(s, dict)]
    legend_h = (metrics.height() + 8) if (style.get("show_legend", True) and series) else 0.0
    vertical = (style.get("orientation") or "vertical").casefold() != "horizontal"
    if vertical:
        plot = inner.adjusted(tick_w, 6, -8, -(legend_h + 6) if legend_h else -6)
    else:
        plot = inner.adjusted(8, metrics.height() + 6, -8, -(legend_h + 6) if legend_h else -6)
    if plot.width() < 8 or plot.height() < 8 or not series:
        _draw_label(painter, item, rect)
        painter.restore()
        return

    grid_color = style.get("grid") or "#2a3a55"
    zero_t = (0.0 - vmin) / span
    if style.get("show_grid", True):
        painter.setPen(QtGui.QPen(qcolor(grid_color), float(style.get("grid_width") or 1), QtCore.Qt.DashLine))
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            if vertical:
                y = plot.bottom() - plot.height() * t
                painter.drawLine(QtCore.QPointF(plot.left(), y), QtCore.QPointF(plot.right(), y))
            else:
                x = plot.left() + plot.width() * t
                painter.drawLine(QtCore.QPointF(x, plot.top()), QtCore.QPointF(x, plot.bottom()))
    if 0.0 <= zero_t <= 1.0:
        painter.setPen(_pen(style.get("crosshair") or "#5a6a84", max(1.2, float(style.get("grid_width") or 1) + 0.5)))
        if vertical:
            y0 = plot.bottom() - plot.height() * zero_t
            painter.drawLine(QtCore.QPointF(plot.left(), y0), QtCore.QPointF(plot.right(), y0))
        else:
            x0 = plot.left() + plot.width() * zero_t
            painter.drawLine(QtCore.QPointF(x0, plot.top()), QtCore.QPointF(x0, plot.bottom()))

    painter.setPen(qcolor(style.get("font_color"), "#f4efe4"))
    painter.setFont(font)
    for t, val in ((1.0, vmax), (0.5, (vmin + vmax) / 2.0), (0.0, vmin)):
        label = _format_graph_tick(val, unit)
        if vertical:
            y = plot.bottom() - plot.height() * t
            label_rect = QtCore.QRectF(inner.left() + 2, y - metrics.height() / 2.0, tick_w - 4, metrics.height())
            painter.drawText(label_rect, int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter), label)
        else:
            x = plot.left() + plot.width() * t
            label_rect = QtCore.QRectF(x - tick_w / 2.0, inner.top() + 2, tick_w, metrics.height())
            painter.drawText(label_rect, int(QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop), label)

    count = max(1, len(series))
    gap = 6.0
    percents = {}
    if isinstance(value, tuple):
        for entry in value:
            if isinstance(entry, tuple) and len(entry) >= 2:
                percents[str(entry[0])] = entry[1]

    def _bar_percent(series_item):
        series_id = str(series_item.get("id") or "")
        cached = percents.get(series_id, _BAR_UNSET)
        if cached is not _BAR_UNSET:
            return 0.0 if cached is None else float(cached)
        if binding_is_configured(series_item):
            raw = read_axis(series_item, series_item.get("input_id"), bool(series_item.get("invert")))
            return axis_display_percent(raw, series_is_centered(series_item))
        return 0.0

    painter.setPen(QtCore.Qt.NoPen)
    if vertical:
        bar_w = max(6.0, (plot.width() - gap * (count - 1)) / count)
        for index, series_item in enumerate(series):
            x = plot.left() + index * (bar_w + gap)
            percent = max(vmin, min(vmax, _bar_percent(series_item)))
            y_val = plot.bottom() - ((percent - vmin) / span) * plot.height()
            y_zero = plot.bottom() - ((0.0 - vmin) / span) * plot.height()
            y_zero = max(plot.top(), min(plot.bottom(), y_zero))
            top = min(y_val, y_zero)
            height = max(1.0, abs(y_val - y_zero))
            bar = QtCore.QRectF(x, top, bar_w, height)
            painter.setBrush(qcolor(series_item.get("color") or "#e41a1c"))
            painter.drawRoundedRect(bar, min(4.0, bar_w / 3.0), min(4.0, bar_w / 3.0))
    else:
        bar_h = max(6.0, (plot.height() - gap * (count - 1)) / count)
        for index, series_item in enumerate(series):
            y = plot.top() + index * (bar_h + gap)
            percent = max(vmin, min(vmax, _bar_percent(series_item)))
            x_val = plot.left() + ((percent - vmin) / span) * plot.width()
            x_zero = plot.left() + ((0.0 - vmin) / span) * plot.width()
            x_zero = max(plot.left(), min(plot.right(), x_zero))
            left = min(x_val, x_zero)
            width = max(1.0, abs(x_val - x_zero))
            bar = QtCore.QRectF(left, y, width, bar_h)
            painter.setBrush(qcolor(series_item.get("color") or "#e41a1c"))
            painter.drawRoundedRect(bar, min(4.0, bar_h / 3.0), min(4.0, bar_h / 3.0))

    if legend_h:
        lx = plot.left()
        ly = plot.bottom() + 4
        for series_item in series:
            text = graph_series_label(series_item)
            width = metrics.horizontalAdvance(text) + 14
            if lx + width > inner.right():
                break
            painter.setPen(qcolor(series_item.get("color") or "#e41a1c"))
            painter.setFont(font)
            painter.drawText(
                QtCore.QRectF(lx, ly, width, legend_h - 2), int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter), text
            )
            lx += width + 8

    painter.setClipping(False)
    _draw_label(painter, item, rect)
    painter.restore()


def paint_sys_stats(painter: QtGui.QPainter, item: dict[str, Any], value):
    from .gradient import is_gradient
    from .sys_stats import sample_counter_widget

    style = item.get("style") or {}
    rect = widget_rect(item)
    radius = _corner_radius(style, 8.0)
    painter.save()
    try:
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.setOpacity(_opacity(style))
        fill_value = style.get("fill")
        border_w = _border_w(style, 0)
        fill_alpha = 255 if is_gradient(fill_value) else qcolor(fill_value, "#121826").alpha()
        if fill_alpha > 0 or border_w > 0 or fill_alpha <= 0:
            set_fill_and_outline(painter, fill_value, style.get("border"), border_w, "#00000000", rect=rect)
            if radius > 0:
                painter.drawPath(_rounded(rect, radius))
            else:
                painter.drawRect(rect)
        inner = rect.adjusted(6, 4, -6, -4)

        def _valid_rows(raw) -> bool:
            if not isinstance(raw, (tuple, list)) or not raw:
                return False
            # Each row must be a sequence (id, text, color, caption) — not a bare int/str.
            first = raw[0]
            return isinstance(first, (tuple, list)) and not isinstance(first, (str, bytes))

        rows = value if _valid_rows(value) else sample_counter_widget(item)
        if not _valid_rows(rows):
            rows = sample_counter_widget(item)
        caption_on = bool(style.get("show_caption", True))
        vertical = str(style.get("orientation") or "vertical").casefold() != "horizontal"
        count = max(1, len(rows))
        if vertical:
            cell_h = inner.height() / count
            cell_w = inner.width()
        else:
            cell_h = inner.height()
            cell_w = inner.width() / count
        base_font = _font(style, item)
        cap_font = _font(style, item, prefix="caption_")
        for index, row in enumerate(rows):
            if isinstance(row, (tuple, list)) and len(row) >= 4:
                _sid, text, color, caption = row[0], row[1], row[2], row[3]
            elif isinstance(row, (tuple, list)) and len(row) >= 2:
                _sid, text = row[0], row[1]
                color = style.get("font_color") or "#f4efe4"
                caption = str(row[2]) if len(row) >= 3 else ""
            else:
                continue
            if vertical:
                cell = QtCore.QRectF(inner.left(), inner.top() + index * cell_h, cell_w, cell_h)
            else:
                cell = QtCore.QRectF(inner.left() + index * cell_w, inner.top(), cell_w, cell_h)
            if caption_on and caption:
                cap_h = QtGui.QFontMetrics(cap_font).height()
                _draw_text_ex(
                    painter,
                    caption,
                    QtCore.QRectF(cell.left(), cell.top(), cell.width(), min(cap_h, cell.height() * 0.45)),
                    cap_font,
                    style.get("caption_font_color") or color,
                    style,
                    prefix="caption_",
                    flags=int(QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop),
                )
                value_rect = QtCore.QRectF(
                    cell.left(),
                    cell.top() + cap_h - 2,
                    cell.width(),
                    max(12.0, cell.height() - cap_h + 2),
                )
            else:
                value_rect = cell
            _draw_text_ex(painter, str(text or ""), value_rect, base_font, color, style)
        if style.get("show_label", False):
            _draw_label(painter, item, rect, font_prefix="caption_")
    finally:
        painter.restore()


def _watch_point(cx: float, cy: float, length: float, clock_deg: float) -> QtCore.QPointF:
    math_rad = math.radians(90.0 - clock_deg)
    return QtCore.QPointF(cx + math.cos(math_rad) * length, cy - math.sin(math_rad) * length)


def _draw_watch_needle(
    painter: QtGui.QPainter, cx: float, cy: float, length: float, clock_deg: float, color, width: float, arrow: bool
):
    width = max(0.5, float(width or 2.0))
    tip = _watch_point(cx, cy, length, clock_deg)
    tail = _watch_point(cx, cy, -length * 0.16, clock_deg)
    painter.setPen(_pen(color, width))
    painter.setBrush(qcolor(color))
    if arrow:
        math_rad = math.radians(90.0 - clock_deg)
        ux, uy = math.cos(math_rad), -math.sin(math_rad)
        px, py = -uy, ux
        arrow_len = max(7.0, width * 3.0)
        arrow_w = max(4.0, width * 1.7)
        base = QtCore.QPointF(tip.x() - ux * arrow_len, tip.y() - uy * arrow_len)
        painter.drawLine(tail, base)
        path = QtGui.QPainterPath()
        path.moveTo(tip)
        path.lineTo(QtCore.QPointF(base.x() + px * arrow_w, base.y() + py * arrow_w))
        path.lineTo(QtCore.QPointF(base.x() - px * arrow_w, base.y() - py * arrow_w))
        path.closeSubpath()
        painter.setPen(QtCore.Qt.NoPen)
        painter.drawPath(path)
    else:
        painter.drawLine(tail, tip)


def paint_stopwatch(painter: QtGui.QPainter, item: dict[str, Any], value):
    from .stopwatch_track import (
        StopwatchOverlayTracker,
        format_stopwatch,
        normalize_stopwatch_face,
        normalize_stopwatch_format,
    )

    style = item.get("style") or {}
    rect = widget_rect(item)
    tracker = StopwatchOverlayTracker()
    widget_id = str(item.get("id") or "")
    elapsed = tracker.elapsed(widget_id)
    running = tracker.running(widget_id)
    fmt = normalize_stopwatch_format(style.get("stopwatch_format"))
    face = normalize_stopwatch_face(style.get("stopwatch_face"))
    label_text = str(item.get("label") or "").strip() if style.get("show_label", False) else ""
    label_font = _font(style, item, prefix="caption_") if label_text else None
    label_h = 0.0
    if label_font is not None:
        label_h = float(QtGui.QFontMetricsF(label_font).height()) + 6.0
        label_h = min(label_h, max(12.0, rect.height() * 0.45))
    content = (
        QtCore.QRectF(rect.left(), rect.top() + label_h, rect.width(), max(1.0, rect.height() - label_h))
        if label_h > 0
        else QtCore.QRectF(rect)
    )
    painter.save()
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
    painter.setOpacity(_opacity(style))
    if face == "analog":
        side = min(content.width(), content.height())
        dial = QtCore.QRectF(content.center().x() - side / 2.0, content.center().y() - side / 2.0, side, side)
        painter.setPen(_pen(style.get("border"), _border_w(style)))
        painter.setBrush(fill_brush(style.get("fill"), "#121826", rect=rect))
        painter.drawEllipse(dial)
        cx, cy = dial.center().x(), dial.center().y()
        radius = side / 2.0 - max(4.0, _border_w(style) + 2.0)
        tick_color = qcolor(style.get("grid") or style.get("font_color") or "#f4efe4")
        for i in range(60):
            major = i % 5 == 0
            inner_r = radius * (0.78 if major else 0.88)
            painter.setPen(_pen(tick_color, 2.2 if major else 1.0))
            painter.drawLine(_watch_point(cx, cy, inner_r, i * 6.0), _watch_point(cx, cy, radius, i * 6.0))
        hours = elapsed / 3600.0
        minutes = (elapsed % 3600.0) / 60.0
        seconds = elapsed % 60.0
        _draw_watch_needle(
            painter,
            cx,
            cy,
            radius * 0.52,
            (hours % 12.0) * 30.0 + minutes * 0.5,
            style.get("needle_hour_color") or "#f4efe4",
            style.get("needle_hour_width") or 5.0,
            bool(style.get("needle_hour_arrow", True)),
        )
        _draw_watch_needle(
            painter,
            cx,
            cy,
            radius * 0.72,
            minutes * 6.0 + seconds * 0.1,
            style.get("needle_minute_color") or "#f4efe4",
            style.get("needle_minute_width") or 3.5,
            bool(style.get("needle_minute_arrow", True)),
        )
        _draw_watch_needle(
            painter,
            cx,
            cy,
            radius * 0.86,
            seconds * 6.0,
            style.get("needle_second_color") or "#ff5a3c",
            style.get("needle_second_width") or 2.0,
            bool(style.get("needle_second_arrow", False)),
        )
        cap = max(3.0, min(8.0, radius * 0.06))
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(qcolor(style.get("needle_second_color") or "#ff5a3c"))
        painter.drawEllipse(QtCore.QPointF(cx, cy), cap, cap)
        painter.setPen(qcolor(style.get("font_color"), "#f4efe4"))
        digital_font = _font(style, item)
        digital_font.setPixelSize(max(8, int(round(_scaled_font_px(style, "font_size", item, 22) * 0.38))))
        painter.setFont(digital_font)
        _draw_text_ex(
            painter,
            format_stopwatch(elapsed, fmt),
            QtCore.QRectF(cx - radius * 0.55, cy + radius * 0.28, radius * 1.1, radius * 0.28),
            digital_font,
            style.get("font_color"),
            style,
        )
    else:
        radius = _corner_radius(style, 8.0)
        set_fill_and_outline(painter, style.get("fill"), style.get("border"), _border_w(style), rect=rect)
        if radius > 0:
            painter.drawPath(_rounded(rect, radius))
        else:
            painter.drawRect(rect)
        _draw_text_ex(
            painter,
            format_stopwatch(elapsed, fmt),
            content.adjusted(4, 2, -4, -2),
            _font(style, item),
            style.get("needle_second_color") if running else style.get("font_color"),
            style,
        )
    if label_text and label_font is not None:
        label_rect = QtCore.QRectF(rect.left(), rect.top() + 4.0, rect.width(), max(1.0, label_h - 2.0))
        label_rect.translate(
            float(style.get("label_offset_x") or 0),
            float(style.get("label_offset_y") or 0),
        )
        _draw_text_ex(
            painter,
            label_text,
            label_rect,
            label_font,
            style.get("caption_font_color") or style.get("font_color"),
            style,
            prefix="caption_",
            flags=int(QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop),
        )
    painter.restore()


def paint_hat(painter: QtGui.QPainter, item: dict[str, Any], value):
    style = item.get("style") or {}
    rect = widget_rect(item)
    x, y = _xy(value)
    eight = int(style.get("hat_positions") or 4) >= 8
    painter.save()
    painter.setOpacity(_opacity(style))
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121826", rect=rect))
    radius = float(style.get("corner_radius") or 8)
    painter.drawRoundedRect(rect, radius, radius)
    cx, cy = rect.center().x(), rect.center().y()
    arm = min(rect.width(), rect.height()) * 0.18
    thickness = min(rect.width(), rect.height()) * (0.14 + 0.04 * float(style.get("grid_width") or 1))
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(qcolor(style.get("crosshair"), "#5a6a84"))
    _hat_plus(painter, cx, cy, arm, thickness)
    if eight:
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(45)
        _hat_plus(painter, 0, 0, arm * 0.92, thickness * 0.85)
        painter.restore()
    nx, ny = 0, 0
    if abs(x) > 0.15 or abs(y) > 0.15:
        if eight:
            nx = 0 if abs(x) < 0.15 else (1 if x > 0 else -1)
            ny = 0 if abs(y) < 0.15 else (1 if y > 0 else -1)
        elif abs(x) >= abs(y):
            nx = 1 if x > 0 else -1
        else:
            ny = 1 if y > 0 else -1
    if nx or ny:
        length = math.hypot(nx, ny) or 1.0
        dist = arm * 1.45
        px = cx + (nx / length) * dist
        py = cy - (ny / length) * dist
        color = qcolor(style.get("fill_on") or style.get("indicator"), "#ff6b35")
    else:
        px, py = cx, cy
        color = qcolor(style.get("indicator"), "#ff5a3c")
    size = float(style.get("indicator_size") or 12) * 0.45
    painter.setBrush(color)
    painter.drawEllipse(QtCore.QPointF(px, py), size, size)
    _draw_axis_labels(painter, item, rect)
    painter.restore()


def _switch_fill_colors(style: dict[str, Any], active: bool):
    if active:
        return qcolor(style.get("fill_on"), "#ff6b35"), qcolor(
            style.get("border_on") or style.get("fill_on"), "#ffcc66"
        )
    return qcolor(style.get("fill"), "#1a2230"), qcolor(style.get("border"), "#3a4a62")


def _switch_4way_geometry(item: dict[str, Any]) -> dict[str, float]:
    """Shared layout for arrows/arcs paint and hit-testing."""
    style = item.get("style") or {}
    rect = widget_rect(item)
    side = min(rect.width(), rect.height())
    cx, cy = rect.center().x(), rect.center().y()
    margin = max(2.0, side * 0.04)
    outer_r = max(8.0, side / 2.0 - margin)
    # indicator_size is ~diameter preference for the center button
    center_r = float(style.get("indicator_size") or 28) * 0.5
    center_r = max(6.0, min(outer_r * 0.55, center_r))
    gap = max(2.5, side * 0.035)
    ring_inner = min(outer_r - gap * 1.5, center_r + gap)
    ring_inner = max(center_r + gap * 0.75, ring_inner)
    if ring_inner >= outer_r - 2.0:
        ring_inner = max(center_r + 1.5, outer_r * 0.55)
    return {
        "cx": cx,
        "cy": cy,
        "side": side,
        "outer_r": outer_r,
        "center_r": center_r,
        "gap": gap,
        "ring_inner": ring_inner,
    }


def _cardinal_arrow_path(
    cx: float, cy: float, slot: str, inner: float, outer: float, half_w: float
) -> QtGui.QPainterPath:
    """Blocky cardinal arrow pointing outward; tip at `outer`, base near `inner`."""
    tip_len = max(6.0, (outer - inner) * 0.42)
    body_outer = outer - tip_len
    body_inner = inner
    if body_outer <= body_inner + 2.0:
        body_outer = (inner + outer) * 0.55
        tip_len = max(4.0, outer - body_outer)
    tip_half = half_w * 1.55
    path = QtGui.QPainterPath()
    if slot == "n":
        path.moveTo(cx, cy - outer)
        path.lineTo(cx + tip_half, cy - body_outer)
        path.lineTo(cx + half_w, cy - body_outer)
        path.lineTo(cx + half_w, cy - body_inner)
        path.lineTo(cx - half_w, cy - body_inner)
        path.lineTo(cx - half_w, cy - body_outer)
        path.lineTo(cx - tip_half, cy - body_outer)
    elif slot == "s":
        path.moveTo(cx, cy + outer)
        path.lineTo(cx + tip_half, cy + body_outer)
        path.lineTo(cx + half_w, cy + body_outer)
        path.lineTo(cx + half_w, cy + body_inner)
        path.lineTo(cx - half_w, cy + body_inner)
        path.lineTo(cx - half_w, cy + body_outer)
        path.lineTo(cx - tip_half, cy + body_outer)
    elif slot == "e":
        path.moveTo(cx + outer, cy)
        path.lineTo(cx + body_outer, cy + tip_half)
        path.lineTo(cx + body_outer, cy + half_w)
        path.lineTo(cx + body_inner, cy + half_w)
        path.lineTo(cx + body_inner, cy - half_w)
        path.lineTo(cx + body_outer, cy - half_w)
        path.lineTo(cx + body_outer, cy - tip_half)
    else:  # w
        path.moveTo(cx - outer, cy)
        path.lineTo(cx - body_outer, cy + tip_half)
        path.lineTo(cx - body_outer, cy + half_w)
        path.lineTo(cx - body_inner, cy + half_w)
        path.lineTo(cx - body_inner, cy - half_w)
        path.lineTo(cx - body_outer, cy - half_w)
        path.lineTo(cx - body_outer, cy - tip_half)
    path.closeSubpath()
    return path


def paint_switch_4way(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Physical 4-way hat that reports as five buttons (N/E/S/W/center)."""
    position = str(value or "")
    if position not in ("n", "e", "s", "w", "center"):
        position = ""
    _paint_switch_cardinal(painter, item, position, ("n", "e", "s", "w"), show_center=True)


def _paint_switch_cardinal(
    painter: QtGui.QPainter,
    item: dict[str, Any],
    position: str,
    slots: tuple[str, ...],
    show_center: bool = True,
):
    """Shared arrows/arcs paint for 4-way and 2-way (subset of cardinals)."""
    style = item.get("style") or {}
    appearance = normalize_switch_appearance(style.get("switch_appearance"))
    geo = _switch_4way_geometry(item)
    cx, cy = geo["cx"], geo["cy"]
    outer_r = geo["outer_r"]
    center_r = geo["center_r"]
    ring_inner = geo["ring_inner"]
    border_w = _border_w(style)
    painter.save()
    painter.setOpacity(_opacity(style))
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)

    if appearance == "arcs":
        # Wider slices when only two directions so the ring still reads clearly.
        span = 78.0 if len(slots) >= 4 else 140.0
        starts = {"e": -span / 2.0, "n": 90.0 - span / 2.0, "w": 180.0 - span / 2.0, "s": -90.0 - span / 2.0}
        for slot in slots:
            active = slot == position
            fill, border = _switch_fill_colors(style, active)
            path = _donut_slice(cx, cy, ring_inner, outer_r, starts[slot], span)
            painter.setPen(_pen(border, border_w * 0.85) if border_w > 0 else QtCore.Qt.NoPen)
            painter.setBrush(fill)
            painter.drawPath(path)
    else:
        half_w = max(5.0, (outer_r - ring_inner) * 0.38)
        for slot in slots:
            active = slot == position
            fill, border = _switch_fill_colors(style, active)
            path = _cardinal_arrow_path(cx, cy, slot, ring_inner, outer_r, half_w)
            painter.setPen(_pen(border, border_w * 0.9) if border_w > 0 else QtCore.Qt.NoPen)
            painter.setBrush(fill)
            painter.drawPath(path)

    if show_center:
        center_active = position == "center"
        if center_active:
            center_fill, center_border = _switch_fill_colors(style, True)
        else:
            center_fill = qcolor(style.get("indicator"), "#2a3548")
            center_border = qcolor(style.get("border"), "#3a4a62")
        painter.setPen(_pen(center_border, border_w) if border_w > 0 else QtCore.Qt.NoPen)
        painter.setBrush(center_fill)
        painter.drawEllipse(QtCore.QPointF(cx, cy), center_r, center_r)

    housing = QtCore.QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2)
    _draw_axis_labels(painter, item, housing)
    painter.restore()


def _switch_is_vertical(item: dict[str, Any]) -> bool:
    return ((item.get("style") or {}).get("orientation") or "vertical").casefold() != "horizontal"


def paint_switch_toggle(painter: QtGui.QPainter, item: dict[str, Any], value):
    """2-way latching or 3-way spring-center switch (slot highlight only, no bat handle)."""
    style = item.get("style") or {}
    widget_type = item.get("type")
    if widget_type == "switch_2way" and normalize_switch_appearance(style.get("switch_appearance")) != "bars":
        slots = switch_2way_cardinal_slots(item)
        raw = str(value or "")
        cardinal = "center" if raw == "center" else switch_2way_value_to_cardinal(item, raw)
        _paint_switch_cardinal(painter, item, cardinal, slots, show_center=True)
        return

    rect = widget_rect(item)
    position = str(value or "")
    vertical = _switch_is_vertical(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    fill, border = _switch_fill_colors(style, False)
    painter.setPen(_pen(border, _border_w(style)) if _border_w(style) > 0 else QtCore.Qt.NoPen)
    painter.setBrush(fill)
    radius = _corner_radius(style, 10.0)
    painter.drawPath(_rounded(rect, radius))

    if vertical:
        inner = rect.adjusted(rect.width() * 0.18, rect.height() * 0.08, -rect.width() * 0.18, -rect.height() * 0.08)
    else:
        inner = rect.adjusted(rect.width() * 0.08, rect.height() * 0.18, -rect.width() * 0.08, -rect.height() * 0.18)
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(qcolor(style.get("track") or "#0b1220"))
    painter.drawPath(_rounded(inner, max(4.0, radius * 0.45)))

    slots = ("a", "center", "b") if widget_type == "switch_2way" else ("up", "center", "down")
    count = len(slots)
    for index, slot in enumerate(slots):
        if vertical:
            h = inner.height() / count
            slot_rect = QtCore.QRectF(inner.left() + 3, inner.top() + h * index + 2, inner.width() - 6, h - 4)
        else:
            w = inner.width() / count
            slot_rect = QtCore.QRectF(inner.left() + w * index + 2, inner.top() + 3, w - 4, inner.height() - 6)
        active = slot == position
        slot_fill, slot_border = _switch_fill_colors(style, active)
        slot_fill.setAlpha(80 if active else 28)
        painter.setPen(_pen(slot_border, 1.1 if active else 0.6))
        painter.setBrush(slot_fill)
        painter.drawRoundedRect(slot_rect, 4, 4)

    painter.restore()

    painter.save()
    painter.setOpacity(_opacity(style))
    _draw_axis_labels(painter, item, rect, ends="ns" if vertical else "ew")
    painter.restore()


def paint_switch_2way(painter: QtGui.QPainter, item: dict[str, Any], value):
    paint_switch_toggle(painter, item, value)


def paint_switch_3way(painter: QtGui.QPainter, item: dict[str, Any], value):
    paint_switch_toggle(painter, item, value)


def _input_key_colors(style: dict[str, Any], pressed: bool):
    if pressed:
        fill = qcolor(style.get("fill_on"), "#4ec8ff")
        border = qcolor(style.get("border_on") or style.get("fill_on"), "#4ec8ff")
    else:
        fill = qcolor(style.get("fill"), "#1a1d22")
        border = qcolor(style.get("border"), "#e8eef8")
    return fill, border


def _map_unit_rect(bounds: QtCore.QRectF, x: float, y: float, w: float, h: float) -> QtCore.QRectF:
    return QtCore.QRectF(
        bounds.left() + bounds.width() * x,
        bounds.top() + bounds.height() * y,
        bounds.width() * w,
        bounds.height() * h,
    )


def _paint_input_keycap(
    painter: QtGui.QPainter, rect: QtCore.QRectF, style: dict[str, Any], label: str, pressed: bool, font: QtGui.QFont
):
    radius = min(_corner_radius(style, 6.0), rect.width() * 0.28, rect.height() * 0.28)
    fill, border = _input_key_colors(style, pressed)
    set_fill_and_outline(painter, fill, border, max(1.0, _border_w(style)), rect=rect)
    if radius > 0:
        painter.drawPath(_rounded(rect, radius))
    else:
        painter.drawRect(rect)
    if not label:
        return
    _draw_text_ex(painter, label, rect, font, style.get("font_color"), style)


def _paint_mouse_region(
    painter: QtGui.QPainter,
    path: QtGui.QPainterPath,
    style: dict[str, Any],
    pressed: bool,
    selected: bool,
    label: str,
    font: QtGui.QFont,
):
    fill, border = _input_key_colors(style, pressed and selected)
    if not selected:
        fill.setAlpha(max(30, int(fill.alpha() * 0.35)))
        border.setAlpha(max(50, int(border.alpha() * 0.45)))
    painter.setPen(_pen(border, max(1.2, _border_w(style))))
    painter.setBrush(fill)
    painter.drawPath(path)
    if label and selected:
        painter.setPen(qcolor(style.get("font_color"), "#f4efe4"))
        painter.setFont(font)
        painter.drawText(path.boundingRect(), int(QtCore.Qt.AlignCenter), label)


def _mouse_region_path(rect: QtCore.QRectF, kind: str) -> QtGui.QPainterPath:
    path = QtGui.QPainterPath()
    if kind == "circle":
        path.addEllipse(rect)
        return path
    radius = min(6.0, rect.width() * 0.18, rect.height() * 0.18)
    path.addRoundedRect(rect, radius, radius)
    return path


def _paint_mouse_silhouette(
    painter: QtGui.QPainter,
    bounds: QtCore.QRectF,
    style: dict[str, Any],
    selected: set[str],
    pressed: set[str],
    font: QtGui.QFont,
):
    body = _map_unit_rect(bounds, 0.16, 0.04, 0.68, 0.92)
    body_path = QtGui.QPainterPath()
    body_path.addRoundedRect(body, body.width() * 0.42, body.height() * 0.22)
    fill, border = _input_key_colors(style, False)
    fill.setAlpha(max(40, int(fill.alpha() * 0.55)))
    painter.setPen(_pen(border, max(1.6, _border_w(style) + 0.4)))
    painter.setBrush(fill)
    painter.drawPath(body_path)

    regions = (
        ("mouse_1", _map_unit_rect(bounds, 0.20, 0.08, 0.28, 0.30), "L"),
        ("mouse_2", _map_unit_rect(bounds, 0.52, 0.08, 0.28, 0.30), "R"),
        ("mouse_3", _map_unit_rect(bounds, 0.44, 0.16, 0.12, 0.16), ""),
        ("wheel_up", _map_unit_rect(bounds, 0.45, 0.10, 0.10, 0.08), "▲"),
        ("wheel_down", _map_unit_rect(bounds, 0.45, 0.30, 0.10, 0.08), "▼"),
        ("mouse_5", _map_unit_rect(bounds, 0.08, 0.40, 0.12, 0.14), "M5"),
        ("mouse_4", _map_unit_rect(bounds, 0.08, 0.56, 0.12, 0.14), "M4"),
        ("wheel_left", _map_unit_rect(bounds, 0.40, 0.18, 0.06, 0.10), "◀"),
        ("wheel_right", _map_unit_rect(bounds, 0.54, 0.18, 0.06, 0.10), "▶"),
        ("mouse_d_1", _map_unit_rect(bounds, 0.22, 0.40, 0.18, 0.08), "2×"),
        ("mouse_d_2", _map_unit_rect(bounds, 0.60, 0.40, 0.18, 0.08), "2×"),
        ("mouse_d_3", _map_unit_rect(bounds, 0.42, 0.42, 0.16, 0.08), "2×"),
    )
    for lookup, rect, label in regions:
        if lookup not in selected and lookup not in ("mouse_1", "mouse_2", "mouse_3"):
            continue
        kind = "circle" if lookup in ("mouse_3", "wheel_up", "wheel_down") else "rect"
        _paint_mouse_region(
            painter,
            _mouse_region_path(rect, kind),
            style,
            lookup in pressed,
            lookup in selected,
            label if lookup in selected else "",
            font,
        )


def _paint_mouse_buttons(
    painter: QtGui.QPainter,
    bounds: QtCore.QRectF,
    style: dict[str, Any],
    selected: set[str],
    pressed: set[str],
    font: QtGui.QFont,
):
    regions = (
        ("mouse_1", _map_unit_rect(bounds, 0.02, 0.08, 0.22, 0.44), "M1", "rect"),
        ("wheel_up", _map_unit_rect(bounds, 0.28, 0.02, 0.26, 0.16), "ScU", "rect"),
        ("mouse_3", _map_unit_rect(bounds, 0.28, 0.20, 0.26, 0.18), "M3", "rect"),
        ("wheel_down", _map_unit_rect(bounds, 0.28, 0.40, 0.26, 0.14), "ScD", "rect"),
        ("mouse_2", _map_unit_rect(bounds, 0.58, 0.08, 0.22, 0.44), "M2", "rect"),
        ("mouse_5", _map_unit_rect(bounds, 0.06, 0.56, 0.18, 0.16), "M5", "rect"),
        ("mouse_4", _map_unit_rect(bounds, 0.12, 0.74, 0.16, 0.16), "M4", "rect"),
        ("wheel_left", _map_unit_rect(bounds, 0.54, 0.60, 0.18, 0.16), "ScL", "circle"),
        ("wheel_right", _map_unit_rect(bounds, 0.74, 0.60, 0.18, 0.16), "ScR", "circle"),
        ("mouse_d_1", _map_unit_rect(bounds, 0.02, 0.00, 0.22, 0.08), "DC1", "rect"),
        ("mouse_d_2", _map_unit_rect(bounds, 0.58, 0.00, 0.22, 0.08), "DC2", "rect"),
        ("mouse_d_3", _map_unit_rect(bounds, 0.28, 0.54, 0.26, 0.08), "DC3", "rect"),
    )

    for lookup, rect, label, kind in regions:
        if lookup not in selected:
            continue
        _paint_mouse_region(
            painter,
            _mouse_region_path(rect, kind),
            style,
            lookup in pressed,
            True,
            label,
            font,
        )


def paint_input_display(painter: QtGui.QPainter, item: dict[str, Any], value):
    from .input_display import (
        KeyboardMouseTracker,
        cell_display_label,
        display_label,
        key_lookup,
        keyboard_cell_for_key,
        normalize_mouse_graphic,
        overlay_keys_from_item,
        split_display_keys,
    )

    style = item.get("style") or {}
    rect = widget_rect(item)
    keys = overlay_keys_from_item(item)
    keyboard_keys, mouse_keys = split_display_keys(keys)
    show_keyboard = bool(style.get("show_keyboard", True)) and bool(keyboard_keys)
    show_mouse = bool(style.get("show_mouse", True)) and bool(mouse_keys)
    pressed = set(value) if isinstance(value, (tuple, list, set)) else set()
    if not pressed:
        pressed = set(KeyboardMouseTracker().sample(item) or ())
    selected_mouse = {key_lookup(key) for key in mouse_keys}

    painter.save()
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
    painter.setOpacity(_opacity(style))
    inner = rect.adjusted(6, 6, -6, -6)
    font = _font(style, item)
    if not show_keyboard and not show_mouse:
        painter.setPen(qcolor(style.get("font_color"), "#f4efe4"))
        painter.setFont(font)
        painter.drawText(inner, int(QtCore.Qt.AlignCenter), "Select keys in the inspector")
        if style.get("show_label", False):
            _draw_label(painter, item, rect)
        painter.restore()
        return

    mouse_width = 0.0
    if show_mouse:
        mouse_width = min(inner.height() * 0.95, inner.width() * (0.34 if show_keyboard else 0.9))
    key_area = QtCore.QRectF(inner)
    mouse_area = QtCore.QRectF()
    if show_mouse:
        mouse_area = QtCore.QRectF(inner.right() - mouse_width, inner.top(), mouse_width, inner.height())
        if show_keyboard:
            key_area = QtCore.QRectF(
                inner.left(), inner.top(), max(12.0, inner.width() - mouse_width - 8.0), inner.height()
            )

    if show_keyboard:
        cells = []
        extra = []
        for key in keyboard_keys:
            cell = keyboard_cell_for_key(key)
            if cell is None:
                extra.append(key)
                continue
            cells.append((cell, key))
        if cells:
            min_c = min(cell.col for cell, _key in cells)
            min_r = min(cell.row for cell, _key in cells)
            max_c = max(cell.col + cell.colspan for cell, _key in cells)
            max_r = max(cell.row + cell.rowspan for cell, _key in cells)
            extra_rows = 1 if extra else 0
            grid_w = max(1, max_c - min_c)
            grid_h = max(1, max_r - min_r + extra_rows)
            gap = max(2.0, min(key_area.width(), key_area.height()) * 0.018)
            unit = min((key_area.width() - gap) / grid_w, (key_area.height() - gap) / grid_h)
            used_w = unit * grid_w
            used_h = unit * grid_h
            ox = key_area.left() + max(0.0, (key_area.width() - used_w) / 2.0)
            oy = key_area.top() + max(0.0, (key_area.height() - used_h) / 2.0)
            key_font = QtGui.QFont(font)
            key_font.setPixelSize(max(7, min(18, int(unit * 0.38))))
            for cell, key in cells:
                kx = ox + (cell.col - min_c) * unit + gap * 0.5
                ky = oy + (cell.row - min_r) * unit + gap * 0.5
                kw = cell.colspan * unit - gap
                kh = cell.rowspan * unit - gap
                cap = QtCore.QRectF(kx, ky, max(4.0, kw), max(4.0, kh))
                _paint_input_keycap(
                    painter, cap, style, cell_display_label(cell, key), key_lookup(key) in pressed, key_font
                )
            if extra:
                extra_unit = min(unit, (used_w - gap) / max(1, len(extra)))
                ey = oy + (max_r - min_r) * unit + gap * 0.5
                for index, key in enumerate(extra):
                    cap = QtCore.QRectF(
                        ox + index * extra_unit + gap * 0.5, ey, max(4.0, extra_unit - gap), max(4.0, unit - gap)
                    )
                    _paint_input_keycap(painter, cap, style, display_label(key), key_lookup(key) in pressed, key_font)
        elif extra:
            count = max(1, len(extra))
            cols = min(count, 8)
            rows = math.ceil(count / cols)
            unit_w = key_area.width() / cols
            unit_h = key_area.height() / rows
            key_font = QtGui.QFont(font)
            key_font.setPixelSize(max(7, min(16, int(min(unit_w, unit_h) * 0.35))))
            for index, key in enumerate(extra):
                col = index % cols
                row = index // cols
                cap = QtCore.QRectF(
                    key_area.left() + col * unit_w + 2,
                    key_area.top() + row * unit_h + 2,
                    max(4.0, unit_w - 4),
                    max(4.0, unit_h - 4),
                )
                _paint_input_keycap(painter, cap, style, display_label(key), key_lookup(key) in pressed, key_font)

    if show_mouse and mouse_area.width() > 8:
        mouse_font = QtGui.QFont(font)
        mouse_font.setPixelSize(max(7, min(14, int(mouse_area.width() * 0.09))))
        if normalize_mouse_graphic(style.get("mouse_graphic")) == "buttons":
            _paint_mouse_buttons(painter, mouse_area, style, selected_mouse, pressed, mouse_font)
        else:
            _paint_mouse_silhouette(painter, mouse_area, style, selected_mouse, pressed, mouse_font)

    if style.get("show_label", False):
        _draw_label(painter, item, rect)
    painter.restore()


def _draw_axis_arrow(
    painter: QtGui.QPainter,
    origin: QtCore.QPointF,
    tip: QtCore.QPointF,
    color,
    width: float,
    arrow_size: float | None = None,
    draw_arrow: bool = True,
):
    """Draw a shaft from origin to tip, with an optional triangular arrowhead at tip."""
    dx = tip.x() - origin.x()
    dy = tip.y() - origin.y()
    length = math.hypot(dx, dy)
    painter.setPen(_pen(color, width))
    painter.setBrush(QtCore.Qt.NoBrush)
    if length < 1.0:
        return
    ux, uy = dx / length, dy / length
    try:
        head = float(arrow_size) if arrow_size is not None else 7.0
    except TypeError, ValueError:
        head = 7.0
    head = max(0.0, head)
    # Stop the shaft short of the tip so the head does not sit under a thick line.
    shaft_end = tip
    if draw_arrow and head > 0.5 and length > head + 2.0:
        shaft_end = QtCore.QPointF(tip.x() - ux * head * 0.55, tip.y() - uy * head * 0.55)
    painter.drawLine(origin, shaft_end)
    if not draw_arrow or head < 0.5 or length < 4.0:
        return
    left = QtCore.QPointF(tip.x() - ux * head - uy * head * 0.38, tip.y() - uy * head + ux * head * 0.38)
    right = QtCore.QPointF(tip.x() - ux * head + uy * head * 0.38, tip.y() - uy * head - ux * head * 0.38)
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(qcolor(color, "#e6e8ec"))
    painter.drawPolygon(QtGui.QPolygonF([tip, left, right]))


def _axis_arrow_size(style: dict[str, Any], width: float) -> float:
    try:
        if style.get("arrow_size") is not None:
            return max(0.0, float(style.get("arrow_size")))
    except TypeError, ValueError:
        pass
    return 7.0


def _xyz_axis_sign(style: dict[str, Any], key: str) -> float:
    return -1.0 if style.get(key) else 1.0


def _xyz_axis_span(style: dict[str, Any]) -> float:
    try:
        span = float(style.get("axis_length") if style.get("axis_length") is not None else 0.30)
    except TypeError, ValueError:
        span = 0.30
    return max(0.12, min(0.48, span))


def _draw_xyz_bounds_box(painter: QtGui.QPainter, project, style: dict[str, Any]):
    """Wire cube for axis space −1…1 on each axis (optional translucent faces)."""
    if not style.get("show_bounds_box"):
        return

    def corner(sx: float, sy: float, sz: float) -> QtCore.QPointF:
        return project(sx, sy, sz)

    edges = (
        ((-1, -1, -1), (1, -1, -1)),
        ((-1, -1, 1), (1, -1, 1)),
        ((-1, 1, -1), (1, 1, -1)),
        ((-1, 1, 1), (1, 1, 1)),
        ((-1, -1, -1), (-1, 1, -1)),
        ((1, -1, -1), (1, 1, -1)),
        ((-1, -1, 1), (-1, 1, 1)),
        ((1, -1, 1), (1, 1, 1)),
        ((-1, -1, -1), (-1, -1, 1)),
        ((1, -1, -1), (1, -1, 1)),
        ((-1, 1, -1), (-1, 1, 1)),
        ((1, 1, -1), (1, 1, 1)),
    )
    fill = style.get("box_fill")
    if fill:
        # Six faces as translucent polygons (painter's projection order is fine for a light guide).
        faces = (
            ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)),
            ((-1, 1, -1), (1, 1, -1), (1, 1, 1), (-1, 1, 1)),
            ((-1, -1, -1), (-1, 1, -1), (-1, 1, 1), (-1, -1, 1)),
            ((1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)),
            ((-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1)),
            ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)),
        )
        color = qcolor(fill, "#20304040")
        if color.alpha() > 0:
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(color)
            for face in faces:
                painter.drawPolygon(QtGui.QPolygonF([corner(*p) for p in face]))
    try:
        width = max(0.5, float(style.get("box_width") or 1.2))
    except TypeError, ValueError:
        width = 1.2
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.setPen(_pen(style.get("box") or style.get("grid") or "#5a6a84", width))
    for a, b in edges:
        painter.drawLine(corner(*a), corner(*b))


def _draw_xyz_plane_grid(
    painter: QtGui.QPainter,
    project,
    style: dict[str, Any],
    half_extent: float = 1.0,
):
    """Grid on the horizontal plane (y = 0). Cartesian uses ±1; polar uses ±sphere R."""
    if not style.get("show_grid"):
        return
    try:
        half = float(half_extent)
    except TypeError, ValueError:
        half = 1.0
    half = max(1e-3, half)
    try:
        divisions = int(style.get("grid_divisions") or 4)
    except TypeError, ValueError:
        divisions = 4
    divisions = max(2, min(12, divisions))
    try:
        width = max(0.5, float(style.get("grid_width") or 1.0))
    except TypeError, ValueError:
        width = 1.0
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.setPen(_pen(style.get("grid") or "#2a3a55", width))
    step = (2.0 * half) / divisions
    t = -half
    for _ in range(divisions + 1):
        painter.drawLine(project(-half, 0.0, t), project(half, 0.0, t))
        painter.drawLine(project(t, 0.0, -half), project(t, 0.0, half))
        t += step


def _default_sphere_gradient(seed: str | None = None) -> dict[str, Any]:
    """Radial shading: light highlight → mid → dark rim (matte ball look)."""
    from .gradient import GRADIENT_TYPE

    base = qcolor(seed, "#b0b0b0")
    highlight = QtGui.QColor(base)
    highlight = highlight.lighter(175)
    highlight.setAlpha(max(base.alpha(), 220))
    mid = QtGui.QColor(base)
    shadow = QtGui.QColor(base)
    shadow = shadow.darker(170)
    return {
        "type": GRADIENT_TYPE,
        "style": "radial",
        "angle": 135.0,
        "scale": 130.0,
        "smoothness": 100.0,
        "stops": [
            {"pos": 0.0, "color": highlight.name(QtGui.QColor().NameFormat.HexArgb)},
            {"pos": 42.0, "color": mid.name(QtGui.QColor().NameFormat.HexArgb)},
            {"pos": 100.0, "color": shadow.name(QtGui.QColor().NameFormat.HexArgb)},
        ],
        "midpoints": [0.45, 0.55],
    }


def _sphere_fill_brush(style: dict[str, Any], ball: QtCore.QRectF) -> QtGui.QBrush | QtCore.Qt.BrushStyle:
    """Solid color or gradient for the ball. Solids get an automatic radial shade."""
    from .gradient import is_gradient, paint_value_brush

    fill = style.get("sphere")
    if fill in (None, ""):
        fill = style.get("sphere_fill")
    if is_gradient(fill):
        return paint_value_brush(fill, ball, "#b0b0b0")
    color = qcolor(fill, "#b0b0b0")
    if color.alpha() <= 0:
        return QtCore.Qt.NoBrush
    # Auto-shade so a flat swatch still reads as a sphere.
    return paint_value_brush(_default_sphere_gradient(color.name(QtGui.QColor().NameFormat.HexArgb)), ball, "#b0b0b0")


def _unit(vx: float, vy: float, vz: float) -> tuple[float, float, float]:
    mag = math.sqrt(vx * vx + vy * vy + vz * vz)
    if mag < 1e-9:
        return 0.0, 0.0, 0.0
    return vx / mag, vy / mag, vz / mag


def _polar_oblique_coeffs():
    """Cabinet oblique: +X screen-horizontal, +Y vertical, +Z toward bottom-left (Bloch-style)."""
    # True ortho with X horizontal and Y vertical collapses +Z onto the vertical —
    # that stacked +Y/+Z into one bipolar line. Oblique keeps all three readable.
    angle = math.radians(35.0)
    z_scale = 0.5  # cabinet foreshortening (far depth reads shorter)
    # −cos → +Z goes left; +sin → +Z goes down (toward the viewer in the diagram).
    return -z_scale * math.cos(angle), z_scale * math.sin(angle)


def _slerp_dirs(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    steps: int,
) -> list[tuple[float, float, float]]:
    """Short-arc directions from unit vector a to b."""
    ax, ay, az = _unit(*a)
    bx, by, bz = _unit(*b)
    dot = max(-1.0, min(1.0, ax * bx + ay * by + az * bz))
    if dot > 0.9995:
        return [(ax, ay, az), (bx, by, bz)]
    if dot < -0.9995:
        # Opposite — pick an arbitrary perpendicular pivot.
        if abs(ax) < 0.9:
            px, py, pz = _unit(0.0, -az, ay)
        else:
            px, py, pz = _unit(-ay, ax, 0.0)
        mid = _unit(px, py, pz)
        return _slerp_dirs(a, mid, max(2, steps // 2)) + _slerp_dirs(mid, b, max(2, steps // 2))[1:]
    omega = math.acos(dot)
    out = []
    for i in range(steps + 1):
        t = i / float(steps)
        s0 = math.sin((1.0 - t) * omega) / math.sin(omega)
        s1 = math.sin(t * omega) / math.sin(omega)
        out.append(_unit(s0 * ax + s1 * bx, s0 * ay + s1 * by, s0 * az + s1 * bz))
    return out


def _draw_projected_polyline(
    painter: QtGui.QPainter,
    project,
    points: list[tuple[float, float, float]],
    pen: QtGui.QPen,
):
    if len(points) < 2:
        return
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.setPen(pen)
    path = QtGui.QPainterPath(project(*points[0]))
    for pt in points[1:]:
        path.lineTo(project(*pt))
    painter.drawPath(path)


def _convex_hull_2d(points: list[QtCore.QPointF]) -> list[QtCore.QPointF]:
    """Monotone-chain convex hull of screen points (outline of the projected sphere)."""
    pts = sorted({(p.x(), p.y()) for p in points})
    if len(pts) <= 2:
        return [QtCore.QPointF(x, y) for x, y in pts]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    return [QtCore.QPointF(x, y) for x, y in hull]


def _sample_sphere_surface(radius: float, lat_steps: int = 16, lon_steps: int = 32) -> list[tuple[float, float, float]]:
    """3D points on the sphere of radius R (includes poles)."""
    pts: list[tuple[float, float, float]] = []
    for i in range(lat_steps + 1):
        el = -math.pi / 2.0 + math.pi * i / lat_steps
        ce = math.cos(el) * radius
        se = math.sin(el) * radius
        if i == 0 or i == lat_steps:
            pts.append((0.0, se, 0.0))
            continue
        for j in range(lon_steps):
            az = 2.0 * math.pi * j / lon_steps
            pts.append((ce * math.cos(az), se, ce * math.sin(az)))
    return pts


def _draw_xyz_sphere(
    painter: QtGui.QPainter,
    project,
    style: dict[str, Any],
    radius: float = 1.0,
    draw_equator: bool = False,
    screen_radius: float | None = None,
    view_cam: tuple[float, float, float] | None = None,
):
    """Fill the projected 3D sphere of radius R; equator is the y=0 great circle of that same R."""
    if not style.get("show_sphere"):
        return
    try:
        radius = float(radius)
    except TypeError, ValueError:
        radius = 1.0
    if radius < 1e-4:
        return
    origin = project(0.0, 0.0, 0.0)
    # Orthographic polar: silhouette is a circle. Oblique xyz: great-circle hull.
    if screen_radius is not None and screen_radius > 1e-3:
        path = QtGui.QPainterPath()
        path.addEllipse(origin, screen_radius, screen_radius)
        bounds = path.boundingRect()
    else:
        kx, ky, kz = _unit(-0.72, -0.42, -1.0)
        if abs(kx) < 0.9:
            ux, uy, uz = _unit(0.0, -kz, ky)
        else:
            ux, uy, uz = _unit(-ky, kx, 0.0)
        vx, vy, vz = _unit(ky * uz - kz * uy, kz * ux - kx * uz, kx * uy - ky * ux)
        path = QtGui.QPainterPath()
        steps = 96
        for i in range(steps):
            t = 2.0 * math.pi * i / steps
            c, s = math.cos(t), math.sin(t)
            p = project(
                radius * (c * ux + s * vx),
                radius * (c * uy + s * vy),
                radius * (c * uz + s * vz),
            )
            if i == 0:
                path.moveTo(p)
            else:
                path.lineTo(p)
        path.closeSubpath()
        bounds = path.boundingRect()
    if bounds.width() < 1e-3 or bounds.height() < 1e-3:
        return
    from .gradient import is_gradient, paint_value_brush

    fill = style.get("sphere")
    if fill in (None, ""):
        fill = style.get("sphere_fill")
    painter.setPen(QtCore.Qt.NoPen)
    if is_gradient(fill):
        brush = paint_value_brush(fill, bounds, "#b0b0b0")
        if brush == QtCore.Qt.NoBrush:
            return
        painter.setBrush(brush)
        painter.drawPath(path)
    else:
        base = qcolor(fill, "#b0b0b0")
        if base.alpha() <= 0:
            return
        screen_r = screen_radius if screen_radius is not None else max(bounds.width(), bounds.height()) * 0.5
        hx = origin.x() - screen_r * 0.22
        hy = origin.y() - screen_r * 0.28
        grad = QtGui.QRadialGradient(QtCore.QPointF(hx, hy), screen_r * 1.2)
        highlight = QtGui.QColor(base.lighter(180))
        highlight.setAlpha(max(base.alpha(), 230))
        shadow = QtGui.QColor(base.darker(175))
        shadow.setAlpha(base.alpha())
        grad.setColorAt(0.0, highlight)
        grad.setColorAt(0.45, base)
        grad.setColorAt(1.0, shadow)
        painter.setBrush(QtGui.QBrush(grad))
        painter.drawPath(path)
    # Equator on the sphere: y = 0, x² + z² = R² (same R as the silhouette).
    if draw_equator and style.get("show_sphere_equator", True):
        try:
            eq_w = max(0.8, float(style.get("sphere_width") or 1.2))
        except TypeError, ValueError:
            eq_w = 1.2
        eq_color = style.get("sphere_border") or style.get("axis") or "#2c4a6e"
        if qcolor(eq_color, "#00000000").alpha() <= 0:
            eq_color = "#2c4a6e"
        steps = 64
        painter.setBrush(QtCore.Qt.NoBrush)
        for i in range(steps):
            a0 = 2.0 * math.pi * i / steps
            a1 = 2.0 * math.pi * (i + 1) / steps
            x0, z0 = radius * math.cos(a0), radius * math.sin(a0)
            x1, z1 = radius * math.cos(a1), radius * math.sin(a1)
            p0 = project(x0, 0.0, z0)
            p1 = project(x1, 0.0, z1)
            if screen_radius is not None:
                p0 = _clamp_to_screen_disk(origin, p0, screen_radius)
                p1 = _clamp_to_screen_disk(origin, p1, screen_radius)
            # Front (+Z toward viewer) solid; back dashed.
            mid_z = (z0 + z1) * 0.5
            pen = _pen(eq_color, eq_w)
            pen.setStyle(QtCore.Qt.SolidLine if mid_z >= 0.0 else QtCore.Qt.DashLine)
            painter.setPen(pen)
            painter.drawLine(p0, p1)
    rim = style.get("sphere_border")
    if rim not in (None, "") and qcolor(rim, "#00000000").alpha() > 0:
        try:
            rim_w = max(0.5, float(style.get("sphere_width") or 1.0))
        except TypeError, ValueError:
            rim_w = 1.0
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(_pen(rim, rim_w))
        painter.drawPath(path)


def _clamp_to_screen_disk(
    origin: QtCore.QPointF,
    point: QtCore.QPointF,
    screen_r: float,
) -> QtCore.QPointF:
    """Keep a projected surface point on/inside the decorative circular ball."""
    if screen_r < 1e-3:
        return point
    dx = point.x() - origin.x()
    dy = point.y() - origin.y()
    mag = math.hypot(dx, dy)
    if mag <= screen_r or mag < 1e-9:
        return point
    return QtCore.QPointF(origin.x() + screen_r * dx / mag, origin.y() + screen_r * dy / mag)


def _draw_front_back_polyline(
    painter: QtGui.QPainter,
    origin: QtCore.QPointF,
    points_3d: list[tuple[float, float, float]],
    project,
    color,
    width: float,
    screen_radius: float | None = None,
):
    """Draw a sphere curve solid on the +Z (front) side and dashed on the back."""
    if len(points_3d) < 2:
        return
    screen_pts: list[QtCore.QPointF] = []
    for p in points_3d:
        sp = project(*p)
        if screen_radius is not None:
            sp = _clamp_to_screen_disk(origin, sp, screen_radius)
        screen_pts.append(sp)
    painter.setBrush(QtCore.Qt.NoBrush)
    for i in range(len(points_3d) - 1):
        mid_z = (points_3d[i][2] + points_3d[i + 1][2]) * 0.5
        pen = _pen(color, width)
        pen.setStyle(QtCore.Qt.SolidLine if mid_z >= 0.0 else QtCore.Qt.DashLine)
        painter.setPen(pen)
        painter.drawLine(screen_pts[i], screen_pts[i + 1])


def _draw_polar_projections(
    painter: QtGui.QPainter,
    project,
    style: dict[str, Any],
    x: float,
    y: float,
    z: float,
    tip_radius: float,
    screen_radius: float | None = None,
):
    """Polar only: meridian through the tip + radial on the plane out to the equator."""
    if tip_radius < 1e-4:
        return
    origin = project(0.0, 0.0, 0.0)
    try:
        path_w = float(
            style.get("projection_width")
            if style.get("projection_width") is not None
            else (style.get("needle_width") or 2.0)
        )
    except TypeError, ValueError:
        path_w = 2.0
    path_w = max(0.8, path_w)
    color = style.get("projection") or style.get("indicator") or "#ff5a3c"
    painter.setBrush(QtCore.Qt.NoBrush)

    # Meridian on the sphere through the tip (north → tip → equator).
    north = (0.0, 1.0, 0.0)
    tip_dir = _unit(x, y, z)
    eq_dir = _unit(x, 0.0, z)
    if eq_dir[0] == 0.0 and eq_dir[2] == 0.0:
        eq_dir = (1.0, 0.0, 0.0)
    eq_on = (eq_dir[0] * tip_radius, 0.0, eq_dir[2] * tip_radius)
    meridian = [
        (d[0] * tip_radius, d[1] * tip_radius, d[2] * tip_radius)
        for d in (_slerp_dirs(north, tip_dir, 20) + _slerp_dirs(tip_dir, eq_dir, 14)[1:])
    ]
    _draw_front_back_polyline(painter, origin, meridian, project, color, path_w, screen_radius)

    if style.get("show_projection", True):
        # Plane radial to the equator (same azimuth) — clamp so it cannot leave the ball.
        end = project(*eq_on)
        if screen_radius is not None:
            end = _clamp_to_screen_disk(origin, end, screen_radius)
        pen = _pen(color, path_w)
        pen.setStyle(QtCore.Qt.SolidLine if eq_on[2] >= 0.0 else QtCore.Qt.DashLine)
        painter.setPen(pen)
        painter.drawLine(origin, end)


def _polar_to_cartesian(azimuth: float, elevation: float, range_v: float) -> tuple[float, float, float]:
    """Map centered axes to Cartesian. Azimuth ±180°, elevation ±90°, range −1…1 → 0…1."""
    az = float(azimuth) * math.pi
    el = float(elevation) * (math.pi / 2.0)
    r = max(0.0, min(1.0, (float(range_v) + 1.0) * 0.5))
    ce = math.cos(el)
    return r * ce * math.cos(az), r * math.sin(el), r * ce * math.sin(az)


def _paint_3d_axes_body(
    painter: QtGui.QPainter,
    item: dict[str, Any],
    x: float,
    y: float,
    z: float,
    sx: float,
    sy: float,
    sz: float,
    mode: str = "cartesian",
):
    """Shared 3D frame: box, grid, sphere, axes, projection + vector, tip dot."""
    style = item.get("style") or {}
    polar = mode == "polar"
    rect = widget_rect(item)
    painter.setPen(_pen(style.get("border"), _border_w(style)))
    painter.setBrush(fill_brush(style.get("fill"), "#121826", rect=rect))
    try:
        radius = max(0.0, float(style.get("corner_radius")))
    except TypeError, ValueError:
        radius = 6.0
    painter.drawRoundedRect(rect, radius, radius)
    inner = _inner_rect(rect, style)
    center = inner.center()
    scale = min(inner.width(), inner.height()) * _xyz_axis_span(style)
    if polar:
        # Textbook Bloch layout: round ball + oblique axes (X right, Y up, Z out).
        _zx, _zy = _polar_oblique_coeffs()

        def project(ax: float, ay: float, az: float) -> QtCore.QPointF:
            return QtCore.QPointF(
                center.x() + scale * (ax + az * _zx),
                center.y() + scale * (-ay + az * _zy),
            )

    else:

        def project(ax: float, ay: float, az: float) -> QtCore.QPointF:
            return QtCore.QPointF(
                center.x() + scale * (ax - az * 0.72),
                center.y() + scale * (-ay + az * 0.42),
            )

    tip_radius = math.sqrt(x * x + y * y + z * z)
    origin = project(0.0, 0.0, 0.0)
    # Polar: axes/grid stay on the unit frame. Sphere + tip/vector scale with range only.
    frame_r = 1.0
    if polar and style.get("show_sphere"):
        sphere_radius = tip_radius if tip_radius >= 1e-4 else 0.2
    else:
        sphere_radius = tip_radius
    polar_screen_r = (scale * sphere_radius) if polar else None
    tip = project(x, y, z)
    if polar_screen_r is not None:
        tip = _clamp_to_screen_disk(origin, tip, polar_screen_r)

    if not polar:
        _draw_xyz_bounds_box(painter, project, style)
    # Polar: draw a true circle (projected oblique sphere is an ellipse — looks wrong).
    _draw_xyz_sphere(
        painter,
        project,
        style,
        sphere_radius,
        draw_equator=polar,
        screen_radius=polar_screen_r,
        view_cam=(0.0, 0.0, 1.0) if polar else None,
    )
    # Polar grid stays on the fixed unit plane (not tied to range).
    _draw_xyz_plane_grid(painter, project, style, half_extent=frame_r if polar else 1.0)

    try:
        axis_width = float(style.get("axis_width") if style.get("axis_width") is not None else 0.5)
    except TypeError, ValueError:
        axis_width = 0.5
    axis_width = max(0.5, axis_width)
    axis_color = style.get("axis") or style.get("border") or "#e6e8ec"
    show_arrows = bool(style.get("show_axis_arrows", True))
    arrow_size = _axis_arrow_size(style, axis_width)
    for axis, sign in (
        ((1.0, 0.0, 0.0), sx),
        ((0.0, 1.0, 0.0), sy),
        ((0.0, 0.0, 1.0), sz),
    ):
        if polar:
            # Positive rays on the fixed unit frame — not scaled by range.
            tail = origin
            head = project(*(frame_r * sign * part for part in axis))
        else:
            tail = project(*(-0.85 * sign * part for part in axis))
            head = project(*(1.08 * sign * part for part in axis))
        _draw_axis_arrow(
            painter,
            tail,
            head,
            axis_color,
            axis_width,
            arrow_size=arrow_size,
            draw_arrow=show_arrows,
        )

    if polar:
        # Meridian / plane radial follow the tip sphere (range), not the unit frame.
        _draw_polar_projections(
            painter,
            project,
            style,
            x,
            y,
            z,
            sphere_radius if tip_radius >= 1e-4 else tip_radius,
            screen_radius=polar_screen_r,
        )
    elif style.get("show_projection", True):
        foot = project(x, 0.0, z)
        on_x = project(x, 0.0, 0.0)
        on_z = project(0.0, 0.0, z)
        try:
            path_w = float(
                style.get("projection_width")
                if style.get("projection_width") is not None
                else (style.get("needle_width") or 2.5)
            )
        except TypeError, ValueError:
            path_w = 2.5
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(
            _pen(
                style.get("projection") or style.get("indicator") or "#ff5a3c",
                max(1.0, path_w),
            )
        )
        painter.drawLine(tip, foot)
        painter.drawLine(foot, on_x)
        painter.drawLine(foot, on_z)
    if style.get("show_vector", False) or polar:
        try:
            vec_w = float(
                style.get("vector_width")
                if style.get("vector_width") is not None
                else (style.get("projection_width") or style.get("needle_width") or 2.5)
            )
        except TypeError, ValueError:
            vec_w = 2.5
        vec_color = style.get("vector") or style.get("indicator") or "#ff5a3c"
        _draw_axis_arrow(
            painter,
            origin,
            tip,
            vec_color,
            max(1.0, vec_w),
            arrow_size=_axis_arrow_size(style, vec_w) * 0.85,
            draw_arrow=bool(style.get("show_vector_arrow", True)),
        )
    _draw_dot_crosshair(painter, inner, tip.x(), tip.y(), style)
    _indicator(painter, tip, style)
    _draw_label(painter, item, rect)


def paint_axis_xyz(painter: QtGui.QPainter, item: dict[str, Any], value):
    """3D axis frame. X right, Y up, Z down-left. Drop to Y=0, then project to X and Z."""
    style = item.get("style") or {}
    x, y, z = _xyz(value)
    x, y, z = _deadzone(x, style), _deadzone(y, style), _deadzone(z, style)
    sx = _xyz_axis_sign(style, "invert_x")
    sy = _xyz_axis_sign(style, "invert_y")
    sz = _xyz_axis_sign(style, "invert_z")
    x, y, z = sx * x, sy * y, sz * z
    painter.save()
    painter.setOpacity(_opacity(style))
    _paint_3d_axes_body(painter, item, x, y, z, sx, sy, sz, mode="cartesian")
    painter.restore()


def paint_axis_polar(painter: QtGui.QPainter, item: dict[str, Any], value):
    """3D polar: azimuth + elevation + range with spherical projection diagram."""
    style = item.get("style") or {}
    az, el, rng = _xyz(value)
    az, el, rng = _deadzone(az, style), _deadzone(el, style), _deadzone(rng, style)
    sx = _xyz_axis_sign(style, "invert_x")
    sy = _xyz_axis_sign(style, "invert_y")
    sz = _xyz_axis_sign(style, "invert_z")
    az, el, rng = sx * az, sy * el, sz * rng
    x, y, z = _polar_to_cartesian(az, el, rng)
    painter.save()
    painter.setOpacity(_opacity(style))
    _paint_3d_axes_body(painter, item, x, y, z, sx, sy, 1.0, mode="polar")
    painter.restore()


def _radar_style_float(style: dict[str, Any], key: str, default: float) -> float:
    try:
        return float(style.get(key) if style.get(key) is not None else default)
    except TypeError, ValueError:
        return default


def _radar_map_axis(value: float, lo: float, hi: float) -> float:
    """Map a centered axis (−1…1) onto [lo, hi]."""
    t = max(0.0, min(1.0, (_clamp(value) + 1.0) * 0.5))
    return lo + (hi - lo) * t


def _radar_axis_from_mapped(mapped: float, lo: float, hi: float) -> float:
    """Inverse of `_radar_map_axis`."""
    span = hi - lo
    if abs(span) < 1e-9:
        return 0.0
    t = max(0.0, min(1.0, (float(mapped) - lo) / span))
    return _clamp(t * 2.0 - 1.0)


def _radar_point(origin: QtCore.QPointF, travel: float, angle_off_deg: float) -> QtCore.QPointF:
    """0° = up (nose), positive = right (clockwise)."""
    rad = math.radians(angle_off_deg)
    return QtCore.QPointF(
        origin.x() + travel * math.sin(rad),
        origin.y() - travel * math.cos(rad),
    )


def paint_axis_radar(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Plan-position radar FoV: angle off, field of regard, and range. No tip dot."""
    style = item.get("style") or {}
    angle_v, for_v, range_v = _xyz(value)
    sx = _xyz_axis_sign(style, "invert_x")
    sy = _xyz_axis_sign(style, "invert_y")
    sz = _xyz_axis_sign(style, "invert_z")
    angle_v, for_v, range_v = sx * angle_v, sy * for_v, sz * range_v

    slew_l = _radar_style_float(style, "slew_left_deg", -60.0)
    slew_r = _radar_style_float(style, "slew_right_deg", 60.0)
    if slew_l > slew_r:
        slew_l, slew_r = slew_r, slew_l
    for_min = max(10.0, min(180.0, _radar_style_float(style, "for_min_deg", 10.0)))
    for_max = max(for_min, min(180.0, _radar_style_float(style, "for_max_deg", 180.0)))
    range_min = _radar_style_float(style, "range_min", 0.0)
    range_max = _radar_style_float(style, "range_max", 100.0)
    if range_max < range_min:
        range_min, range_max = range_max, range_min

    angle_off = _radar_map_axis(angle_v, slew_l, slew_r)
    for_half = _radar_map_axis(for_v, for_min, for_max)
    range_now = _radar_map_axis(range_v, range_min, range_max)

    rect = widget_rect(item)
    painter.save()
    painter.setOpacity(_opacity(style))
    side = min(rect.width(), rect.height())
    circle = QtCore.QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side)
    painter.setPen(_pen(style.get("border"), _border_w(style, 1.5)))
    painter.setBrush(fill_brush(style.get("fill"), "#0a1220", rect=circle))
    painter.drawEllipse(circle)

    origin = circle.center()
    travel = max(8.0, min(circle.width(), circle.height()) / 2.0 - 2.0)
    try:
        rings = max(1, min(12, int(style.get("ring_count") or 5)))
    except TypeError, ValueError:
        rings = 5
    _draw_ring_grid(painter, circle, style, rings)
    _draw_crosshairs(painter, circle, style)

    # Cardinal rays (nose up) with optional end arrows — positive only from center.
    try:
        axis_w = max(0.5, float(style.get("axis_width") if style.get("axis_width") is not None else 0.5))
    except TypeError, ValueError:
        axis_w = 0.5
    axis_color = style.get("axis") or style.get("border") or "#e6e8ec"
    show_arrows = bool(style.get("show_axis_arrows", True))
    arrow_size = _axis_arrow_size(style, axis_w)
    for deg in (0.0, 90.0, -90.0, 180.0):
        _draw_axis_arrow(
            painter,
            origin,
            _radar_point(origin, travel, deg),
            axis_color,
            axis_w,
            arrow_size=arrow_size,
            draw_arrow=show_arrows,
        )

    if style.get("show_slew_limits", True):
        lim_pen = _pen(
            style.get("projection") or "#ff5a3c", max(1.0, _radar_style_float(style, "projection_width", 1.5))
        )
        lim_pen.setStyle(QtCore.Qt.DotLine)
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(lim_pen)
        painter.drawLine(origin, _radar_point(origin, travel, slew_l))
        painter.drawLine(origin, _radar_point(origin, travel, slew_r))

    span = max(1e-6, range_max - range_min)
    range_t = max(0.0, min(1.0, (range_now - range_min) / span))
    fov_r = max(4.0, travel * range_t)
    left_deg = angle_off - for_half
    right_deg = angle_off + for_half
    # Qt arc: 0° = east, positive = CCW. Our 0° = up → Qt 90°; CW right → negative span.
    start_qt = 90.0 - left_deg
    span_qt = -(right_deg - left_deg)

    wedge = QtGui.QPainterPath()
    wedge.moveTo(origin)
    if for_half >= 179.9:
        wedge.addEllipse(origin, fov_r, fov_r)
    else:
        arc_rect = QtCore.QRectF(origin.x() - fov_r, origin.y() - fov_r, fov_r * 2.0, fov_r * 2.0)
        wedge.arcTo(arc_rect, start_qt, span_qt)
        wedge.closeSubpath()

    fov_fill = style.get("fov_fill")
    if fov_fill not in (None, "") and qcolor(fov_fill, "#00000000").alpha() > 0:
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(qcolor(fov_fill, "#40ff5a3c"))
        painter.drawPath(wedge)
        if style.get("show_fov_scan", True) and for_half < 179.9:
            # Light scan lines inside the wedge (reference cue).
            scan = qcolor(style.get("fov") or "#ff5a3c", "#ff5a3c")
            scan.setAlpha(max(40, min(120, scan.alpha() // 2 if scan.alpha() else 70)))
            painter.setPen(_pen(scan, 1.0))
            steps = max(4, min(24, int(for_half / 6.0) + 3))
            for i in range(1, steps):
                t = i / float(steps)
                a = left_deg + (right_deg - left_deg) * t
                painter.drawLine(origin, _radar_point(origin, fov_r, a))

    try:
        fov_w = max(1.0, float(style.get("fov_width") if style.get("fov_width") is not None else 2.0))
    except TypeError, ValueError:
        fov_w = 2.0
    fov_color = style.get("fov") or style.get("indicator") or "#ff5a3c"
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.setPen(_pen(fov_color, fov_w))
    if for_half >= 179.9:
        painter.drawEllipse(origin, fov_r, fov_r)
    else:
        painter.drawLine(origin, _radar_point(origin, fov_r, left_deg))
        painter.drawLine(origin, _radar_point(origin, fov_r, right_deg))
        painter.drawArc(
            QtCore.QRectF(origin.x() - fov_r, origin.y() - fov_r, fov_r * 2.0, fov_r * 2.0),
            int(start_qt * 16),
            int(span_qt * 16),
        )
    # Bore-sight ray (angle off).
    painter.setPen(_pen(fov_color, max(1.0, fov_w * 0.85)))
    painter.drawLine(origin, _radar_point(origin, fov_r, angle_off))

    _draw_label(painter, item, rect)
    painter.restore()


def paint_axis_ternary(painter: QtGui.QPainter, item: dict[str, Any], value):
    """Power triangle. No square chrome — fill/border apply to the triangle. Dot uses shared indicator style."""
    from .gradient import is_gradient

    style = item.get("style") or {}
    rect = widget_rect(item)
    x, y, z = _xyz(value)
    painter.save()
    painter.setOpacity(_opacity(style))
    top, left, right = _ternary_triangle(item)
    centroid = _ternary_centroid(top, left, right)
    tri = QtGui.QPolygonF([top, left, right])
    fill = style.get("fill")
    brush = fill_brush(fill, "#00000000", rect=rect)
    # Transparent fill → no triangle body; border still outlines the edges.
    if not is_gradient(fill) and qcolor(fill, "#00000000").alpha() <= 0:
        painter.setBrush(QtCore.Qt.NoBrush)
    else:
        painter.setBrush(brush)
    border_w = max(1.0, _border_w(style, 1.8))
    if style.get("border_enabled", True):
        painter.setPen(_pen(style.get("border") or "#e6e8ec", border_w))
    else:
        painter.setPen(QtCore.Qt.NoPen)
    painter.drawPolygon(tri)
    try:
        axis_width = float(style.get("axis_width") if style.get("axis_width") is not None else 0.5)
    except TypeError, ValueError:
        axis_width = 0.5
    axis_width = max(0.5, axis_width)
    axis_color = style.get("axis") or style.get("crosshair") or style.get("border") or "#e6e8ec"
    show_arrows = bool(style.get("show_axis_arrows", True))
    arrow_size = _axis_arrow_size(style, axis_width)
    for tip in (top, left, right):
        _draw_axis_arrow(
            painter,
            centroid,
            tip,
            axis_color,
            axis_width,
            arrow_size=arrow_size,
            draw_arrow=show_arrows,
        )
    live = _ternary_point(top, left, right, x, y, z)
    _draw_dot_crosshair(painter, rect, live.x(), live.y(), style)
    _indicator(painter, live, style)
    _draw_label(painter, item, rect)
    painter.restore()


_PAINTERS = {
    "custom_gauge": paint_gauge,
    "custom_button": paint_custom_button,
    "axis_bar": paint_axis_bar,
    "axis_radio": paint_axis_radio,
    "axis_fader": paint_axis_fader,
    "axis_radial": paint_axis_radial,
    "axis_encoder": paint_axis_encoder,
    "axis_paddle": paint_axis_paddle,
    "axis_dial": paint_axis_radial,
    "axis_stick_square": paint_axis_stick_square,
    "axis_stick_circle": paint_axis_stick_circle,
    "axis_crosshair": paint_axis_crosshair,
    "axis_mouse": paint_axis_mouse,
    "axis_xyz": paint_axis_xyz,
    "axis_polar": paint_axis_polar,
    "axis_ternary": paint_axis_ternary,
    "axis_radar": paint_axis_radar,
    "axis_graph": paint_axis_graph,
    "axis_bars": paint_axis_bars,
    "history": paint_history,
    "button": paint_button,
    "push_button": paint_push_button,
    "gps_button": paint_gps_button,
    "display_button": paint_display_button,
    "led": paint_led,
    "speed_tape": paint_hud_tape,
    "altitude_tape": paint_hud_tape,
    "heading_tape": paint_hud_tape,
    "toggle": paint_toggle,
    "hat": paint_hat,
    "switch_4way": paint_switch_4way,
    "switch_2way": paint_switch_2way,
    "switch_3way": paint_switch_3way,
    "rocker_2way": paint_rocker,
    "rocker_3way": paint_rocker,
    "metal_rocker": paint_rocker,
    "rotary_knob": paint_cockpit_knob,
    "dual_shaft_knob": paint_dual_shaft_knob,
    **dict.fromkeys(AIRBUS_ROTARY_TYPES, paint_airbus_knob),
    **dict.fromkeys(BOEING_ROTARY_TYPES, paint_boeing_knob),
    **dict.fromkeys(THUMBWHEEL_TYPES, paint_thumbwheel),
    "selector_knob": paint_cockpit_knob,
    "efis_range_knob": paint_cockpit_knob,
    "cockpit_panel": paint_cockpit_panel,
    "label": paint_label,
    "backlit_label": paint_backlit_label,
    "segment_display": paint_segment_display,
    "sys_stats": paint_sys_stats,
    "stopwatch": paint_stopwatch,
    "input_display": paint_input_display,
    "shape": paint_shape,
    "panel": paint_shape,
    "image": paint_image,
    "svg": paint_image,
    "application": paint_application,
    "remote_view": paint_remote_view,
    "streamdeck": paint_streamdeck,
    "browser": paint_browser,
    "efb": paint_efb,
    "ocr": paint_ocr,
}


def paint_widget(
    painter: QtGui.QPainter,
    item: dict[str, Any],
    value,
    *,
    draw_shadow: bool = True,
    crop_ghost: bool = False,
    enabled: bool = True,
):
    if not item.get("visible", True):
        # Editor-hidden widgets stay off the canvas. A runtime show can still paint
        # them on the live overlay without changing the saved flag.
        from .bindings import widget_is_live_visible

        if not widget_is_live_visible(item):
            return
    from .blink import blink_paint_item

    item = blink_paint_item(item, value.values if isinstance(value, GaugeReading) else value) or item
    fn = _PAINTERS.get(item.get("type"), paint_button)
    # Always isolate widget paint so a mid-draw exception cannot leave the
    # caller's QPainter with an unbalanced save stack (QBackingStore spam).
    painter.save()
    try:
        if not enabled:
            painter.setOpacity(painter.opacity() * 0.45)
        if abs(widget_rotation_deg(item)) >= 0.001:
            apply_widget_rotation(painter, item)
        active = crop_is_active(item)
        if active and crop_ghost:
            painter.save()
            painter.setOpacity(painter.opacity() * 0.5)
            fn(painter, item, value)
            painter.restore()
        if draw_shadow:
            paint_widget_drop_shadow(painter, item)
        if active:
            # Several painters (application capture included) replace or disable
            # the painter clip. Render the full widget offscreen, then copy the crop.
            _paint_cropped_body(painter, item, value, fn)
            _paint_crop_border(painter, item, cropped_rect(item))
        else:
            fn(painter, item, value)
    except Exception:
        syslog.exception(f"OBS OVERLAY: paint failed for {item.get('type')} id={item.get('id')}")
    finally:
        painter.restore()


def _math_angle_deg(px: float, py: float, cx: float, cy: float) -> float:
    """0° = east, counter-clockwise, Y up (matches paint_axis_radial / encoder)."""
    return math.degrees(math.atan2(-(py - cy), px - cx))


def _undo_invert_display(item: dict[str, Any], axis: float) -> float:
    if (item.get("style") or {}).get("invert_display"):
        return -axis
    return axis


def value_from_point(item: dict[str, Any], x: float, y: float):
    """Map a scene point onto the value the widget would display (before binding invert)."""
    widget_type = item.get("type")
    style = item.get("style") or {}
    local = scene_to_widget_local(item, x, y)
    x, y = local.x(), local.y()
    rect = widget_rect(item)
    if widget_type in (
        "label",
        "backlit_label",
        "segment_display",
        "panel",
        "shape",
        "image",
        "svg",
        "application",
        "remote_view",
        "streamdeck",
        "browser",
        "efb",
        "ocr",
        "button",
        "push_button",
        "gps_button",
        "display_button",
        "rotary_knob",
        "dual_shaft_knob",
        *AIRBUS_ROTARY_TYPES,
        *BOEING_ROTARY_TYPES,
        "thumbwheel",
        "cockpit_panel",
        "axis_mouse",
        "axis_graph",
        "axis_bars",
        "history",
        "sys_stats",
        "stopwatch",
    ):
        return None
    if widget_type == "input_display":
        from .input_display import input_display_key_at_point

        return input_display_key_at_point(item, x, y)
    if widget_type == "toggle":
        vertical = str(style.get("orientation") or "horizontal").casefold() == "vertical"
        t = (y - rect.y()) / max(1.0, rect.height()) if vertical else (x - rect.x()) / max(1.0, rect.width())
        return "on" if t >= 0.5 else "off"
    if widget_type in SELECTOR_KNOB_TYPES:
        offset = local - rect.center()
        angle = math.degrees(math.atan2(offset.x(), -offset.y()))
        positions = switch_positions(item)
        angles = _selector_angles(len(positions))
        index = min(range(len(angles)), key=lambda index: abs((angle - angles[index] + 180) % 360 - 180))
        return positions[index]
    if widget_type in ROCKER_WIDGET_TYPES:
        gear = widget_type == "rocker_2way" and style.get("aircraft_landing_gear")
        vertical = gear or style.get("orientation") != "horizontal"
        offset = y - rect.y() if vertical else x - rect.x()
        length = rect.height() if vertical else rect.width()
        positions = switch_positions(widget_type)
        index = int(offset / max(1.0, length) * len(positions))
        return positions[max(0, min(index, len(positions) - 1))]
    if widget_type == "switch_4way":
        geo = _switch_4way_geometry(item)
        cx, cy = geo["cx"], geo["cy"]
        dx = x - cx
        dy = cy - y
        if math.hypot(dx, dy) <= geo["center_r"]:
            return "center"
        if abs(dx) >= abs(dy):
            return "e" if dx > 0 else "w"
        return "n" if dy > 0 else "s"
    if widget_type == "switch_2way":
        style_app = normalize_switch_appearance((style.get("switch_appearance") or "arrows"))
        if style_app != "bars":
            geo = _switch_4way_geometry(item)
            cx, cy = geo["cx"], geo["cy"]
            dx = x - cx
            dy = cy - y
            if math.hypot(dx, dy) <= geo["center_r"]:
                return "center"
            first, second = switch_2way_cardinal_slots(item)
            if first in ("n", "s"):
                cardinal = "n" if dy > 0 else "s"
            else:
                cardinal = "e" if dx > 0 else "w"
            return switch_2way_cardinal_to_value(item, cardinal) or None
        vertical = (style.get("orientation") or "vertical").casefold() != "horizontal"
        t = (y - rect.y()) / max(1.0, rect.height()) if vertical else (x - rect.x()) / max(1.0, rect.width())
        if t < 1.0 / 3.0:
            return "a"
        if t > 2.0 / 3.0:
            return "b"
        return "center"
    if widget_type == "switch_3way":
        vertical = (style.get("orientation") or "vertical").casefold() != "horizontal"
        t = (y - rect.y()) / max(1.0, rect.height()) if vertical else (x - rect.x()) / max(1.0, rect.width())
        if t < 1.0 / 3.0:
            return "up"
        if t > 2.0 / 3.0:
            return "down"
        return "center"
    if widget_type == "hat":
        cx, cy = rect.center().x(), rect.center().y()
        dx = x - cx
        dy = cy - y
        dead = min(rect.width(), rect.height()) * 0.18
        if math.hypot(dx, dy) < dead:
            return (0, 0)
        eight = int(style.get("hat_positions") or 4) >= 8
        if eight:
            nx = 0 if abs(dx) < dead * 0.55 else (1 if dx > 0 else -1)
            ny = 0 if abs(dy) < dead * 0.55 else (1 if dy > 0 else -1)
            if nx == 0 and ny == 0:
                if abs(dx) >= abs(dy):
                    nx = 1 if dx > 0 else -1
                else:
                    ny = 1 if dy > 0 else -1
            return (nx, ny)
        if abs(dx) >= abs(dy):
            return (1 if dx > 0 else -1, 0)
        return (0, 1 if dy > 0 else -1)
    if widget_type in ("axis_stick_square", "axis_stick_circle", "axis_crosshair"):
        if widget_type == "axis_stick_square":
            inner = _inner_rect(rect, style)
            hw = max(1.0, inner.width() / 2.0)
            hh = max(1.0, inner.height() / 2.0)
            ax = _clamp((x - inner.center().x()) / hw)
            ay = _clamp((y - inner.center().y()) / hh)
        else:
            side = min(rect.width(), rect.height())
            radius = max(1.0, side / 2.0)
            if widget_type == "axis_crosshair":
                radius = max(8.0, radius - 2)
            ax = (x - rect.center().x()) / radius
            ay = (y - rect.center().y()) / radius
            mag = math.hypot(ax, ay)
            if mag > 1.0:
                ax /= mag
                ay /= mag
        return (_clamp(ax), _clamp(ay))
    if widget_type == "axis_radar":
        # Drag sets angle off + range; FoR stays at mid (0) — use the axis binding for FoR width.
        style = item.get("style") or {}
        cx, cy = rect.center().x(), rect.center().y()
        side = min(rect.width(), rect.height())
        travel = max(8.0, side / 2.0 - 2.0)
        dx = x - cx
        dy = cy - y
        dist = math.hypot(dx, dy)
        # 0° = up, positive = right (CW)
        angle_off = math.degrees(math.atan2(dx, -dy)) if dist > 1e-6 else 0.0
        slew_l = _radar_style_float(style, "slew_left_deg", -60.0)
        slew_r = _radar_style_float(style, "slew_right_deg", 60.0)
        if slew_l > slew_r:
            slew_l, slew_r = slew_r, slew_l
        angle_off = max(slew_l, min(slew_r, angle_off))
        range_t = max(0.0, min(1.0, dist / travel))
        range_min = _radar_style_float(style, "range_min", 0.0)
        range_max = _radar_style_float(style, "range_max", 100.0)
        if range_max < range_min:
            range_min, range_max = range_max, range_min
        range_now = range_min + (range_max - range_min) * range_t
        ax = _radar_axis_from_mapped(angle_off, slew_l, slew_r)
        az = _radar_axis_from_mapped(range_now, range_min, range_max)
        if style.get("invert_x"):
            ax = -ax
        if style.get("invert_z"):
            az = -az
        return (_clamp(ax), 0.0, _clamp(az))
    if widget_type == "axis_ternary":
        top, left, right = _ternary_triangle(item)
        return _point_to_ternary_values(QtCore.QPointF(x, y), top, left, right)
    if widget_type == "axis_radio":
        steps = max(2, int(style.get("radio_steps") or 5))
        vertical = (style.get("orientation") or "horizontal").casefold() == "vertical"
        if vertical:
            t = (y - rect.y()) / max(1.0, rect.height())
            cell = max(0, min(steps - 1, int(t * steps)))
            idx = steps - 1 - cell
        else:
            t = (x - rect.x()) / max(1.0, rect.width())
            idx = max(0, min(steps - 1, int(t * steps)))
        axis = _clamp(-1.0 + 2.0 * idx / (steps - 1))
        return _undo_invert_display(item, axis)
    if widget_type == "axis_encoder":
        ticks = max(4, int(style.get("radio_steps") or 16))
        cx, cy = rect.center().x(), rect.center().y()
        ang = _math_angle_deg(x, y, cx, cy)
        span = 360.0 / ticks
        cw = (90.0 - ang) % 360.0
        idx = int(cw / span) % ticks
        axis = _clamp(-1.0 + 2.0 * idx / (ticks - 1))
        return _undo_invert_display(item, axis)
    if widget_type == "axis_paddle":
        cx, cy = rect.center().x(), rect.center().y()
        # Clock degrees: 0 = up, positive clockwise (matches paint).
        math_ang = _math_angle_deg(x, y, cx, cy)
        clock_ang = (90.0 - math_ang) % 360.0
        start_deg = _paddle_deg(style.get("paddle_start_deg"), 0.0)
        end_deg = _paddle_deg(style.get("paddle_end_deg"), 70.0)
        direction = normalize_paddle_direction(style.get("paddle_direction"))
        t = _paddle_progress_along_arc(clock_ang, start_deg, end_deg, direction)
        return _undo_invert_display(item, _clamp(t * 2.0 - 1.0))
    if widget_type in ("axis_radial", "axis_dial"):
        cx, cy = rect.center().x(), rect.center().y()
        ang = _math_angle_deg(x, y, cx, cy)
        rel = (225.0 - ang) % 360.0
        if rel <= 270.0:
            t = rel / 270.0
        else:
            t = 0.0 if rel >= 315.0 else 1.0
        return _undo_invert_display(item, _clamp(t * 2.0 - 1.0))
    inner = _inner_rect(rect, style)
    if widget_type == "axis_fader":
        inner = rect.adjusted(3, 3, -3, -3)
    vertical = (style.get("orientation") or "vertical").casefold() != "horizontal"
    if vertical:
        t = (inner.bottom() - y) / max(1.0, inner.height())
    else:
        t = (x - inner.left()) / max(1.0, inner.width())
    axis = _clamp(t * 2.0 - 1.0)
    if widget_type == "axis_fader":
        detents = style.get("axis_detents")
        if isinstance(detents, (list, tuple)):
            nearby = [value for value in detents if type(value) in (int, float) and -1 <= value <= 1]
            if nearby:
                nearest = min(nearby, key=lambda value: abs(value - axis))
                if abs(nearest - axis) <= 0.06:
                    axis = nearest
    return _undo_invert_display(item, axis)


def _fill_checkerboard(painter: QtGui.QPainter, rect: QtCore.QRect, tile: int = 8):
    light = QtGui.QColor("#3a4250")
    dark = QtGui.QColor("#2a3140")
    painter.fillRect(rect, dark)
    y = rect.y()
    while y < rect.y() + rect.height():
        x = rect.x()
        row = ((y - rect.y()) // tile) & 1
        while x < rect.x() + rect.width():
            col = ((x - rect.x()) // tile) & 1
            if (row + col) & 1:
                painter.fillRect(x, y, tile, tile, light)
            x += tile
        y += tile


def paint_background(
    painter: QtGui.QPainter,
    canvas: dict[str, Any],
    rect: QtCore.QRect,
    preview: bool = False,
    fallback_chroma: bool = True,
):
    if is_onscreen_mode(canvas):
        if preview:
            painter.fillRect(rect, QtGui.QColor("#1b2230"))
        return
    if not fallback_chroma:
        return
    color = canvas_fill_color(canvas)
    if preview and color.alpha() < 255:
        _fill_checkerboard(painter, rect)
        if color.alpha() > 0:
            painter.fillRect(rect, color)
        return
    painter.fillRect(rect, color)
