"""Light platform for vida — Z-Wave Multilevel Switch (CC 38) dimmers."""
from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.exceptions import HomeAssistantError

from .api import VidaError
from .entity import VidaEntity, build_platform_setup
from .mapper import brightness_to_level, level_to_brightness


class VidaLight(VidaEntity, LightEntity):
    """A dimmable light backed by CC 38 (state = currentValue, control = targetValue)."""

    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, coordinator, entry_id, node_id, desc) -> None:
        super().__init__(coordinator, entry_id, node_id, desc)
        self._max = int(desc.max_value) if desc.max_value else 99

    @property
    def is_on(self):
        level = self._value
        return None if level is None else level > 0

    @property
    def brightness(self):
        level = self._value
        return None if level is None else level_to_brightness(int(level), self._max)

    async def async_turn_on(self, **kwargs: Any) -> None:
        if ATTR_BRIGHTNESS in kwargs:
            level = brightness_to_level(kwargs[ATTR_BRIGHTNESS], self._max)
        else:
            # No brightness given: go to full. (The device's own "restore state"
            # parameter decides what a physical press does; this is an explicit on.)
            level = self._max
        await self._set_level(level)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set_level(0)

    async def _set_level(self, level: int) -> None:
        # Z-Wave Multilevel Switch Set. Verified against the gateway web UI:
        # args is an OBJECT {"value", "duration"} (an array is rejected with a
        # misleading "Driver not running"). State follows from value_updated.
        try:
            await self.coordinator.client.send_command(
                self._node_id, self._desc.cc, "set", {"value": level, "duration": 0}, self._desc.endpoint
            )
        except VidaError as err:
            raise HomeAssistantError(f"vida light command failed: {err}") from err
        self.coordinator.values[(self._node_id, self._desc.key)] = level
        self.async_write_ha_state()


async_setup_entry = build_platform_setup("light", VidaLight)
