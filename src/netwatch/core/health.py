"""Transparent, confidence-aware connection health scoring."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite


class HealthBand(StrEnum):
    EXCELLENT = "Excellent"
    GOOD = "Good"
    FAIR = "Fair"
    POOR = "Poor"
    UNKNOWN = "Unknown"


@dataclass(frozen=True, slots=True)
class ConnectionMetrics:
    """Measurements from one bounded rolling window.

    Availability and loss are ratios in [0, 1]. Latency and jitter are milliseconds.
    Missing values are omitted from the score rather than treated as zero.
    """
    availability: float | None
    latency_ms: float | None
    jitter_ms: float | None
    packet_loss: float | None
    sample_count: int


@dataclass(frozen=True, slots=True)
class HealthScore:
    score: int | None
    band: HealthBand
    confidence: float
    components: dict[str, float]
    explanation: str


_WEIGHTS = {
    "reliability": 0.40,
    "responsiveness": 0.25,
    "stability": 0.20,
    "delivery": 0.15,
}


def _ratio(value: float | None) -> float | None:
    if value is None or not isfinite(value):
        return None
    return min(1.0, max(0.0, value))


def _quality(value: float | None, *, good: float, bad: float) -> float | None:
    if value is None or not isfinite(value) or value < 0:
        return None
    if value <= good:
        return 100.0
    if value >= bad:
        return 0.0
    return 100.0 * (bad - value) / (bad - good)


def score_connection(metrics: ConnectionMetrics) -> HealthScore:
    """Score measured connection quality; return Unknown without enough evidence.

    Packet loss must come from an independent packet-delivery measurement. Do not
    pass the same HTTPS success ratio as both availability and packet loss.
    """
    if metrics.sample_count < 3:
        return HealthScore(None, HealthBand.UNKNOWN, 0.0, {},
                           "Collect at least three valid checks before scoring this connection.")

    candidates = {
        "reliability": None if _ratio(metrics.availability) is None
            else _ratio(metrics.availability) * 100.0,
        "responsiveness": _quality(metrics.latency_ms, good=40.0, bad=500.0),
        "stability": _quality(metrics.jitter_ms, good=10.0, bad=200.0),
        "delivery": None if _ratio(metrics.packet_loss) is None
            else 100.0 - _ratio(metrics.packet_loss) * 100.0,
    }
    available = {name: value for name, value in candidates.items() if value is not None}
    if not available:
        return HealthScore(None, HealthBand.UNKNOWN, 0.0, {},
                           "There are not enough usable measurements to calculate connection health.")

    weight_total = sum(_WEIGHTS[name] for name in available)
    score = round(sum(value * _WEIGHTS[name] for name, value in available.items()) / weight_total)
    confidence = min(1.0, metrics.sample_count / 20.0) * weight_total
    band = (
        HealthBand.EXCELLENT if score >= 90 else
        HealthBand.GOOD if score >= 75 else
        HealthBand.FAIR if score >= 50 else
        HealthBand.POOR
    )
    weakest = min(available, key=available.get)
    explanations = {
        "reliability": "connection availability is the main issue",
        "responsiveness": "response time is the main issue",
        "stability": "response-time consistency is the main issue",
        "delivery": "some checks are not reaching their destination",
    }
    explanation = (
        "All measured areas are performing well."
        if score >= 90 else f"Main issue: {explanations[weakest]}."
    )
    return HealthScore(score, band, confidence, available, explanation)
