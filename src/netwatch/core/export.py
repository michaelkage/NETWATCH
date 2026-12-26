"""Portable CSV and JSON exports for historical monitoring data."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from netwatch.core.analytics import summarize_history
from netwatch.core.storage import HistoryStore


def export_history(store: HistoryStore, target_id: str, destination: str | Path,
                   format: str | None = None) -> Path:
    path = Path(destination).expanduser()
    selected = (format or path.suffix.lstrip(".")).lower()
    if selected not in {"csv", "json"}:
        raise ValueError("Export format must be CSV or JSON.")
    rows = store.history(target_id, limit=100_000)
    summary = summarize_history(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "target_id": target_id,
        "samples": rows,
        "summary": {
            "sent": summary.sent, "received": summary.received,
            "loss_percent": summary.loss_percent, "uptime_percent": summary.uptime_percent,
            "average_ms": summary.average_ms, "minimum_ms": summary.minimum_ms,
            "maximum_ms": summary.maximum_ms, "p50_ms": summary.p50_ms,
            "p95_ms": summary.p95_ms, "outage_count": summary.outage_count,
            "longest_outage_seconds": summary.longest_outage_seconds,
        },
    }
    if selected == "json":
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        fields = ["target", "kind", "timestamp", "success", "latency_ms", "error", "network_id", "details"]
        with path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({**row, "details": json.dumps(row.get("details", {}), ensure_ascii=False)})
    return path
