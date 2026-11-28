"""Config flow for the vida integration."""
from __future__ import annotations

from typing import Any, Mapping

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import VidaAuthError, VidaClient, VidaError
from .const import CONF_RESYNC, DEFAULT_RESYNC_SECONDS, DOMAIN

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


def _base_url(host: str) -> str:
    host = host.strip()
    if host.startswith(("http://", "https://")):
        return host.rstrip("/")
    return f"http://{host}"


class VidaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the UI setup: gateway host + credentials, validated via /api/login."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> "VidaOptionsFlow":
        return VidaOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            base = _base_url(user_input[CONF_HOST])
            session = async_get_clientsession(self.hass)
            client = VidaClient(
                base,
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
                session=session,
            )
            try:
                await client.login()
            except VidaAuthError:
                errors["base"] = "invalid_auth"
            except VidaError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(base)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Vida HA ({user_input[CONF_HOST]})",
                    data={
                        CONF_HOST: base,
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The gateway rejected the stored credentials (401/403 at /api/login)."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            client = VidaClient(
                entry.data[CONF_HOST],
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
                session=async_get_clientsession(self.hass),
            )
            try:
                await client.login()
            except VidaAuthError:
                errors["base"] = "invalid_auth"
            except Exception:  # noqa: BLE001
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME, default=entry.data.get(CONF_USERNAME, "")): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"host": entry.data[CONF_HOST]},
        )

class VidaOptionsFlow(OptionsFlow):
    """Options: adjust the periodic resync interval."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        current = self.config_entry.options.get(CONF_RESYNC, DEFAULT_RESYNC_SECONDS)
        schema = vol.Schema(
            {
                vol.Optional(CONF_RESYNC, default=current): vol.All(
                    vol.Coerce(int), vol.Range(min=30, max=3600)
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
