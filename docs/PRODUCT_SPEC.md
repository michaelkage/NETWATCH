# NETWATCH Product Specification

Status: implementation baseline, 26 December 2026.

## Product promise

NETWATCH answers four ordinary questions: is my device connected to a network, does that network reach the internet, is the connection stable and responsive, and what devices/data activity can this computer actually observe?

The default experience uses everyday language. Protocol names, raw addresses and logs belong in Advanced mode.

## Connection state model

- **No network:** the operating system reports no active network interface.
- **Wi-Fi connected:** associated with a Wi-Fi network; this alone does not prove internet access.
- **Mobile data connected:** the operating system reports an active cellular connection, where exposed.
- **Internet available:** a validated OS signal or successful HTTPS check confirms external access.
- **Internet uncertain:** probes disagree, are blocked, or have insufficient evidence.
- **Internet unavailable:** independent evidence indicates external access is unavailable.
- **Monitoring paused:** no active measurements are being collected.

ICMP is diagnostic only. A missing ICMP reply is not proof of an outage.

## Health score

The score is a summary of measured connection quality, not a speed-test result.

| Component | Weight | Input | Mapping |
|---|---:|---|---|
| Reliability | 40% | Successful checks / total checks | 0–100% directly |
| Responsiveness | 25% | Mean response time | 100 at <=40 ms; 0 at >=500 ms; linear between |
| Stability | 20% | Smoothed response-time variation | 100 at <=10 ms; 0 at >=200 ms; linear between |
| Delivery | 15% | Independent packet-delivery measurement | 100 minus packet-loss percentage |

The desktop HTTPS check currently supplies reliability, responsiveness and stability. Delivery is omitted until an independent packet-delivery measurement is available; it must never reuse the same HTTPS success ratio. Weights are renormalised over components that have valid measurements. Missing values are never silently converted to zero or 100.

Minimum evidence: three samples. Confidence is calculated as the lesser of 1 and sample_count / 20, multiplied by the sum of weights for available components. Confidence is displayed separately from the score.

Bands:
- 90–100: Excellent
- 75–89: Good
- 50–74: Fair
- 1–49: Poor
- Insufficient evidence: Unknown

The interface should explain the weakest measured component and show improving/stable/worsening only when enough recent observations exist.

## Monitoring profiles

| Profile | Default cadence | Intended use |
|---|---:|---|
| Battery Saver | 60 seconds | Low activity and long battery life |
| Balanced | 15 seconds | Normal everyday monitoring |
| Live | 5 seconds | Short diagnostic sessions; higher battery/network cost |

Profiles are defaults, not guarantees. Platform power restrictions may lengthen the effective interval. A device capability check may recommend a profile, but users can override it. No automatic speed tests.

Every target has independent scheduling, bounded concurrency, no overlapping probes to the same target, cancellation on stop/network change, and explicit timeouts.

## Device discovery

The first desktop implementation reads the operating system's neighbour cache only. It does not perform an active subnet sweep or connect to router administration interfaces.

Device states must distinguish recently reachable according to the OS cache, cached/stale, unconfirmed/incomplete, and previously remembered but not currently observed. A cache entry is not proof a device is online. Names are shown only when the OS or a future authorised router adapter can resolve them. Unknown devices are not automatically threats. MAC randomisation can make one physical device appear under multiple identities.

Router-backed discovery requires explicit opt-in and a supported router integration. Never ask users to paste router administrator passwords into NETWATCH.

## History

Store timestamped measurements and distinct user-facing events. Event categories include internet unavailable/restored, quality degraded/recovered, new device observed, monitoring paused/resumed and manual speed test completed.

History is local by default, scoped to a network profile where reliable network identity is available, retention is configurable, and export/clear controls are explicit. Do not infer that a device is suspicious because it has not appeared recently.

## Speed and data

A real speed test must be manually started, cancellable, disclose its selected server and estimated/actual data transferred, and never run automatically. Interface byte counters are traffic totals/rates, not an internet speed test.

Data usage must state its source and scope: interface counters since boot, application-attributed totals only where the OS exposes them, Wi-Fi/mobile separation only where reliable, and estimates/unavailable values clearly labelled. Never describe since-boot counters as monthly usage.

## Privacy and remote access

Local-only is the default. Monitoring and local history must work without an account or cloud service. Cloud backup, account sync and remote monitoring are separate opt-ins. Remote access requires authenticated device pairing, encryption and revocation. Router credentials must never be exposed to a remote viewer.

## Current implementation boundary

Implemented in the initial Signal Observatory desktop slice:
- real HTTPS and ICMP checks with separate meaning;
- bounded rolling health scoring with confidence;
- system theme selection and Battery Saver/Balanced/Live cadence;
- passive OS neighbour-cache discovery;
- local event history;
- OS interface byte counters and current interface throughput.

Not yet implemented in this slice:
- router-backed device names and inventory;
- saved per-network histories;
- mobile-data accounting and per-app totals;
- manual speed-test backend;
- notification preferences UI;
- Android UI migration to this product model;
- cloud sync, accounts and remote monitoring;
- unified Rust engine bindings for every platform.
