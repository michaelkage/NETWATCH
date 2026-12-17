# NETWATCH Android

This is the native Android application module. It is a Kotlin + Jetpack Compose app and does not require Termux, Python, PySide6, or a WebView.

## Build a debug APK

Requirements: JDK 17, Android SDK Platform 35, Android Build Tools 35.0.0, and Gradle 8.9.

From this directory:

```sh
gradle --no-daemon :app:assembleDebug
```

APK output:

```
app/build/outputs/apk/debug/app-debug.apk
```

GitHub Actions builds this APK and uploads it as the `NETWATCH-android-debug` artifact.

## Current implementation scope

- Native Compose command-centre screen.
- User-controlled start/stop monitoring.
- Foreground service with an ongoing notification.
- TCP connection timing to port 443, with a five-second interval.
- One configurable hostname or IP address.

This is an initial Android foundation, not desktop feature parity. ICMP, DNS/HTTP probe types, multi-target monitoring, persistent history, charts, alert rules, and settings still need implementation.

## Background execution and distribution

The monitor is explicitly started by the user and runs as an Android foreground service. Android versions and device vendors can still impose background and battery restrictions.

The service declares the `specialUse` foreground-service type for user-enabled network monitoring. Google Play distribution requires checking the current foreground-service policy and supplying the requested declaration/justification. CI currently produces an unsigned debug APK for development and sideload testing; it is not a production-signed release.
