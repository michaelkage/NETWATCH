# Netwatch

A minimal cross-platform network monitor for Windows, macOS and Linux.

## Status
Foundation release (0.1.0): shared desktop shell, continuous ICMP reachability checks, per-target rolling statistics, interface throughput, tests and three-platform packaging workflow.

An ICMP failure is not proof that the internet is offline. Some networks block ICMP; Netwatch reports probe reachability rather than an absolute internet-availability claim.

## Development
Requires Python 3.11+.

    python -m venv .venv
    python -m pip install -e ".[dev]"
    python -m netwatch

## Architecture
- netwatch.core: platform-independent measurements and statistics.
- netwatch.network: network probes and OS-aware interface discovery.
- netwatch.ui: shared PySide6 desktop interface.
- tests: deterministic tests without live network access.

## Roadmap
1. Shared monitoring engine and desktop shell.
2. Multi-target monitoring, graphs and persistent history.
3. DNS, route and HTTP/TLS diagnostics.
4. Speed testing, alerts and export.
5. Signed installers and release automation.
