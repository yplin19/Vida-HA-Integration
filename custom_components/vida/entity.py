"""Shared entity bases and platform setup helper for vida."""
from __future__ import annotations

from typing import Callable, Iterable, List, Optional, Set, Tuple

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import VidaCoordinator
from .mapper import EntityDescriptor

_ENTITY_CATEGORIES = {
    "config": EntityCategory.CONFIG,
    "diagnostic": EntityCategory.DIAGNOSTIC,
}


def gateway_identifier(entry_id: str) -> Tuple[str, str]:
    """Device-registry identifier of the gateway (hub) device for a config entry."""
    return (DOMAIN, f"{entry_id}:gateway")


class VidaEntity(CoordinatorEntity[VidaCoordinator]):
    """Base for Z-Wave node entities; one HA device per node, via the gateway."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: VidaCoordinator,
        entry_id: str,
        node_id: int,
        desc: EntityDescriptor,
    ) -> None:
        super().__init__(coordinator)
        self._entry_id = entry_id
        self._node_id = node_id
        self._desc = desc
        self._attr_unique_id = f"{entry_id}:{node_id}:{desc.key}"
        self._attr_name = desc.name
        if desc.entity_category in _ENTITY_CATEGORIES:
            self._attr_entity_category = _ENTITY_CATEGORIES[desc.entity_category]
        node = coordinator.nodes.get(node_id, {})
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}:{node_id}")},
            name=node.get("label") or f"Node {node_id}",
            manufacturer=node.get("manufacturer"),
            model=node.get("label"),
            via_device=gateway_identifier(entry_id),
        )

    @property
    def available(self) -> bool:
        return (
            super().available
            and self._node_id in self.coordinator.nodes
            and self.coordinator.driver_running is not False
        )

    @property
    def _value(self):
        return self.coordinator.value_for(self._node_id, self._desc.key)


class VidaGatewayEntity(CoordinatorEntity[VidaCoordinator]):
    """Diagnostic entity on the gateway (hub) device, fed by GET /api/system."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: VidaCoordinator, entry_id: str, key: str, name: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}:gateway:{key}"
        self._attr_name = name
        # The device itself is registered (name/model/firmware) in __init__.py.
        self._attr_device_info = DeviceInfo(identifiers={gateway_identifier(entry_id)})

    @property
    def available(self) -> bool:
        # Independent of the Z-Wave node fetch: only needs the gateway itself.
        return self.coordinator.system is not None


GatewayFactory = Callable[[VidaCoordinator, str], Iterable[Entity]]


def build_platform_setup(
    platform: str,
    factory: Callable[[VidaCoordinator, str, int, EntityDescriptor], VidaEntity],
    gateway_entities: Optional[GatewayFactory] = None,
):
    """Build an async_setup_entry for `platform`.

    Adds node entities (auto-including nodes that appear later) and, optionally,
    a fixed set of gateway entities.
    """

    async def async_setup_entry(
        hass: HomeAssistant,
        entry: ConfigEntry,
        async_add_entities: AddEntitiesCallback,
    ) -> None:
        coordinator: VidaCoordinator = hass.data[DOMAIN][entry.entry_id]
        if gateway_entities is not None:
            async_add_entities(list(gateway_entities(coordinator, entry.entry_id)))

        known: Set[Tuple[int, str]] = set()

        @callback
        def _sync() -> None:
            # Drop keys for nodes that are gone (e.g. excluded). descriptors are
            # only rebuilt on an authoritative refresh — preserved during a driver
            # outage — so this won't forget a node that's merely temporarily down.
            # Without this, a node re-paired to the same id wouldn't get entities
            # re-added until a reload (its uids would still be in `known`).
            valid = {(nid, d.key) for nid, ds in coordinator.descriptors.items() for d in ds}
            known.intersection_update(valid)

            new: List[VidaEntity] = []
            for node_id, descs in coordinator.descriptors.items():
                for desc in descs:
                    if desc.platform != platform:
                        continue
                    uid = (node_id, desc.key)
                    if uid in known:
                        continue
                    known.add(uid)
                    new.append(factory(coordinator, entry.entry_id, node_id, desc))
            if new:
                async_add_entities(new)

        _sync()
        entry.async_on_unload(coordinator.async_add_listener(_sync))

    return async_setup_entry
