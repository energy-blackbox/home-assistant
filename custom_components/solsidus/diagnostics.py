"""Diagnostics download with identifying fields removed."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .const import CONF_SESSION
from .coordinator import SolsidusConfigEntry

TO_REDACT = {
    CONF_HOST,
    CONF_PASSWORD,
    CONF_SESSION,
    "device_id",
    "serial",
    "ssid",
    "ip",
    "active_manifest_id",
    "package_id",
    "tariff_revision",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SolsidusConfigEntry
) -> dict[str, Any]:
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "data": async_redact_data(asdict(entry.runtime_data.data), TO_REDACT),
    }
