import json
from datetime import UTC, datetime

from netwatch.core.engine import MonitorTarget, ProbeKind
from netwatch.core.rust_engine import RustProcessEngine, rust_result_key, rust_target_argument


def test_rust_target_arguments_cover_supported_probe_types():
    assert rust_target_argument(MonitorTarget.create("4.2.2.2", kind=ProbeKind.ICMP)) == "icmp://4.2.2.2"
    assert rust_target_argument(MonitorTarget.create("cloudflare.com", kind=ProbeKind.DNS)) == "dns://cloudflare.com"
    assert rust_target_argument(MonitorTarget.create("cloudflare.com", kind=ProbeKind.TCP, port=443)) == "tcp://cloudflare.com:443"
    assert rust_target_argument(MonitorTarget.create("https://example.com/health", kind=ProbeKind.HTTP)) == "https://example.com/health"


def test_rust_bridge_decodes_json_result_to_existing_domain_model(tmp_path):
    target = MonitorTarget.create("https://example.com/health", kind=ProbeKind.HTTP)
    received = []
    engine = RustProcessEngine(received.append, tmp_path / "netwatch-rs")
    wire = rust_target_argument(target)
    payload = {
        "target": wire,
        "protocol": "https",
        "timestamp_ms": 1_700_000_000_000,
        "success": True,
        "latency_ms": 42.5,
        "error": None,
    }
    engine._read_results_from_line(json.dumps(payload), {wire: target})
    assert len(received) == 1
    assert received[0].target_id == target.target_id
    assert received[0].kind is ProbeKind.HTTP
    assert received[0].success is True
    assert received[0].latency_ms == 42.5
    assert received[0].details["engine"] == "rust"
    assert received[0].timestamp == datetime.fromtimestamp(1_700_000_000, UTC)
    engine.close()


def test_rust_bridge_rejects_non_https_http_targets():
    target = MonitorTarget.create("http://example.com", kind=ProbeKind.HTTP)
    try:
        rust_target_argument(target)
    except ValueError:
        pass
    else:
        raise AssertionError("The Rust engine must not silently upgrade plain HTTP.")



def test_rust_bridge_matches_tcp_cli_display_format(tmp_path):
    target = MonitorTarget.create(
        "127.0.0.1", kind=ProbeKind.TCP, port=8443
    )
    received = []
    engine = RustProcessEngine(received.append, tmp_path / "netwatch-rs")
    argument = rust_target_argument(target)
    result_key = rust_result_key(target)
    assert argument == "tcp://127.0.0.1:8443"
    assert result_key == "127.0.0.1:8443"
    payload = {
        "target": result_key,
        "protocol": "tcp",
        "timestamp_ms": 1_700_000_000_000,
        "success": True,
        "latency_ms": 1.2,
        "error": None,
    }
    engine._read_results_from_line(json.dumps(payload), {result_key: target})
    assert len(received) == 1
    assert received[0].target_id == target.target_id
    assert received[0].kind is ProbeKind.TCP
    assert received[0].success is True
    engine.close()
