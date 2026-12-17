# NETWATCH Android

Native Kotlin + Jetpack Compose app. No Termux, Python, PySide6, or WebView required.

## Build a debug APK

Requires JDK 17, Android SDK Platform 35, Build Tools 35.0.0, and Gradle 8.9.

```sh
gradle --no-daemon :app:assembleDebug
```

Output: `app/build/outputs/apk/debug/app-debug.apk`. GitHub Actions uploads the APK as `NETWATCH-android-debug`.

## Current capabilities

- Native command-centre interface.
- Add/remove multiple targets; target list persists on-device.
- User-controlled foreground service and ongoing notification.
- TCP connection timing to port 443, one probe per target each round.
- Per-target online/offline state and latency.
- Local SQLite probe journal that survives app/service restarts.

Probe selection, history browsing/export, charts, alert rules, and signed production releases remain planned. Android background and battery restrictions still apply. The declared `specialUse` foreground-service type requires policy review and justification for Google Play distribution. CI currently builds an unsigned debug APK for sideload testing.
