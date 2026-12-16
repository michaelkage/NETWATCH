"""Local-first SQLite persistence for samples, events and preferences."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Self

from netwatch.core.engine import ProbeResult


class HistoryStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS samples (
                id INTEGER PRIMARY KEY,
                target_id TEXT NOT NULL,
                target TEXT NOT NULL,
                kind TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                success INTEGER NOT NULL,
                latency_ms REAL,
                error TEXT,
                details_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS idx_samples_target_time
                ON samples(target_id, timestamp);
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY,
                timestamp TEXT NOT NULL,
                severity TEXT NOT NULL,
                category TEXT NOT NULL,
                message TEXT NOT NULL,
                target_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_events_time ON events(timestamp);
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );
        """)
        self._db.commit()

    def add_sample(self, result: ProbeResult) -> None:
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO samples
                (target_id,target,kind,timestamp,success,latency_ms,error,details_json)
                VALUES (?,?,?,?,?,?,?,?)""",
                (result.target_id, result.target, result.kind.value, result.timestamp.isoformat(),
                 int(result.success), result.latency_ms, result.error,
                 json.dumps(result.details, separators=(",", ":"))),
            )

    def add_event(self, severity: str, category: str, message: str,
                  target_id: str | None = None) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO events(timestamp,severity,category,message,target_id) VALUES(?,?,?,?,?)",
                (datetime.now(UTC).isoformat(), severity, category, message, target_id),
            )

    def set_setting(self, key: str, value: object) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO settings(key,value_json) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
                (key, json.dumps(value)),
            )

    def get_setting(self, key: str, default: object = None) -> object:
        with self._lock:
            row = self._db.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def history(self, target_id: str, limit: int = 1000) -> list[dict[str, object]]:
        if not 1 <= limit <= 100_000:
            raise ValueError("History limit must be between 1 and 100000.")
        with self._lock:
            rows = self._db.execute(
                """SELECT target,kind,timestamp,success,latency_ms,error,details_json
                FROM samples WHERE target_id=? ORDER BY timestamp DESC LIMIT ?""",
                (target_id, limit),
            ).fetchall()
        return [
            {"target": r[0], "kind": r[1], "timestamp": r[2], "success": bool(r[3]),
             "latency_ms": r[4], "error": r[5], "details": json.loads(r[6])}
            for r in reversed(rows)
        ]

    def events(self, limit: int = 500) -> list[dict[str, object]]:
        if not 1 <= limit <= 100_000:
            raise ValueError("Event limit must be between 1 and 100000.")
        with self._lock:
            rows = self._db.execute(
                "SELECT timestamp,severity,category,message,target_id FROM events "
                "ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{"timestamp": r[0], "severity": r[1], "category": r[2],
                 "message": r[3], "target_id": r[4]} for r in rows]

    def prune(self, retention_days: int = 30) -> int:
        if retention_days < 1:
            raise ValueError("Retention must be at least one day.")
        cutoff = (datetime.now(UTC) - timedelta(days=retention_days)).isoformat()
        with self._lock, self._db:
            cursor = self._db.execute("DELETE FROM samples WHERE timestamp < ?", (cutoff,))
            self._db.execute("DELETE FROM events WHERE timestamp < ?", (cutoff,))
            return cursor.rowcount

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()
