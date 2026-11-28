"""Data coordinator for the vida integration."""
from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import gateway, mapper
from .api import (
    VidaApiError,
    VidaAuthError,
    VidaClient,
    VidaWsClient,
    fetch_snapshot,
    needs_refresh,
    parse_event,
)
from .const import DEFAULT_RESYNC_SECONDS, DOMAIN
from .mapper import EntityDescriptor, make_key

_LOGGER = logging.getLogger(__name__)


class VidaCoordinator(DataUpdateCoordinator[Dict[int, dict]]):
    """Polls the gateway for node state and applies live WS updates."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: VidaClient,
        session: Any,
        base_url: str,
        resync_seconds: int = DEFAULT_RESYNC_SECONDS,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name="vida",
            config_entry=entry,
            update_interval=timedelta(seconds=resync_seconds),
        )
        self.client = client
        self.nodes: Dict[int, dict] = {}
        self.descriptors: Dict[int, List[EntityDescriptor]] = {}
        self.values: Dict[Tuple[int, str], Any] = {}
        self.system: Optional[gateway.GatewayStatus] = None  # gateway's own status
        self.boot_time: Optional[datetime] = None
        self.driver_running: Optional[bool] = None  # None = unknown
        self._ws = VidaWsClient(session, base_url, client, self._handle_ws, _LOGGER)
        self._ws_task = None

    async def _async_update_data(self) -> Dict[int, dict]:
        # Gateway status first and independently: it must stay visible when the
        # Z-Wave driver is stopped or the node fetch fails.
        await self._async_update_system()
        try:
            snap = await fetch_snapshot(self.client)
        except VidaAuthError as err:
            # Only a real 401/403 from /api/login gets here -> HA starts reauth.
            self.driver_running = None
            raise ConfigEntryAuthFailed(str(err)) from err
        except VidaApiError as err:
            # e.g. 502 "Gateway unreachable": the Z-Wave service behind the web
            # server is down, so the driver state is unknown, not "running".
            self.driver_running = None
            raise UpdateFailed(str(err)) from err
        except Exception as err:  # noqa: BLE001 - network/timeout
            self.driver_running = None
            raise UpdateFailed(f"gateway unreachable: {err}") from err

        self.driver_running = snap.driver_running
        if snap.nodes is None:
            # Driver stopped: a normal state, not a failed update. Keep the
            # last-known nodes so entities stay registered (shown unavailable).
            _LOGGER.debug("vida Z-Wave driver is not running")
            return self.nodes

        descriptors: Dict[int, List[EntityDescriptor]] = {}
        values: Dict[Tuple[int, str], Any] = {}
        for node_id, node in snap.nodes.items():
            descriptors[node_id] = mapper.map_node(node)
            for value in node.get("values", []) or []:
                desc = mapper.map_value(value)
                if desc is not None:
                    values[(node_id, desc.key)] = value.get("value")
        self.nodes = snap.nodes
        self.descriptors = descriptors
        self.values = values  # replace wholesale so removed nodes don't linger
        self._reconcile_devices(set(snap.nodes))
        return self.nodes

    def _reconcile_devices(self, node_ids: set) -> None:
        """Remove HA devices for nodes no longer on the network (e.g. excluded).

        Only runs on an authoritative node list (driver up, fetch succeeded), so
        a driver outage — which keeps the last-known nodes — never deletes anything.
        """
        registry = dr.async_get(self.hass)
        devices = [
            (d.id, d.identifiers)
            for d in dr.async_entries_for_config_entry(registry, self.config_entry.entry_id)
        ]
        for device_id in mapper.stale_node_device_ids(
            devices, DOMAIN, self.config_entry.entry_id, node_ids
        ):
            _LOGGER.info("vida: removing device for a node no longer on the network")
            registry.async_remove_device(device_id)

    async def _async_update_system(self) -> None:
        """Refresh the gateway's own status; never fails the node update."""
        try:
            self.system = gateway.parse_system(await self.client.system())
        except Exception as err:  # noqa: BLE001 - incl. timeouts; status is best-effort
            _LOGGER.debug("vida gateway status unavailable: %s", err)
            self.system = None
            return
        uptime = self.system.uptime_seconds if self.system else None
        self.boot_time = gateway.boot_time(dt_util.utcnow(), uptime, self.boot_time)

    def value_for(self, node_id: int, key: str) -> Any:
        return self.values.get((node_id, key))

    @callback
    def _handle_ws(self, msg: dict) -> None:
        if needs_refresh(msg):
            # node added/removed/replaced, or an interview finished (node_ready).
            self.hass.async_create_task(self.async_request_refresh())
            return
        update = parse_event(msg)
        if update is None:
            return
        if update.node_id not in self.nodes:
            # A newly paired node: pull its full model so entities get created.
            self.hass.async_create_task(self.async_request_refresh())
            return
        key = make_key(update.cc, update.endpoint, update.property, update.property_key)
        self.values[(update.node_id, key)] = update.value
        self.async_update_listeners()

    async def async_start_ws(self) -> None:
        self._ws_task = self.hass.async_create_background_task(self._ws.run(), "vida_ws")

    async def async_stop_ws(self) -> None:
        self._ws.stop()
        if self._ws_task is not None:
            self._ws_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ws_task
            self._ws_task = None
