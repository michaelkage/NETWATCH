# NETWATCH

A focused, cross-platform network monitor for Windows, macOS and Linux.

## Prebuilt packages

The CI pipeline produces these packages for the supported x64 platforms:

| Platform | Installer | Fallback archive |
|---|---|---|
| Windows x64 | `NETWATCH-windows-x64-Setup.exe` (Inno Setup) | `NETWATCH-windows-x64.zip` |
| macOS Intel x64 | `NETWATCH-macos-native.dmg` | `NETWATCH-macos-native.zip` |
| Linux amd64 | `NETWATCH-linux-x64.deb` | `NETWATCH-linux-x64.tar.gz` |

For pull requests and branch builds, download the files from the workflow's **Artifacts** section. Tagged GitHub Releases receive the package files automatically.

**Platform notes**
- Windows setup installs NETWATCH for all users, creates a Start-menu shortcut and includes an uninstaller. A desktop shortcut is optional.
- The macOS DMG contains `NETWATCH.app` and an Applications shortcut. This build targets Intel x64; Apple Silicon has not yet been built natively.
- The Debian package targets amd64 and is built on Ubuntu 22.04 as its compatibility baseline. It declares the Qt/X11 runtime dependencies required by the desktop application.
- The current packages are not code-signed. The macOS app is not notarized, so Gatekeeper may show an unidentified-developer warning. Windows SmartScreen may also show a reputation warning.

## One-command installation (Python tool fallback)

**macOS / Linux (Bash or Zsh):**
```sh
curl -fsSL https://raw.githubusercontent.com/michaelkage/NETWATCH/feat/cross-platform-foundation/install.sh | sh
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/michaelkage/NETWATCH/feat/cross-platform-foundation/install.ps1 | iex
```

The installer bootstraps [uv](https://docs.astral.sh/uv/) if needed, then installs NETWATCH and its Python dependencies in an isolated tool environment. Python does not need to be preinstalled. Launch from a terminal with `netwatch`.

These bootstrap links currently track the open foundation branch. Once the pull request is merged, the links can move to `main` for the permanent installation channel.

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
- `packaging/`: native installer definitions and build scripts.
- `tests`: deterministic tests without live network access.

Multi-target monitoring, DNS/route/HTTP diagnostics, speed testing, alerts, persistent history, signed installers, Apple Silicon-native packaging, and Linux formats beyond Debian remain future work.
