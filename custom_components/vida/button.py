"""Button platform for vida (per-node "Re-interview")."""
from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from .api import VidaError
from .entity import VidaEntity, VidaGatewayEntity, build_platform_setup


class VidaInterviewButton(VidaEntity, ButtonEntity):
    """Re-interview the node. Battery (sleeping) nodes run it on their next wake-up.

    The gateway sends a ``node_ready`` WebSocket event when the interview
    finishes; the coordinator then re-fetches the node, so any newly discovered
    values appear as entities automatically.
    """

    _attr_icon = "mdi:refresh"

    async def async_press(self) -> None:
        try:
            await self.coordinator.client.interview_node(self._node_id)
        except VidaError as err:
            raise HomeAssistantError(f"vida re-interview failed: {err}") from err


class VidaRestartDriverButton(VidaGatewayEntity, ButtonEntity):
    """Start the gateway's Z-Wave driver if it is stopped, otherwise restart it."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, entry_id) -> None:
        super().__init__(coordinator, entry_id, "restart_zwave_driver", "Restart Z-Wave driver")

    async def async_press(self) -> None:
        client = self.coordinator.client
        try:
            if self.coordinator.driver_running is False:
                await client.start_driver()
            else:
                await client.restart_driver()
        except VidaError as err:
            raise HomeAssistantError(f"vida Z-Wave driver restart failed: {err}") from err
        await self.coordinator.async_request_refresh()


class _GatewayActionButton(VidaGatewayEntity, ButtonEntity):
    """Base for a gateway-level action button that then refreshes."""

    _attr_entity_category = EntityCategory.CONFIG
    _action = ""   # client method name
    _label = ""

    def __init__(self, coordinator, entry_id, key, name, action, icon) -> None:
        super().__init__(coordinator, entry_id, key, name)
        self._action = action
        self._attr_icon = icon

    async def async_press(self) -> None:
        try:
            await getattr(self.coordinator.client, self._action)()
        except VidaError as err:
            raise HomeAssistantError(f"vida {self._action} failed: {err}") from err
        await self.coordinator.async_request_refresh()


def _gateway_buttons(coordinator, entry_id):
    return [
        VidaRestartDriverButton(coordinator, entry_id),
        _GatewayActionButton(coordinator, entry_id, "add_device",
                             "Add Z-Wave device", "start_inclusion", "mdi:plus-network"),
        _GatewayActionButton(coordinator, entry_id, "remove_device",
                             "Remove Z-Wave device", "start_exclusion", "mdi:minus-network"),
    ]


async_setup_entry = build_platform_setup("button", VidaInterviewButton, _gateway_buttons)
