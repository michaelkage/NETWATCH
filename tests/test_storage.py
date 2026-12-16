from datetime import UTC, datetime

from netwatch.core.engine import ProbeKind, ProbeResult
from netwatch.core.storage import HistoryStore


def test_history_settings_events_and_pruning(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    result = ProbeResult("target-1", "localhost", ProbeKind.ICMP,
                         datetime.now(UTC), True, 1.25)
    store.add_sample(result)
    store.add_event("info", "recovery", "Target recovered", "target-1")
    store.set_setting("theme", "dark")
    rows = store.history("target-1")
    assert len(rows) == 1
    assert rows[0]["latency_ms"] == 1.25
    assert store.events()[0]["category"] == "recovery"
    assert store.get_setting("theme") == "dark"
    assert store.prune(30) == 0
    store.close()


def test_history_limit_is_bounded(tmp_path):
    import pytest
    store = HistoryStore(tmp_path / "history.sqlite3")
    with pytest.raises(ValueError):
        store.history("target", 0)
    store.close()
