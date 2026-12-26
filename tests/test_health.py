from netwatch.core.health import (
    ConnectionMetrics,
    HealthBand,
    score_connection,
)


def test_health_requires_minimum_measurements():
    result = score_connection(ConnectionMetrics(1.0, 10.0, 2.0, 0.0, 2))
    assert result.score is None
    assert result.band is HealthBand.UNKNOWN
    assert result.confidence == 0.0


def test_healthy_connection_scores_excellent():
    result = score_connection(ConnectionMetrics(1.0, 20.0, 3.0, 0.0, 20))
    assert result.score == 100
    assert result.band is HealthBand.EXCELLENT
    assert result.confidence == 1.0


def test_unavailable_measurements_are_not_fabricated():
    result = score_connection(ConnectionMetrics(0.99, None, None, 0.01, 10))
    assert result.score is not None
    assert set(result.components) == {"reliability", "delivery"}
    assert result.confidence < 0.5


def test_bad_latency_reduces_score():
    result = score_connection(ConnectionMetrics(1.0, 500.0, 10.0, 0.0, 20))
    assert result.band in {HealthBand.GOOD, HealthBand.FAIR}
    assert result.components["responsiveness"] == 0.0


def test_non_finite_measurements_are_ignored():
    result = score_connection(ConnectionMetrics(1.0, float("nan"), 0.0, 0.0, 20))
    assert result.score is not None
    assert "responsiveness" not in result.components
