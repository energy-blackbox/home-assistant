"""Solsidus: local, read-only Home Assistant integration for the Solsidus box."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SolsidusClient
from .const import CONF_SESSION
from .coordinator import SolsidusConfigEntry, SolsidusCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.UPDATE]


async def async_setup_entry(hass: HomeAssistant, entry: SolsidusConfigEntry) -> bool:
    def save_session(token: str) -> None:
        # No update listener is registered, so this does not reload the entry.
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_SESSION: token}
        )

    client = SolsidusClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data.get(CONF_PASSWORD),
        token=entry.data.get(CONF_SESSION),
        on_sign_in=save_session,
    )
    coordinator = SolsidusCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SolsidusConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
