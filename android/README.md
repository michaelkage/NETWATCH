# NETWATCH Android

Native Kotlin + Jetpack Compose app. No Termux, Python, PySide6, or WebView required.

## Build a debug APK

Requires JDK 17, Android SDK Platform 35, Build Tools 35.0.0, and Gradle 8.9.

```sh
gradle --no-daemon :app:testDebugUnitTest :app:assembleDebug
```

Output: `app/build/outputs/apk/debug/app-debug.apk`.

GitHub Actions packages this as `NETWATCH-android-debug.apk` inside the `NETWATCH-android-and-termux` artifact, alongside the Termux installer. Main-branch builds and version-tag builds create this artifact.

## Current capabilities

- Native command-centre interface.
- Add/remove multiple targets; target list persists on-device.
- User-controlled foreground service and ongoing notification.
- TCP connection timing using legacy `host[:port]` or explicit `tcp://host:port` syntax; host-only entries retain port 443.
- DNS resolution checks using `dns://hostname` (system resolver; this is not a direct UDP DNS query or DNS-server latency measurement).
- HTTPS health checks using `https://hostname/path` (TLS validation and response status; 2.5-second read timeout).
- Per-target online/offline state, elapsed probe time, and last probe timestamp.
- Protocol-aware failure diagnostics for DNS lookup errors, TCP timeouts/refusals, HTTPS timeouts, TLS validation failures, and non-success HTTP status codes. Stable diagnostic codes are included in the stored history error and result broadcast.
- Local SQLite probe journal that survives app/service restarts, with automatic retention capped at the newest 100,000 samples.
- History browsing, per-target filtering, latency trends, and CSV export.
- Configurable target-failure notifications and optional high-latency threshold alerts; notifications fire on state transitions to avoid repeated alerts every probe round.

### Target examples

```text
example.com                 # TCP port 443 (legacy)
tcp://example.com:8443      # Explicit TCP
dns://example.com           # Resolve through Android's configured resolver
https://example.com/health  # HTTPS response check
```

HTTPS targets reject user-info and fragments. Only HTTPS is supported; cleartext HTTP is intentionally not enabled.

## Current limitations and distribution

- DNS timing measures the system resolver call, not a specific DNS server or raw UDP exchange.
- HTTPS checks use a HEAD request; servers that reject HEAD may report failure even if GET would succeed. HTTP status failures are reported separately from DNS, transport, timeout, and TLS failures.
- Up to four targets are probed concurrently, with an independent fixed-delay schedule per target. Each target's next probe is scheduled after its previous probe completes plus the selected interval; a slow target does not delay the cadence or status updates of other targets.
- A target never overlaps its own probes, including when its interval is changed while a probe is in flight. Android's system DNS resolver may have platform-controlled blocking behavior; if all four workers are occupied by stalled resolver calls, additional targets wait for an available worker.
- Alert state is held in the running service; restarting the service resets transition tracking. Android notification permission and channel settings control whether alerts are visible.
- Android background execution and battery restrictions still apply.
- Local history retains at most 100,000 newest samples. Older rows are pruned in batches of 500 successful inserts; CSV export includes all samples still retained on the device.
- The declared `specialUse` foreground-service type requires policy review and justification before Google Play distribution.
- CI builds a debug-signed APK intended for sideload testing, not a production Play Store release.

For desktop and terminal editions, see the [main README](../README.md).
