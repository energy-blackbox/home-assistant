"""Binary sensors for the Solsidus box.

Battery fault and Battery alarm (keys inverter_fault and inverter_alarm, kept
so existing entity IDs stay) are the BMS flags of the telemetry minute. Grid,
Inverter faults, Inverter warnings and the settings come from GET
/api/inverter/live (firmware 1.12.2) and are added once the box reports them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import live
from .coordinator import SolsidusConfigEntry, SolsidusCoordinator, SolsidusData
from .entity import Candidate, SolsidusEntity, async_add_when_reported
from .sensor import fresh_point

# Telemetry status flags (ebb-firmware ebb_telemetry_store.h). The profiles
# fill them from the battery (BMS) fault and alarm bits.
FLAG_FAULT = 1 << 1
FLAG_ALARM = 1 << 2


def _flag(bit: int) -> Callable[[SolsidusData], bool | None]:
    def value(data: SolsidusData) -> bool | None:
        point = fresh_point(data)
        return None if point is None else bool(int(point.get("flags", 0)) & bit)

    return value


@dataclass(frozen=True, kw_only=True)
class SolsidusBinaryDescription(BinarySensorEntityDescription):
    value_fn: Callable[[SolsidusData], bool | None]
    attrs_fn: Callable[[SolsidusData], dict[str, Any]] | None = None


BINARY_SENSORS: tuple[SolsidusBinaryDescription, ...] = (
    SolsidusBinaryDescription(
        key="inverter_connected",
        translation_key="inverter_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda d: d.status.get("inverter", {}).get("online"),
    ),
    SolsidusBinaryDescription(
        key="inverter_fault",
        translation_key="inverter_fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=_flag(FLAG_FAULT),
    ),
    SolsidusBinaryDescription(
        key="inverter_alarm",
        translation_key="inverter_alarm",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=_flag(FLAG_ALARM),
    ),
    SolsidusBinaryDescription(
        key="forecast_up_to_date",
        translation_key="forecast_up_to_date",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.status.get("forecast", {}).get("fresh"),
    ),
    SolsidusBinaryDescription(
        key="cloud_connected",
        translation_key="cloud_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.status.get("cloud", {}).get("state") == "connected",
    ),
)


LIVE_BINARY_SENSORS: tuple[SolsidusBinaryDescription, ...] = (
    SolsidusBinaryDescription(
        key="grid_on",
        translation_key="grid_on",
        device_class=BinarySensorDeviceClass.POWER,
        value_fn=live.grid_on,
    ),
    SolsidusBinaryDescription(
        key="inverter_faults",
        translation_key="inverter_faults",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: live.problem(d, "fault"),
        attrs_fn=lambda d: live.problem_attrs(d, "fault"),
    ),
    SolsidusBinaryDescription(
        key="inverter_warnings",
        translation_key="inverter_warnings",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: live.problem(d, "warning"),
        attrs_fn=lambda d: live.problem_attrs(d, "warning"),
    ),
    SolsidusBinaryDescription(
        key="zero_export",
        translation_key="zero_export",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: live.value(d, "settings", "zero_export"),
    ),
    SolsidusBinaryDescription(
        key="solar_sell",
        translation_key="solar_sell",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: live.value(d, "settings", "solar_sell"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolsidusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        SolsidusBinarySensor(coordinator, description) for description in BINARY_SENSORS
    )

    def candidates(data: SolsidusData, known: set[str]) -> list[Candidate]:
        return [
            (
                d.key,
                d.value_fn(data) is not None,
                lambda d=d: SolsidusBinarySensor(coordinator, d),
            )
            for d in LIVE_BINARY_SENSORS
        ]

    async_add_when_reported(hass, entry, Platform.BINARY_SENSOR, async_add_entities, candidates)


class SolsidusBinarySensor(SolsidusEntity, BinarySensorEntity):
    entity_description: SolsidusBinaryDescription

    def __init__(
        self, coordinator: SolsidusCoordinator, description: SolsidusBinaryDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        return super().available and self.is_on is not None

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
