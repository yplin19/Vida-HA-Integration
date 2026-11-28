"""Pure parsing of the vida gateway's own status (GET /api/system).

No Home Assistant imports, so it is unit-tested standalone.

Sample payload::

    {"cpu":4,"memory":9,"storage":14,"uptime":"23h 3m",
     "network":{"ip":"192.0.2.50","interface":"eth0"},
     "mqtt":{"connected":true}}

cpu/memory/storage are small integers assumed to be percentages (not
documented). ``mqtt.connected`` is the gateway's link to the vida cloud broker.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

_UNIT_SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
_UPTIME_TOKEN = re.compile(r"(\d+)\s*([dhms])")

# Uptime has minute resolution, so a boot time derived from it jitters between
# polls. Keep the previous value unless it moved by more than this.
BOOT_TIME_TOLERANCE = timedelta(minutes=2)


@dataclass(frozen=True)
class GatewayStatus:
    cpu: Optional[float]
    memory: Optional[float]
    storage: Optional[float]
    uptime_seconds: Optional[int]
    ip: Optional[str]
    interface: Optional[str]
    cloud_connected: Optional[bool]


def parse_uptime(text: Any) -> Optional[int]:
    """Parse "23h 3m" / "1d 2h 3m 4s" into seconds; None if unrecognised."""
    if not isinstance(text, str):
        return None
    tokens = _UPTIME_TOKEN.findall(text)
    if not tokens:
        return None
    return sum(int(n) * _UNIT_SECONDS[u] for n, u in tokens)


def parse_system(payload: Any) -> Optional[GatewayStatus]:
    if not isinstance(payload, dict):
        return None
    network = payload.get("network") if isinstance(payload.get("network"), dict) else {}
    mqtt = payload.get("mqtt") if isinstance(payload.get("mqtt"), dict) else {}
    connected = mqtt.get("connected")
    return GatewayStatus(
        cpu=payload.get("cpu"),
        memory=payload.get("memory"),
        storage=payload.get("storage"),
        uptime_seconds=parse_uptime(payload.get("uptime")),
        ip=network.get("ip"),
        interface=network.get("interface"),
        cloud_connected=bool(connected) if connected is not None else None,
    )


def boot_time(
    now: datetime, uptime_seconds: Optional[int], previous: Optional[datetime]
) -> Optional[datetime]:
    """Boot time = now - uptime, de-jittered against the previous value."""
    if uptime_seconds is None:
        return previous
    computed = now - timedelta(seconds=uptime_seconds)
    if previous is not None and abs(computed - previous) <= BOOT_TIME_TOLERANCE:
        return previous
    return computed
