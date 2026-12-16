from datetime import datetime, timezone

from icmplib import ping

from netwatch.core.models import ProbeSample


def probe_once(target: str, timeout: float = 1.5) -> ProbeSample:
    """Probe without requiring administrator/root privileges."""
    now = datetime.now(timezone.utc)
    try:
        host = ping(target, count=1, timeout=timeout, privileged=False)
        latency = float(host.avg_rtt) if host.is_alive else None
        return ProbeSample(target, now, latency, None if host.is_alive else "No ICMP response")
    except (OSError, ValueError, RuntimeError) as exc:
        return ProbeSample(target, now, None, str(exc))
