"""Threshold-based alert state transitions with duplicate suppression."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from netwatch.core.engine import ProbeResult


@dataclass(frozen=True, slots=True)
class AlertEvent:
    timestamp: datetime
    severity: str
    category: str
    message: str
    target_id: str


@dataclass(slots=True)
class AlertPolicy:
    latency_warning_ms: float = 150.0
    latency_critical_ms: float = 400.0
    loss_warning_percent: float = 10.0


class AlertManager:
    def __init__(self, policy: AlertPolicy | None = None) -> None:
        self.policy = policy or AlertPolicy()
        self._states: dict[str, str] = {}

    def evaluate(self, result: ProbeResult, loss_percent: float = 0.0) -> list[AlertEvent]:
        state = "down" if not result.success else (
            "critical" if result.latency_ms is not None and result.latency_ms >= self.policy.latency_critical_ms
            else "warning" if (
                (result.latency_ms is not None and result.latency_ms >= self.policy.latency_warning_ms)
                or loss_percent >= self.policy.loss_warning_percent
            ) else "healthy"
        )
        previous = self._states.get(result.target_id)
        self._states[result.target_id] = state
        if previous == state or (previous is None and state == "healthy"):
            return []
        if state == "healthy":
            message, severity, category = "Connectivity recovered", "info", "recovery"
        elif state == "down":
            message, severity, category = result.error or "Target is unreachable", "critical", "outage"
        else:
            message, severity, category = (
                f"Target health degraded ({state})", state, "threshold"
            )
        return [AlertEvent(datetime.now(UTC), severity, category, message, result.target_id)]
