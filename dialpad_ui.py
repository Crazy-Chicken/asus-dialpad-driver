#!/usr/bin/env python3
"""Elegant always-on-top ring overlay for the ASUS DialPad driver."""

from __future__ import annotations

import json
import logging
import os
import signal
import socket
import sys
import time

os.environ.pop("QT_STYLE_OVERRIDE", None)


def _configure_overlay_platform() -> None:
    """Use XWayland on Wayland compositors (including Hyprland).

    Native Wayland does not allow a regular client to position itself or stay
    above all windows without a layer-shell protocol.  XWayland with
    override-redirect windows gives exactly the click-through overlay needed
    here.  If no X11 display is available, keep Qt's default platform.
    """

    forced = os.environ.get("DIALPAD_UI_PLATFORM")
    if forced:
        os.environ["QT_QPA_PLATFORM"] = forced
        return

    display = os.environ.get("DISPLAY", "")
    x_sockets = []
    try:
        import glob

        x_sockets = sorted(glob.glob("/tmp/.X11-unix/X*"))
        socket_numbers = {
            os.path.basename(path)[1:]
            for path in x_sockets
            if os.path.basename(path)[1:].isdigit()
        }
    except Exception:
        socket_numbers = set()

    if display.startswith(":"):
        number = display[1:].split(".")[0]
        if number.isdigit() and number not in socket_numbers:
            display = ""
    elif not display and socket_numbers:
        number = sorted(socket_numbers, key=lambda value: int(value))[0]
        display = f":{number}"
        os.environ["DISPLAY"] = display

    if display:
        # xcb is required for override-redirect positioning and
        # WindowStaysOnTopHint on Wayland compositors such as Hyprland.
        os.environ["QT_QPA_PLATFORM"] = "xcb"


_configure_overlay_platform()

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from dialpad_ring import (
    PADDING,
    RingSettings,
    RingState,
    load_ring_settings,
    paint_ring,
)
from dialpad_shared import SOCKET_PATH

SYSTEMD_JOURNAL_AVAILABLE = False
try:
    from systemd.journal import JournalHandler

    SYSTEMD_JOURNAL_AVAILABLE = True
except ImportError:
    pass

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(message)s",
    level=os.environ.get("LOG", "INFO"),
)
log = logging.getLogger("asus-dialpad-driver-ui")
if SYSTEMD_JOURNAL_AVAILABLE:
    log.addHandler(JournalHandler())


