"""Config flow: zeroconf discovery or a manually entered address, plus re-auth."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import (
    SolsidusAuthError,
    SolsidusClient,
    SolsidusError,
    SolsidusLockedOutError,
    SolsidusPasswordNotSetError,
)
from .const import CONF_SESSION, DOMAIN

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class SolsidusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a Solsidus box."""

    VERSION = 1

    def __init__(self) -> None:
        self._host: str | None = None
        self._session_token = ""

    def _client(self, host: str, password: str | None = None) -> SolsidusClient:
        return SolsidusClient(async_get_clientsession(self.hass), host, password)

    async def _validate(
        self, host: str, password: str | None
    ) -> tuple[str | None, dict[str, str]]:
        """Sign in when a password is given and read the device id.

        Returns the device id, or the form errors. A box on firmware before
        1.9.0 reads without a password, so an empty password is accepted there.
        The session from this sign-in is kept for the entry, so setting the
        entry up needs no second sign-in.
        """
        client = self._client(host, password)
        try:
            if password:
                await client.login()
            status = await client.status()
        except SolsidusAuthError:
            return None, {"base": "invalid_auth"}
        except SolsidusPasswordNotSetError:
            return None, {"base": "password_not_set"}
        except SolsidusLockedOutError:
            return None, {"base": "locked_out"}
        except SolsidusError:
            return None, {"base": "cannot_connect"}
        device_id = str(status.get("device", {}).get("device_id") or "")
        if not device_id:
            return None, {"base": "not_set_up"}
        self._session_token = client.session_token or ""
        return device_id, {}

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        host = discovery_info.host
        client = self._client(host)
        try:
            try:
                status = await client.status()
            except (SolsidusAuthError, SolsidusPasswordNotSetError):
                # Firmware 1.9.0+ reads need a session; identity stays open.
                device_id = str((await client.identity()).get("device_id") or "")
            else:
                device_id = str(status.get("device", {}).get("device_id") or "")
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
        errors: dict[str, str] = {}
        if user_input is not None:
            password = user_input.get(CONF_PASSWORD) or ""
            device_id, errors = await self._validate(self._host, password)
            if device_id:
                return self.async_create_entry(
                    title="Solsidus",
                    data={
                        CONF_HOST: self._host,
                        CONF_PASSWORD: password,
                        CONF_SESSION: self._session_token,
                    },
                )
        return self.async_show_form(
            step_id="zeroconf_confirm",
            data_schema=vol.Schema({vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"host": self._host},
            errors=errors,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            password = user_input.get(CONF_PASSWORD) or ""
            device_id, errors = await self._validate(host, password)
            if device_id:
                data = {
                    CONF_HOST: host,
                    CONF_PASSWORD: password,
                    CONF_SESSION: self._session_token,
                }
                await self.async_set_unique_id(device_id)
                self._abort_if_unique_id_configured(updates=data)
                return self.async_create_entry(title="Solsidus", data=data)

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST): str,
                    vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        host = entry.data[CONF_HOST]
        errors: dict[str, str] = {}
        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            device_id, errors = await self._validate(host, password)
            if device_id:
                await self.async_set_unique_id(device_id)
                self._abort_if_unique_id_mismatch()
                # The old session is dropped; the one from this sign-in replaces it.
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_PASSWORD: password,
                        CONF_SESSION: self._session_token,
                    },
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"host": host, "url": f"http://{host}"},
            errors=errors,
        )
