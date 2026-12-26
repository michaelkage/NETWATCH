import socketserver
import threading

import pytest

from netwatch.core.engine import MonitorTarget, ProbeKind
from netwatch.core.rust_engine import RustProcessEngine, find_rust_engine_binary


class _NoopHandler(socketserver.BaseRequestHandler):
    def handle(self):
        return


@pytest.mark.skipif(find_rust_engine_binary() is None, reason="Rust CLI is not built in the Python test job")
def test_rust_process_engine_streams_a_real_local_tcp_result():
    binary = find_rust_engine_binary()
    assert binary is not None
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _NoopHandler)
    server.daemon_threads = True
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    received = []
    result_ready = threading.Event()
    engine = RustProcessEngine(
        lambda result: (received.append(result), result_ready.set()),
        binary,
        max_workers=2,
    )
    target = MonitorTarget.create(
        "127.0.0.1",
        kind=ProbeKind.TCP,
        port=server.server_address[1],
        interval=1.0,
        timeout=2.0,
    )
    try:
        engine.add(target)
        assert result_ready.wait(8.0), "Rust engine did not stream a result before timeout."
        assert received[0].success is True
        assert received[0].kind is ProbeKind.TCP
        assert received[0].details["engine"] == "rust"
    finally:
        engine.close()
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2.0)
