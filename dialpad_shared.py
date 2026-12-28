"""Shared configuration helpers for the ASUS DialPad driver.

The module intentionally has no Qt dependency so it can be imported by the
driver, the overlay and the graphical settings application.
"""

from __future__ import annotations

import configparser
import importlib
import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable

try:
    from libevdev import EV_KEY, EV_REL
except Exception:  # pragma: no cover - only useful in an incomplete install
    EV_KEY = None
    EV_REL = None

log = logging.getLogger("asus-dialpad-shared")

CONFIG_FILE_NAME = "dialpad_dev"
SHORTCUTS_FILE_NAME = "shortcuts.json"
RING_SETTINGS_FILE_NAME = "ring.json"
SETTINGS_LOCK_FILE_NAME = ".dialpad_settings.lock"
SETTINGS_SOCKET_PATH = "/tmp/dialpad-settings.sock"
SOCKET_PATH = "/tmp/dialpad.sock"

CONFIG_SECTION = "main"

# Keys that are stored in the classic ini file.  Keep the old misspelled
# "treshold" key for compatibility with layouts and existing configs.
CORE_DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "socket_enabled": True,
    "layout": "proartp16",
    "activation_time": 1.0,
    "settings_hold_time": 3.0,
    "disable_due_inactivity_time": 120.0,
    "touchpad_disables_dialpad": True,
    "slices_minimum_count": 4,
    "default_treshold": 90,
    "center_dwell_time": 0.20,
    "config_supress_app_specifics_shortcuts": False,
    "top_right_icon_coactivator_key": "",
    "socket_send_progress_above_treshold": 0,
}

CORE_TYPES: dict[str, type] = {
    "enabled": bool,
    "socket_enabled": bool,
    "layout": str,
    "activation_time": float,
    "settings_hold_time": float,
    "disable_due_inactivity_time": float,
    "touchpad_disables_dialpad": bool,
    "slices_minimum_count": int,
    "default_treshold": int,
    "center_dwell_time": float,
    "config_supress_app_specifics_shortcuts": bool,
    "top_right_icon_coactivator_key": str,
    "socket_send_progress_above_treshold": int,
}

STANDARD_PROFILE_KEYS = {"center", "clockwise", "counterclockwise"}


class ShortcutsConfigError(ValueError):
    """Raised when shortcuts.json cannot be parsed into a usable model."""


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------


