from collections import deque

from netwatch.core.models import ProbeSample, TargetStats


class TargetStatistics:
    """Bounded rolling statistics; jitter is smoothed RTT variation."""

    def __init__(self, window: int = 120) -> None:
        if window < 1:
            raise ValueError("window must be at least 1")
        self._samples = deque(maxlen=window)
        self._last_latency: float | None = None
        self._jitter: float | None = None

    def add(self, sample: ProbeSample) -> None:
        self._samples.append(sample)
        if sample.latency_ms is not None:
            if self._last_latency is not None:
                variation = abs(sample.latency_ms - self._last_latency)
                self._jitter = variation if self._jitter is None else self._jitter + (variation - self._jitter) / 16
            self._last_latency = sample.latency_ms

    def snapshot(self) -> TargetStats:
        sent = len(self._samples)
        values = [s.latency_ms for s in self._samples if s.latency_ms is not None]
        received = len(values)
        return TargetStats(sent, received, sent - received,
            ((sent - received) / sent * 100) if sent else 0.0,
            sum(values) / received if received else None,
            min(values) if values else None, max(values) if values else None, self._jitter)
