# NETWATCH

A focused, cross-platform network monitor for Windows, macOS and Linux.

## One-command installation

**macOS / Linux (Bash or Zsh):**
```sh
curl -fsSL https://raw.githubusercontent.com/michaelkage/NETWATCH/main/install.sh | sh
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/michaelkage/NETWATCH/main/install.ps1 | iex
```

The installer bootstraps [uv](https://docs.astral.sh/uv/) if needed, then installs NETWATCH and its Python dependencies in an isolated tool environment. Python does not need to be preinstalled. Launch from a terminal with `netwatch`.

The install commands currently track the foundation branch. After it is merged, change the installer ref to `main` for the permanent release channel.

## Development

    python -m venv .venv
    python -m pip install -e ".[dev]"
    python -m netwatch

## Measurements

- ICMP reachability and round-trip latency.
- Rolling packet-loss and smoothed RTT-variation statistics.
- Recent latency graph (last 90 probes).
- Download/upload rates from interface byte counters. These are **not** an internet speed test.

An ICMP failure is not proof that the internet is offline; some networks and hosts block ICMP.

## Architecture

- `netwatch.core`: platform-independent measurements and statistics.
- `netwatch.network`: probes and interface discovery.
- `netwatch.ui`: shared PySide6 interface.
- `tests`: deterministic tests without live network access.

Multi-target monitoring, DNS/route/HTTP diagnostics, speed testing, alerts, persistent history, and signed native installers remain future work.
