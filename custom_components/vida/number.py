"""Number platform for vida — writable Z-Wave configuration parameters (CC 112)."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.exceptions import HomeAssistantError

from .api import VidaError
from .entity import VidaEntity, build_platform_setup
from .mapper import CC_CONFIGURATION, config_param_number


class VidaNumber(VidaEntity, NumberEntity):
    """A writable configuration parameter."""

    def __init__(self, coordinator, entry_id, node_id, desc) -> None:
        super().__init__(coordinator, entry_id, node_id, desc)
        self._attr_native_unit_of_measurement = desc.unit
        self._attr_native_min_value = desc.min_value if desc.min_value is not None else -2147483648
        self._attr_native_max_value = desc.max_value if desc.max_value is not None else 2147483647
        self._attr_native_step = desc.step if desc.step is not None else 1
        self._attr_mode = NumberMode.BOX

    @property
    def native_value(self):
        return self._value

    async def async_set_native_value(self, value: float) -> None:
        # Verified against the gateway web UI: a Configuration Set is
        #   {cc:112, command:"set", args:{parameterNumber:N, value:V}}
        # (object args; an array returns a misleading "Driver not running").
        if self._desc.cc == CC_CONFIGURATION:
            args = {"parameterNumber": config_param_number(self._desc.property), "value": int(value)}
        else:
            args = {"value": int(value)}
        try:
            await self.coordinator.client.send_command(
                self._node_id, self._desc.cc, "set", args, self._desc.endpoint
            )
        except VidaError as err:
            raise HomeAssistantError(f"vida set value failed: {err}") from err
        self.coordinator.values[(self._node_id, self._desc.key)] = int(value)
        self.async_write_ha_state()


async_setup_entry = build_platform_setup("number", VidaNumber)
