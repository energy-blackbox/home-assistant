"""Polling coordinator for one Solsidus box."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    SolsidusAuthError,
    SolsidusClient,
    SolsidusError,
    SolsidusNotSupportedError,
    SolsidusPasswordNotSetError,
)
from .const import (
    CONF_SESSION,
    DOMAIN,
    FIRMWARE_EVERY_N_REFRESHES,
    SCAN_INTERVAL,
    UNSUPPORTED_RECHECK_S,
)

_LOGGER = logging.getLogger(__name__)

type SolsidusConfigEntry = ConfigEntry[SolsidusCoordinator]


@dataclass
class SolsidusData:
    """One refresh worth of box state."""

    status: dict[str, Any]
    telemetry: dict[str, Any] | None
    firmware: dict[str, Any] | None
    # GET /api/inverter/live (firmware 1.12.2) and GET /api/pv/live (1.5.0);
    # None when the firmware has no such endpoint or the read failed.
    inverter_live: dict[str, Any] | None = None
    pv_live: dict[str, Any] | None = None


class SolsidusCoordinator(DataUpdateCoordinator[SolsidusData]):
    """Reads /api/status, the newest telemetry point and the live views once a minute."""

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
        # Endpoint -> (monotonic time, firmware version) of its last 404.
        self._unsupported: dict[str, tuple[float, str | None]] = {}

    async def _optional(
        self,
        name: str,
        read: Callable[[], Awaitable[dict[str, Any]]],
        firmware_version: str | None,
    ) -> dict[str, Any] | None:
        """Read an endpoint that older firmware does not have.

        A 404 is not an error: the dependent entities stay unavailable and the
        endpoint is tried again only after a firmware change or
        UNSUPPORTED_RECHECK_S, so an old box sees no extra requests and the
        log stays quiet.
        """
        seen = self._unsupported.get(name)
        if (
            seen is not None
            and seen[1] == firmware_version
            and time.monotonic() - seen[0] < UNSUPPORTED_RECHECK_S
        ):
            return None
        try:
            data = await read()
        except SolsidusNotSupportedError:
            if seen is None:
                _LOGGER.debug("%s: not in firmware %s", name, firmware_version)
            self._unsupported[name] = (time.monotonic(), firmware_version)
            return None
        except SolsidusError as err:
            _LOGGER.debug("%s read failed: %s", name, err)
            return None
        self._unsupported.pop(name, None)
        return data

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

        version = status.get("device", {}).get("firmware_version")
        inverter_live = await self._optional(
            "/api/inverter/live", self.client.inverter_live, version
        )
        pv_live = await self._optional("/api/pv/live", self.client.pv_live, version)

        return SolsidusData(
            status=status,
            telemetry=telemetry,
            firmware=self._firmware,
            inverter_live=inverter_live,
            pv_live=pv_live,
        )
