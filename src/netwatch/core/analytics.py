"""Historical analytics derived from persisted samples."""
from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class HistorySummary:
    sent: int
    received: int
    loss_percent: float
    uptime_percent: float
    average_ms: float | None
    minimum_ms: float | None
    maximum_ms: float | None
    p50_ms: float | None
    p95_ms: float | None
    outage_count: int
    longest_outage_seconds: float


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def summarize_history(rows: Iterable[dict[str, object]]) -> HistorySummary:
    samples = list(rows)
    if not samples:
        return HistorySummary(0, 0, 0.0, 0.0, None, None, None, None, None, 0, 0.0)
    latencies = [
        float(row["latency_ms"]) for row in samples
        if row.get("success") and row.get("latency_ms") is not None
    ]
    received = sum(bool(row.get("success")) for row in samples)
    outage_count = 0
    longest = current = 0.0
    previous: datetime | None = None
    in_outage = False
    for row in samples:
        timestamp = datetime.fromisoformat(str(row["timestamp"]))
        if not row.get("success"):
            if not in_outage:
                outage_count += 1
                in_outage = True
                current = 0.0
            if previous is not None:
                current += max(0.0, (timestamp - previous).total_seconds())
                longest = max(longest, current)
        else:
            in_outage = False
            current = 0.0
        previous = timestamp
    sent = len(samples)
    return HistorySummary(
        sent, received, (sent - received) * 100.0 / sent,
        received * 100.0 / sent,
        sum(latencies) / len(latencies) if latencies else None,
        min(latencies) if latencies else None,
        max(latencies) if latencies else None,
        _percentile(latencies, 0.50), _percentile(latencies, 0.95),
        outage_count, longest,
    )
