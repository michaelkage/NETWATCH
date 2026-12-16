from datetime import datetime, timezone

from netwatch.core.models import ProbeSample
from netwatch.core.statistics import TargetStatistics


def sample(latency):
    return ProbeSample("example.test", datetime.now(timezone.utc), latency)


def test_statistics_count_loss_and_latency():
    stats = TargetStatistics()
    stats.add(sample(10.0))
    stats.add(sample(None))
    stats.add(sample(20.0))
    result = stats.snapshot()
    assert (result.sent, result.received, result.lost) == (3, 2, 1)
    assert round(result.loss_percent, 2) == 33.33
    assert result.average_ms == 15.0
    assert result.minimum_ms == 10.0
    assert result.maximum_ms == 20.0


def test_window_is_bounded():
    stats = TargetStatistics(window=2)
    stats.add(sample(10.0))
    stats.add(sample(20.0))
    stats.add(sample(None))
    result = stats.snapshot()
    assert result.sent == 2
    assert result.received == 1
    assert result.loss_percent == 50.0


def test_empty_statistics_are_safe():
    result = TargetStatistics().snapshot()
    assert result.sent == 0
    assert result.average_ms is None
    assert result.loss_percent == 0.0
