"""Validated, atomic JSON configuration stored in the user's config directory."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


DEFAULTS: dict[str, Any] = {
    "probe_interval": 1.0,
    "probe_timeout": 2.0,
    "history_retention_days": 30,
    "max_concurrent_probes": 8,
    "theme": "dark",
    "minimize_to_tray": False,
    "start_minimized": False,
    "default_target": "4.2.2.2",
    "selected_interface": None,
}


def config_path() -> Path:
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    elif os.uname().sysname == "Darwin":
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

    def _validate(self) -> None:
        self.values["probe_interval"] = min(3600.0, max(0.2, float(self.values["probe_interval"])))
        self.values["probe_timeout"] = min(60.0, max(0.1, float(self.values["probe_timeout"])))
        self.values["history_retention_days"] = min(3650, max(1, int(self.values["history_retention_days"])))
        self.values["max_concurrent_probes"] = min(64, max(1, int(self.values["max_concurrent_probes"])))
        if self.values["theme"] not in {"dark", "light", "system"}:
            self.values["theme"] = "dark"
        if not isinstance(self.values["default_target"], str) or not self.values["default_target"].strip():
            self.values["default_target"] = DEFAULTS["default_target"]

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
