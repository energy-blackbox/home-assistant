"""Polling coordinator for one Solsidus box."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    SolsidusAuthError,
    SolsidusClient,
    SolsidusError,
    SolsidusPasswordNotSetError,
)
from .const import CONF_SESSION, DOMAIN, FIRMWARE_EVERY_N_REFRESHES, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type SolsidusConfigEntry = ConfigEntry[SolsidusCoordinator]


@dataclass
class SolsidusData:
    """One refresh worth of box state."""

    status: dict[str, Any]
    telemetry: dict[str, Any] | None
    firmware: dict[str, Any] | None


class SolsidusCoordinator(DataUpdateCoordinator[SolsidusData]):
    """Reads /api/status and the newest telemetry point once a minute."""

    config_entry: SolsidusConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: SolsidusConfigEntry, client: SolsidusClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self._refreshes = 0
        self._firmware: dict[str, Any] | None = None

    async def _async_update_data(self) -> SolsidusData:
        try:
            status = await self.client.status()
        except (SolsidusAuthError, SolsidusPasswordNotSetError) as err:
            # Polling stops and Home Assistant asks the owner for the password.
            if self.config_entry.data.get(CONF_SESSION):
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data={**self.config_entry.data, CONF_SESSION: ""},
                )
            raise ConfigEntryAuthFailed(str(err)) from err
        except SolsidusError as err:
            raise UpdateFailed(str(err)) from err

        # Telemetry and firmware are secondary: if one fails, keep the
        # status entities alive and mark only the dependent ones unavailable.
        try:
            telemetry = await self.client.latest_telemetry()
        except SolsidusError as err:
            _LOGGER.debug("Telemetry read failed: %s", err)
            telemetry = None

        if self._firmware is None or self._refreshes % FIRMWARE_EVERY_N_REFRESHES == 0:
            try:
                self._firmware = await self.client.firmware()
            except SolsidusError as err:
                _LOGGER.debug("Firmware read failed: %s", err)
        self._refreshes += 1

        return SolsidusData(status=status, telemetry=telemetry, firmware=self._firmware)
