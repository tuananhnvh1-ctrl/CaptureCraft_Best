from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

try:
    from platformdirs import user_config_dir
except Exception:  # pragma: no cover - fallback for very small environments
    def user_config_dir(appname: str, appauthor: str | None = None) -> str:
        return str(Path.home() / f".{appname.lower()}")

APP_NAME = "CaptureCraft"
ORG_NAME = "CaptureCraft"

CONFIG_DIR = Path(user_config_dir(APP_NAME, ORG_NAME))
CONFIG_PATH = CONFIG_DIR / "settings.json"
LOG_PATH = CONFIG_DIR / "capturecraft.log"


def get_log_path() -> str:
    return str(LOG_PATH)


def default_settings() -> Dict[str, Any]:
    return {
        "output_dir": str(Path.home() / "Videos" / "CaptureCraft"),
        "capture_mode": "Full Screen",
        "monitor_index": 1,
        "fps": 30,
        "audio_source": "None",
        "copy_screenshot_to_clipboard": False,
        "minimize_to_tray": True,
        "hotkeys": {
            "start_stop": "<ctrl>+<alt>+r",
            "pause_resume": "<ctrl>+<alt>+p",
            "screenshot": "<ctrl>+<alt>+s",
        },
    }


def _deep_merge(base: Dict[str, Any], updates: Dict[str, Any]) -> Dict[str, Any]:
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


class SettingsManager:
    def __init__(self) -> None:
        self.config_dir = CONFIG_DIR
        self.config_path = CONFIG_PATH
        self.data: Dict[str, Any] = default_settings()
        self.load()

    def load(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        if not self.config_path.exists():
            self.save()
            return
        try:
            loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.data = _deep_merge(default_settings(), loaded)
        except Exception:
            self.data = default_settings()

    def save(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")

    def get(self, key: str, default: Any = None) -> Any:
        current: Any = self.data
        for part in key.split("/"):
            if not isinstance(current, dict) or part not in current:
                return default
            current = current[part]
        return current

    def set(self, key: str, value: Any) -> None:
        current = self.data
        parts = key.split("/")
        for part in parts[:-1]:
            current = current.setdefault(part, {})
        current[parts[-1]] = value
        self.save()
