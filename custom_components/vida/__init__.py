"""The vida integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import VidaClient, VidaError
from .const import CONF_RESYNC, DEFAULT_RESYNC_SECONDS, DOMAIN, PLATFORMS
from .coordinator import VidaCoordinator
from .entity import gateway_identifier

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up vida from a config entry."""
    session = async_get_clientsession(hass)
    base_url = entry.data[CONF_HOST]
    client = VidaClient(
        base_url,
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        session=session,
    )
    resync = entry.options.get(CONF_RESYNC, DEFAULT_RESYNC_SECONDS)
    coordinator = VidaCoordinator(hass, entry, client, session, base_url, resync)

    await coordinator.async_config_entry_first_refresh()

    await _async_register_gateway_device(hass, entry, client, base_url)
    _remove_legacy_config_numbers(hass, entry)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await coordinator.async_start_ws()
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options change (e.g. resync interval)."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    coordinator: VidaCoordinator = hass.data[DOMAIN][entry.entry_id]
    await coordinator.async_stop_ws()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok


async def _async_register_gateway_device(
    hass: HomeAssistant, entry: ConfigEntry, client: VidaClient, base_url: str
) -> None:
    """Create/update the hub device so node devices can sit "via" it."""
    sw_version = None
    try:
        info = await client.version()
        if isinstance(info, dict):
            sw_version = info.get("version")
    except VidaError as err:
        _LOGGER.debug("vida firmware version unavailable: %s", err)
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={gateway_identifier(entry.entry_id)},
        name="Vida Gateway",
        manufacturer="VIDA by Fermax",
        model="DSGW-090",
        sw_version=sw_version,
        configuration_url=base_url,
    )


def _remove_legacy_config_numbers(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Drop entities left over from earlier mappings of CC 112 / CC 38.

    CC 112 config params were briefly read-only *sensors*; they are writable
    *numbers* again now. CC 38 was a *number*; it is a *light* now. Remove the
    stale ones so they don't linger as unavailable orphans.
    """
    registry = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(registry, entry.entry_id):
        stale = (
            (ent.domain == "sensor" and ":112_" in ent.unique_id)  # old read-only config sensors
            or (ent.domain == "number" and ":38_" in ent.unique_id)  # old dimmer targetValue number
        )
        if stale:
            registry.async_remove(ent.entity_id)
