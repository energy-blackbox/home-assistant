"""Firmware version as a Home Assistant update entity (display only, no install)."""

from __future__ import annotations

from homeassistant.components.update import UpdateDeviceClass, UpdateEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SolsidusConfigEntry, SolsidusCoordinator
from .entity import SolsidusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolsidusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([SolsidusFirmware(entry.runtime_data)])


class SolsidusFirmware(SolsidusEntity, UpdateEntity):
    """Shows the running and offered firmware. Updates are installed by the box."""

    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_translation_key = "firmware"

    def __init__(self, coordinator: SolsidusCoordinator) -> None:
        super().__init__(coordinator, "firmware")

    @property
    def installed_version(self) -> str | None:
        firmware = self.coordinator.data.firmware or {}
        return firmware.get("running_version") or self.coordinator.data.status.get(
            "device", {}
        ).get("firmware_version")

    @property
    def latest_version(self) -> str | None:
        firmware = self.coordinator.data.firmware or {}
        return firmware.get("target_version") or self.installed_version

    @property
    def in_progress(self) -> bool:
        firmware = self.coordinator.data.firmware or {}
        # Phases from ebb-firmware components/ota/ota.c phase_name().
        return firmware.get("phase") in ("downloading", "rebooting")