def config_dir_path(config_dir: str | os.PathLike[str] | None = None) -> Path:
    if config_dir:
        return Path(config_dir).expanduser().resolve()

    env_dir = os.environ.get("DIALPAD_CONFIG_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()

    app_dir = app_dir_path()
    # Older installations kept dialpad_dev/ring.json/shortcuts.json next to
    # the driver; newer upstream installations use the XDG config directory.
    if any(
        (app_dir / name).exists()
        for name in (CONFIG_FILE_NAME, RING_SETTINGS_FILE_NAME, SHORTCUTS_FILE_NAME)
    ):
        return app_dir

    xdg_config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return (Path(xdg_config) / "asus-dialpad-driver").resolve()


def app_dir_path() -> Path:
    return Path(__file__).resolve().parent


def parse_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on", "y"}


def bool_to_config(value: Any) -> str:
    return "1" if parse_bool(value) else "0"


def _to_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value: Any, default: int) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _atomic_write_text(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def write_json(path: Path, data: Any) -> None:
    _atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


# ---------------------------------------------------------------------------
# Classic ini configuration
# ---------------------------------------------------------------------------


def _coerce_core_value(key: str, value: Any) -> Any:
    expected = CORE_TYPES.get(key, str)
    if expected is bool:
        return parse_bool(value, bool(CORE_DEFAULTS.get(key, False)))
    if expected is int:
        return _to_int(value, int(CORE_DEFAULTS.get(key, 0)))
    if expected is float:
        return _to_float(value, float(CORE_DEFAULTS.get(key, 0.0)))
    return "" if value is None else str(value)


def read_core_config(config_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    directory = config_dir_path(config_dir)
    config = configparser.ConfigParser()
    path = directory / CONFIG_FILE_NAME

    try:
        config.read(path, encoding="utf-8")
    except Exception:
        log.exception("Could not read %s", path)

    if not config.has_section(CONFIG_SECTION):
        config.add_section(CONFIG_SECTION)

    result: dict[str, Any] = {}
    for key, default in CORE_DEFAULTS.items():
        raw = config.get(CONFIG_SECTION, key, fallback=None)
        result[key] = default if raw is None else _coerce_core_value(key, raw)
    return result


def update_core_config(
    config_dir: str | os.PathLike[str] | None,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Update the classic ini file without dropping unknown keys.

    Returns the complete, parsed core config after the update.
    """

    directory = config_dir_path(config_dir)
    path = directory / CONFIG_FILE_NAME

    config = configparser.ConfigParser()
    try:
        config.read(path, encoding="utf-8")
    except Exception:
        log.exception("Could not read %s", path)

    if not config.has_section(CONFIG_SECTION):
        config.add_section(CONFIG_SECTION)

    for key, value in updates.items():
        if key not in CORE_TYPES:
            continue
        if CORE_TYPES[key] is bool:
            serialized = bool_to_config(value)
        elif CORE_TYPES[key] is float:
            serialized = repr(float(value))
        elif CORE_TYPES[key] is int:
            serialized = str(int(value))
        else:
            serialized = "" if value is None else str(value)
        config.set(CONFIG_SECTION, key, serialized)

    # Fill missing keys so a new installation is complete immediately.
    for key, default in CORE_DEFAULTS.items():
        if not config.has_option(CONFIG_SECTION, key):
            if CORE_TYPES[key] is bool:
                serialized = bool_to_config(default)
            elif CORE_TYPES[key] is float:
                serialized = repr(float(default))
            else:
                serialized = str(default)
            config.set(CONFIG_SECTION, key, serialized)

    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=str(directory), prefix=".dialpad_dev.", delete=False
    ) as handle:
        config.write(handle)
        tmp_name = handle.name
    try:
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass

    return read_core_config(directory)


# ---------------------------------------------------------------------------
# Layout loading and shortcut model conversion
# ---------------------------------------------------------------------------


def available_layouts() -> list[str]:
    layouts_dir = app_dir_path() / "layouts"
    try:
        return sorted(
            path.stem for path in layouts_dir.glob("*.py") if not path.name.startswith("_")
        )
    except OSError:
        return []


def detect_layout_name(config_dir: str | os.PathLike[str] | None = None) -> str:
    core = read_core_config(config_dir)
    layout = str(core.get("layout") or "").strip()
    if layout and (app_dir_path() / "layouts" / f"{layout}.py").exists():
        return layout
    layouts = available_layouts()
    if "proartp16" in layouts:
        return "proartp16"
    return layouts[0] if layouts else "proartp16"


def load_layout_module(layout_name: str):
    app_dir = str(app_dir_path())
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)
    importlib.invalidate_caches()
    return importlib.import_module(f"layouts.{layout_name}")


def layout_app_shortcuts(layout_name: str) -> dict[str, Any]:
    try:
        module = load_layout_module(layout_name)
        shortcuts = getattr(module, "app_shortcuts", {})
        return shortcuts if isinstance(shortcuts, dict) else {}
    except Exception:
        log.exception("Could not load layout %s", layout_name)
        return {}


# --- key conversion --------------------------------------------------------


def _key_lookup(name: str):
    if EV_KEY is None or EV_REL is None:
        return None
    raw = str(name).strip()
    if "." in raw:
        raw = raw.split(".")[-1]
    if raw.startswith("KEY_"):
        return getattr(EV_KEY, raw, None)
    if raw.startswith("REL_"):
        return getattr(EV_REL, raw, None)
    # A single character is a valid legacy shortcut.
    if len(raw) == 1:
        return raw
    return getattr(EV_KEY, raw, None)


def key_to_json(value: Any) -> Any:
    """Convert an evdev event, list of events or primitive value to JSON."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return [key_to_json(item) for item in value]
    if isinstance(value, dict):
        return {str(k): key_to_json(v) for k, v in value.items()}
    name = getattr(value, "name", None)
    if name:
        return name
    if isinstance(value, int) and EV_KEY is not None and EV_REL is not None:
        if 0 <= value < len(EV_KEY.codes) and EV_KEY.codes[value] is not None:
            return EV_KEY.codes[value].name
        if 0 <= value < len(EV_REL.codes) and EV_REL.codes[value] is not None:
            return EV_REL.codes[value].name
    return value


def key_from_json(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return [key_from_json(item) for item in value]
    if isinstance(value, int):
        if EV_KEY is not None and 0 <= value < len(EV_KEY.codes) and EV_KEY.codes[value] is not None:
            return EV_KEY.codes[value]
        return value
    if isinstance(value, str):
        event = _key_lookup(value)
        if event is not None:
            return event
        return value
    return value


# --- action conversion -----------------------------------------------------


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def action_to_json(action: Any) -> dict[str, Any] | None:
    if not isinstance(action, dict):
        return None

    result: dict[str, Any] = {}
    if "key" in action:
        result["key"] = key_to_json(action.get("key"))
    if "value" in action:
        # In shortcut actions "value" is the event value (e.g. [1, 120]
        # for a wheel), not a key code, so keep numbers untouched.
        result["value"] = action.get("value")
    if "command" in action and action.get("command") is not None:
        result["command"] = str(action.get("command"))
    if "modifier" in action:
        result["modifier"] = key_to_json(action.get("modifier"))
    if "trigger" in action:
        result["trigger"] = str(action.get("trigger"))
    if "duration" in action:
        result["duration"] = _to_float(action.get("duration"), 0.0)
    if "title" in action and action.get("title") is not None:
        result["title"] = str(action.get("title"))
    return result


def action_from_json(action: Any) -> dict[str, Any] | None:
    if not isinstance(action, dict):
        return None
    result: dict[str, Any] = {}
    if action.get("key") not in (None, "", []):
        result["key"] = key_from_json(action.get("key"))
    if action.get("value") is not None:
        result["value"] = action.get("value")
    if action.get("command"):
        result["command"] = str(action.get("command"))
    if action.get("modifier") not in (None, "", "none"):
        result["modifier"] = key_from_json(action.get("modifier"))
    trigger = str(action.get("trigger") or "release").strip().lower()
    result["trigger"] = "immediate" if trigger == "immediate" else "release"
    if action.get("duration") not in (None, ""):
        result["duration"] = _to_float(action.get("duration"), 0.0)
    if action.get("title"):
        result["title"] = str(action.get("title"))
    return result


def actions_to_json(actions: Any) -> list[dict[str, Any]]:
    result = []
    for action in _as_list(actions):
        converted = action_to_json(action)
        if converted is not None:
            result.append(converted)
    return result


def actions_from_json(actions: Any) -> list[dict[str, Any]]:
    result = []
    for action in _as_list(actions):
        converted = action_from_json(action)
        if converted is not None:
            result.append(converted)
    return result


# --- whole model -----------------------------------------------------------


def shortcuts_model_from_layout(shortcuts: dict[str, Any]) -> dict[str, Any]:
    profiles: list[dict[str, Any]] = []

    for match, definition in shortcuts.items():
        if not isinstance(definition, dict):
            continue

        profile: dict[str, Any] = {
            "match": str(match),
            "center": actions_to_json(definition.get("center")),
        }

        slices: list[dict[str, Any]] = []
        for key, value in definition.items():
            if key in STANDARD_PROFILE_KEYS or not isinstance(value, dict):
                continue
            slice_data: dict[str, Any] = {
                "name": str(key),
                "enabled": value.get("enabled", True) is not False,
                "icon": str(value.get("icon") or ""),
                "value": str(value.get("value") or ""),
                "unit": str(value.get("unit") or ""),
                "command": str(value.get("command") or ""),
                "treshold": _to_int(value.get("treshold"), 90),
                "clockwise": actions_to_json(value.get("clockwise")),
                "counterclockwise": actions_to_json(value.get("counterclockwise")),
            }
            icons = value.get("icons")
            if isinstance(icons, dict):
                slice_data["icons"] = {
                    str(state): str(icon) for state, icon in icons.items() if icon
                }
            slices.append(slice_data)

        if slices:
            profile["slices"] = slices
            # Keep top-level directions for round-tripping even if the driver
            # ignores them in selector mode.
            profile["clockwise"] = actions_to_json(definition.get("clockwise"))
            profile["counterclockwise"] = actions_to_json(definition.get("counterclockwise"))
        else:
            profile["clockwise"] = actions_to_json(definition.get("clockwise"))
            profile["counterclockwise"] = actions_to_json(definition.get("counterclockwise"))

        profiles.append(profile)

    if not any(profile["match"] == "none" for profile in profiles):
        profiles.insert(
            0,
            {
                "match": "none",
                "center": [],
                "clockwise": [],
                "counterclockwise": [],
            },
        )

    return {"version": 1, "profiles": profiles}


def shortcuts_layout_from_model(model: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    profiles = model.get("profiles")
    if not isinstance(profiles, list):
        raise ShortcutsConfigError("shortcuts.json: 'profiles' must be a list")

    for profile in profiles:
        if not isinstance(profile, dict):
            continue
        match = str(profile.get("match") or "").strip()
        if not match:
            continue

        definition: dict[str, Any] = {}
        center = actions_from_json(profile.get("center"))
        if center:
            definition["center"] = center

        slices = profile.get("slices")
        if isinstance(slices, list) and slices:
            for slice_data in slices:
                if not isinstance(slice_data, dict):
                    continue
                name = str(slice_data.get("name") or "").strip()
                if not name:
                    continue
                value: dict[str, Any] = {}
                icon = str(slice_data.get("icon") or "").strip()
                if icon:
                    value["icon"] = icon
                icons = slice_data.get("icons")
                if isinstance(icons, dict) and icons:
                    value["icons"] = {
                        str(state): str(icon_path)
                        for state, icon_path in icons.items()
                        if icon_path
                    }
                display_value = str(slice_data.get("value") or "").strip()
                if display_value:
                    value["value"] = display_value
                unit = str(slice_data.get("unit") or "").strip()
                if unit:
                    value["unit"] = unit
                command = str(slice_data.get("command") or "").strip()
                if command:
                    value["command"] = command
                if slice_data.get("enabled", True) is False:
                    value["enabled"] = False
                threshold = _to_int(slice_data.get("treshold"), 90)
                if threshold != 90:
                    value["treshold"] = threshold
                clockwise = actions_from_json(slice_data.get("clockwise"))
                counterclockwise = actions_from_json(slice_data.get("counterclockwise"))
                if clockwise:
                    value["clockwise"] = clockwise
                if counterclockwise:
                    value["counterclockwise"] = counterclockwise
                definition[name] = value
        else:
            clockwise = actions_from_json(profile.get("clockwise"))
            counterclockwise = actions_from_json(profile.get("counterclockwise"))
            if clockwise:
                definition["clockwise"] = clockwise
            if counterclockwise:
                definition["counterclockwise"] = counterclockwise

        result[match] = definition

    if "none" not in result:
        result["none"] = {}
    return result


def load_shortcuts_model(
    config_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any] | None:
    directory = config_dir_path(config_dir)
    path = directory / SHORTCUTS_FILE_NAME
    if not path.exists():
        return None
    try:
        data = read_json(path)
        if not isinstance(data, dict) or not isinstance(data.get("profiles"), list):
            raise ShortcutsConfigError("shortcuts.json has an unsupported structure")
        return data
    except Exception as exc:
        log.exception("Could not read %s", path)
        raise ShortcutsConfigError(str(exc)) from exc


def save_shortcuts_model(
    config_dir: str | os.PathLike[str] | None,
    model: dict[str, Any],
) -> None:
    directory = config_dir_path(config_dir)
    write_json(directory / SHORTCUTS_FILE_NAME, model)


def default_shortcuts_model(
    config_dir: str | os.PathLike[str] | None = None,
    layout_name: str | None = None,
) -> dict[str, Any]:
    if layout_name is None:
        layout_name = detect_layout_name(config_dir)
    return shortcuts_model_from_layout(layout_app_shortcuts(layout_name))


def load_shortcuts_layout(
    config_dir: str | os.PathLike[str] | None = None,
    layout_name: str | None = None,
) -> dict[str, Any]:
    """Return shortcuts in the format expected by dialpad.py."""

    model = None
    try:
        model = load_shortcuts_model(config_dir)
    except ShortcutsConfigError:
        model = None
    if model is None:
        if layout_name is None:
            layout_name = detect_layout_name(config_dir)
        return layout_app_shortcuts(layout_name)
    return shortcuts_layout_from_model(model)


# ---------------------------------------------------------------------------
# IPC helpers
# ---------------------------------------------------------------------------


def notify_ring_ui(payload: dict[str, Any], socket_path: str = SOCKET_PATH) -> bool:
    import socket

    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            sock.sendto(
                (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"),
                socket_path,
            )
        finally:
            sock.close()
        return True
    except Exception:
        return False


def notify_settings_ui(payload: dict[str, Any]) -> bool:
    return notify_ring_ui(payload, SETTINGS_SOCKET_PATH)


# ---------------------------------------------------------------------------
# Presentation helpers (shared by ring and settings preview)
# ---------------------------------------------------------------------------


def display_titles(titles: Iterable[Any]) -> list[str]:
    result: list[str] = []
    for title in titles or []:
        result.append("" if title is None else str(title))
    while result and not result[-1]:
        result.pop()
    return result


def human_key_name(name: Any) -> str:
    if not name:
        return ""
    raw = str(name)
    if "." in raw:
        raw = raw.split(".")[-1]
    raw = raw.replace("KEY_", "").replace("REL_", "")
    special = {
        "LEFTCTRL": "Ctrl",
        "RIGHTCTRL": "Right Ctrl",
        "LEFTSHIFT": "Shift",
        "RIGHTSHIFT": "Right Shift",
        "LEFTALT": "Alt",
        "RIGHTALT": "AltGr",
        "LEFTMETA": "Super",
        "RIGHTMETA": "Right Super",
        "SPACE": "Space",
        "ENTER": "Enter",
        "TAB": "Tab",
        "BACKSPACE": "Backspace",
        "ESC": "Esc",
        "DELETE": "Delete",
        "INSERT": "Insert",
        "HOME": "Home",
        "END": "End",
        "PAGEUP": "Page Up",
        "PAGEDOWN": "Page Down",
        "UP": "↑",
        "DOWN": "↓",
        "LEFT": "←",
        "RIGHT": "→",
        "VOLUMEUP": "Volume +",
        "VOLUMEDOWN": "Volume −",
        "MUTE": "Mute",
        "BRIGHTNESSUP": "Brightness +",
        "BRIGHTNESSDOWN": "Brightness −",
        "PLAYPAUSE": "Play/Pause",
        "NEXTSONG": "Next",
        "PREVIOUSSONG": "Previous",
        "WHEEL": "Wheel",
        "WHEEL_HI_RES": "Wheel Hi-Res",
    }
    if raw in special:
        return special[raw]
    if len(raw) == 1:
        return raw.upper()
    return raw.replace("_", " ").title()


def human_keys(keys: Iterable[Any]) -> str:
    return " + ".join(human_key_name(key) for key in keys if key)
