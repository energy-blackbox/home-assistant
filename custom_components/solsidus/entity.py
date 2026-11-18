"""Base entity for the Solsidus box."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import SolsidusCoordinator


class SolsidusEntity(CoordinatorEntity[SolsidusCoordinator]):
    """All entities belong to one device per box."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SolsidusCoordinator, key: str) -> None:
        super().__init__(coordinator)
        device_id = coordinator.config_entry.unique_id
        status = coordinator.data.status
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name="Solsidus",
            manufacturer=MANUFACTURER,
            sw_version=status.get("device", {}).get("firmware_version"),
            configuration_url=coordinator.client.base_url,
        )
