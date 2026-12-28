#!/usr/bin/env python3
"""Graphical settings application for the ASUS DialPad driver.

The application edits three things:
  * classic driver options in dialpad_dev;
  * ring appearance / position in ring.json;
  * user shortcut profiles in shortcuts.json.
"""

from __future__ import annotations

import copy
import fcntl
import json
import logging
import math
import os
import signal
import socket
import sys
from pathlib import Path
from typing import Any

os.environ.pop("QT_STYLE_OVERRIDE", None)

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QKeyEvent,
    QPainter,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dialpad_ring import PADDING, RingSettings, RingState, load_ring_settings, paint_ring, save_ring_settings
from dialpad_shared import (
    CORE_DEFAULTS,
    SETTINGS_LOCK_FILE_NAME,
    SETTINGS_SOCKET_PATH,
    ShortcutsConfigError,
    config_dir_path,
    default_shortcuts_model,
    detect_layout_name,
    human_key_name,
    human_keys,
    load_shortcuts_model,
    notify_ring_ui,
    read_core_config,
    save_shortcuts_model,
    update_core_config,
)

try:
    from libevdev import EV_KEY
except Exception:
    EV_KEY = None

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
log = logging.getLogger("asus-dialpad-settings")
if SYSTEMD_JOURNAL_AVAILABLE:
    log.addHandler(JournalHandler())


APP_STYLESHEET = """
* {
    outline: none;
}
QWidget {
    background-color: #0d1117;
    color: #e6e1d8;
    font-size: 10pt;
}
QMainWindow {
    background-color: #0d1117;
}
QFrame#header {
    background-color: #11161f;
    border-bottom: 1px solid #232a36;
}
QLabel#title {
    font-size: 21pt;
    font-weight: 600;
    color: #f1ece3;
}
QLabel#subtitle {
    color: #8d96a3;
}
QLabel {
    background: transparent;
}
QLabel#muted {
    color: #8d96a3;
}
QLabel#sectionTitle {
    color: #c8a66a;
    font-weight: 600;
}
QListWidget#sidebar {
    background-color: #10151d;
    border: none;
    border-right: 1px solid #232a36;
    padding: 10px;
    color: #aeb6c2;
}
QListWidget#sidebar::item {
    padding: 11px 14px;
    margin: 2px 0;
    border-radius: 8px;
}
QListWidget#sidebar::item:hover {
    background-color: #171e29;
}
QListWidget#sidebar::item:selected {
    background-color: #202838;
    color: #f1ece3;
}
QGroupBox {
    background-color: #121821;
    border: 1px solid #232b38;
    border-radius: 10px;
    margin-top: 17px;
    padding: 16px 14px 12px 14px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: #c8a66a;
}
QFrame#card {
    background-color: #121821;
    border: 1px solid #232b38;
    border-radius: 10px;
}
QFrame#actionRow {
    background-color: #0f141c;
    border: 1px solid #1f2835;
    border-radius: 8px;
}
QPushButton {
    background-color: #1b2330;
    border: 1px solid #2c3646;
    border-radius: 7px;
    padding: 7px 13px;
    color: #e6e1d8;
}
QPushButton:hover {
    background-color: #222c3c;
}
QPushButton:pressed {
    background-color: #161d28;
}
QPushButton:disabled {
    color: #56606f;
    background-color: #141a23;
}
QPushButton#accent {
    background-color: #c8a66a;
    color: #12151a;
    border: none;
    font-weight: 600;
    padding: 9px 20px;
}
QPushButton#accent:hover {
    background-color: #d6b77e;
}
QPushButton#ghost {
    background-color: transparent;
    border: 1px solid #2c3646;
    color: #aeb6c2;
}
QPushButton#ghost:hover {
    background-color: #1b2330;
}
QPushButton#danger {
    background-color: transparent;
    border: 1px solid #5a3038;
    color: #e08b96;
}
QPushButton#danger:hover {
    background-color: #2a1a1f;
}
QPushButton#link {
    background-color: transparent;
    border: none;
    color: #c8a66a;
    padding: 2px 4px;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #0e131b;
    border: 1px solid #2a3444;
    border-radius: 6px;
    padding: 6px 8px;
    min-height: 20px;
    selection-background-color: #3a4a63;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #c8a66a;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #121821;
    border: 1px solid #2a3444;
    selection-background-color: #2a3547;
    padding: 4px;
}
QCheckBox {
    spacing: 9px;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border: 1px solid #3a4558;
    border-radius: 4px;
    background-color: #0e131b;
}
QCheckBox::indicator:checked {
    background-color: #c8a66a;
    border-color: #c8a66a;
}
QSlider::groove:horizontal {
    height: 4px;
    background: #2a3444;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #c8a66a;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    width: 16px;
    margin: -6px 0;
    border-radius: 8px;
    background: #f1ece3;
}
QScrollArea {
    border: none;
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #2a3444;
    border-radius: 5px;
    min-height: 30px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QListWidget#profiles {
    background-color: #0e131b;
    border: 1px solid #2a3444;
    border-radius: 8px;
    padding: 4px;
}
QListWidget#profiles::item {
    padding: 9px 8px;
    border-radius: 6px;
}
QListWidget#profiles::item:selected {
    background-color: #2a3547;
}
QSplitter::handle {
    background-color: #232b38;
    width: 1px;
}
"""


# ---------------------------------------------------------------------------
# Small reusable widgets
# ---------------------------------------------------------------------------


class ColorButton(QPushButton):
    colorChanged = Signal(str)

    def __init__(self, color: str, parent=None) -> None:
        super().__init__(parent)
        self._color = QColor(color).name() if QColor(color).isValid() else "#ffffff"
        self.setMinimumWidth(120)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._pick)
        self._refresh()

    def color(self) -> str:
        return self._color

    def set_color(self, color: str) -> None:
        parsed = QColor(color)
        if not parsed.isValid():
            return
        self._color = parsed.name()
        self._refresh()

    def _refresh(self) -> None:
        self.setText(self._color.upper())
        foreground = "#12151a" if QColor(self._color).lightness() > 145 else "#f1ece3"
        self.setStyleSheet(
            "QPushButton {"
            f"background-color: {self._color}; color: {foreground};"
            "border: 1px solid #3a4558; border-radius: 6px; padding: 6px 10px;"
            "font-weight: 600; }"
            "QPushButton:hover { border: 1px solid #f1ece3; }"
        )

    def _pick(self) -> None:
        selected = QColorDialog.getColor(QColor(self._color), self, "Выберите цвет")
        if selected.isValid():
            self.set_color(selected.name())
            self.colorChanged.emit(self._color)


class HotkeyCaptureButton(QPushButton):
    keysChanged = Signal(list)

    MODIFIER_NAMES = {
        "KEY_LEFTSHIFT",
        "KEY_RIGHTSHIFT",
        "KEY_LEFTCTRL",
        "KEY_RIGHTCTRL",
        "KEY_LEFTALT",
        "KEY_RIGHTALT",
        "KEY_LEFTMETA",
        "KEY_RIGHTMETA",
    }

    QT_FALLBACK = {
        Qt.Key_Space: "KEY_SPACE",
        Qt.Key_Return: "KEY_ENTER",
        Qt.Key_Enter: "KEY_ENTER",
        Qt.Key_Tab: "KEY_TAB",
        Qt.Key_Backspace: "KEY_BACKSPACE",
        Qt.Key_Escape: "KEY_ESC",
        Qt.Key_Delete: "KEY_DELETE",
        Qt.Key_Insert: "KEY_INSERT",
        Qt.Key_Home: "KEY_HOME",
        Qt.Key_End: "KEY_END",
        Qt.Key_PageUp: "KEY_PAGEUP",
        Qt.Key_PageDown: "KEY_PAGEDOWN",
        Qt.Key_Up: "KEY_UP",
        Qt.Key_Down: "KEY_DOWN",
        Qt.Key_Left: "KEY_LEFT",
        Qt.Key_Right: "KEY_RIGHT",
        Qt.Key_Minus: "KEY_MINUS",
        Qt.Key_Equal: "KEY_EQUAL",
        Qt.Key_BracketLeft: "KEY_LEFTBRACE",
        Qt.Key_BracketRight: "KEY_RIGHTBRACE",
        Qt.Key_Backslash: "KEY_BACKSLASH",
        Qt.Key_Semicolon: "KEY_SEMICOLON",
        Qt.Key_Apostrophe: "KEY_APOSTROPHE",
        Qt.Key_Comma: "KEY_COMMA",
        Qt.Key_Period: "KEY_DOT",
        Qt.Key_Slash: "KEY_SLASH",
        Qt.Key_QuoteLeft: "KEY_GRAVE",
        Qt.Key_VolumeUp: "KEY_VOLUMEUP",
        Qt.Key_VolumeDown: "KEY_VOLUMEDOWN",
        Qt.Key_VolumeMute: "KEY_MUTE",
        Qt.Key_MediaPlay: "KEY_PLAYPAUSE",
        Qt.Key_MediaNext: "KEY_NEXTSONG",
        Qt.Key_MediaPrevious: "KEY_PREVIOUSSONG",
        Qt.Key_MonBrightnessUp: "KEY_BRIGHTNESSUP",
        Qt.Key_MonBrightnessDown: "KEY_BRIGHTNESSDOWN",
    }

    def __init__(self, keys: list[str] | None = None, parent=None) -> None:
        super().__init__(parent)
        self._keys: list[str] = list(keys or [])
        self._capturing = False
        self._captured: list[str] = []
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Нажмите и введите сочетание клавиш. ПКМ — очистить.")
        self.setText(human_keys(self._keys) or "Нажмите, чтобы задать клавиши")
        self.clicked.connect(self.start_capture)

    def keys(self) -> list[str]:
        return list(self._keys)

    def set_keys(self, keys: list[str] | None) -> None:
        self._keys = list(keys or [])
        if not self._capturing:
            self.setText(human_keys(self._keys) or "Нажмите, чтобы задать клавиши")

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self.set_keys([])
        self.keysChanged.emit([])
        event.accept()

    def start_capture(self) -> None:
        if self._capturing:
            return
        self._capturing = True
        self._captured = []
        self.setFocus(Qt.OtherFocusReason)
        self.grabKeyboard()
        self.setText("Нажмите сочетание… (Esc — отмена)")
        self.setStyleSheet(
            "QPushButton { background-color: #2a3547; border: 1px solid #c8a66a;"
            "border-radius: 7px; padding: 7px 13px; color: #f1ece3; }"
        )

    def _cancel(self) -> None:
        self._capturing = False
        self._captured = []
        self.releaseKeyboard()
        self.setStyleSheet("")
        self.setText(human_keys(self._keys) or "Нажмите, чтобы задать клавиши")

    def _finish(self) -> None:
        if self._captured:
            self._keys = list(self._captured)
            self.keysChanged.emit(list(self._keys))
        self._capturing = False
        self._captured = []
        self.releaseKeyboard()
        self.setStyleSheet("")
        self.setText(human_keys(self._keys) or "Нажмите, чтобы задать клавиши")

    def _event_key_name(self, event: QKeyEvent) -> str | None:
        platform = QGuiApplication.platformName().lower()
        native = int(event.nativeScanCode() or 0)
        code = native - 8 if platform.startswith(("xcb", "x11")) else native
        if EV_KEY is not None and 0 <= code < len(EV_KEY.codes):
            event_code = EV_KEY.codes[code]
            if event_code is not None:
                name = getattr(event_code, "name", None)
                if name:
                    return name

        key = event.key()
        if Qt.Key_A <= key <= Qt.Key_Z:
            return f"KEY_{chr(key).upper()}"
        if Qt.Key_0 <= key <= Qt.Key_9:
            return f"KEY_{chr(key)}"
        if Qt.Key_F1 <= key <= Qt.Key_F24:
            return f"KEY_F{key - Qt.Key_F1 + 1}"
        return self.QT_FALLBACK.get(key)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if not self._capturing:
            super().keyPressEvent(event)
            return
        if event.isAutoRepeat():
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self._cancel()
            event.accept()
            return

        name = self._event_key_name(event)
        if name:
            if name in self.MODIFIER_NAMES:
                if name not in self._captured:
                    self._captured.append(name)
                self.setText(human_keys(self._captured) + " + …")
            else:
                if name not in self._captured:
                    self._captured.append(name)
                self._finish()
        event.accept()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if self._capturing:
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        if self._capturing:
            self._cancel()
        super().focusOutEvent(event)


