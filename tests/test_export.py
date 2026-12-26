import json
from datetime import UTC, datetime

from netwatch.core.engine import ProbeKind, ProbeResult
from netwatch.core.export import export_history
from netwatch.core.storage import HistoryStore


def test_export_json_and_csv(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    store.add_sample(ProbeResult("target", "localhost", ProbeKind.ICMP,
                                 datetime.now(UTC), True, 2.5))
    json_path = export_history(store, "target", tmp_path / "report.json")
    data = json.loads(json_path.read_text())
    assert data["summary"]["received"] == 1
    assert data["samples"][0]["network_id"] is None
    csv_path = export_history(store, "target", tmp_path / "report.csv")
    assert "latency_ms" in csv_path.read_text(encoding="utf-8-sig")
    store.close()