class RingOverlay(QWidget):
    def __init__(self) -> None:
        super().__init__()

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput
            # Without bypassing the window manager, GNOME/XWayland overrides
            # move() and puts the ring at its default cascade position.
            | Qt.BypassWindowManagerHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self.setWindowTitle("ASUS DialPad")

        self.settings = load_ring_settings()
        self.state = RingState()
        self._fade = 0.0
        self._preview_until = 0.0
        self._preview_state: RingState | None = None
        self._preview_previous_settings: RingSettings | None = None
        self._socket: socket.socket | None = None
        self._buffer = ""

        self._fade_animation = QPropertyAnimation(self, b"fade", self)
        self._fade_animation.setEasingCurve(QEasingCurve.OutCubic)
        self._fade_animation.finished.connect(self._on_fade_finished)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._evaluate_visibility)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._end_preview)

        self._apply_settings()
        self.hide()
        self._init_socket()

        self._socket_timer = QTimer(self)
        self._socket_timer.timeout.connect(self._read_socket)
        self._socket_timer.start(30)

        log.info("DialPad ring overlay initialized")

    # -- Qt animated property ------------------------------------------------

    def _get_fade(self) -> float:
        return self._fade

    def _set_fade(self, value: float) -> None:
        self._fade = max(0.0, min(1.0, float(value)))
        self.update()

    fade = Property(float, _get_fade, _set_fade)

    # -- settings / position -------------------------------------------------

    def _apply_settings(self, reload_from_disk: bool = True) -> None:
        if reload_from_disk:
            self.settings = load_ring_settings()
        dimension = self.settings.size + PADDING * 2
        self.setFixedSize(dimension, dimension)
        self._position_window()
        self._fade_animation.setDuration(max(0, self.settings.fade_duration))
        self.update()

    def _reload_settings(self) -> None:
        self._apply_settings()
        self._evaluate_visibility()

    def _target_screen(self):
        screens = QGuiApplication.screens()
        if not screens:
            return None
        index = self.settings.monitor
        if 0 <= index < len(screens):
            return screens[index]
        return QGuiApplication.primaryScreen() or screens[0]

    def _position_window(self) -> None:
        screen = self._target_screen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        width = self.width()
        height = self.height()
        anchor = self.settings.anchor

        if anchor == "center":
            x = geometry.center().x() - width // 2
            y = geometry.center().y() - height // 2
        elif anchor == "top_left":
            x = geometry.left() + 18
            y = geometry.top() + 18
        elif anchor == "top_right":
            x = geometry.right() - width - 18
            y = geometry.top() + 18
        elif anchor == "bottom_left":
            x = geometry.left() + 18
            y = geometry.bottom() - height - 18
        elif anchor == "bottom_right":
            x = geometry.right() - width - 18
            y = geometry.bottom() - height - 18
        else:  # custom means "relative to the center"
            x = geometry.center().x() - width // 2
            y = geometry.center().y() - height // 2

        x += self.settings.offset_x
        y += self.settings.offset_y
        x = max(geometry.left(), min(x, geometry.right() - width + 1))
        y = max(geometry.top(), min(y, geometry.bottom() - height + 1))
        self.move(x, y)

    # -- socket --------------------------------------------------------------

    def _init_socket(self) -> None:
        try:
            if os.path.exists(SOCKET_PATH):
                os.unlink(SOCKET_PATH)
            self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            self._socket.bind(SOCKET_PATH)
            self._socket.setblocking(False)
            log.info("Listening on %s", SOCKET_PATH)
        except Exception:
            log.exception("Could not bind UI socket %s", SOCKET_PATH)
            self._socket = None

    def _read_socket(self) -> None:
        if self._socket is None:
            return
        while True:
            try:
                data, _ = self._socket.recvfrom(65535)
            except BlockingIOError:
                break
            except OSError:
                # The socket is closed during normal service shutdown.
                break
            except Exception:
                log.exception("Socket receive error")
                break
            if not data:
                continue
            self._buffer += data.decode("utf-8", errors="replace")
            while "\n" in self._buffer:
                line, self._buffer = self._buffer.split("\n", 1)
                line = line.strip()
                if line:
                    self._handle_line(line)
            # Backward compatibility with senders that do not add a newline.
            if self._buffer and self._buffer.lstrip().startswith("{"):
                try:
                    obj = json.loads(self._buffer)
                except json.JSONDecodeError:
                    continue
                self._buffer = ""
                self._handle_message(obj)

    def _handle_line(self, line: str) -> None:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            log.debug("Ignoring malformed socket message: %r", line[:200])
            return
        if isinstance(message, dict):
            self._handle_message(message)

    def _handle_message(self, message: dict) -> None:
        if message.get("settings_changed"):
            if self._preview_state is not None:
                self._preview_timer.stop()
                self._end_preview()
            self._reload_settings()
            return

        if message.get("preview"):
            self._start_preview(message)
            return

        if message.get("ping"):
            return

        changed = False
        if "enabled" in message:
            self.state.enabled = bool(message.get("enabled"))
            if not self.state.enabled:
                self.state.clear_interaction()
            changed = True

        if "mode" in message:
            mode = str(message.get("mode") or "single")
            mode = "selector" if mode == "selector" else "single"
            if mode != self.state.mode:
                self.state.finger_angle = None
                self.state.progress_angle = None
                self.state.value = None
                self.state.value_angle_start = None
            self.state.mode = mode
            changed = True

        if "titles" in message:
            titles = message.get("titles")
            self.state.titles = list(titles) if isinstance(titles, list) else []
            changed = True

        if "icons" in message:
            icons = message.get("icons")
            self.state.icons = list(icons) if isinstance(icons, list) else []
            changed = True

        if "title" in message:
            title = message.get("title")
            self.state.title = None if title is None else str(title)
            changed = True

        if "slice_count" in message:
            try:
                self.state.slice_count = max(0, int(message.get("slice_count") or 0))
            except (TypeError, ValueError):
                self.state.slice_count = 0
            changed = True

        if "finger_angle" in message:
            value = message.get("finger_angle")
            try:
                self.state.finger_angle = None if value is None else float(value) % 360.0
            except (TypeError, ValueError):
                self.state.finger_angle = None
            changed = True

        if "progress_angle" in message:
            value = message.get("progress_angle")
            try:
                self.state.progress_angle = None if value is None else float(value)
            except (TypeError, ValueError):
                self.state.progress_angle = None
            changed = True

        if "touch" in message:
            self.state.touch = bool(message.get("touch"))
            changed = True

        if message.get("input") == "center":
            self.state.center_pressed = bool(message.get("value"))
            if not self.state.center_pressed and self.state.value_show_only_progress:
                self.state.value = None
                self.state.value_angle_start = None
                self.state.unit = None
            changed = True
        elif "value" in message or "value_angle_start" in message:
            if "value" in message:
                self.state.value = message.get("value")
            if "value_angle_start" in message:
                self.state.value_angle_start = message.get("value_angle_start")
            if "unit" in message:
                self.state.unit = message.get("unit")
            if "value_show_only_progress" in message:
                self.state.value_show_only_progress = bool(message.get("value_show_only_progress"))
            elif message.get("input") in {"clockwise", "counterclockwise"}:
                self.state.value_show_only_progress = False
            changed = True

        if changed:
            if self.state.touch:
                self._hide_timer.stop()
            self._evaluate_visibility()
            self.update()

    # -- preview -------------------------------------------------------------

    def _start_preview(self, message: dict) -> None:
        preview = RingState(
            enabled=True,
            mode="selector",
            touch=True,
            title="Громкость",
            titles=["Громкость", "Яркость", "Прокрутка", "Редактор"],
            icons=[None, None, None, None],
            slice_count=4,
            finger_angle=45,
            progress_angle=62,
            value=45,
            value_angle_start=0,
            unit="%",
            value_show_only_progress=False,
        )
        if message.get("title") is not None:
            preview.title = str(message.get("title"))
        if isinstance(message.get("titles"), list):
            preview.titles = list(message.get("titles"))
        if isinstance(message.get("icons"), list):
            preview.icons = list(message.get("icons"))
        if message.get("mode") in {"single", "selector"}:
            preview.mode = str(message.get("mode"))
        if message.get("value") is not None:
            preview.value = message.get("value")
        if message.get("unit") is not None:
            preview.unit = str(message.get("unit"))

        preview_settings = message.get("settings")
        if isinstance(preview_settings, dict):
            if self._preview_previous_settings is None:
                self._preview_previous_settings = load_ring_settings()
            self.settings = RingSettings.from_dict(preview_settings)
            self._apply_settings(reload_from_disk=False)

        self._preview_state = preview
        self._preview_until = time.monotonic() + 4.0
        self._preview_timer.start(4000)
        self._show_ring()

    def _end_preview(self) -> None:
        self._preview_state = None
        self._preview_until = 0.0
        if self._preview_previous_settings is not None:
            self.settings = self._preview_previous_settings
            self._preview_previous_settings = None
            self._apply_settings(reload_from_disk=False)
        self._evaluate_visibility()

    # -- visibility ----------------------------------------------------------

    def _effective_state(self) -> RingState:
        return self._preview_state if self._preview_state is not None else self.state

    def _evaluate_visibility(self) -> None:
        state = self._effective_state()
        if state is None:
            return

        if self._preview_state is not None:
            self._show_ring()
            return

        if not state.enabled:
            self._hide_ring()
            return

        if not self.settings.enabled or self.settings.visibility == "never":
            self._hide_ring()
            return

        if self.settings.hide_single_action and state.mode != "selector":
            self._hide_ring()
            return

        if self.settings.visibility == "always":
            self._show_ring()
            return

        if state.touch or state.center_pressed:
            self._hide_timer.stop()
            self._show_ring()
            return

        # Keep the ring visible for a moment after the finger is lifted or a
        # short contact gap.  This also masks brief jumps at the circle edge.
        if self.isVisible():
            if not self._hide_timer.isActive():
                self._hide_timer.start(1200)
            return

        self._hide_ring()

    def _show_ring(self) -> None:
        self._hide_timer.stop()
        if not self.isVisible():
            self._position_window()
            self.show()
            # Some XWayland setups apply the position only after mapping.
            self._position_window()
        if self.settings.fade_duration <= 0:
            self._fade_animation.stop()
            self._set_fade(1.0)
            return
        if self._fade >= 0.99:
            return
        self._fade_animation.stop()
        self._fade_animation.setStartValue(self._fade)
        self._fade_animation.setEndValue(1.0)
        self._fade_animation.start()

    def _hide_ring(self) -> None:
        self._hide_timer.stop()
        if not self.isVisible():
            self._set_fade(0.0)
            return
        if self.settings.fade_duration <= 0:
            self._fade_animation.stop()
            self._set_fade(0.0)
            self.hide()
            return
        if self._fade <= 0.01:
            self.hide()
            return
        self._fade_animation.stop()
        self._fade_animation.setStartValue(self._fade)
        self._fade_animation.setEndValue(0.0)
        self._fade_animation.start()

    def _on_fade_finished(self) -> None:
        if self._fade <= 0.01:
            self.hide()

    # -- painting ------------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.transparent)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)

        state = self._effective_state()
        if state is None or self._fade <= 0.001:
            return
        rect = QRectF(PADDING, PADDING, self.settings.size, self.settings.size)
        paint_ring(painter, rect, state, self.settings, self._fade)


def main() -> int:
    try:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName("ASUS DialPad Ring")
    app.setQuitOnLastWindowClosed(False)

    window = RingOverlay()
    window.show()
    window.hide()

    def shutdown(*_args) -> None:
        log.info("Exiting ring overlay")
        window._socket_timer.stop()
        if window._socket is not None:
            try:
                window._socket.close()
            except Exception:
                pass
        try:
            if os.path.exists(SOCKET_PATH):
                os.unlink(SOCKET_PATH)
        except OSError:
            pass
        app.quit()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        return app.exec()
    except KeyboardInterrupt:
        shutdown()
        return 0


if __name__ == "__main__":
    sys.exit(main())
