"""Switch platform for vida (writeable binary switches, CC 37)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.exceptions import HomeAssistantError

from .api import VidaError
from .entity import VidaEntity, build_platform_setup


class VidaSwitch(VidaEntity, SwitchEntity):
    """A controllable on/off device."""

    @property
    def is_on(self):
        value = self._value
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)

    async def _set(self, on: bool) -> None:
        # Z-Wave Binary Switch Set. Exact command/args is NOT yet verified
        # args is an object (same shape verified for the dimmer).
        try:
            await self.coordinator.client.send_command(
                self._node_id, self._desc.cc, "set", {"value": bool(on)}, self._desc.endpoint
            )
        except VidaError as err:
            raise HomeAssistantError(f"vida switch command failed: {err}") from err
        self.coordinator.values[(self._node_id, self._desc.key)] = on
        self.async_write_ha_state()


async_setup_entry = build_platform_setup("switch", VidaSwitch)
