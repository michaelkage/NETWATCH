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
- TCP connection timing to each target’s configured port (443 by default), one probe per target each round.
- Per-target ports can be entered as `example.com:443` or `192.0.2.1:8443`; host-only entries default to port 443.
- Per-target online/offline state and latency.
- Local SQLite probe journal that survives app/service restarts.

## Current limitations and distribution

- ICMP, DNS, and HTTP probe selection, and configurable alert rules are not implemented yet.
- Android currently supports TCP probes only; ICMP, DNS, and HTTP probe selection are not available.
- Android background execution and battery restrictions still apply.
- The declared `specialUse` foreground-service type requires policy review and justification before Google Play distribution.
- CI builds a debug-signed APK intended for sideload testing, not a production Play Store release.

For desktop and terminal editions, see the [main README](../README.md).
