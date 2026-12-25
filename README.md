# NETWATCH

A focused, cross-platform network monitor for Windows, macOS and Linux.

## Prebuilt packages

The CI pipeline produces these packages for the supported x64 platforms:

| Platform | Installer | Fallback archive |
|---|---|---|
| Windows x64 | `NETWATCH-windows-x64-Setup.exe` (Inno Setup) | `NETWATCH-windows-x64.zip` |
| macOS Intel x64 | `NETWATCH-macos-native.dmg` | `NETWATCH-macos-native.zip` |
| Linux amd64 | `NETWATCH-linux-x64.deb` | `NETWATCH-linux-x64.tar.gz` |

For pull requests and branch builds, download the files from the workflow's **Artifacts** section. Tagged GitHub Releases receive the desktop packages, standalone Rust CLI binaries, Android APK and Termux installer automatically.

**Platform notes**
- Windows setup installs NETWATCH for all users, creates a Start-menu shortcut and includes an uninstaller. A desktop shortcut is optional.
- The macOS DMG contains `NETWATCH.app` and an Applications shortcut. This build targets Intel x64; Apple Silicon has not yet been built natively.
- The Debian package targets amd64 and is built on Ubuntu 22.04 as its compatibility baseline. It declares the Qt/X11 runtime dependencies required by the desktop application.
- The current packages are not code-signed. The macOS app is not notarized, so Gatekeeper may show an unidentified-developer warning. Windows SmartScreen may also show a reputation warning.

## One-command installation (Python tool fallback)

**macOS / Linux (Bash or Zsh):**
```sh
curl -fsSL https://raw.githubusercontent.com/michaelkage/NETWATCH/main/install.sh | sh
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/michaelkage/NETWATCH/main/install.ps1 | iex
```

The installer bootstraps [uv](https://docs.astral.sh/uv/) if needed, then installs NETWATCH and its Python dependencies in an isolated tool environment. Python does not need to be preinstalled. On Windows, the installer also adds the `uv` tool executable directory to your user PATH. Launch from a new terminal with `netwatch`.

The installers track `main`, so fresh installations always use the current stable source.

## Terminal edition and Termux

The lightweight terminal dashboard shares NETWATCH's monitoring engine and does not install Qt:

```sh
python -m pip install ".[terminal]"
netwatch-tui
```

You can monitor multiple targets at launch:

```sh
netwatch-tui --target 1.1.1.1 --target 8.8.8.8 --interval 1
```

On Android, install [Termux](https://termux.dev/) from a supported distribution source, then run:

```sh
curl -fsSL https://raw.githubusercontent.com/michaelkage/NETWATCH/main/install-termux.sh | bash
```

Launch with `netwatch-tui`. The terminal edition is independent of the native Android APK. The APK is a standalone Kotlin + Jetpack Compose app and does not require Termux. ICMP availability can vary by Android kernel and device permissions; a missing ICMP response does not necessarily mean the internet is unavailable.

## Native Rust probe runner

The Rust workspace includes a native asynchronous CLI alongside the existing Python desktop/TUI and Kotlin Android applications. This is an additive engine milestone; the existing app interfaces have not yet been switched over to Rust.

Build and run from the repository root with Rust stable:

```sh
cargo run --release -p netwatch-cli -- --target 1.1.1.1:443 --target dns://example.com
```

Supported target forms are legacy `host[:port]`, `tcp://host:port`, `dns://hostname`, `https://hostname/path`, and `icmp://IP`. The CLI automatically opens a live terminal dashboard when run interactively and emits one JSON object per probe when its output is piped. The dashboard shows each target's state, latest latency, rolling packet loss, average latency, and p95 latency. Use `--output terminal` or `--output json` to force a format. Interactive runs monitor continuously by default; use `--count 1` for a one-shot dashboard or `--count 0` for continuous output. Piped runs default to one probe per target. `--interval-seconds`, `--timeout-ms`, `--concurrency`, and `--resolver` configure the engine. ICMP may require OS-specific raw-socket permissions.

```sh
cargo test --workspace
cargo clippy --workspace --all-targets -- -D warnings
cargo bench -p netwatch-core
```

## Android app

The standalone Android app supports multiple saved targets and protocol-aware TCP, DNS resolution, and HTTPS health probes, with a foreground service, per-target status/latency, a local SQLite probe journal, and configurable outage/latency notifications. It defaults to 60-second checks, limits concurrency to two, slows to 120 seconds with the screen off or Android Battery Saver, and pauses active probes while Android reports no validated internet. It does not require Termux. The current CI package is a debug-signed APK for sideload testing, not a production Play Store release. See [android/README.md](android/README.md) for supported target syntax and limitations.

Main-branch and manually dispatched Actions builds package `NETWATCH-android-debug.apk` together with `NETWATCH-termux-installer.sh` in the `NETWATCH-android-and-termux` artifact. Version tags matching `v*` include those assets in the GitHub Release.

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

Android's current protocol modes are TCP (legacy host[:port] and explicit `tcp://`), DNS lookup (`dns://hostname`), and HTTPS response checks (`https://hostname/path`). These measure different things: TCP connection establishment, system DNS resolution, and HTTPS response status respectively. Android's battery-aware scheduler uses passive OS connectivity state to avoid repeated active requests while the default network is unvalidated. Android ICMP, UDP DNS query timing, and HTTP (cleartext) are not included in this milestone. Desktop speed testing, configurable alerts, signed installers, Apple Silicon-native packaging, and Linux formats beyond Debian also remain future work.