class ActionRow(QFrame):
    removeRequested = Signal(object)
    duplicateRequested = Signal(object)
    changed = Signal()

    MODIFIERS = [
        ("", "Нет"),
        ("KEY_LEFTSHIFT", "Shift"),
        ("KEY_LEFTCTRL", "Ctrl"),
        ("KEY_LEFTALT", "Alt"),
        ("KEY_LEFTMETA", "Super"),
    ]
    TRIGGERS = [("immediate", "Немедленно"), ("release", "При отпускании")]

    def __init__(self, data: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("actionRow")
        self._loading = False
        self._data = copy.deepcopy(data or {})

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 9, 10, 9)
        root.setSpacing(7)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.type_combo = QComboBox()
        self.type_combo.addItem("Клавиша", "key")
        self.type_combo.addItem("Команда", "command")
        self.type_combo.setFixedWidth(116)
        self.type_combo.setToolTip(
            "Клавиша или сочетание клавиш, либо команда, которая выполняется в shell"
        )
        top.addWidget(self.type_combo)

        self.stack_host = QWidget()
        self.stack_host.setMinimumWidth(0)
        self.stack_host.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.stack = QStackedLayout(self.stack_host)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.hotkey = HotkeyCaptureButton()
        self.hotkey.setMinimumWidth(0)
        self.hotkey.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.command = QLineEdit()
        self.command.setMinimumWidth(0)
        self.command.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.command.setPlaceholderText("Например: pactl set-sink-volume @DEFAULT_SINK@ +5%")
        self.stack.addWidget(self.hotkey)
        self.stack.addWidget(self.command)
        top.addWidget(self.stack_host, 1)

        self.duplicate_button = QPushButton("Копия")
        self.duplicate_button.setObjectName("ghost")
        self.duplicate_button.setFixedWidth(62)
        self.duplicate_button.setToolTip("Дублировать это действие")
        top.addWidget(self.duplicate_button)

        self.remove_button = QPushButton("Удалить")
        self.remove_button.setObjectName("danger")
        self.remove_button.setFixedWidth(82)
        top.addWidget(self.remove_button)
        root.addLayout(top)

        details = QGridLayout()
        details.setContentsMargins(0, 0, 0, 0)
        details.setHorizontalSpacing(8)
        details.setVerticalSpacing(6)
        details.addWidget(self._label("Модификатор"), 0, 0)
        self.modifier = QComboBox()
        for value, label in self.MODIFIERS:
            self.modifier.addItem(label, value)
        self.modifier.setMinimumWidth(0)
        self.modifier.setToolTip(
            "Выполнять действие только когда эта клавиша зажата"
        )
        details.addWidget(self.modifier, 0, 1)

        details.addWidget(self._label("Срабатывание"), 0, 2)
        self.trigger = QComboBox()
        for value, label in self.TRIGGERS:
            self.trigger.addItem(label, value)
        self.trigger.setMinimumWidth(0)
        self.trigger.setToolTip(
            "Немедленно при шаге прокрутки или когда палец отпущен"
        )
        details.addWidget(self.trigger, 0, 3)

        details.addWidget(self._label("Удержание"), 1, 0)
        self.duration = QDoubleSpinBox()
        self.duration.setRange(0.0, 30.0)
        self.duration.setSingleStep(0.1)
        self.duration.setDecimals(1)
        self.duration.setSuffix(" с")
        self.duration.setFixedWidth(84)
        self.duration.setToolTip(
            "Минимальное удержание для срабатывания «при отпускании»"
        )
        details.addWidget(self.duration, 1, 1)

        details.addWidget(self._label("Подпись"), 1, 2)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Необязательно")
        self.title.setMinimumWidth(0)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.title.setToolTip("Что показать в кольце при выполнении действия")
        details.addWidget(self.title, 1, 3)

        self.value_label = self._label("Значение события")
        details.addWidget(self.value_label, 2, 0)
        self.event_value = QLineEdit()
        self.event_value.setPlaceholderText("Для колеса: 1, 120")
        self.event_value.setMinimumWidth(0)
        self.event_value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.event_value.setToolTip(
            "Значения для REL_WHEEL / других событий. Для обычных клавиш можно не заполнять."
        )
        details.addWidget(self.event_value, 2, 1, 1, 3)
        details.setColumnStretch(1, 1)
        details.setColumnStretch(3, 1)
        root.addLayout(details)

        self.type_combo.currentIndexChanged.connect(self._type_changed)
        self.modifier.currentIndexChanged.connect(self._touch)
        self.trigger.currentIndexChanged.connect(self._touch)
        self.duration.valueChanged.connect(self._touch)
        self.title.textChanged.connect(self._touch)
        self.hotkey.keysChanged.connect(self._touch)
        self.hotkey.keysChanged.connect(self._update_value_visibility)
        self.command.textChanged.connect(self._touch)
        self.command.textChanged.connect(self.command.setToolTip)
        self.event_value.textChanged.connect(self._touch)
        self.event_value.textChanged.connect(self._update_value_visibility)
        self.remove_button.clicked.connect(lambda: self.removeRequested.emit(self))
        self.duplicate_button.clicked.connect(
            lambda: self.duplicateRequested.emit(self)
        )

        self.set_data(data or {})

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        return label

    def _type_changed(self, _index: int) -> None:
        is_key = self.type_combo.currentData() == "key"
        self.stack.setCurrentIndex(0 if is_key else 1)
        self._update_value_visibility()
        if not self._loading:
            self._touch()

    def _update_value_visibility(self, *_args) -> None:
        if self.type_combo.currentData() != "key":
            self.value_label.setVisible(False)
            self.event_value.setVisible(False)
            return
        keys = self.hotkey.keys()
        has_relative_key = any(str(key).startswith("REL_") for key in keys)
        has_value = bool(self.event_value.text().strip())
        visible = has_relative_key or has_value
        self.value_label.setVisible(visible)
        self.event_value.setVisible(visible)

    def _touch(self, *_args) -> None:
        if not self._loading:
            self._data = self.get_data()
            self.changed.emit()

    def set_data(self, data: dict[str, Any]) -> None:
        self._loading = True
        self._data = copy.deepcopy(data or {})
        has_command = bool(self._data.get("command")) and not self._data.get("key")
        self.type_combo.setCurrentIndex(0 if not has_command else 1)
        self.stack.setCurrentIndex(0 if not has_command else 1)
        raw_key = self._data.get("key")
        if isinstance(raw_key, list):
            keys = raw_key
        elif raw_key:
            keys = [raw_key]
        else:
            keys = []
        self.hotkey.set_keys(keys)
        command_text = str(self._data.get("command") or "")
        self.command.setText(command_text)
        self.command.setCursorPosition(0)
        self.command.setToolTip(command_text)
        modifier = str(self._data.get("modifier") or "")
        index = self.modifier.findData(modifier)
        self.modifier.setCurrentIndex(index if index >= 0 else 0)
        trigger = str(self._data.get("trigger") or "release")
        index = self.trigger.findData(trigger)
        self.trigger.setCurrentIndex(index if index >= 0 else 1)
        self.duration.setValue(float(self._data.get("duration") or 0.0))
        self.title.setText(str(self._data.get("title") or ""))
        event_value = self._data.get("value")
        if isinstance(event_value, (list, tuple)):
            self.event_value.setText(", ".join(str(item) for item in event_value))
        elif event_value is None:
            self.event_value.setText("")
        else:
            self.event_value.setText(str(event_value))
        self._type_changed(self.type_combo.currentIndex())
        self._loading = False

    @staticmethod
    def _parse_event_value(text: str) -> Any:
        text = text.strip()
        if not text:
            return None
        parts = [part.strip() for part in text.replace(";", ",").split(",") if part.strip()]
        numbers = []
        for part in parts:
            try:
                numbers.append(int(part))
            except ValueError:
                try:
                    numbers.append(float(part))
                except ValueError:
                    return text
        if len(numbers) == 1:
            return numbers[0]
        return numbers

    def get_data(self) -> dict[str, Any]:
        mode = self.type_combo.currentData()
        result: dict[str, Any] = {
            "trigger": self.trigger.currentData(),
            "duration": round(float(self.duration.value()), 2),
        }
        modifier = self.modifier.currentData()
        if modifier:
            result["modifier"] = modifier
        title = self.title.text().strip()
        if title:
            result["title"] = title

        if mode == "command":
            command = self.command.text().strip()
            if command:
                result["command"] = command
        else:
            keys = self.hotkey.keys()
            if keys:
                # A single relative wheel event is useful for scrolling.
                if all(key.startswith("REL_") for key in keys):
                    result["key"] = keys
                elif len(keys) == 1:
                    result["key"] = keys[0]
                else:
                    result["key"] = keys
            event_value = self._parse_event_value(self.event_value.text())
            if event_value is not None:
                result["value"] = event_value
        return result


