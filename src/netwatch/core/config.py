"""Validated, atomic JSON configuration stored in the user's config directory."""
from __future__ import annotations

import json
import math
import os
import platform
import tempfile
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "probe_interval": 1.0,
    "probe_timeout": 2.0,
    "history_retention_days": 30,
    "max_concurrent_probes": 8,
    "theme": "system",
    "monitoring_profile": "balanced",
    "minimize_to_tray": False,
    "start_minimized": False,
    "default_target": "4.2.2.2",
    "selected_interface": None,
    "check_for_updates": True,
    "last_update_check": 0.0,
}


def config_path() -> Path:
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    elif platform.system() == "Darwin":
        root = Path.home() / "Library/Application Support"
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / "NETWATCH" / "settings.json"


class Settings:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else config_path()
        self.values = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.values.update({k: v for k, v in data.items() if k in DEFAULTS})
        except (OSError, json.JSONDecodeError):
            return
        self._validate()

    @staticmethod
    def _number(value: Any, default: float, minimum: float, maximum: float) -> float:
        if isinstance(value, bool):
            return default
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return default
        if not math.isfinite(number):
            return default
        return min(maximum, max(minimum, number))

    @staticmethod
    def _integer(value: Any, default: int, minimum: int, maximum: int) -> int:
        if isinstance(value, bool):
            return default
        try:
            number = int(value)
        except (TypeError, ValueError, OverflowError):
            return default
        return min(maximum, max(minimum, number))

    def _validate(self) -> None:
        self.values["probe_interval"] = self._number(
            self.values.get("probe_interval"), DEFAULTS["probe_interval"], 0.2, 3600.0
        )
        self.values["probe_timeout"] = self._number(
            self.values.get("probe_timeout"), DEFAULTS["probe_timeout"], 0.1, 60.0
        )
        self.values["history_retention_days"] = self._integer(
            self.values.get("history_retention_days"), DEFAULTS["history_retention_days"], 1, 3650
        )
        self.values["max_concurrent_probes"] = self._integer(
            self.values.get("max_concurrent_probes"), DEFAULTS["max_concurrent_probes"], 1, 64
        )
        theme = self.values.get("theme")
        if not isinstance(theme, str) or theme not in {"dark", "light", "system"}:
            self.values["theme"] = DEFAULTS["theme"]
        profile = self.values.get("monitoring_profile")
        if not isinstance(profile, str) or profile not in {"battery_saver", "balanced", "live"}:
            self.values["monitoring_profile"] = DEFAULTS["monitoring_profile"]
        for key in ("minimize_to_tray", "start_minimized", "check_for_updates"):
            if not isinstance(self.values.get(key), bool):
                self.values[key] = DEFAULTS[key]
        self.values["last_update_check"] = self._number(
            self.values.get("last_update_check"), DEFAULTS["last_update_check"], 0.0, 4102444800.0
        )
        target = self.values.get("default_target")
        if not isinstance(target, str) or not target.strip():
            self.values["default_target"] = DEFAULTS["default_target"]
        interface = self.values.get("selected_interface")
        if interface is not None and not isinstance(interface, str):
            self.values["selected_interface"] = None

    def save(self) -> None:
        self._validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix="settings-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(self.values, stream, indent=2, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def get(self, key: str) -> Any:
        return self.values[key]

    def set(self, key: str, value: Any) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        previous = self.values[key]
        self.values[key] = value
        try:
            self._validate()
            self.save()
        except (TypeError, ValueError):
            self.values[key] = previous
            raise
