# NETWATCH

A local-first, cross-platform network monitor for Windows, macOS, Linux and Android. The desktop experience is being rebuilt around **Signal Observatory**: connection health, device visibility, network history and clear explanations instead of a wall of probe output.

## Current desktop experience

The desktop launcher opens the Signal Observatory interface with Home, Devices, Wi-Fi, History, Speed, Data and Settings sections.

- The Home page reports a confidence-aware connection health score using real HTTPS probe measurements.
- HTTPS availability and ICMP response are shown separately. An ICMP failure alone is never treated as proof that the internet is offline.
- Monitoring defaults to the Balanced profile (15-second checks); Battery Saver uses 60 seconds and Live uses 5 seconds. Two independent targets are checked with bounded concurrency.
- Devices are discovered from the operating system's neighbour cache only. NETWATCH now remembers observed devices and user-assigned names in a separate local inventory per Wi-Fi access point, using SSID plus BSSID when the operating system exposes it. Identically named networks at different access points no longer share device memories. Discovery is passive; it does not scan every address or log into the router. A fresh cache entry means recently seen, not guaranteed online. Identically named SSIDs are currently treated as the same profile.
- History shows locally stored state-change events and measurements scoped to the current Wi-Fi SSID when its name is available. When the operating system exposes the access-point BSSID, each router gets its own profile. If BSSID is unavailable, NETWATCH uses an SSID-only fallback.
- Data usage shows system network counters since boot and current interface throughput. These figures are not monthly totals and are not separated into Wi-Fi/mobile on every platform.
- The speed-test screen is intentionally unavailable until a cancellable, data-aware speed-test backend exists.
- Settings are stored locally. System theme is the default.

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

The Rust workspace includes a native asynchronous CLI alongside the Python desktop/TUI and Kotlin Android applications. Packaged desktop builds bundle the Rust CLI and use it as the active probe backend through a cancellable JSON Lines process bridge. Source checkouts without a built binary retain the Python compatibility engine.

Build and run from the repository root with Rust stable:

```sh
cargo run --release -p netwatch-cli -- --target 1.1.1.1:443 --target dns://example.com
```

Supported target forms are legacy `host[:port]`, `tcp://host:port`, `dns://hostname`, `https://hostname/path`, and `icmp://IP`. The CLI automatically opens a live terminal dashboard when run interactively and emits one JSON object per probe when its output is piped. The dashboard shows each target's state, latest latency, rolling packet loss, average latency, and p95 latency. Use `--output terminal` or `--output json` to force a format. Interactive runs monitor continuously by default; use `--count 1` for a one-shot dashboard or `--count 0` for continuous output. `--interval-seconds`, `--timeout-ms`, `--concurrency`, and `--resolver` configure the engine. ICMP may require OS-specific raw-socket permissions.

```sh
cargo test --workspace
cargo clippy --workspace --all-targets -- -D warnings
cargo bench -p netwatch-core
```

## Android app

The standalone Android app supports multiple saved targets and protocol-aware TCP, DNS resolution, and HTTPS health probes, with a foreground service, per-target status/latency, a local SQLite probe journal, and configurable outage/latency notifications. It does not require Termux. See [android/README.md](android/README.md) for battery policy, supported target syntax and limitations.

## Development

```sh
python -m venv .venv
python -m pip install -e ".[dev]"
python -m netwatch
pytest
```

## Measurements and limitations

- The desktop health score uses a bounded window of HTTPS probe results: availability, response time and response-time variation. Independent packet-delivery scoring is omitted until a separate measurement is available.
- The score requires at least three samples. Confidence increases with sample count and with the amount of measured data available. Missing measurements are excluded and disclosed.
- ICMP reachability is displayed as a separate diagnostic. Some networks block ICMP.
- Interface byte counters report traffic since system start. They are not an internet speed test.
- Device discovery reads the operating system's neighbour cache. It can miss quiet devices and does not identify every device name.
- Nearby Wi-Fi scanning, router-backed device inventory, router-backed automatic device names, separate histories for identically named SSIDs, mobile-data separation, remote monitoring, cloud sync and a real speed test are not implemented in this desktop slice.
- Android retains its existing native foreground service and battery-aware scheduling. Its Compose interface now has Home, Devices, History and Settings sections with the Signal Observatory visual system; router device discovery is explicitly unavailable until a supported source exists.

## Architecture

- `src/netwatch/core`: Python monitoring orchestration, settings, health scoring, alerts and SQLite history.
- `src/netwatch/network`: probes, interface counters and passive neighbour-cache discovery.
- `src/netwatch/ui`: Signal Observatory desktop interface.
- `crates/netwatch-core`: platform-independent asynchronous Rust probe engine and statistics; packaged desktop builds consume it through the JSON Lines CLI, while Android uses `crates/netwatch-android-ffi` for TCP and HTTPS through JNI.
- `android/`: native Kotlin + Jetpack Compose app and battery-aware foreground service.
- `packaging/`: native installer definitions and build scripts.
- `tests/`: deterministic tests without live network access.

See [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md) and [docs/IMPLEMENTATION_BLUEPRINT.md](docs/IMPLEMENTATION_BLUEPRINT.md) for the product rules and implementation sequence.
