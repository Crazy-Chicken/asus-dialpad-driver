"""Ring overlay settings and painting used by the UI and settings preview."""

from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer

from dialpad_shared import (
    RING_SETTINGS_FILE_NAME,
    config_dir_path,
    read_json,
    write_json,
)

log = logging.getLogger("asus-dialpad-ring")

PADDING = 28
BASE_SIZE = 280


@dataclass
class RingSettings:
    enabled: bool = True
    visibility: str = "on_touch"  # always | on_touch | never
    hide_single_action: bool = False
    style: str = "glass"  # glass | minimal | neon | classic
    anchor: str = "center"  # center | top_left | top_right | bottom_left | bottom_right | custom
    offset_x: int = 0
    offset_y: int = 0
    monitor: int = -1
    size: int = 280
    opacity: int = 97
    accent_color: str = "#c8a66a"
    track_color: str = "#3d4350"
    background_color: str = "#10141b"
    text_color: str = "#f1ece3"
    muted_text_color: str = "#9aa3b0"
    ring_width: int = 3
    center_scale: float = 0.58
    background_opacity: int = 86
    show_title: bool = True
    show_value: bool = True
    show_icons: bool = True
    show_slice_labels: bool = True
    show_progress: bool = True
    font_scale: float = 1.0
    fade_duration: int = 170

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "visibility": self.visibility,
            "hide_single_action": self.hide_single_action,
            "style": self.style,
            "anchor": self.anchor,
            "offset_x": self.offset_x,
            "offset_y": self.offset_y,
            "monitor": self.monitor,
            "size": self.size,
            "opacity": self.opacity,
            "accent_color": self.accent_color,
            "track_color": self.track_color,
            "background_color": self.background_color,
            "text_color": self.text_color,
            "muted_text_color": self.muted_text_color,
            "ring_width": self.ring_width,
            "center_scale": self.center_scale,
            "background_opacity": self.background_opacity,
            "show_title": self.show_title,
            "show_value": self.show_value,
            "show_icons": self.show_icons,
            "show_slice_labels": self.show_slice_labels,
            "show_progress": self.show_progress,
            "font_scale": self.font_scale,
            "fade_duration": self.fade_duration,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "RingSettings":
        settings = cls()
        if not isinstance(data, dict):
            return settings

        settings.enabled = _as_bool(data.get("enabled"), settings.enabled)
        visibility = str(data.get("visibility") or settings.visibility)
        settings.visibility = visibility if visibility in {"always", "on_touch", "never"} else settings.visibility
        settings.hide_single_action = _as_bool(data.get("hide_single_action"), settings.hide_single_action)
        style = str(data.get("style") or settings.style)
        settings.style = style if style in {"glass", "minimal", "neon", "classic"} else settings.style
        anchor = str(data.get("anchor") or settings.anchor)
        settings.anchor = (
            anchor
            if anchor in {"center", "top_left", "top_right", "bottom_left", "bottom_right", "custom"}
            else settings.anchor
        )
        settings.offset_x = _clamp_int(data.get("offset_x"), -20000, 20000, settings.offset_x)
        settings.offset_y = _clamp_int(data.get("offset_y"), -20000, 20000, settings.offset_y)
        settings.monitor = _clamp_int(data.get("monitor"), -1, 64, settings.monitor)
        settings.size = _clamp_int(data.get("size"), 140, 640, settings.size)
        settings.opacity = _clamp_int(data.get("opacity"), 20, 100, settings.opacity)
        settings.accent_color = _color_or(data.get("accent_color"), settings.accent_color)
        settings.track_color = _color_or(data.get("track_color"), settings.track_color)
        settings.background_color = _color_or(data.get("background_color"), settings.background_color)
        settings.text_color = _color_or(data.get("text_color"), settings.text_color)
        settings.muted_text_color = _color_or(data.get("muted_text_color"), settings.muted_text_color)
        settings.ring_width = _clamp_int(data.get("ring_width"), 1, 16, settings.ring_width)
        settings.center_scale = _clamp_float(data.get("center_scale"), 0.3, 0.78, settings.center_scale)
        settings.background_opacity = _clamp_int(
            data.get("background_opacity"), 0, 100, settings.background_opacity
        )
        settings.show_title = _as_bool(data.get("show_title"), settings.show_title)
        settings.show_value = _as_bool(data.get("show_value"), settings.show_value)
        settings.show_icons = _as_bool(data.get("show_icons"), settings.show_icons)
        settings.show_slice_labels = _as_bool(data.get("show_slice_labels"), settings.show_slice_labels)
        settings.show_progress = _as_bool(data.get("show_progress"), settings.show_progress)
        settings.font_scale = _clamp_float(data.get("font_scale"), 0.6, 1.8, settings.font_scale)
        settings.fade_duration = _clamp_int(data.get("fade_duration"), 0, 600, settings.fade_duration)
        return settings


