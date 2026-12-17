# NETWATCH Android

Native Kotlin + Jetpack Compose app. No Termux, Python, PySide6, or WebView required.

## Build a debug APK

Requires JDK 17, Android SDK Platform 35, Build Tools 35.0.0, and Gradle 8.9.

```sh
gradle --no-daemon :app:assembleDebug
```

Output: `app/build/outputs/apk/debug/app-debug.apk`.

GitHub Actions packages this as `NETWATCH-android-debug.apk` inside the `NETWATCH-android-and-termux` artifact, alongside the Termux installer. Main-branch builds and version-tag builds create this artifact.

## Current capabilities

- Native command-centre interface.
- Add/remove multiple targets; target list persists on-device.
- User-controlled foreground service and ongoing notification.
- TCP connection timing to port 443, one probe per target each round.
- Per-target online/offline state and latency.
- Local SQLite probe journal that survives app/service restarts.

## Current limitations and distribution

- Probe selection, history browsing/export, charts, and configurable alert rules are not implemented yet.
- Probes currently use TCP port 443; ICMP, DNS, and HTTP probe selection are not available in this Android app.
- Android background execution and battery restrictions still apply.
- The declared `specialUse` foreground-service type requires policy review and justification before Google Play distribution.
- CI builds a debug-signed APK intended for sideload testing, not a production Play Store release.

For desktop and terminal editions, see the [main README](../README.md).
