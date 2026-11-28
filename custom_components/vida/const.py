"""Constants for the vida integration."""
from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "vida"

# Entity platforms this integration provides.
PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.LIGHT,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
]

# Config entry keys (host/username/password reuse homeassistant.const).
CONF_RESYNC = "resync_seconds"

DEFAULT_RESYNC_SECONDS = 300