class ActionListEditor(QWidget):
    changed = Signal()

    def __init__(self, title: str, description: str = "", direction: str = "rotation", parent=None) -> None:
        super().__init__(parent)
        self._direction = direction
        self._rows: list[ActionRow] = []
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(7)

        header = QHBoxLayout()
        label = QLabel(title)
        label.setStyleSheet("font-weight: 600; color: #e6e1d8;")
        header.addWidget(label)
        header.addStretch(1)
        self.add_button = QPushButton("+ Добавить действие")
        self.add_button.setObjectName("ghost")
        self.add_button.clicked.connect(self.add_action)
        header.addWidget(self.add_button)
        root.addLayout(header)

        if description:
            hint = QLabel(description)
            hint.setObjectName("muted")
            hint.setWordWrap(True)
            root.addWidget(hint)

        self.rows_container = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_container)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(6)
        root.addWidget(self.rows_container)

        self.empty_label = QLabel("Действия не заданы")
        self.empty_label.setObjectName("muted")
        root.addWidget(self.empty_label)

    def add_action(self, data: dict[str, Any] | None = None) -> None:
        if data is None:
            data = {
                "trigger": "release" if self._direction == "center" else "immediate",
                "duration": 0.5 if self._direction == "center" else 0.0,
            }
        row = ActionRow(data)
        row.removeRequested.connect(self._remove_row)
        row.duplicateRequested.connect(self._duplicate_row)
        row.changed.connect(self.changed)
        self._rows.append(row)
        self.rows_layout.addWidget(row)
        self._refresh_empty()
        self._touch()

    def _duplicate_row(self, row: ActionRow) -> None:
        if row not in self._rows:
            return
        index = self._rows.index(row)
        copy_row = ActionRow(row.get_data())
        copy_row.removeRequested.connect(self._remove_row)
        copy_row.duplicateRequested.connect(self._duplicate_row)
        copy_row.changed.connect(self.changed)
        self._rows.insert(index + 1, copy_row)
        self.rows_layout.insertWidget(index + 1, copy_row)
        self._refresh_empty()
        self._touch()

    def _remove_row(self, row: ActionRow) -> None:
        if row in self._rows:
            self._rows.remove(row)
            row.setParent(None)
            row.deleteLater()
        self._refresh_empty()
        self._touch()

    def _refresh_empty(self) -> None:
        self.empty_label.setVisible(not self._rows)

    def _touch(self) -> None:
        if not self._loading:
            self.changed.emit()

    def set_actions(self, actions: list[dict[str, Any]] | None) -> None:
        self._loading = True
        for row in self._rows:
            row.setParent(None)
            row.deleteLater()
        self._rows = []
        for action in actions or []:
            if isinstance(action, dict):
                row = ActionRow(action)
                row.removeRequested.connect(self._remove_row)
                row.duplicateRequested.connect(self._duplicate_row)
                row.changed.connect(self.changed)
                self._rows.append(row)
                self.rows_layout.addWidget(row)
        self._refresh_empty()
        self._loading = False

    def get_actions(self) -> list[dict[str, Any]]:
        return [row.get_data() for row in self._rows if row.get_data()]


