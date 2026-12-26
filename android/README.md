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
- Battery-first defaults: 60-second ECO checks, selectable 10/30/60-second cadence, at most two simultaneous probes, and a 350 ms start stagger between targets.
- Adaptive background cadence: when the screen is off or Android Battery Saver is enabled, checks automatically slow to 120 seconds without changing the saved interval.
- Passive connectivity awareness: Android's validated-network callback pauses all active probes when the OS reports no validated internet connection, records one offline transition per target, and resumes with an immediate probe when connectivity returns. No repeated internet-check request is sent while offline.
- Coalesced history refreshes so a burst of target results does not queue redundant SQLite reads.
- TCP connection timing uses the shared Rust probe engine through JNI when the native library is packaged, with Kotlin fallback. Legacy `host[:port]` and explicit `tcp://host:port` syntax are supported; host-only entries retain port 443.
- DNS resolution checks using `dns://hostname` stay on Android’s system resolver, preserving per-network DNS behavior; this is not a direct UDP DNS-server latency measurement.
- HTTPS health checks use the shared Rust engine through JNI when packaged, with Kotlin fallback and bounded timeouts.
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
- Probe cadence is 60 seconds by default. Choose 10 seconds for faster updates, 30 seconds for balanced monitoring, or 60 seconds for ECO mode. Existing saved intervals below 10 seconds are raised to 10 seconds.
- HTTPS checks use a HEAD request; servers that reject HEAD may report failure even if GET would succeed. HTTP status failures are reported separately from DNS, transport, timeout, and TLS failures.
- Up to two targets are probed concurrently, with an independent fixed-delay schedule per target. Starts are staggered to avoid a burst of simultaneous connections. Each target's next probe is scheduled after its previous probe completes plus the effective interval; a slow target does not delay the cadence or status updates of other targets.
- A target never overlaps its own probes, including when its interval is changed while a probe is in flight. Android's system DNS resolver may have platform-controlled blocking behavior; if both workers are occupied by stalled resolver calls, additional targets wait for an available worker.
- When Android marks the default network as unvalidated (including captive-portal states), NETWATCH deliberately pauses target probes and records the OS connectivity state instead. This is optimized for internet monitoring; it will not continue probing LAN-only targets while Android reports no validated internet.
- Alert state is held in the running service; restarting the service resets transition tracking. Android notification permission and channel settings control whether alerts are visible.
- Android background execution and battery restrictions still apply. The 120-second screen-off/Battery Saver cadence reduces wakeups but does not guarantee zero battery use while the user has explicitly started the foreground monitor.
- Local history retains at most 100,000 newest samples. Older rows are pruned in batches of 500 successful inserts; CSV export includes all samples still retained on the device.
- The declared `specialUse` foreground-service type requires policy review and justification before Google Play distribution.
- CI builds a debug-signed APK intended for sideload testing, not a production Play Store release.

For desktop and terminal editions, see the [main README](../README.md).


### Shared Rust engine on Android

The APK build compiles `netwatch-android-ffi` for Android arm64 and packages `libnetwatch_android.so`. The Kotlin foreground service calls this JNI adapter for TCP and HTTPS checks on its existing bounded worker pool. DNS remains on Android’s configured resolver; connectivity validation, battery policy, scheduling, notifications and SQLite remain native Kotlin. If the JNI library cannot be loaded (including on unsupported ABIs or in a source-only development build), the service falls back to its Kotlin TCP/HTTPS implementation.
