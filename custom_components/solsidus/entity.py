"""Base entity for the Solsidus box."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import SolsidusConfigEntry, SolsidusCoordinator, SolsidusData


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


# One candidate entity: its key (unique_id without the device prefix), whether
# the box reports its value now, and how to build it.
type Candidate = tuple[str, bool, Callable[[], Entity]]


@callback
def async_add_when_reported(
    hass: HomeAssistant,
    entry: SolsidusConfigEntry,
    domain: str,
    async_add_entities: AddConfigEntryEntitiesCallback,
    candidates: Callable[[SolsidusData, set[str]], Iterable[Candidate]],
) -> None:
    """Add live entities once the box reports their value.

    What the box reads depends on the firmware and the inverter profile: a
    single-phase inverter has no L2/L3 voltage, older firmware no live view at
    all. An entity is added the first time its value is reported, or at once
    when it is already in the entity registry (so a restart keeps it while the
    box has not read it yet). candidates() gets the registry keys too, so it
    can rebuild per-pack and per-MPPT entities from them.
    """
    coordinator = entry.runtime_data
    prefix = f"{entry.unique_id}_"
    known = {
        item.unique_id.removeprefix(prefix)
        for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if item.domain == domain and item.unique_id.startswith(prefix)
    }
    added: set[str] = set()

    @callback
    def add_new() -> None:
        new: list[Entity] = []
        for key, reported, build in candidates(coordinator.data, known):
            if key not in added and (reported or key in known):
                added.add(key)
                new.append(build())
        if new:
            async_add_entities(new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
