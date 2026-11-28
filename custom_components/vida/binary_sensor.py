"""Binary sensor platform for vida."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)

from .entity import VidaEntity, VidaGatewayEntity, build_platform_setup


def _coerce(value):
    if value is None:
        return None
    try:
        return BinarySensorDeviceClass(value)
    except ValueError:
        return None


class VidaBinarySensor(VidaEntity, BinarySensorEntity):
    """A boolean value from a Z-Wave node (motion, contact, battery-low, ...)."""

    def __init__(self, coordinator, entry_id, node_id, desc) -> None:
        super().__init__(coordinator, entry_id, node_id, desc)
        self._attr_device_class = _coerce(desc.device_class)

    @property
    def is_on(self):
        value = self._value
        return None if value is None else bool(value)


class VidaCloudConnection(VidaGatewayEntity, BinarySensorEntity):
    """Whether the gateway is connected to the vida cloud MQTT broker (mqtt.connected)."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator, entry_id) -> None:
        super().__init__(coordinator, entry_id, "cloud_connection", "Cloud connection")

    @property
    def is_on(self):
        system = self.coordinator.system
        return None if system is None else system.cloud_connected


class VidaZwaveDriver(VidaGatewayEntity, BinarySensorEntity):
    """Whether the gateway's Z-Wave driver is running (GET /api/zwave/controller)."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator, entry_id) -> None:
        super().__init__(coordinator, entry_id, "zwave_driver", "Z-Wave driver")

    @property
    def available(self) -> bool:
        return self.coordinator.driver_running is not None

    @property
    def is_on(self):
        return self.coordinator.driver_running


async_setup_entry = build_platform_setup(
    "binary_sensor",
    VidaBinarySensor,
    lambda coordinator, entry_id: [
        VidaCloudConnection(coordinator, entry_id),
        VidaZwaveDriver(coordinator, entry_id),
    ],
)