@dataclass
class RingState:
    enabled: bool = False
    mode: str = "single"  # single | selector
    touch: bool = False
    title: str | None = None
    titles: list[Any] = field(default_factory=list)
    icons: list[Any] = field(default_factory=list)
    slice_count: int = 0
    finger_angle: float | None = None
    progress_angle: float | None = None
    value: Any = None
    value_angle_start: float | None = None
    unit: str | None = None
    center_pressed: bool = False
    value_show_only_progress: bool = True

    def clear_interaction(self) -> None:
        self.touch = False
        self.center_pressed = False
        self.finger_angle = None
        self.progress_angle = None
        self.value = None
        self.value_angle_start = None
        self.unit = None
        self.value_show_only_progress = True


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _clamp_int(value: Any, minimum: int, maximum: int, default: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def _clamp_float(value: Any, minimum: float, maximum: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def _color_or(value: Any, default: str) -> str:
    color = QColor(str(value or ""))
    return color.name() if color.isValid() else default


def load_ring_settings(config_dir: str | os.PathLike[str] | None = None) -> RingSettings:
    directory = config_dir_path(config_dir)
    path = directory / RING_SETTINGS_FILE_NAME
    if not path.exists():
        return RingSettings()
    try:
        data = read_json(path)
        return RingSettings.from_dict(data)
    except Exception:
        log.exception("Could not read %s, using ring defaults", path)
        return RingSettings()


def save_ring_settings(
    config_dir: str | os.PathLike[str] | None,
    settings: RingSettings,
) -> None:
    directory = config_dir_path(config_dir)
    write_json(directory / RING_SETTINGS_FILE_NAME, settings.to_dict())


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------


def _qcolor(value: str, alpha: int | None = None) -> QColor:
    color = QColor(value)
    if not color.isValid():
        color = QColor("#ffffff")
    if alpha is not None:
        color.setAlpha(max(0, min(255, alpha)))
    return color


def _icon_image(path: str, size: int) -> QImage | None:
    if not path or size <= 0:
        return None
    path = path.strip()
    if path.endswith(".svg") and os.path.isfile(path):
        renderer = QSvgRenderer(path)
        if not renderer.isValid():
            return None
        default_size = renderer.defaultSize()
        if default_size.isEmpty():
            default_size.setWidth(size)
            default_size.setHeight(size)
        scale = min(size / default_size.width(), size / default_size.height())
        width = max(1, int(default_size.width() * scale))
        height = max(1, int(default_size.height() * scale))
        image = QImage(width * 2, height * 2, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        renderer.render(painter)
        painter.end()
        image.setDevicePixelRatio(2.0)
        return image
    return None


@lru_cache(maxsize=256)
def _render_icon(path: str, size: int, color_name: str) -> QImage | None:
    image = _icon_image(path, size)
    if image is None:
        icon = QIcon.fromTheme(path)
        if icon.isNull() and not path.endswith("-symbolic"):
            icon = QIcon.fromTheme(path + "-symbolic")
        if icon.isNull():
            return None
        pixmap = icon.pixmap(size, size)
        if pixmap.isNull():
            return None
        image = pixmap.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
        if pixmap.devicePixelRatio() > 1:
            image.setDevicePixelRatio(pixmap.devicePixelRatio())

    tinted = QImage(image)
    painter = QPainter(tinted)
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(tinted.rect(), _qcolor(color_name))
    painter.end()
    return tinted


def _draw_icon(
    painter: QPainter,
    path: Any,
    center: QPointF,
    size: int,
    color: QColor,
) -> bool:
    if not path:
        return False
    image = _render_icon(str(path), max(10, size), color.name())
    if image is None or image.isNull():
        return False
    width = image.width() / max(1.0, image.devicePixelRatio())
    height = image.height() / max(1.0, image.devicePixelRatio())
    rect = QRectF(center.x() - width / 2, center.y() - height / 2, width, height)
    painter.drawImage(rect, image)
    return True


def _annulus_path(
    center: QPointF,
    inner_radius: float,
    outer_radius: float,
    start_deg: float,
    span_deg: float,
) -> QPainterPath:
    path = QPainterPath()
    outer_rect = QRectF(
        center.x() - outer_radius,
        center.y() - outer_radius,
        outer_radius * 2,
        outer_radius * 2,
    )
    inner_rect = QRectF(
        center.x() - inner_radius,
        center.y() - inner_radius,
        inner_radius * 2,
        inner_radius * 2,
    )
    qt_start = 90.0 - start_deg
    path.arcMoveTo(outer_rect, qt_start)
    path.arcTo(outer_rect, qt_start, -span_deg)
    path.arcTo(inner_rect, qt_start - span_deg, span_deg)
    path.closeSubpath()
    return path


def _numeric_value(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("%", "")
    try:
        return float(text)
    except ValueError:
        return None


def _value_text(state: RingState, settings: RingSettings) -> str | None:
    if state.value is None or state.value_show_only_progress or not settings.show_value:
        return None
    text = str(state.value)
    number = _numeric_value(state.value)
    if number is not None:
        if abs(number - round(number)) < 0.05:
            text = str(int(round(number)))
        else:
            text = f"{number:.1f}"
    if state.unit:
        text += str(state.unit)
    return text


def paint_ring(
    painter: QPainter,
    rect: QRectF,
    state: RingState,
    settings: RingSettings,
    fade: float = 1.0,
) -> None:
    """Paint the complete ring into ``rect``.

    ``rect`` should already include the transparent padding used for glow and
    labels.  The method is shared by the overlay and the settings preview.
    """

    if fade <= 0.001:
        return

    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.TextAntialiasing, True)
    painter.setOpacity(max(0.0, min(1.0, fade * settings.opacity / 100.0)))

    size = min(rect.width(), rect.height())
    if size <= 20:
        painter.restore()
        return

    center = rect.center()
    outer_radius = size / 2.0 - 2.0
    scale = size / BASE_SIZE
    ring_width = max(1.0, settings.ring_width * scale)
    accent = _qcolor(settings.accent_color)
    track = _qcolor(settings.track_color)
    background = _qcolor(settings.background_color)
    text_color = _qcolor(settings.text_color)
    muted = _qcolor(settings.muted_text_color)
    center_radius = outer_radius * settings.center_scale
    inner_radius = min(outer_radius - ring_width * 1.6, center_radius + ring_width * 2.0)

    # The driver owns the geometry of the physical dial.  Its padded title
    # list must be used as-is; filtering empty trailing entries would change
    # the sector width and make the highlight jump away from the finger.
    raw_titles = list(state.titles) if state.mode == "selector" else []
    slice_count = int(state.slice_count or len(raw_titles) or 0)
    slices: list[str] = []
    if slice_count > 0:
        for index in range(slice_count):
            if index < len(raw_titles) and raw_titles[index] is not None:
                slices.append(str(raw_titles[index]))
            else:
                slices.append("")
    active_index = -1
    if state.title:
        try:
            active_index = slices.index(str(state.title))
        except ValueError:
            active_index = -1

    style = settings.style
    background_alpha = int(settings.background_opacity / 100.0 * 255)

    # Soft outer veil / glass surface.
    if style in {"glass", "neon"}:
        veil = QColor(background)
        veil.setAlpha(max(0, int(background_alpha * 0.22)))
        painter.setPen(Qt.NoPen)
        painter.setBrush(veil)
        painter.drawEllipse(center, outer_radius, outer_radius)

    # Wheel background track.
    if style == "classic":
        painter.setPen(QPen(_qcolor(settings.track_color, 125), max(1.0, scale * 1.2)))
        painter.setBrush(Qt.NoBrush)
        for index in range(96):
            angle = math.radians(index * 360.0 / 96.0)
            point = QPointF(
                center.x() + math.sin(angle) * (outer_radius - ring_width),
                center.y() - math.cos(angle) * (outer_radius - ring_width),
            )
            painter.drawPoint(point)
    else:
        if style == "neon":
            glow = QColor(accent)
            glow.setAlpha(32)
            painter.setPen(QPen(glow, ring_width * 5.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(center, outer_radius - ring_width * 1.5, outer_radius - ring_width * 1.5)
        painter.setPen(QPen(track, ring_width))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(center, outer_radius - ring_width * 1.5, outer_radius - ring_width * 1.5)

    # Selector slices.
    if slices:
        count = len(slices)
        slice_angle = 360.0 / count
        gap = min(2.4, slice_angle * 0.1)

        for index in range(count):
            start = index * slice_angle
            if index == active_index:
                band_color = QColor(accent)
                band_color.setAlpha(58 if style != "neon" else 92)
                painter.setPen(Qt.NoPen)
                painter.setBrush(band_color)
                painter.drawPath(
                    _annulus_path(
                        center,
                        inner_radius,
                        outer_radius - ring_width * 0.5,
                        start + gap,
                        slice_angle - gap * 2,
                    )
                )

            if index > 0:
                boundary = start
                angle_rad = math.radians(boundary - 90.0)
                start_point = QPointF(
                    center.x() + math.cos(angle_rad) * inner_radius,
                    center.y() + math.sin(angle_rad) * inner_radius,
                )
                end_point = QPointF(
                    center.x() + math.cos(angle_rad) * (outer_radius - ring_width * 0.5),
                    center.y() + math.sin(angle_rad) * (outer_radius - ring_width * 0.5),
                )
                separator = QColor(track)
                separator.setAlpha(140)
                painter.setPen(QPen(separator, max(1.0, scale)))
                painter.drawLine(start_point, end_point)

        painter.setPen(QPen(track, max(1.0, ring_width * 0.7)))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(center, inner_radius, inner_radius)

        # Slice labels and icons.
        label_radius = (inner_radius + outer_radius) / 2.0
        label_size = max(8, int(size * 0.039))
        icon_size = max(14, int(min(34 * scale, (outer_radius - inner_radius) * 0.68)))
        label_font = painter.font()
        label_font.setPixelSize(label_size)
        label_font.setWeight(QFont.Medium)
        painter.setFont(label_font)
        metrics = QFontMetrics(label_font)
        max_text_width = max(
            36, int(2.0 * math.pi * label_radius / max(1, count) * 0.72)
        )

        for index, title in enumerate(slices):
            middle_angle = index * slice_angle + slice_angle / 2.0
            angle_rad = math.radians(middle_angle - 90.0)
            position = QPointF(
                center.x() + math.cos(angle_rad) * label_radius,
                center.y() + math.sin(angle_rad) * label_radius,
            )
            is_active = index == active_index
            color = accent if is_active else text_color
            icon_path = state.icons[index] if index < len(state.icons) else None
            if settings.show_icons and _draw_icon(painter, icon_path, position, icon_size, color):
                continue
            if not settings.show_slice_labels or not title:
                continue
            painter.setPen(color)
            text = metrics.elidedText(str(title), Qt.ElideRight, max_text_width)
            text_rect = QRectF(
                position.x() - max_text_width / 2.0,
                position.y() - label_size * 0.8,
                max_text_width,
                label_size * 1.6,
            )
            painter.drawText(text_rect, Qt.AlignCenter, text)

    # Progress arc.  Prefer the real angle travelled by the finger; the
    # percentage fallback is only for older senders.
    arc_span_deg: float | None = None
    if state.progress_angle is not None:
        arc_span_deg = max(-360.0, min(360.0, float(state.progress_angle)))
    else:
        progress = _numeric_value(state.value)
        if progress is not None:
            arc_span_deg = max(-360.0, min(360.0, 360.0 * progress / 100.0))

    if settings.show_progress and arc_span_deg is not None and abs(arc_span_deg) > 0.05:
        start_deg = state.value_angle_start or 0.0
        qt_start = 90.0 - start_deg
        span = -arc_span_deg
        arc_rect = QRectF(
            center.x() - (outer_radius - ring_width * 1.5),
            center.y() - (outer_radius - ring_width * 1.5),
            (outer_radius - ring_width * 1.5) * 2,
            (outer_radius - ring_width * 1.5) * 2,
        )
        if style == "neon":
            glow = QColor(accent)
            glow.setAlpha(50)
            painter.setPen(QPen(glow, ring_width * 5.2, Qt.SolidLine, Qt.RoundCap))
            painter.drawArc(arc_rect, int(qt_start * 16), int(span * 16))
        painter.setPen(QPen(accent, ring_width * 1.9, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(arc_rect, int(qt_start * 16), int(span * 16))

    # Small marker on the track that follows the absolute finger angle.
    if settings.show_progress and state.finger_angle is not None:
        angle_rad = math.radians(float(state.finger_angle) - 90.0)
        marker_radius = outer_radius - ring_width * 1.5
        marker_center = QPointF(
            center.x() + math.cos(angle_rad) * marker_radius,
            center.y() + math.sin(angle_rad) * marker_radius,
        )
        marker_size = max(3.0, ring_width * 1.7)
        if style == "neon":
            glow = QColor(accent)
            glow.setAlpha(70)
            painter.setPen(QPen(glow, marker_size * 4.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(marker_center, marker_size * 2.2, marker_size * 2.2)
        painter.setPen(QPen(background, max(1.0, scale)))
        painter.setBrush(accent)
        painter.drawEllipse(marker_center, marker_size, marker_size)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(settings.text_color))
        painter.drawEllipse(marker_center, marker_size * 0.38, marker_size * 0.38)

    # Center disc.
    center_color = _qcolor(settings.background_color, background_alpha)
    if style == "minimal":
        center_color.setAlpha(max(0, int(background_alpha * 0.58)))
    if state.center_pressed:
        center_fill = QColor(accent)
        center_fill.setAlpha(245)
        center_text = background
        center_muted = QColor(background)
        center_muted.setAlpha(190)
    else:
        center_fill = center_color
        center_text = text_color
        center_muted = muted

    painter.setPen(QPen(_qcolor(settings.track_color, 150), max(1.0, scale)))
    painter.setBrush(center_fill)
    painter.drawEllipse(center, center_radius, center_radius)

    if style in {"glass", "neon"} and not state.center_pressed:
        gradient = QRadialGradient(
            QPointF(center.x() - center_radius * 0.25, center.y() - center_radius * 0.3),
            center_radius * 1.4,
        )
        highlight = QColor(255, 255, 255, 14 if style == "glass" else 22)
        gradient.setColorAt(0.0, highlight)
        gradient.setColorAt(0.72, Qt.transparent)
        painter.setPen(Qt.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(center, center_radius, center_radius)

    # Center text and selected function icon.
    title = state.title if state.mode == "selector" else (state.title or "")
    value_text = _value_text(state, settings)
    if settings.show_title:
        title = title or ""
    else:
        title = ""

    center_icon_drawn = False
    if (
        state.mode == "selector"
        and 0 <= active_index < len(state.icons)
        and state.icons[active_index]
    ):
        icon_size = max(16, int(center_radius * 0.38))
        icon_center = QPointF(center.x(), center.y() - center_radius * 0.44)
        center_icon_drawn = _draw_icon(
            painter,
            state.icons[active_index],
            icon_center,
            icon_size,
            center_text,
        )

    if not title and not value_text and state.mode == "selector" and settings.show_title:
        hint_font = painter.font()
        hint_font.setPixelSize(max(9, int(center_radius * 0.14 * settings.font_scale)))
        hint_font.setWeight(QFont.Medium)
        painter.setFont(hint_font)
        painter.setPen(muted)
        painter.drawText(
            QRectF(
                center.x() - center_radius * 0.78,
                center.y() - center_radius * 0.35,
                center_radius * 1.56,
                center_radius * 0.70,
            ),
            Qt.AlignCenter,
            "Выберите\nфункцию",
        )

    if title or value_text:
        title_font = painter.font()
        value_font = painter.font()
        title_font.setPixelSize(max(9, int(center_radius * 0.155 * settings.font_scale)))
        title_font.setWeight(QFont.DemiBold)
        value_font.setPixelSize(max(10, int(center_radius * 0.245 * settings.font_scale)))
        value_font.setWeight(QFont.Bold)

        if center_icon_drawn:
            if title and value_text:
                title_rect = QRectF(
                    center.x() - center_radius * 0.84,
                    center.y() - center_radius * 0.16,
                    center_radius * 1.68,
                    center_radius * 0.28,
                )
                value_rect = QRectF(
                    center.x() - center_radius * 0.84,
                    center.y() + center_radius * 0.12,
                    center_radius * 1.68,
                    center_radius * 0.38,
                )
            elif title:
                title_rect = QRectF(
                    center.x() - center_radius * 0.84,
                    center.y() - center_radius * 0.04,
                    center_radius * 1.68,
                    center_radius * 0.40,
                )
                value_rect = None
            else:
                title_rect = None
                value_rect = QRectF(
                    center.x() - center_radius * 0.84,
                    center.y() - center_radius * 0.10,
                    center_radius * 1.68,
                    center_radius * 0.46,
                )
        elif title and value_text:
            title_rect = QRectF(
                center.x() - center_radius * 0.84,
                center.y() - center_radius * 0.46,
                center_radius * 1.68,
                center_radius * 0.46,
            )
            value_rect = QRectF(
                center.x() - center_radius * 0.84,
                center.y() + center_radius * 0.02,
                center_radius * 1.68,
                center_radius * 0.48,
            )
        elif title:
            title_rect = QRectF(
                center.x() - center_radius * 0.84,
                center.y() - center_radius * 0.28,
                center_radius * 1.68,
                center_radius * 0.56,
            )
            value_rect = None
        else:
            title_rect = None
            value_rect = QRectF(
                center.x() - center_radius * 0.84,
                center.y() - center_radius * 0.33,
                center_radius * 1.68,
                center_radius * 0.66,
            )

        painter.setPen(center_muted)
        painter.setFont(title_font)
        if title_rect is not None and title:
            metrics = QFontMetrics(title_font)
            elided = metrics.elidedText(title, Qt.ElideRight, int(title_rect.width()))
            painter.drawText(title_rect, Qt.AlignCenter, elided)

        if value_rect is not None and value_text:
            painter.setPen(center_text)
            painter.setFont(value_font)
            metrics = QFontMetrics(value_font)
            elided = metrics.elidedText(value_text, Qt.ElideRight, int(value_rect.width()))
            painter.drawText(value_rect, Qt.AlignCenter, elided)

    painter.restore()
