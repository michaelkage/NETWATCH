"""Local-first SQLite persistence for samples, events and preferences."""
from __future__ import annotations

import hashlib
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
                details_json TEXT NOT NULL DEFAULT '{}',
                network_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_samples_target_time
                ON samples(target_id, timestamp);
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY,
                timestamp TEXT NOT NULL,
                severity TEXT NOT NULL,
                category TEXT NOT NULL,
                message TEXT NOT NULL,
                target_id TEXT,
                network_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_events_time ON events(timestamp);
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS network_profiles (
                network_id TEXT PRIMARY KEY,
                network_name TEXT NOT NULL,
                network_identity TEXT,
                created_at TEXT NOT NULL,
                last_seen TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS known_devices (
                device_key TEXT PRIMARY KEY,
                network_id TEXT NOT NULL REFERENCES network_profiles(network_id) ON DELETE CASCADE,
                address TEXT NOT NULL,
                hardware_address TEXT NOT NULL,
                interface TEXT,
                display_name TEXT,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                last_state TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_known_devices_network
                ON known_devices(network_id, last_seen DESC);
        """)
        profile_columns = {str(row[1]) for row in self._db.execute("PRAGMA table_info(network_profiles)")}
        if "network_identity" not in profile_columns:
            self._db.execute("ALTER TABLE network_profiles ADD COLUMN network_identity TEXT")
        for table in ("samples", "events"):
            columns = {
                str(row[1]) for row in self._db.execute(f"PRAGMA table_info({table})")
            }
            if "network_id" not in columns:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN network_id TEXT")
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_samples_network_time ON samples(network_id, timestamp)"
        )
        self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_network_time ON events(network_id, timestamp)"
        )
        self._db.commit()

    def upsert_network_profile(self, network_name: str, network_identity: str | None = None) -> str:
        """Remember a Wi-Fi network, separating identical SSIDs by access-point BSSID."""
        name = network_name.strip()
        if not name or len(name) > 128:
            raise ValueError("Network name must contain 1 to 128 characters.")
        identity = network_identity.strip().lower() if network_identity else None
        if identity is not None and len(identity) > 128:
            raise ValueError("Network identity must be 128 characters or fewer.")
        legacy_id = hashlib.sha256(name.encode("utf-8")).hexdigest()[:24]
        now = datetime.now(UTC).isoformat()
        with self._lock, self._db:
            network_id = legacy_id
            if not identity:
                known = self._db.execute(
                    "SELECT network_id FROM network_profiles WHERE network_name=? ORDER BY last_seen DESC LIMIT 2",
                    (name,),
                ).fetchall()
                if len(known) == 1:
                    network_id = str(known[0][0])
            if identity:
                row = self._db.execute(
                    "SELECT network_id FROM network_profiles WHERE network_name=? AND network_identity=?",
                    (name, identity),
                ).fetchone()
                if row:
                    network_id = str(row[0])
                else:
                    legacy = self._db.execute(
                        "SELECT network_id FROM network_profiles WHERE network_id=? AND network_name=? AND network_identity IS NULL",
                        (legacy_id, name),
                    ).fetchone()
                    if legacy:
                        network_id = str(legacy[0])
                    else:
                        network_id = hashlib.sha256((name.casefold() + "|bssid:" + identity).encode("utf-8")).hexdigest()[:24]
            self._db.execute(
                """INSERT INTO network_profiles
                (network_id,network_name,network_identity,created_at,last_seen)
                VALUES(?,?,?,?,?) ON CONFLICT(network_id) DO UPDATE SET
                network_name=excluded.network_name,
                network_identity=COALESCE(excluded.network_identity,network_profiles.network_identity),
                last_seen=excluded.last_seen""",
                (network_id, name, identity, now, now),
            )
        return network_id

    def set_active_network(self, network_id: str | None) -> None:
        """Select the local network profile used for new samples and events."""
        with self._lock:
            if network_id is not None:
                row = self._db.execute(
                    "SELECT 1 FROM network_profiles WHERE network_id=?", (network_id,)
                ).fetchone()
                if row is None:
                    raise KeyError("Network profile was not found.")
            with self._db:
                self._db.execute(
                    "INSERT INTO settings(key,value_json) VALUES('active_network_id',?) "
                    "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
                    (json.dumps(network_id),),
                )

    def _active_network_id_unlocked(self) -> str | None:
        row = self._db.execute(
            "SELECT value_json FROM settings WHERE key='active_network_id'"
        ).fetchone()
        value = json.loads(row[0]) if row else None
        return value if isinstance(value, str) else None

    def upsert_device(
        self,
        network_id: str,
        address: str,
        hardware_address: str,
        state: str,
        interface: str | None = None,
    ) -> str:
        """Remember a cache observation without claiming it proves the device is online."""
        ip = address.strip()
        mac = hardware_address.strip().lower()
        if not ip or len(ip) > 64 or len(mac) > 64:
            raise ValueError("Device address fields are invalid.")
        if state not in {"Recently reachable", "Cached"}:
            raise ValueError("Unsupported neighbour-cache state.")
        device_key = f"{network_id}:{mac}" if mac else f"{network_id}:{ip}"
        now = datetime.now(UTC).isoformat()
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO known_devices
                (device_key,network_id,address,hardware_address,interface,first_seen,last_seen,last_state)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(device_key) DO UPDATE SET
                network_id=excluded.network_id,address=excluded.address,
                hardware_address=excluded.hardware_address,interface=excluded.interface,
                last_seen=excluded.last_seen,last_state=excluded.last_state""",
                (device_key, network_id, ip, mac, interface, now, now, state),
            )
        return device_key

    def devices_for_network(self, network_id: str) -> list[dict[str, object]]:
        with self._lock:
            rows = self._db.execute(
                """SELECT device_key,address,hardware_address,interface,display_name,
                first_seen,last_seen,last_state FROM known_devices
                WHERE network_id=? ORDER BY COALESCE(display_name,address), address""",
                (network_id,),
            ).fetchall()
        keys = (
            "device_key", "address", "hardware_address", "interface",
            "display_name", "first_seen", "last_seen", "last_state",
        )
        return [dict(zip(keys, row, strict=True)) for row in rows]

    def rename_device(self, device_key: str, display_name: str | None) -> None:
        """Set a user's local label; an empty label restores the generated name."""
        name = display_name.strip() if display_name else None
        if name is not None and len(name) > 64:
            raise ValueError("Device names must be 64 characters or fewer.")
        with self._lock, self._db:
            cursor = self._db.execute(
                "UPDATE known_devices SET display_name=? WHERE device_key=?",
                (name or None, device_key),
            )
            if cursor.rowcount != 1:
                raise KeyError("Remembered device was not found.")

    def add_sample(self, result: ProbeResult) -> None:
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO samples
                (target_id,target,kind,timestamp,success,latency_ms,error,details_json,network_id)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (result.target_id, result.target, result.kind.value, result.timestamp.isoformat(),
                 int(result.success), result.latency_ms, result.error,
                 json.dumps(result.details, separators=(",", ":")),
                 self._active_network_id_unlocked()),
            )

    def add_event(self, severity: str, category: str, message: str,
                  target_id: str | None = None) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO events(timestamp,severity,category,message,target_id,network_id) "
                "VALUES(?,?,?,?,?,?)",
                (
                    datetime.now(UTC).isoformat(), severity, category, message, target_id,
                    self._active_network_id_unlocked(),
                ),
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

    def history(
        self,
        target_id: str,
        limit: int = 1000,
        network_id: str | None = None,
    ) -> list[dict[str, object]]:
        if not 1 <= limit <= 100_000:
            raise ValueError("History limit must be between 1 and 100000.")
        with self._lock:
            if network_id is None:
                rows = self._db.execute(
                    """SELECT target,kind,timestamp,success,latency_ms,error,details_json,network_id
                    FROM samples WHERE target_id=? ORDER BY timestamp DESC LIMIT ?""",
                    (target_id, limit),
                ).fetchall()
            else:
                rows = self._db.execute(
                    """SELECT target,kind,timestamp,success,latency_ms,error,details_json,network_id
                    FROM samples WHERE target_id=? AND network_id=?
                    ORDER BY timestamp DESC LIMIT ?""",
                    (target_id, network_id, limit),
                ).fetchall()
        return [
            {"target": r[0], "kind": r[1], "timestamp": r[2], "success": bool(r[3]),
             "latency_ms": r[4], "error": r[5], "details": json.loads(r[6]), "network_id": r[7]}
            for r in reversed(rows)
        ]

    def events(
        self,
        limit: int = 500,
        network_id: str | None = None,
    ) -> list[dict[str, object]]:
        if not 1 <= limit <= 100_000:
            raise ValueError("Event limit must be between 1 and 100000.")
        with self._lock:
            if network_id is None:
                rows = self._db.execute(
                    "SELECT timestamp,severity,category,message,target_id,network_id FROM events "
                    "ORDER BY timestamp DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT timestamp,severity,category,message,target_id,network_id FROM events "
                    "WHERE network_id=? ORDER BY timestamp DESC LIMIT ?", (network_id, limit)
                ).fetchall()
        return [
            {"timestamp": r[0], "severity": r[1], "category": r[2],
             "message": r[3], "target_id": r[4], "network_id": r[5]}
            for r in rows
        ]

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