class IconsEditor(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[QLineEdit, QLineEdit, QPushButton]] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        header = QHBoxLayout()
        label = QLabel("Иконки по значению (дополнительно)")
        label.setObjectName("muted")
        header.addWidget(label)
        header.addStretch(1)
        add = QPushButton("+ Иконка")
        add.setObjectName("ghost")
        add.clicked.connect(lambda: self.add_row("", ""))
        header.addWidget(add)
        root.addLayout(header)

        self.rows_container = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_container)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        root.addWidget(self.rows_container)

    def add_row(self, state: str, path: str) -> None:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        state_edit = QLineEdit()
        state_edit.setPlaceholderText("true / false / 45")
        state_edit.setText(state)
        path_edit = QLineEdit()
        path_edit.setPlaceholderText("/path/to/icon.svg")
        path_edit.setText(path)
        browse = QPushButton("…")
        browse.setFixedWidth(32)
        remove = QPushButton("×")
        remove.setObjectName("danger")
        remove.setFixedWidth(32)
        layout.addWidget(state_edit, 0)
        layout.addWidget(path_edit, 1)
        layout.addWidget(browse)
        layout.addWidget(remove)
        self.rows_layout.addWidget(row)
        self._rows.append((state_edit, path_edit, row))

        browse.clicked.connect(lambda: self._browse(path_edit))
        remove.clicked.connect(lambda: self._remove(row))

    def _browse(self, edit: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Выберите иконку", "", "Иконки (*.svg *.png);;Все файлы (*)"
        )
        if path:
            edit.setText(path)

    def _remove(self, row: QWidget) -> None:
        self._rows = [entry for entry in self._rows if entry[2] is not row]
        row.setParent(None)
        row.deleteLater()

    def set_icons(self, icons: dict[str, str] | None) -> None:
        for _state, _path, row in self._rows:
            row.setParent(None)
            row.deleteLater()
        self._rows = []
        for state, path in (icons or {}).items():
            self.add_row(str(state), str(path))

    def get_icons(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for state_edit, path_edit, _row in self._rows:
            state = state_edit.text().strip()
            path = path_edit.text().strip()
            if state and path:
                result[state] = path
        return result


class FunctionWheelPreview(QWidget):
    """Compact preview of the selector wheel and its sector order."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._titles: list[str] = []
        self._icons: list[Any] = []
        self._active: str | None = None
        self.setMinimumSize(170, 170)
        self.setMaximumHeight(190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip("Порядок функций по часовой стрелке")

    def set_functions(self, slices: list[dict[str, Any]], active_index: int) -> None:
        self._titles = [
            str(item.get("name") or f"Функция {index + 1}")
            for index, item in enumerate(slices)
        ]
        self._icons = [item.get("icon") or None for item in slices]
        if 0 <= active_index < len(self._titles):
            self._active = self._titles[active_index]
        else:
            self._active = None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor("#232b38"))
        painter.setBrush(QColor("#0b0e13"))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 10, 10)

        if not self._titles:
            painter.setPen(QColor("#8d96a3"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Добавьте функцию")
            return

        margin = 12
        side = min(self.width() - margin * 2, self.height() - margin * 2)
        ring_rect = QRectF(
            (self.width() - side) / 2,
            (self.height() - side) / 2,
            side,
            side,
        )
        settings = RingSettings(
            size=int(side),
            style="minimal",
            show_title=False,
            show_value=False,
            show_icons=True,
            show_slice_labels=True,
            show_progress=False,
            ring_width=2,
            center_scale=0.36,
            opacity=100,
            background_opacity=82,
            accent_color="#c8a66a",
            track_color="#3d4350",
            background_color="#10141b",
            text_color="#e8e3da",
            muted_text_color="#8f96a3",
            font_scale=0.9,
        )
        state = RingState(
            enabled=True,
            mode="selector",
            touch=True,
            title=self._active,
            titles=self._titles,
            icons=self._icons,
            slice_count=len(self._titles),
            value=None,
        )
        paint_ring(painter, ring_rect, state, settings, 1.0)


class ProfileEditor(QWidget):
    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._profile: dict[str, Any] = {}
        self._slices: list[dict[str, Any]] = []
        self._mode = "single"
        self._current_slice_index = -1
        self._slice_editor: SliceEditor | None = None
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        match_group = QGroupBox("Приложение")
        match_form = QFormLayout(match_group)
        self.match = QLineEdit()
        self.match.setPlaceholderText("Например: code, firefox, telegram или none")
        match_form.addRow("Совпадение", self.match)
        root.addWidget(match_group)

        mode_group = QGroupBox("Режим работы")
        mode_layout = QVBoxLayout(mode_group)
        mode_layout.setSpacing(7)
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Что делает прокрутка"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem(
            "Одиночный — одно действие на каждый шаг", "single"
        )
        self.mode_combo.addItem(
            "Селектор — колесо функций", "selector"
        )
        mode_row.addWidget(self.mode_combo, 1)
        mode_layout.addLayout(mode_row)
        self.mode_hint = QLabel("")
        self.mode_hint.setObjectName("muted")
        self.mode_hint.setWordWrap(True)
        self.mode_hint.setMinimumHeight(34)
        mode_layout.addWidget(self.mode_hint)
        root.addWidget(mode_group)

        self.center_group = QGroupBox("Центральная кнопка")
        center_layout = QVBoxLayout(self.center_group)
        self.center_editor = ActionListEditor(
            "Нажатие в центре",
            "В одиночном режиме это обычное действие. В селекторе центр "
            "входит в выбранную функцию и возвращает к колесу.",
            direction="center",
        )
        center_layout.addWidget(self.center_editor)

        self.single_group = QGroupBox("Действия одиночного режима")
        single_layout = QVBoxLayout(self.single_group)
        single_hint = QLabel(
            "Каждый шаг прокрутки выполняет действие из выбранного направления. "
            "Можно добавить несколько вариантов — например, с модификатором."
        )
        single_hint.setObjectName("muted")
        single_hint.setWordWrap(True)
        single_layout.addWidget(single_hint)
        self.cw_editor = ActionListEditor(
            "По часовой стрелке",
            "Один шаг поворота по часовой — одно действие.",
            direction="rotation",
        )
        self.ccw_editor = ActionListEditor(
            "Против часовой стрелки",
            "Один шаг поворота против часовой — одно действие.",
            direction="rotation",
        )
        single_layout.addWidget(self.cw_editor)
        single_layout.addWidget(self.ccw_editor)
        root.addWidget(self.single_group)

        self.selector_group = QGroupBox("Колесо функций")
        selector_layout = QVBoxLayout(self.selector_group)
        selector_hint = QLabel(
            "Функции становятся секторами колеса. Порядок в списке — это порядок "
            "по часовой стрелке. Выберите функцию слева и настройте её действия справа."
        )
        selector_hint.setObjectName("muted")
        selector_hint.setWordWrap(True)
        selector_layout.addWidget(selector_hint)

        top_card = QFrame()
        top_card.setObjectName("card")
        top_layout = QHBoxLayout(top_card)
        top_layout.setContentsMargins(12, 10, 12, 10)
        top_layout.setSpacing(12)
        self.wheel_preview = FunctionWheelPreview()
        self.wheel_preview.setFixedWidth(185)
        top_layout.addWidget(self.wheel_preview)

        functions_column = QVBoxLayout()
        functions_column.setSpacing(7)
        order_hint = QLabel(
            "Порядок в списке = порядок секторов по часовой стрелке. "
            "Выберите функцию, чтобы настроить её действия."
        )
        order_hint.setObjectName("muted")
        order_hint.setWordWrap(True)
        functions_column.addWidget(order_hint)

        self.function_list = QListWidget()
        self.function_list.setObjectName("profiles")
        self.function_list.setMinimumHeight(115)
        self.function_list.setMaximumHeight(155)
        self.function_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.function_list.currentRowChanged.connect(self._function_selected)
        functions_column.addWidget(self.function_list)

        buttons = QGridLayout()
        buttons.setSpacing(6)
        self.add_slice_button = QPushButton("+ Функция")
        self.add_slice_button.setObjectName("ghost")
        self.add_slice_button.clicked.connect(self.add_slice)
        self.duplicate_slice_button = QPushButton("Дублировать")
        self.duplicate_slice_button.setObjectName("ghost")
        self.duplicate_slice_button.clicked.connect(self.duplicate_slice)
        self.remove_slice_button = QPushButton("Удалить")
        self.remove_slice_button.setObjectName("danger")
        self.remove_slice_button.clicked.connect(self.remove_slice)
        self.up_slice_button = QPushButton("↑")
        self.up_slice_button.setToolTip("Переместить функцию раньше по часовой стрелке")
        self.up_slice_button.clicked.connect(lambda: self.move_slice(-1))
        self.down_slice_button = QPushButton("↓")
        self.down_slice_button.setToolTip("Переместить функцию позже по часовой стрелке")
        self.down_slice_button.clicked.connect(lambda: self.move_slice(1))
        buttons.addWidget(self.add_slice_button, 0, 0, 1, 2)
        buttons.addWidget(self.duplicate_slice_button, 0, 2, 1, 2)
        buttons.addWidget(self.remove_slice_button, 1, 0, 1, 2)
        buttons.addWidget(self.up_slice_button, 1, 2)
        buttons.addWidget(self.down_slice_button, 1, 3)
        functions_column.addLayout(buttons)
        top_layout.addLayout(functions_column, 1)
        selector_layout.addWidget(top_card)

        self.slice_host = QWidget()
        self.slice_host_layout = QVBoxLayout(self.slice_host)
        self.slice_host_layout.setContentsMargins(0, 0, 0, 0)
        self.slice_host_layout.setSpacing(8)
        selector_layout.addWidget(self.slice_host)
        root.addWidget(self.selector_group)
        root.addWidget(self.center_group)

        self.match.textChanged.connect(self._notify_changed)
        self.center_editor.changed.connect(self._notify_changed)
        self.cw_editor.changed.connect(self._notify_changed)
        self.ccw_editor.changed.connect(self._notify_changed)
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)

        root.addStretch(1)
        self._update_mode()

    def _notify_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def _ensure_visible(self, widget: QWidget) -> None:
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if isinstance(parent, QScrollArea):
            QTimer.singleShot(0, lambda: parent.ensureWidgetVisible(widget, 0, 20))

    def _mode_index(self) -> int:
        index = self.mode_combo.findData(self._mode)
        return max(0, index)

    def _update_mode(self) -> None:
        selector = self._mode == "selector"
        self.mode_combo.blockSignals(True)
        self.mode_combo.setCurrentIndex(self._mode_index())
        self.mode_combo.blockSignals(False)
        self.single_group.setVisible(not selector)
        self.selector_group.setVisible(selector)
        # In selector mode the centre is a navigation zone (return to the
        # wheel), not an action button, so its shortcut editor is irrelevant.
        self.center_group.setVisible(not selector)
        if selector:
            self.mode_hint.setText(
                "Ведите палец из центра к сектору — функция сразу выбирается. "
                "Не отпуская палец, вращайте по кольцу, чтобы менять значение. "
                "Верните палец в центр — снова появится колесо функций."
            )
        else:
            self.mode_hint.setText(
                "Прокрутка сразу выполняет действие: отдельно по часовой и "
                "против часовой стрелки. Функции колеса можно добавить, "
                "переключив режим на «Селектор»."
            )

    def set_profile(self, profile: dict[str, Any]) -> None:
        self._loading = True
        self._profile = copy.deepcopy(profile or {})
        self._slices = copy.deepcopy(self._profile.get("slices") or [])
        self._mode = "selector" if self._slices else "single"
        self.match.setText(str(self._profile.get("match") or ""))
        self.center_editor.set_actions(self._profile.get("center") or [])
        self.cw_editor.set_actions(self._profile.get("clockwise") or [])
        self.ccw_editor.set_actions(self._profile.get("counterclockwise") or [])
        self._current_slice_index = -1
        self._clear_slice_editor()
        self._loading = False
        self._update_mode()
        self._rebuild_function_list(0)
        self._update_wheel_preview()

    def _mode_changed(self, _index: int) -> None:
        if self._loading:
            return
        mode = str(self.mode_combo.currentData() or "single")
        if mode == self._mode:
            return
        if mode == "single" and self._slices:
            answer = QMessageBox.question(
                self,
                "Одиночный режим",
                "Функции колеса останутся в памяти до сохранения, но в "
                "одиночном режиме не будут записаны в конфиг. Продолжить?",
            )
            if answer != QMessageBox.Yes:
                self.mode_combo.blockSignals(True)
                self.mode_combo.setCurrentIndex(self._mode_index())
                self.mode_combo.blockSignals(False)
                return
        self._mode = mode
        if mode == "selector" and not self._slices:
            first_slice = self._new_slice()
            # Make the transition from single mode useful immediately: the
            # first wheel function starts with the existing scroll actions.
            first_slice["clockwise"] = self.cw_editor.get_actions()
            first_slice["counterclockwise"] = self.ccw_editor.get_actions()
            self._slices.append(first_slice)
            self._update_mode()
            self._rebuild_function_list(0)
        else:
            self._update_mode()
            if mode == "selector":
                self._rebuild_function_list(max(0, self._current_slice_index))
            else:
                self._commit_current_slice()
                self._clear_slice_editor()
                self._current_slice_index = -1
                self._rebuild_function_list()
        self._update_wheel_preview()
        self.changed.emit()
        if mode == "selector":
            self._ensure_visible(self.selector_group)

    def _unique_slice_name(self, base: str) -> str:
        names = {str(item.get("name") or "") for item in self._slices}
        if base not in names:
            return base
        index = 2
        while f"{base} {index}" in names:
            index += 1
        return f"{base} {index}"

    def _new_slice(self) -> dict[str, Any]:
        next_index = len(self._slices) + 1
        return {
            "name": self._unique_slice_name(f"Функция {next_index}"),
            "enabled": True,
            "icon": "",
            "value": "",
            "unit": "",
            "command": "",
            "treshold": 90,
            "clockwise": [],
            "counterclockwise": [],
            "icons": {},
        }

    def add_slice(self) -> None:
        self._commit_current_slice()
        self._detach_editor()
        self._slices.append(self._new_slice())
        index = len(self._slices) - 1
        self._rebuild_function_list(index)
        self._update_mode()
        self._update_wheel_preview()
        self.changed.emit()
        self._ensure_visible(self.selector_group)

    def duplicate_slice(self) -> None:
        self._commit_current_slice()
        index = self._current_slice_index
        if not (0 <= index < len(self._slices)):
            return
        self._detach_editor()
        copied = copy.deepcopy(self._slices[index])
        copied["name"] = self._unique_slice_name(
            f"{copied.get('name') or 'Функция'} копия"
        )
        self._slices.insert(index + 1, copied)
        self._rebuild_function_list(index + 1)
        self._update_wheel_preview()
        self.changed.emit()

    def remove_slice(self) -> None:
        self._commit_current_slice()
        index = self._current_slice_index
        if not (0 <= index < len(self._slices)):
            return
        name = str(self._slices[index].get("name") or "функцию")
        if (
            QMessageBox.question(
                self,
                "Удалить функцию",
                f"Удалить «{name}» из колеса?",
            )
            != QMessageBox.Yes
        ):
            return
        self._detach_editor()
        self._slices.pop(index)
        if not self._slices:
            self._mode = "single"
            self._update_mode()
            self._clear_slice_editor()
            self._current_slice_index = -1
            self._rebuild_function_list()
        else:
            self._rebuild_function_list(max(0, index - 1))
        self._update_wheel_preview()
        self.changed.emit()

    def move_slice(self, delta: int) -> None:
        self._commit_current_slice()
        index = self._current_slice_index
        target = index + delta
        if not (0 <= index < len(self._slices)) or not (
            0 <= target < len(self._slices)
        ):
            return
        self._detach_editor()
        self._slices[index], self._slices[target] = (
            self._slices[target],
            self._slices[index],
        )
        self._rebuild_function_list(target)
        self._update_wheel_preview()
        self.changed.emit()

    def _rebuild_function_list(self, select: int = 0) -> None:
        self.function_list.blockSignals(True)
        self.function_list.clear()
        for index, data in enumerate(self._slices):
            name = str(data.get("name") or f"Функция {index + 1}")
            suffix = "" if data.get("enabled", True) is not False else " · выкл."
            item = QListWidgetItem(f"{index + 1}. {name}{suffix}")
            item.setData(Qt.UserRole, index)
            self.function_list.addItem(item)
        self.function_list.blockSignals(False)
        if self._slices and self._mode == "selector":
            self.function_list.setCurrentRow(
                max(0, min(select, self.function_list.count() - 1))
            )
        else:
            self._clear_slice_editor()
            self._current_slice_index = -1

    def _function_selected(self, row: int) -> None:
        if self._loading or row < 0:
            return
        if row == self._current_slice_index and self._slice_editor is not None:
            return
        self._commit_current_slice()
        self._current_slice_index = row
        self._show_slice_editor(row)
        self._update_wheel_preview()
        self.changed.emit()

    def _detach_editor(self) -> None:
        self._clear_slice_editor()
        self._current_slice_index = -1

    def _clear_slice_editor(self) -> None:
        if self._slice_editor is not None:
            self._slice_editor.setParent(None)
            self._slice_editor.deleteLater()
            self._slice_editor = None
        while self.slice_host_layout.count():
            item = self.slice_host_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _show_slice_editor(self, row: int) -> None:
        self._clear_slice_editor()
        if not (0 <= row < len(self._slices)):
            return
        editor = SliceEditor(
            row + 1,
            self._slices[row],
            show_remove=False,
            show_navigation=True,
        )
        editor.changed.connect(self._slice_changed)
        editor.backRequested.connect(lambda: self._ensure_visible(self.selector_group))
        editor.previousRequested.connect(lambda: self._select_relative_slice(-1))
        editor.nextRequested.connect(lambda: self._select_relative_slice(1))
        editor.set_navigation(row > 0, row < len(self._slices) - 1)
        self._slice_editor = editor
        self.slice_host_layout.addWidget(editor)

    def _select_relative_slice(self, delta: int) -> None:
        target = self._current_slice_index + delta
        if 0 <= target < self.function_list.count():
            self.function_list.setCurrentRow(target)
            if self._slice_editor is not None:
                self._ensure_visible(self._slice_editor)

    def _commit_current_slice(self) -> None:
        index = self._current_slice_index
        if self._slice_editor is None or not (0 <= index < len(self._slices)):
            return
        self._slices[index] = self._slice_editor.get_data()
        self._update_function_item(index)

    def _slice_changed(self) -> None:
        if self._loading:
            return
        self._commit_current_slice()
        self._update_wheel_preview()
        self.changed.emit()

    def _update_function_item(self, index: int) -> None:
        item = self.function_list.item(index)
        if item is None:
            return
        name = str(self._slices[index].get("name") or f"Функция {index + 1}")
        suffix = "" if self._slices[index].get("enabled", True) is not False else " · выкл."
        item.setText(f"{index + 1}. {name}{suffix}")

    def _update_wheel_preview(self) -> None:
        active_indices = [
            index
            for index, item in enumerate(self._slices)
            if item.get("enabled", True) is not False
        ]
        active_slices = [self._slices[index] for index in active_indices]
        active_index = -1
        if self._current_slice_index in active_indices:
            active_index = active_indices.index(self._current_slice_index)
        self.wheel_preview.set_functions(active_slices, active_index)

    def get_profile(self) -> dict[str, Any]:
        self._commit_current_slice()
        profile = copy.deepcopy(self._profile)
        profile["match"] = self.match.text().strip()
        profile["center"] = self.center_editor.get_actions()
        if self._mode == "selector":
            profile["slices"] = copy.deepcopy(self._slices)
        else:
            profile.pop("slices", None)
        profile["clockwise"] = self.cw_editor.get_actions()
        profile["counterclockwise"] = self.ccw_editor.get_actions()
        return profile


class SliceEditor(QFrame):
    removeRequested = Signal(object)
    changed = Signal()
    backRequested = Signal()
    previousRequested = Signal()
    nextRequested = Signal()

    def __init__(
        self,
        number: int,
        data: dict[str, Any],
        parent=None,
        show_remove: bool = True,
        show_navigation: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self._number = number
        self._data = copy.deepcopy(data or {})
        self._loading = True

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 14)
        root.setSpacing(9)

        header = QHBoxLayout()
        self.title_label = QLabel(f"Функция {number}")
        self.title_label.setObjectName("sectionTitle")
        header.addWidget(self.title_label)
        header.addStretch(1)
        self.remove_button = QPushButton("Удалить функцию")
        self.remove_button.setObjectName("danger")
        self.remove_button.clicked.connect(lambda: self.removeRequested.emit(self))
        self.remove_button.setVisible(show_remove)
        header.addWidget(self.remove_button)
        root.addLayout(header)

        basics = QFormLayout()
        basics.setSpacing(7)
        self.name = QLineEdit(str(self._data.get("name") or ""))
        self.name.setPlaceholderText("Например: Громкость")
        basics.addRow("Название", self.name)

        icon_row = QHBoxLayout()
        self.icon = QLineEdit(str(self._data.get("icon") or ""))
        self.icon.setPlaceholderText("/path/to/icon.svg или имя темы")
        icon_button = QPushButton("…")
        icon_button.setFixedWidth(32)
        icon_button.clicked.connect(self._browse_icon)
        icon_row.addWidget(self.icon, 1)
        icon_row.addWidget(icon_button)
        icon_widget = QWidget()
        icon_widget.setLayout(icon_row)
        icon_row.setContentsMargins(0, 0, 0, 0)
        basics.addRow("Иконка", icon_widget)

        self.threshold = QSpinBox()
        self.threshold.setRange(15, 360)
        self.threshold.setSingleStep(5)
        self.threshold.setSuffix("°")
        self.threshold.setValue(int(self._data.get("treshold") or 90))
        self.threshold.setToolTip(
            "Сколько градусов нужно повернуть, чтобы выполнить одно действие функции"
        )
        basics.addRow("Порог поворота", self.threshold)

        self.active_in_wheel = QCheckBox("Показывать функцию в колесе")
        self.active_in_wheel.setChecked(
            self._data.get("enabled", True) is not False
        )
        self.active_in_wheel.setToolTip(
            "Выключите, чтобы временно убрать функцию из колеса, не удаляя настройки"
        )
        basics.addRow("", self.active_in_wheel)
        root.addLayout(basics)

        root.addWidget(self._section_title("Что показывать в кольце"))
        display = QFormLayout()
        display.setSpacing(7)
        self.value_command = QLineEdit(str(self._data.get("value") or ""))
        self.value_command.setPlaceholderText(
            "Команда, вывод которой показывается в центре кольца"
        )
        display.addRow("Значение", self.value_command)
        self.unit = QLineEdit(str(self._data.get("unit") or ""))
        self.unit.setPlaceholderText("%, °C, …")
        display.addRow("Единица", self.unit)
        root.addLayout(display)
        display_hint = QLabel(
            "Например, для громкости: команда вывода громкости и единица «%». "
            "Если оставить пустым, в кольце будет только название функции."
        )
        display_hint.setObjectName("muted")
        display_hint.setWordWrap(True)
        root.addWidget(display_hint)

        self.icons_editor = IconsEditor()
        self.icons_editor.set_icons(self._data.get("icons") or {})
        root.addWidget(self.icons_editor)

        root.addWidget(self._section_title("Действия функции"))
        self.cw_editor = ActionListEditor(
            "По часовой стрелке",
            "Один шаг поворота по часовой — одно действие этой функции.",
            direction="rotation",
        )
        self.cw_editor.set_actions(self._data.get("clockwise") or [])
        root.addWidget(self.cw_editor)

        self.ccw_editor = ActionListEditor(
            "Против часовой стрелки",
            "Один шаг поворота против часовой — одно действие этой функции.",
            direction="rotation",
        )
        self.ccw_editor.set_actions(self._data.get("counterclockwise") or [])
        root.addWidget(self.ccw_editor)

        root.addWidget(self._section_title("Возврат в центр"))
        command_row = QHBoxLayout()
        self.slice_command = QLineEdit(str(self._data.get("command") or ""))
        self.slice_command.setPlaceholderText(
            "Необязательно: команда при возврате пальца в центр"
        )
        command_row.addWidget(self.slice_command, 1)
        root.addLayout(command_row)
        command_hint = QLabel(
            "Для функций-переключателей (например, уведомления), у которых "
            "нет действий по прокрутке: команда выполнится, когда вы вернёте "
            "палец из функции в центр. Для обычных функций оставьте пустым."
        )
        command_hint.setObjectName("muted")
        command_hint.setWordWrap(True)
        root.addWidget(command_hint)

        for field in (self.value_command, self.slice_command):
            field.setCursorPosition(0)
            if field.text():
                field.setToolTip(field.text())
            field.textChanged.connect(field.setToolTip)

        if show_navigation:
            navigation = QHBoxLayout()
            navigation.setSpacing(7)
            back_button = QPushButton("← К колесу функций")
            back_button.setObjectName("ghost")
            back_button.clicked.connect(self.backRequested)
            navigation.addWidget(back_button)
            navigation.addStretch(1)
            self.previous_button = QPushButton("← Предыдущая")
            self.previous_button.setObjectName("ghost")
            self.previous_button.clicked.connect(self.previousRequested)
            navigation.addWidget(self.previous_button)
            self.next_button = QPushButton("Следующая →")
            self.next_button.setObjectName("ghost")
            self.next_button.clicked.connect(self.nextRequested)
            navigation.addWidget(self.next_button)
            root.addLayout(navigation)

        self.name.textChanged.connect(self._name_changed)
        self.name.textChanged.connect(self._touch)
        self.icon.textChanged.connect(self._touch)
        self.threshold.valueChanged.connect(self._touch)
        self.active_in_wheel.toggled.connect(self._touch)
        self.active_in_wheel.toggled.connect(self._name_changed)
        self.value_command.textChanged.connect(self._touch)
        self.unit.textChanged.connect(self._touch)
        self.slice_command.textChanged.connect(self._touch)
        self.cw_editor.changed.connect(self.changed)
        self.ccw_editor.changed.connect(self.changed)
        self._name_changed()

        self._loading = False

    @staticmethod
    def _section_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        return label

    def set_number(self, number: int) -> None:
        self._number = number
        self._name_changed()

    def set_navigation(self, has_previous: bool, has_next: bool) -> None:
        if hasattr(self, "previous_button"):
            self.previous_button.setEnabled(has_previous)
        if hasattr(self, "next_button"):
            self.next_button.setEnabled(has_next)

    def _name_changed(self) -> None:
        name = self.name.text().strip() or f"Функция {self._number}"
        self.title_label.setText(f"Функция {self._number} · {name}")

    def _browse_icon(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите иконку",
            "",
            "Иконки (*.svg *.png);;Все файлы (*)",
        )
        if path:
            self.icon.setText(path)

    def _touch(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def get_data(self) -> dict[str, Any]:
        return {
            "name": self.name.text().strip() or f"Функция {self._number}",
            "enabled": bool(self.active_in_wheel.isChecked()),
            "icon": self.icon.text().strip(),
            "icons": self.icons_editor.get_icons(),
            "value": self.value_command.text().strip(),
            "unit": self.unit.text().strip(),
            "command": self.slice_command.text().strip(),
            "treshold": int(self.threshold.value()),
            "clockwise": self.cw_editor.get_actions(),
            "counterclockwise": self.ccw_editor.get_actions(),
        }


class ProfileListPage(QWidget):
    def __init__(self, config_dir: Path, layout_name: str, model: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.config_dir = config_dir
        self.layout_name = layout_name
        self.profiles = copy.deepcopy(model.get("profiles") or [])
        if not any(item.get("match") == "none" for item in self.profiles):
            self.profiles.insert(
                0,
                {"match": "none", "center": [], "clockwise": [], "counterclockwise": []},
            )
        self._current_index = -1
        self._loading = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        left = QFrame()
        left.setObjectName("card")
        left.setFixedWidth(250)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(8)
        label = QLabel("Профили приложений")
        label.setObjectName("sectionTitle")
        left_layout.addWidget(label)
        hint = QLabel("Первый подходящий профиль используется для активного окна.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        left_layout.addWidget(hint)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("profiles")
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_widget.currentRowChanged.connect(self._selection_changed)
        left_layout.addWidget(self.list_widget, 1)

        buttons = QHBoxLayout()
        self.add_button = QPushButton("+")
        self.add_button.setToolTip("Добавить профиль приложения")
        self.add_button.clicked.connect(self.add_profile)
        self.remove_button = QPushButton("−")
        self.remove_button.setToolTip("Удалить выбранный профиль")
        self.remove_button.clicked.connect(self.remove_profile)
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        left_layout.addLayout(buttons)

        reset = QPushButton("Сбросить к layout")
        reset.setObjectName("ghost")
        reset.clicked.connect(self.reset_to_layout)
        left_layout.addWidget(reset)
        root.addWidget(left)

        right = QScrollArea()
        right.setWidgetResizable(True)
        self.editor = ProfileEditor()
        self.editor.changed.connect(self._editor_changed)
        right.setWidget(self.editor)
        root.addWidget(right, 1)

        self._reload_list()
        if self.list_widget.count():
            self.list_widget.setCurrentRow(0)

    def _reload_list(self, select: int = 0) -> None:
        self._loading = True
        self.list_widget.clear()
        for index, profile in enumerate(self.profiles):
            match = str(profile.get("match") or "—")
            selector = " · селектор" if profile.get("slices") else ""
            item = QListWidgetItem(f"{match}{selector}")
            item.setData(Qt.UserRole, index)
            self.list_widget.addItem(item)
        self._loading = False
        if self.list_widget.count():
            self.list_widget.setCurrentRow(max(0, min(select, self.list_widget.count() - 1)))

    def _selection_changed(self, row: int) -> None:
        if self._loading or row < 0:
            return
        self._commit_current()
        self._current_index = row
        if 0 <= row < len(self.profiles):
            self.editor.set_profile(self.profiles[row])

    def _commit_current(self) -> None:
        if 0 <= self._current_index < len(self.profiles):
            self.profiles[self._current_index] = self.editor.get_profile()
            self._refresh_item(self._current_index)

    def _refresh_item(self, index: int) -> None:
        item = self.list_widget.item(index)
        if item is None:
            return
        profile = self.profiles[index]
        match = str(profile.get("match") or "—")
        selector = " · селектор" if profile.get("slices") else ""
        item.setText(f"{match}{selector}")

    def _editor_changed(self) -> None:
        if 0 <= self._current_index < len(self.profiles):
            self.profiles[self._current_index] = self.editor.get_profile()
            self._refresh_item(self._current_index)

    def add_profile(self) -> None:
        match, ok = QInputDialog.getText(
            self,
            "Новый профиль",
            "Имя приложения, путь к бинарнику или часть заголовка окна:",
        )
        if not ok:
            return
        match = match.strip()
        if not match:
            return
        if any(str(item.get("match")) == match for item in self.profiles):
            QMessageBox.information(self, "Профиль уже существует", f"Профиль «{match}» уже есть.")
            return
        profile = {"match": match, "center": [], "clockwise": [], "counterclockwise": []}
        self.profiles.append(profile)
        self._reload_list(len(self.profiles) - 1)

    def remove_profile(self) -> None:
        index = self.list_widget.currentRow()
        if index < 0:
            return
        profile = self.profiles[index]
        if str(profile.get("match")) == "none":
            QMessageBox.information(self, "Глобальный профиль", "Профиль none удалить нельзя.")
            return
        if (
            QMessageBox.question(
                self,
                "Удалить профиль",
                f"Удалить профиль «{profile.get('match')}»?",
            )
            != QMessageBox.Yes
        ):
            return
        self.profiles.pop(index)
        self._current_index = -1
        self._reload_list(max(0, index - 1))

    def reset_to_layout(self) -> None:
        if (
            QMessageBox.question(
                self,
                "Восстановить из layout",
                "Все пользовательские профили будут заменены настройками из layout-файла. Продолжить?",
            )
            != QMessageBox.Yes
        ):
            return
        model = default_shortcuts_model(self.config_dir, self.layout_name)
        self.profiles = copy.deepcopy(model.get("profiles") or [])
        self._current_index = -1
        self._reload_list(0)

    def get_model(self) -> dict[str, Any]:
        self._commit_current()
        return {"version": 1, "profiles": copy.deepcopy(self.profiles)}


class GeneralPage(QWidget):
    def __init__(self, core: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self._core = core
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        activation = QGroupBox("Активация и меню")
        form = QFormLayout(activation)
        form.setSpacing(9)
        self.activation_time = QDoubleSpinBox()
        self.activation_time.setRange(0.2, 10.0)
        self.activation_time.setSingleStep(0.1)
        self.activation_time.setDecimals(1)
        self.activation_time.setSuffix(" с")
        form.addRow("Удержание для активации", self.activation_time)

        self.settings_hold_time = QDoubleSpinBox()
        self.settings_hold_time.setRange(0.5, 30.0)
        self.settings_hold_time.setSingleStep(0.5)
        self.settings_hold_time.setDecimals(1)
        self.settings_hold_time.setSuffix(" с")
        form.addRow("Удержание для настроек", self.settings_hold_time)

        hold_hint = QLabel(
            "Зажмите верхний правый угол тачпада: короткое удержание включает DialPad, "
            "долгое — открывает это окно. Значение «настройки» должно быть больше «активации»."
        )
        hold_hint.setObjectName("muted")
        hold_hint.setWordWrap(True)
        hold_hint.setMinimumHeight(34)
        form.addRow(hold_hint)

        self.coactivator = QComboBox()
        self.coactivator.setEditable(True)
        for value in ["", "Shift", "Control", "Alt", "Shift Control", "Control Alt", "Shift Alt"]:
            self.coactivator.addItem(value or "Не требуется", value)
        form.addRow("Дополнительная клавиша", self.coactivator)
        root.addWidget(activation)

        behavior = QGroupBox("Поведение")
        form = QFormLayout(behavior)
        form.setSpacing(9)
        self.inactivity = QDoubleSpinBox()
        self.inactivity.setRange(0.0, 86400.0)
        self.inactivity.setSingleStep(10.0)
        self.inactivity.setDecimals(0)
        self.inactivity.setSuffix(" с")
        self.inactivity.setSpecialValueText("выключено")
        form.addRow("Автоотключение при бездействии", self.inactivity)

        self.touchpad_disables = QCheckBox("Отключение тачпада отключает DialPad")
        form.addRow("", self.touchpad_disables)

        self.suppress_app = QCheckBox("Игнорировать настройки конкретных приложений")
        form.addRow("", self.suppress_app)

        self.socket_enabled = QCheckBox("Передавать события в кольцо (внутренний сокет)")
        form.addRow("", self.socket_enabled)
        socket_hint = QLabel("Если выключить, кольцо и визуальная обратная связь не работают.")
        socket_hint.setObjectName("muted")
        form.addRow(socket_hint)
        root.addWidget(behavior)

        scrolling = QGroupBox("Прокрутка")
        form = QFormLayout(scrolling)
        form.setSpacing(9)
        self.default_treshold = QSpinBox()
        self.default_treshold.setRange(15, 360)
        self.default_treshold.setSingleStep(5)
        self.default_treshold.setSuffix("°")
        form.addRow("Шаг поворота", self.default_treshold)

        self.center_dwell_time = QDoubleSpinBox()
        self.center_dwell_time.setRange(0.0, 2.0)
        self.center_dwell_time.setSingleStep(0.05)
        self.center_dwell_time.setDecimals(2)
        self.center_dwell_time.setSuffix(" с")
        self.center_dwell_time.setToolTip(
            "Сколько держать палец в центре, чтобы сработала центральная "
            "кнопка или сброс селектора"
        )
        form.addRow("Задержка центра", self.center_dwell_time)
        dwell_hint = QLabel(
            "Защита от случайных срабатываний при прокрутке. 0 — срабатывать сразу."
        )
        dwell_hint.setObjectName("muted")
        dwell_hint.setWordWrap(True)
        form.addRow(dwell_hint)

        self.progress_threshold = QSpinBox()
        self.progress_threshold.setRange(0, 360)
        self.progress_threshold.setSuffix("°")
        form.addRow("Порог показа прогресса", self.progress_threshold)
        progress_hint = QLabel("0 — показывать прогресс всегда. Старое значение 120 скрывало прогресс.")
        progress_hint.setObjectName("muted")
        form.addRow(progress_hint)
        root.addWidget(scrolling)

        root.addStretch(1)
        self.load(core)

    def load(self, core: dict[str, Any]) -> None:
        self._core = core
        self.activation_time.setValue(float(core.get("activation_time", 1.0)))
        self.settings_hold_time.setValue(float(core.get("settings_hold_time", 3.0)))
        coactivator = str(core.get("top_right_icon_coactivator_key") or "").strip()
        index = self.coactivator.findData(coactivator)
        if index < 0 and coactivator:
            self.coactivator.addItem(coactivator, coactivator)
            index = self.coactivator.count() - 1
        self.coactivator.setCurrentIndex(max(0, index))
        self.inactivity.setValue(float(core.get("disable_due_inactivity_time", 0.0)))
        self.touchpad_disables.setChecked(bool(core.get("touchpad_disables_dialpad", True)))
        self.suppress_app.setChecked(bool(core.get("config_supress_app_specifics_shortcuts", False)))
        self.socket_enabled.setChecked(bool(core.get("socket_enabled", True)))
        self.default_treshold.setValue(int(core.get("default_treshold", 90)))
        self.center_dwell_time.setValue(float(core.get("center_dwell_time", 0.20)))
        self.progress_threshold.setValue(int(core.get("socket_send_progress_above_treshold", 0)))

    def collect(self) -> dict[str, Any]:
        coactivator = self.coactivator.currentData()
        if coactivator is None:
            coactivator = self.coactivator.currentText().strip()
        return {
            "activation_time": round(float(self.activation_time.value()), 2),
            "settings_hold_time": round(float(self.settings_hold_time.value()), 2),
            "top_right_icon_coactivator_key": str(coactivator or "").strip(),
            "disable_due_inactivity_time": float(self.inactivity.value()),
            "touchpad_disables_dialpad": bool(self.touchpad_disables.isChecked()),
            "config_supress_app_specifics_shortcuts": bool(self.suppress_app.isChecked()),
            "socket_enabled": bool(self.socket_enabled.isChecked()),
            "default_treshold": int(self.default_treshold.value()),
            "center_dwell_time": round(float(self.center_dwell_time.value()), 3),
            "socket_send_progress_above_treshold": int(self.progress_threshold.value()),
        }


class RingPreview(QWidget):
    def __init__(self, settings: RingSettings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.state = RingState(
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
        self._phase = 0.0
        self.setMinimumSize(320, 340)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.start(60)

    def set_settings(self, settings: RingSettings) -> None:
        self.settings = settings
        self.update()

    def _animate(self) -> None:
        self._phase = (self._phase + 0.045) % (math.pi * 2)
        self.state.value = 45 + math.sin(self._phase) * 35
        self.state.progress_angle = 62 + math.sin(self._phase) * 24
        self.state.finger_angle = (45 + math.sin(self._phase) * 24) % 360
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#171d27"))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 14, 14)

        # Subtle desktop-like background so translucent ring elements are visible.
        painter.setBrush(QColor("#0b0e13"))
        painter.drawRoundedRect(self.rect().adjusted(18, 45, -18, -18), 12, 12)
        painter.setPen(QColor("#2a3342"))
        for offset in range(80, self.height(), 70):
            painter.drawLine(30, offset, self.width() - 30, offset)
        painter.setPen(Qt.NoPen)

        margin = 26
        side = min(self.width() - margin * 2, self.height() - margin * 2 - 28)
        rect = QRectF(
            (self.width() - side) / 2,
            (self.height() - side) / 2 + 8,
            side,
            side,
        )
        paint_ring(painter, rect, self.state, self.settings, 1.0)


class RingPage(QWidget):
    def __init__(self, settings: RingSettings, parent=None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._loading = True

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 10, 0)
        content_layout.setSpacing(12)

        appearance = QGroupBox("Внешний вид")
        form = QFormLayout(appearance)
        form.setSpacing(9)
        self.enabled = QCheckBox("Показывать кольцо")
        form.addRow("", self.enabled)

        self.visibility = QComboBox()
        self.visibility.addItem("Только при касании (рекомендуется)", "on_touch")
        self.visibility.addItem("Всегда, пока DialPad активен", "always")
        self.visibility.addItem("Не показывать", "never")
        form.addRow("Когда показывать", self.visibility)

        self.hide_single = QCheckBox("Скрывать в одиночном режиме (не селектор)")
        form.addRow("", self.hide_single)

        self.style = QComboBox()
        self.style.addItem("Glass — мягкое стекло", "glass")
        self.style.addItem("Minimal — только кольцо", "minimal")
        self.style.addItem("Neon — свечение", "neon")
        self.style.addItem("Classic — пунктирное кольцо", "classic")
        form.addRow("Стиль", self.style)

        presets = QHBoxLayout()
        for name, colors in [
            ("ProArt", ("#c8a66a", "#3d4350", "#10141b", "#f1ece3")),
            ("Graphite", ("#d8d8d8", "#3d4350", "#10141b", "#f5f5f5")),
            ("Aurora", ("#57d6c7", "#2d4c4c", "#0c1718", "#e8fffb")),
            ("Rose", ("#e89aa8", "#553d45", "#1a1013", "#ffeef1")),
        ]:
            button = QPushButton(name)
            button.setObjectName("ghost")
            button.clicked.connect(lambda _checked=False, c=colors: self._apply_preset(c))
            presets.addWidget(button)
        presets.addStretch(1)
        form.addRow("Палитра", self._wrap_layout(presets))
        content_layout.addWidget(appearance)

        geometry = QGroupBox("Положение и размер")
        form = QFormLayout(geometry)
        form.setSpacing(9)
        self.anchor = QComboBox()
        self.anchor.addItem("По центру экрана", "center")
        self.anchor.addItem("Сверху слева", "top_left")
        self.anchor.addItem("Сверху справа", "top_right")
        self.anchor.addItem("Снизу слева", "bottom_left")
        self.anchor.addItem("Снизу справа", "bottom_right")
        self.anchor.addItem("Смещение от центра", "custom")
        form.addRow("Якорь", self.anchor)

        offset_row = QHBoxLayout()
        self.offset_x = QSpinBox()
        self.offset_x.setRange(-10000, 10000)
        self.offset_x.setSuffix(" px")
        self.offset_x.setToolTip("Смещение по X от выбранного якоря")
        self.offset_y = QSpinBox()
        self.offset_y.setRange(-10000, 10000)
        self.offset_y.setSuffix(" px")
        self.offset_y.setToolTip("Смещение по Y от выбранного якоря")
        offset_row.addWidget(QLabel("X"))
        offset_row.addWidget(self.offset_x)
        offset_row.addWidget(QLabel("Y"))
        offset_row.addWidget(self.offset_y)
        form.addRow("Смещение", self._wrap_layout(offset_row))

        self.monitor = QComboBox()
        self.monitor.addItem("Основной монитор", -1)
        for index, screen in enumerate(QGuiApplication.screens()):
            geometry_text = screen.geometry()
            self.monitor.addItem(
                f"{index + 1}: {screen.name()} ({geometry_text.width()}×{geometry_text.height()})",
                index,
            )
        form.addRow("Монитор", self.monitor)

        self.size = QSpinBox()
        self.size.setRange(140, 640)
        self.size.setSingleStep(10)
        self.size.setSuffix(" px")
        form.addRow("Диаметр", self.size)

        opacity_row = QHBoxLayout()
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(20, 100)
        self.opacity_value = QLabel("")
        self.opacity_value.setObjectName("muted")
        self.opacity_value.setFixedWidth(44)
        opacity_row.addWidget(self.opacity, 1)
        opacity_row.addWidget(self.opacity_value)
        form.addRow("Прозрачность", self._wrap_layout(opacity_row))
        content_layout.addWidget(geometry)

        colors_group = QGroupBox("Цвета")
        form = QFormLayout(colors_group)
        form.setSpacing(9)
        self.accent = ColorButton("#c8a66a")
        self.track = ColorButton("#3d4350")
        self.background = ColorButton("#10141b")
        self.text = ColorButton("#f1ece3")
        self.muted = ColorButton("#9aa3b0")
        form.addRow("Акцент / прогресс", self.accent)
        form.addRow("Дорожка", self.track)
        form.addRow("Фон", self.background)
        form.addRow("Текст", self.text)
        form.addRow("Второстепенный текст", self.muted)
        content_layout.addWidget(colors_group)

        details = QGroupBox("Детали")
        form = QFormLayout(details)
        form.setSpacing(9)
        self.ring_width = QSpinBox()
        self.ring_width.setRange(1, 16)
        self.ring_width.setSuffix(" px")
        form.addRow("Толщина кольца", self.ring_width)

        self.center_scale = QSpinBox()
        self.center_scale.setRange(30, 78)
        self.center_scale.setSuffix(" %")
        form.addRow("Размер центра", self.center_scale)

        self.font_scale = QSpinBox()
        self.font_scale.setRange(60, 180)
        self.font_scale.setSuffix(" %")
        form.addRow("Масштаб текста", self.font_scale)

        self.background_opacity = QSlider(Qt.Horizontal)
        self.background_opacity.setRange(0, 100)
        form.addRow("Плотность фона", self.background_opacity)

        self.show_title = QCheckBox("Название функции в центре")
        self.show_value = QCheckBox("Значение в центре")
        self.show_icons = QCheckBox("Иконки секторов")
        self.show_labels = QCheckBox("Подписи секторов")
        self.show_progress = QCheckBox("Дуга прогресса")
        for widget in (
            self.show_title,
            self.show_value,
            self.show_icons,
            self.show_labels,
            self.show_progress,
        ):
            form.addRow("", widget)
        content_layout.addWidget(details)

        content_layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        preview_column = QVBoxLayout()
        preview_title = QLabel("Предпросмотр")
        preview_title.setObjectName("sectionTitle")
        preview_column.addWidget(preview_title)
        self.preview = RingPreview(settings)
        preview_column.addWidget(self.preview, 1)
        test_button = QPushButton("Показать на экране")
        test_button.setObjectName("accent")
        test_button.clicked.connect(self.show_on_screen)
        preview_column.addWidget(test_button)
        reset = QPushButton("Сбросить настройки кольца")
        reset.setObjectName("ghost")
        reset.clicked.connect(self._reset)
        preview_column.addWidget(reset)
        root.addLayout(preview_column, 0)

        self._connect_signals()
        self.load(settings)
        self._loading = False
        self._sync_preview()

    @staticmethod
    def _wrap_layout(layout) -> QWidget:
        widget = QWidget()
        widget.setLayout(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        return widget

    def _connect_signals(self) -> None:
        for widget in (
            self.enabled,
            self.hide_single,
            self.show_title,
            self.show_value,
            self.show_icons,
            self.show_labels,
            self.show_progress,
        ):
            widget.toggled.connect(self._sync_preview)
        for widget in (self.visibility, self.style, self.anchor, self.monitor):
            widget.currentIndexChanged.connect(self._sync_preview)
        for widget in (
            self.size,
            self.offset_x,
            self.offset_y,
            self.ring_width,
            self.center_scale,
            self.font_scale,
            self.background_opacity,
        ):
            widget.valueChanged.connect(self._sync_preview)
        self.opacity.valueChanged.connect(self._sync_preview)
        for button in (self.accent, self.track, self.background, self.text, self.muted):
            button.colorChanged.connect(self._sync_preview)

    def load(self, settings: RingSettings) -> None:
        self._settings = settings
        self.enabled.setChecked(settings.enabled)
        index = self.visibility.findData(settings.visibility)
        self.visibility.setCurrentIndex(max(0, index))
        self.hide_single.setChecked(settings.hide_single_action)
        index = self.style.findData(settings.style)
        self.style.setCurrentIndex(max(0, index))
        index = self.anchor.findData(settings.anchor)
        self.anchor.setCurrentIndex(max(0, index))
        self.offset_x.setValue(settings.offset_x)
        self.offset_y.setValue(settings.offset_y)
        index = self.monitor.findData(settings.monitor)
        self.monitor.setCurrentIndex(max(0, index))
        self.size.setValue(settings.size)
        self.opacity.setValue(settings.opacity)
        self.opacity_value.setText(f"{settings.opacity}%")
        self.accent.set_color(settings.accent_color)
        self.track.set_color(settings.track_color)
        self.background.set_color(settings.background_color)
        self.text.set_color(settings.text_color)
        self.muted.set_color(settings.muted_text_color)
        self.ring_width.setValue(settings.ring_width)
        self.center_scale.setValue(round(settings.center_scale * 100))
        self.font_scale.setValue(round(settings.font_scale * 100))
        self.background_opacity.setValue(settings.background_opacity)
        self.show_title.setChecked(settings.show_title)
        self.show_value.setChecked(settings.show_value)
        self.show_icons.setChecked(settings.show_icons)
        self.show_labels.setChecked(settings.show_slice_labels)
        self.show_progress.setChecked(settings.show_progress)
        self._sync_preview()

    def _apply_preset(self, colors) -> None:
        accent, track, background, text = colors
        self.accent.set_color(accent)
        self.track.set_color(track)
        self.background.set_color(background)
        self.text.set_color(text)
        self._sync_preview()

    def _reset(self) -> None:
        self.load(RingSettings())

    def collect(self) -> RingSettings:
        return RingSettings(
            enabled=self.enabled.isChecked(),
            visibility=str(self.visibility.currentData()),
            hide_single_action=self.hide_single.isChecked(),
            style=str(self.style.currentData()),
            anchor=str(self.anchor.currentData()),
            offset_x=int(self.offset_x.value()),
            offset_y=int(self.offset_y.value()),
            monitor=int(self.monitor.currentData()),
            size=int(self.size.value()),
            opacity=int(self.opacity.value()),
            accent_color=self.accent.color(),
            track_color=self.track.color(),
            background_color=self.background.color(),
            text_color=self.text.color(),
            muted_text_color=self.muted.color(),
            ring_width=int(self.ring_width.value()),
            center_scale=round(self.center_scale.value() / 100.0, 2),
            background_opacity=int(self.background_opacity.value()),
            show_title=self.show_title.isChecked(),
            show_value=self.show_value.isChecked(),
            show_icons=self.show_icons.isChecked(),
            show_slice_labels=self.show_labels.isChecked(),
            show_progress=self.show_progress.isChecked(),
            font_scale=round(self.font_scale.value() / 100.0, 2),
            fade_duration=int(self._settings.fade_duration),
        )

    def _sync_preview(self, *_args) -> None:
        if self._loading:
            return
        self.opacity_value.setText(f"{self.opacity.value()}%")
        self.preview.set_settings(self.collect())

    def show_on_screen(self) -> None:
        settings = self.collect()
        payload = {
            "preview": True,
            "settings": settings.to_dict(),
            "enabled": True,
            "mode": "selector",
            "titles": ["Громкость", "Яркость", "Прокрутка", "Редактор"],
            "icons": [None, None, None, None],
            "slice_count": 4,
            "title": "Громкость",
            "finger_angle": 45,
            "progress_angle": 62,
            "value": 45,
            "unit": "%",
            "value_show_only_progress": False,
        }
        if notify_ring_ui(payload):
            self.parentWidget().window().statusBarMessage("Тестовое кольцо показано на экране")
        else:
            QMessageBox.information(
                self,
                "Кольцо не запущено",
                "Не удалось отправить тест. Проверьте сервис asus_dialpad_driver_ui.",
            )


class AboutPage(QWidget):
    def __init__(self, config_dir: Path, layout_name: str, parent=None) -> None:
        super().__init__(parent)
        self.config_dir = config_dir
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        info = QGroupBox("ASUS DialPad")
        form = QFormLayout(info)
        form.addRow("Layout", QLabel(layout_name))
        form.addRow("Папка конфигурации", QLabel(str(config_dir)))
        form.addRow("Файл настроек", QLabel(str(config_dir / "ring.json")))
        form.addRow("Файл шорткатов", QLabel(str(config_dir / "shortcuts.json")))
        hint = QLabel(
            "Долгое удержание верхнего правого угла тачпада открывает это окно. "
            "Если сервис не запущен, используйте ярлык «Настройки ASUS DialPad»."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        form.addRow("Подсказка", hint)
        root.addWidget(info)

        actions = QGroupBox("Сервис")
        actions_layout = QVBoxLayout(actions)
        open_button = QPushButton("Открыть папку конфигурации")
        open_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.config_dir)))
        )
        actions_layout.addWidget(open_button)
        restart = QPushButton("Перезапустить сервисы драйвера")
        restart.clicked.connect(self._restart_services)
        actions_layout.addWidget(restart)
        restore = QPushButton("Восстановить обычные жесты тачпада")
        restore.clicked.connect(self._restore_touchpad)
        actions_layout.addWidget(restore)
        restore_hint = QLabel(
            "Если после DialPad перестали работать прокрутка и жесты тачпада, "
            "эта кнопка снова включает touchpad в GNOME."
        )
        restore_hint.setObjectName("muted")
        restore_hint.setWordWrap(True)
        actions_layout.addWidget(restore_hint)
        root.addWidget(actions)

        root.addStretch(1)

    def _restore_touchpad(self) -> None:
        import subprocess

        user = os.environ.get("USER") or os.environ.get("LOGNAME") or ""
        commands = [
            ["gsettings", "set", "org.gnome.desktop.peripherals.touchpad", "send-events", "enabled"],
            ["gsettings", "set", "org.gnome.desktop.peripherals.touchpad", "two-finger-scrolling-enabled", "true"],
            ["synclient", "TouchpadOff=0"],
            # Restarting the driver sends the vendor lock/deactivate sequence
            # (0x61/0x00) and always leaves the touchpad in normal HID mode.
            ["systemctl", "--user", "restart", f"asus_dialpad_driver@{user}.service"],
        ]
        errors = []
        for command in commands:
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=15)
                if result.returncode != 0:
                    errors.append(result.stderr.strip() or " ".join(command))
            except FileNotFoundError:
                continue
            except Exception as exc:
                errors.append(str(exc))
        # Remove the marker used by the driver to recover after a crash.
        try:
            marker = f"/tmp/.dialpad_touchpad_disabled_{os.getuid()}"
            if os.path.exists(marker):
                os.unlink(marker)
        except OSError:
            pass
        if errors:
            QMessageBox.warning(self, "Ошибка", "\n".join(errors))
        else:
            QMessageBox.information(
                self,
                "Готово",
                "Обычные жесты тачпада включены, режим DialPad сброшен.",
            )

    def _restart_services(self) -> None:
        import subprocess

        user = os.environ.get("USER") or os.environ.get("LOGNAME") or ""
        commands = [
            ["systemctl", "--user", "restart", f"asus_dialpad_driver@{user}.service"],
            ["systemctl", "--user", "restart", f"asus_dialpad_driver_ui@{user}.service"],
        ]
        errors = []
        for command in commands:
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=10)
                if result.returncode != 0:
                    errors.append(result.stderr.strip() or " ".join(command))
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            QMessageBox.warning(self, "Ошибка", "\n".join(errors))
        else:
            QMessageBox.information(self, "Готово", "Сервисы перезапущены.")


class SettingsWindow(QMainWindow):
    def __init__(self, config_dir: Path, layout_name: str) -> None:
        super().__init__()
        self.config_dir = config_dir
        self.layout_name = layout_name
        self._status_callback = None
        self.setWindowTitle("Настройки ASUS DialPad")
        self.setMinimumSize(1040, 720)
        self.resize(1160, 800)

        self.core = read_core_config(config_dir)
        self.ring_settings = load_ring_settings(config_dir)
        try:
            model = load_shortcuts_model(config_dir)
        except ShortcutsConfigError as exc:
            QMessageBox.warning(
                self,
                "Файл шорткатов повреждён",
                f"shortcuts.json не удалось прочитать, будут показаны настройки layout.\n\n{exc}",
            )
            model = None
        if model is None:
            model = default_shortcuts_model(config_dir, layout_name)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setObjectName("header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 18, 24, 16)
        header_layout.setSpacing(10)
        title_column = QVBoxLayout()
        title_column.setSpacing(2)
        title = QLabel("ASUS DialPad")
        title.setObjectName("title")
        subtitle = QLabel(
            f"Настройки кольца, жестов и шорткатов · layout {layout_name}"
        )
        subtitle.setObjectName("subtitle")
        title_column.addWidget(title)
        title_column.addWidget(subtitle)
        header_layout.addLayout(title_column, 1)
        self.header_hint = QLabel("Удерживайте верхний правый угол тачпада дольше для меню")
        self.header_hint.setObjectName("muted")
        header_layout.addWidget(self.header_hint)
        root.addWidget(header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.nav = QListWidget()
        self.nav.setObjectName("sidebar")
        self.nav.setFixedWidth(205)
        for text in ("Общие", "Кольцо", "Действия и шорткаты", "О программе"):
            item = QListWidgetItem(text)
            self.nav.addItem(item)
        body.addWidget(self.nav)

        self.stack = QStackedWidget()
        self.general_page = GeneralPage(self.core)
        self.ring_page = RingPage(self.ring_settings)
        self.shortcuts_page = ProfileListPage(config_dir, layout_name, model)
        self.about_page = AboutPage(config_dir, layout_name)
        for page in (
            self.general_page,
            self.ring_page,
            self.shortcuts_page,
            self.about_page,
        ):
            wrapper = QWidget()
            wrapper_layout = QVBoxLayout(wrapper)
            wrapper_layout.setContentsMargins(24, 20, 24, 20)
            wrapper_layout.addWidget(page)
            self.stack.addWidget(wrapper)
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)

        footer = QFrame()
        footer.setStyleSheet(
            "QFrame { background-color: #11161f; border-top: 1px solid #232a36; }"
        )
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(24, 12, 24, 12)
        self.status_label = QLabel("Изменения сохраняются в файлы драйвера")
        self.status_label.setObjectName("muted")
        footer_layout.addWidget(self.status_label, 1)
        self.close_button = QPushButton("Закрыть")
        self.close_button.setObjectName("ghost")
        self.close_button.clicked.connect(self.close)
        footer_layout.addWidget(self.close_button)
        self.save_button = QPushButton("Сохранить")
        self.save_button.setObjectName("accent")
        self.save_button.clicked.connect(self.save_all)
        footer_layout.addWidget(self.save_button)
        root.addWidget(footer)

        self.setCentralWidget(central)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_S and event.modifiers() & Qt.ControlModifier:
            self.save_all()
            event.accept()
            return
        super().keyPressEvent(event)

    def statusBarMessage(self, text: str) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet("color: #c8a66a;")

    def save_all(self) -> None:
        core_updates = self.general_page.collect()
        ring_settings = self.ring_page.collect()
        shortcuts_model = self.shortcuts_page.get_model()

        seen_matches: set[str] = set()
        for profile in shortcuts_model.get("profiles", []):
            match = str(profile.get("match") or "").strip()
            if not match:
                QMessageBox.warning(
                    self,
                    "Проверьте профили",
                    "У каждого профиля должно быть заполнено поле «Совпадение».",
                )
                self.nav.setCurrentRow(2)
                return
            if match in seen_matches:
                QMessageBox.warning(
                    self,
                    "Проверьте профили",
                    f"Профиль «{match}» встречается больше одного раза.",
                )
                self.nav.setCurrentRow(2)
                return
            seen_matches.add(match)

            slices = profile.get("slices", []) or []
            if slices and not any(
                slice_data.get("enabled", True) is not False
                for slice_data in slices
            ):
                QMessageBox.warning(
                    self,
                    "Нет активных функций",
                    f"В профиле «{match}» все функции выключены. "
                    "Включите хотя бы одну функцию для колеса.",
                )
                self.nav.setCurrentRow(2)
                return

            slice_names: set[str] = set()
            for slice_data in slices:
                name = str(slice_data.get("name") or "").strip()
                if not name:
                    QMessageBox.warning(
                        self,
                        "Проверьте функции",
                        f"У функции в профиле «{match}» должно быть название.",
                    )
                    self.nav.setCurrentRow(2)
                    return
                if name in slice_names:
                    QMessageBox.warning(
                        self,
                        "Проверьте функции",
                        f"В профиле «{match}» название «{name}» встречается больше одного раза.",
                    )
                    self.nav.setCurrentRow(2)
                    return
                slice_names.add(name)

        activation = float(core_updates.get("activation_time", 1.0))
        hold = float(core_updates.get("settings_hold_time", 3.0))
        if hold <= activation:
            QMessageBox.warning(
                self,
                "Проверьте время удержания",
                "Время удержания для настроек должно быть больше времени активации.",
            )
            self.nav.setCurrentRow(0)
            return

        # Keep the internal state and layout name controlled by the driver.
        current_core = read_core_config(self.config_dir)
        core_updates["enabled"] = current_core.get("enabled", False)
        core_updates["layout"] = current_core.get("layout", self.layout_name)

        try:
            update_core_config(self.config_dir, core_updates)
            save_ring_settings(self.config_dir, ring_settings)
            save_shortcuts_model(self.config_dir, shortcuts_model)
        except Exception as exc:
            log.exception("Could not save settings")
            QMessageBox.critical(self, "Ошибка сохранения", str(exc))
            return

        # Tell the overlay to reload colors/size immediately. The driver
        # notices the ini/json writes through its inotify watch.
        notify_ring_ui({"settings_changed": True})
        self.statusBarMessage("Сохранено. Кольцо и шорткаты обновятся автоматически.")
        log.info("Settings saved to %s", self.config_dir)


# ---------------------------------------------------------------------------
# Single instance / launcher
# ---------------------------------------------------------------------------


class SettingsServer:
    def __init__(self, window: SettingsWindow) -> None:
        self.window = window
        self.socket: socket.socket | None = None
        self._lock_handle = None
        self._buffer = ""
        self._timer = QTimer(window)
        self._timer.timeout.connect(self._poll)
        self._timer.start(80)

    def acquire(self) -> bool:
        lock_path = Path("/tmp") / f"dialpad-settings-{os.getuid()}.lock"
        try:
            self._lock_handle = open(lock_path, "w")
            fcntl.flock(self._lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False

        try:
            if os.path.exists(SETTINGS_SOCKET_PATH):
                os.unlink(SETTINGS_SOCKET_PATH)
            self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            self.socket.bind(SETTINGS_SOCKET_PATH)
            self.socket.setblocking(False)
        except Exception:
            log.exception("Could not create settings socket")
            self.socket = None
        return True

    def _poll(self) -> None:
        if self.socket is None:
            return
        while True:
            try:
                data, _ = self.socket.recvfrom(4096)
            except BlockingIOError:
                break
            except Exception:
                break
            if not data:
                continue
            try:
                message = json.loads(data.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(message, dict) and message.get("show"):
                self.window.showNormal()
                self.window.raise_()
                self.window.activateWindow()

    def close(self) -> None:
        if self.socket is not None:
            try:
                self.socket.close()
            except Exception:
                pass
            self.socket = None
        try:
            if os.path.exists(SETTINGS_SOCKET_PATH):
                os.unlink(SETTINGS_SOCKET_PATH)
        except OSError:
            pass
        if self._lock_handle is not None:
            try:
                fcntl.flock(self._lock_handle, fcntl.LOCK_UN)
                self._lock_handle.close()
            except Exception:
                pass
            self._lock_handle = None


def choose_font(app: QApplication) -> None:
    families = set(QFontDatabase.families())
    for family in ("Noto Sans", "Ubuntu", "DejaVu Sans"):
        if family in families:
            font = QFont(family, 10)
            app.setFont(font)
            break


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="ASUS DialPad settings")
    parser.add_argument("--config-dir", default=None)
    parser.add_argument("--layout", default=None)
    parser.add_argument("--no-single-instance", action="store_true")
    args, qt_args = parser.parse_known_args()

    config_dir = config_dir_path(args.config_dir)
    layout_name = args.layout or detect_layout_name(config_dir)

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("ASUS DialPad Settings")
    app.setApplicationDisplayName("Настройки ASUS DialPad")
    app.setStyle("Fusion")
    choose_font(app)
    app.setStyleSheet(APP_STYLESHEET)

    if not args.no_single_instance:
        # A lightweight lock check before creating the window prevents a
        # second instance from briefly flashing on screen.
        lock_path = Path("/tmp") / f"dialpad-settings-{os.getuid()}.lock"
        try:
            probe = open(lock_path, "w")
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(probe, fcntl.LOCK_UN)
            probe.close()
        except OSError:
            from dialpad_shared import notify_settings_ui

            notify_settings_ui({"show": True})
            return 0

    window = SettingsWindow(config_dir, layout_name)
    server = SettingsServer(window)
    if not args.no_single_instance:
        if not server.acquire():
            from dialpad_shared import notify_settings_ui

            notify_settings_ui({"show": True})
            return 0

    window.show()
    window.raise_()
    window.activateWindow()

    def shutdown(*_args) -> None:
        server.close()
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
