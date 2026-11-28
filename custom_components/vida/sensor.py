"""Sensor platform for vida."""
from __future__ import annotations

from typing import Any, Callable, Optional

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE

from .coordinator import VidaCoordinator
from .entity import VidaEntity, VidaGatewayEntity, build_platform_setup


def _coerce(enum, value):
    if value is None:
        return None
    try:
        return enum(value)
    except ValueError:
        return None


class VidaSensor(VidaEntity, SensorEntity):
    """A read-only numeric/enum value from a Z-Wave node."""

    def __init__(self, coordinator, entry_id, node_id, desc) -> None:
        super().__init__(coordinator, entry_id, node_id, desc)
        self._attr_device_class = _coerce(SensorDeviceClass, desc.device_class)
        self._attr_state_class = _coerce(SensorStateClass, desc.state_class)
        self._attr_native_unit_of_measurement = desc.unit

    @property
    def native_value(self):
        return self._value


class VidaGatewaySensor(VidaGatewayEntity, SensorEntity):
    """A gateway status value from GET /api/system."""

    def __init__(
        self,
        coordinator: VidaCoordinator,
        entry_id: str,
        key: str,
        name: str,
        value_fn: Callable[[VidaCoordinator], Any],
        *,
        unit: Optional[str] = None,
        device_class: Optional[SensorDeviceClass] = None,
        state_class: Optional[SensorStateClass] = None,
        icon: Optional[str] = None,
    ) -> None:
        super().__init__(coordinator, entry_id, key, name)
        self._value_fn = value_fn
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = state_class
        if icon:
            self._attr_icon = icon

    @property
    def native_value(self):
        return self._value_fn(self.coordinator)


def _gateway_sensors(coordinator: VidaCoordinator, entry_id: str):
    def status(attr: str):
        return lambda c: getattr(c.system, attr) if c.system else None

    # cpu/memory/storage are assumed to be percentages (gateway reports them as small ints; treated as %).
    usage = dict(unit=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT)
    return [
        VidaGatewaySensor(coordinator, entry_id, "cpu", "CPU usage", status("cpu"), icon="mdi:cpu-64-bit", **usage),
        VidaGatewaySensor(coordinator, entry_id, "memory", "Memory usage", status("memory"), icon="mdi:memory", **usage),
        VidaGatewaySensor(coordinator, entry_id, "storage", "Storage usage", status("storage"), icon="mdi:harddisk", **usage),
        VidaGatewaySensor(
            coordinator, entry_id, "last_boot", "Last boot",
            lambda c: c.boot_time, device_class=SensorDeviceClass.TIMESTAMP,
        ),
        VidaGatewaySensor(coordinator, entry_id, "ip", "IP address", status("ip"), icon="mdi:ip-network"),
    ]


async_setup_entry = build_platform_setup("sensor", VidaSensor, _gateway_sensors)
