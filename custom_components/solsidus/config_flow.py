"""Config flow: zeroconf discovery or a manually entered address."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import SolsidusClient, SolsidusError
from .const import DOMAIN


class SolsidusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a Solsidus box."""

    VERSION = 1

    def __init__(self) -> None:
        self._host: str | None = None

    async def _device_id(self, host: str) -> str:
        """Return the box's device id; empty when setup is not finished."""
        client = SolsidusClient(async_get_clientsession(self.hass), host)
        status = await client.status()
        return str(status.get("device", {}).get("device_id") or "")

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        host = discovery_info.host
        try:
            device_id = await self._device_id(host)
        except SolsidusError:
            return self.async_abort(reason="cannot_connect")
        if not device_id:
            return self.async_abort(reason="not_set_up")

        await self.async_set_unique_id(device_id)
        # Known box at a new address: follow it instead of offering it again.
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})

        self._host = host
        self.context["title_placeholders"] = {"host": host}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._host is not None
        if user_input is not None:
            return self.async_create_entry(title="Solsidus", data={CONF_HOST: self._host})
        self._set_confirm_only()
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={"host": self._host},
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                device_id = await self._device_id(host)
            except SolsidusError:
                errors["base"] = "cannot_connect"
            else:
                if not device_id:
                    errors["base"] = "not_set_up"
                else:
                    await self.async_set_unique_id(device_id)
                    self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                    return self.async_create_entry(title="Solsidus", data={CONF_HOST: host})

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_HOST): str}),
            errors=errors,
        )
