from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ProbeSample:
    target: str
    timestamp: datetime
    latency_ms: float | None
    error: str | None = None

    @property
    def reachable(self) -> bool:
        return self.latency_ms is not None


@dataclass(frozen=True, slots=True)
class TargetStats:
    sent: int
    received: int
    lost: int
    loss_percent: float
    average_ms: float | None
    minimum_ms: float | None
    maximum_ms: float | None
    jitter_ms: float | None
