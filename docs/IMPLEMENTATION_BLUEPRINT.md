# NETWATCH Implementation Blueprint

Status: active plan. Milestones marked "Implemented (desktop slice)" are limited to the current desktop implementation; they do not imply cross-platform completion.

| # | Milestone | Goal | Status |
|---:|---|---|---|
| 1 | Product domain | Define connection states, device identity and network-profile boundaries. | In progress |
| 2 | Health scoring | Implement weighted, confidence-aware scoring and deterministic tests. | Implemented (Python desktop) |
| 3 | Adaptive monitoring | Expose Battery Saver, Balanced and Live cadence with bounded concurrent probes. | Implemented (desktop baseline) |
| 4 | Network awareness | Separate HTTPS internet evidence from ICMP diagnostics and OS interface state. | Implemented (desktop baseline) |
| 5 | Device discovery | Read OS neighbour caches without active scans; label cache evidence honestly. | Implemented (desktop baseline) |
| 6 | Network profiles | Persist independent histories and preferences for each recognised network. | Implemented (SSID + BSSID identity when available; SSID fallback) |
| 7 | Event history | Store outages, recoveries and quality transitions as distinct local events. | Partially implemented |
| 8 | Data accounting | Show interface totals/rates and add platform-specific Wi-Fi/mobile accounting adapters. | Partially implemented |
| 9 | Speed testing | Add manual, cancellable download/upload testing with explicit data accounting. | Not started |
| 10 | Desktop navigation | Replace the technical single-dashboard flow with seven clear product destinations. | Implemented (first pass) |
| 11 | Visual identity | Apply Signal Observatory visual system and system/light/dark theme support. | Implemented (first pass) |
| 12 | Android experience | Align Compose screens and settings while preserving foreground-service battery policy. | Implemented (simplified Home; optional advanced checks in Settings) |
| 13 | Cross-platform integration | Connect Rust probes to native platform adapters behind stable domain contracts. | Implemented for desktop and Android TCP/HTTPS (CLI bridge + JNI); Android DNS and OS APIs remain Kotlin-native |
| 14 | Documentation and packaging | Keep README, platform limitations and CI build workflows accurate. | Partially implemented |

## Architecture

### Desktop (current)
- PySide6 owns presentation and UI-thread state.
- Packaged desktop builds run the shared Rust probe engine through a cancellable JSON Lines process bridge. Source checkouts without the native binary use the Python compatibility engine.
- HTTPS checks are the primary internet-availability evidence.
- ICMP remains a separate diagnostic.
- SQLite stores local probe samples and events, tagged to the active SSID profile when available.
- psutil provides interface counters.
- Device discovery reads the OS neighbour cache only.

### Rust (existing foundation)
The Rust workspace provides asynchronous TCP, DNS, HTTPS and ICMP probe providers, bounded concurrency, cancellation and rolling statistics. Packaged desktop builds consume its CLI through a cancellable JSON Lines process boundary. Android packages a JNI adapter for TCP and HTTPS checks; Kotlin retains system DNS, connectivity callbacks, power-state APIs, foreground scheduling and notifications.

### Android (current)
The native Kotlin service retains its validated-network callback, foreground-service lifecycle, staggered scheduling and power-aware cadence. TCP and HTTPS checks use the shared Rust core through JNI on the existing bounded worker pool. DNS remains on Android’s system resolver. Do not replace native connectivity and power-state APIs with polling.

### Platform adapters
Native adapters own capabilities that differ by OS: connectivity and validated-internet state, Wi-Fi SSID/radio details, cellular state and data counters, neighbour/ARP cache and optional router integrations, notifications and background execution policy.

The product domain consumes typed capability results with explicit available, unsupported, permission_denied and error states.

## Implementation guardrails

1. Do not invent device names or online state.
2. Do not equate ICMP failure with internet failure.
3. Do not run speed tests in the background.
4. Do not perform active LAN scans by default.
5. Do not make disruptive router or network changes without explicit consent.
6. Keep cloud/account features disabled unless the user opts in.
7. Test calculations and parsers deterministically without requiring live network access.
8. Update README and platform limitation notes whenever a capability changes.
9. Verify builds and CI before claiming completion.
