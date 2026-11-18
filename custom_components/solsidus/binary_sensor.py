"""Binary sensors for the Solsidus box."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SolsidusConfigEntry, SolsidusCoordinator, SolsidusData
from .entity import SolsidusEntity
from .sensor import fresh_point

# Telemetry status flags (ebb-firmware ebb_telemetry_store.h).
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


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolsidusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        SolsidusBinarySensor(coordinator, description) for description in BINARY_SENSORS
    )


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
