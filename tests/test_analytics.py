from datetime import UTC, datetime, timedelta

from netwatch.core.analytics import summarize_history


def test_summary_percentiles_loss_and_outages():
    start = datetime.now(UTC)
    rows = [
        {"timestamp": (start + timedelta(seconds=i)).isoformat(),
         "success": ok, "latency_ms": latency}
        for i, (ok, latency) in enumerate([(True, 10.0), (False, None), (False, None), (True, 30.0)])
    ]
    summary = summarize_history(rows)
    assert summary.sent == 4
    assert summary.received == 2
    assert summary.loss_percent == 50
    assert summary.uptime_percent == 50
    assert summary.p50_ms == 20
    assert summary.p95_ms == 29
    assert summary.outage_count == 1
    # Outage duration runs from the first failed sample until the first recovery.
    assert summary.longest_outage_seconds == 2


def test_empty_summary():
    summary = summarize_history([])
    assert summary.sent == 0
    assert summary.average_ms is None
