"""Sensors for the Solsidus box.

Live values come from the newest one-minute telemetry point (GET
/api/telemetry). Each telemetry field is shown only when the box marked it
valid and the point is fresh; otherwise the entity is unavailable, never a
stale or invented number. Sign conventions follow the telemetry dictionary:
grid power is positive when importing, battery power is positive when charging.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, UTC
import time
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import COUNTER_DROP_HOLD_S, CONTROLLER_STATES, TELEMETRY_MAX_AGE_S
from .coordinator import SolsidusConfigEntry, SolsidusCoordinator, SolsidusData
from .entity import SolsidusEntity

# Telemetry valid_mask bits (ebb-firmware ebb_telemetry_store.h).
VALID_PV_W = 1 << 0
VALID_LOAD_W = 1 << 1
VALID_GRID_W = 1 << 2
VALID_BATT_W = 1 << 3
VALID_SOC = 1 << 4
VALID_PV_ENERGY = 1 << 6
VALID_LOAD_ENERGY = 1 << 7
VALID_IMPORT_ENERGY = 1 << 8
VALID_EXPORT_ENERGY = 1 << 9
VALID_CHARGE_ENERGY = 1 << 10
VALID_DISCHARGE_ENERGY = 1 << 11
VALID_BATT_V = 1 << 12
VALID_BATT_A = 1 << 13
VALID_BATT_TEMP = 1 << 14


def fresh_point(data: SolsidusData) -> dict[str, Any] | None:
    """Newest telemetry point, or None when missing or too old."""
    point = data.telemetry
    if not point:
        return None
    if time.time() - float(point.get("time", 0)) > TELEMETRY_MAX_AGE_S:
        return None
    return point


@dataclass(frozen=True, kw_only=True)
class TelemetrySensorDescription(SensorEntityDescription):
    field: str
    valid_bit: int


TELEMETRY_SENSORS: tuple[TelemetrySensorDescription, ...] = (
    TelemetrySensorDescription(
        key="battery_level",
        translation_key="battery_level",
        field="soc",
        valid_bit=VALID_SOC,
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    TelemetrySensorDescription(
        key="solar_power",
        translation_key="solar_power",
        field="pv_w",
        valid_bit=VALID_PV_W,
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    TelemetrySensorDescription(
        key="home_power",
        translation_key="home_power",
        field="load_w",
        valid_bit=VALID_LOAD_W,
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    TelemetrySensorDescription(
        key="grid_power",
        translation_key="grid_power",
        field="grid_w",
        valid_bit=VALID_GRID_W,
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    TelemetrySensorDescription(
        key="battery_power",
        translation_key="battery_power",
        field="batt_w",
        valid_bit=VALID_BATT_W,
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    TelemetrySensorDescription(
        key="solar_energy",
        translation_key="solar_energy",
        field="pv_kwh",
        valid_bit=VALID_PV_ENERGY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    TelemetrySensorDescription(
        key="home_energy",
        translation_key="home_energy",
        field="load_kwh",
        valid_bit=VALID_LOAD_ENERGY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    TelemetrySensorDescription(
        key="grid_import_energy",
        translation_key="grid_import_energy",
        field="import_kwh",
        valid_bit=VALID_IMPORT_ENERGY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    TelemetrySensorDescription(
        key="grid_export_energy",
        translation_key="grid_export_energy",
        field="export_kwh",
        valid_bit=VALID_EXPORT_ENERGY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    TelemetrySensorDescription(
        key="battery_charge_energy",
        translation_key="battery_charge_energy",
        field="charge_kwh",
        valid_bit=VALID_CHARGE_ENERGY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    TelemetrySensorDescription(
        key="battery_discharge_energy",
        translation_key="battery_discharge_energy",
        field="discharge_kwh",
        valid_bit=VALID_DISCHARGE_ENERGY,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    TelemetrySensorDescription(
        key="battery_temperature",
        translation_key="battery_temperature",
        field="batt_temp_c",
        valid_bit=VALID_BATT_TEMP,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    TelemetrySensorDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        field="batt_v",
        valid_bit=VALID_BATT_V,
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    TelemetrySensorDescription(
        key="battery_current",
        translation_key="battery_current",
        field="batt_a",
        valid_bit=VALID_BATT_A,
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


def _last_decision(data: SolsidusData) -> dict[str, Any]:
    return data.status.get("last_decision") or {}


def _projected_saving(data: SolsidusData) -> float | None:
    saving = _last_decision(data).get("managed_savings") or {}
    micros = saving.get("total_managed_micros")
    if saving.get("availability") != "available" or micros is None:
        return None
    return round(micros / 1_000_000, 2)


def _projected_saving_attrs(data: SolsidusData) -> dict[str, Any]:
    saving = _last_decision(data).get("managed_savings") or {}

    def eur(key: str) -> float | None:
        value = saving.get(key)
        return None if value is None else round(value / 1_000_000, 2)

    return {
        "date": saving.get("effective_date"),
        "confidence": saving.get("confidence"),
        "range_low": eur("range_low_total_micros"),
        "range_high": eur("range_high_total_micros"),
    }


def _next_decision(data: SolsidusData) -> datetime | None:
    epoch = data.status.get("controller", {}).get("next_decision_epoch_s")
    return None if not epoch else datetime.fromtimestamp(epoch, UTC)


def _controller_state(data: SolsidusData) -> str | None:
    state = data.status.get("controller", {}).get("state")
    return state if state in CONTROLLER_STATES else None


def _planned_target_attrs(data: SolsidusData) -> dict[str, Any]:
    decision = _last_decision(data)
    window = decision.get("charge_window") or {}
    return {
        "status": decision.get("status"),
        "explanation": decision.get("explanation"),
        "decided_at": decision.get("decided_at"),
        "charge_window_start": window.get("start"),
        "charge_window_end": window.get("end"),
    }


@dataclass(frozen=True, kw_only=True)
class StatusSensorDescription(SensorEntityDescription):
    value_fn: Callable[[SolsidusData], Any]
    attrs_fn: Callable[[SolsidusData], dict[str, Any]] | None = None
    unit_fn: Callable[[SolsidusData], str | None] | None = None


STATUS_SENSORS: tuple[StatusSensorDescription, ...] = (
    StatusSensorDescription(
        key="active_charge_target",
        translation_key="active_charge_target",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.status.get("inverter", {}).get("active_target_pct"),
    ),
    StatusSensorDescription(
        key="planned_charge_target",
        translation_key="planned_charge_target",
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda d: _last_decision(d).get("target_pct"),
        attrs_fn=_planned_target_attrs,
    ),
    StatusSensorDescription(
        key="controller_state",
        translation_key="controller_state",
        device_class=SensorDeviceClass.ENUM,
        options=CONTROLLER_STATES,
        value_fn=_controller_state,
        attrs_fn=lambda d: {"reason": d.status.get("controller", {}).get("reason")},
    ),
    StatusSensorDescription(
        key="next_decision",
        translation_key="next_decision",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_next_decision,
    ),
    StatusSensorDescription(
        key="solar_forecast",
        translation_key="solar_forecast",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=lambda d: d.status.get("forecast", {}).get("tomorrow_pv_kwh"),
        attrs_fn=lambda d: {
            "date": (d.status.get("forecast", {}).get("calibration") or {}).get(
                "effective_local_date"
            ),
            "provider": d.status.get("forecast", {}).get("provider"),
        },
    ),
    StatusSensorDescription(
        key="projected_saving",
        translation_key="projected_saving",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=_projected_saving,
        attrs_fn=_projected_saving_attrs,
        unit_fn=lambda d: (_last_decision(d).get("managed_savings") or {}).get("currency"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolsidusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        (
            CounterSensor
            if description.state_class is SensorStateClass.TOTAL_INCREASING
            else TelemetrySensor
        )(coordinator, description)
        for description in TELEMETRY_SENSORS
    ]
    entities += [StatusSensor(coordinator, description) for description in STATUS_SENSORS]
    async_add_entities(entities)


class TelemetrySensor(SolsidusEntity, SensorEntity):
    entity_description: TelemetrySensorDescription

    def __init__(
        self, coordinator: SolsidusCoordinator, description: TelemetrySensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    def _point(self) -> dict[str, Any] | None:
        point = fresh_point(self.coordinator.data)
        if point is None or not int(point.get("valid", 0)) & self.entity_description.valid_bit:
            return None
        return point

    @property
    def available(self) -> bool:
        return super().available and self._point() is not None

    @property
    def native_value(self) -> float | None:
        point = self._point()
        return None if point is None else point.get(self.entity_description.field)


class CounterSensor(TelemetrySensor, RestoreSensor):
    """Lifetime energy counter that ignores short drops.

    Home Assistant treats any decrease of a total_increasing sensor as a meter
    reset; if the inverter briefly reports a low value (for example 0) and then
    recovers, the Energy dashboard would count the whole lifetime total again.
    A lower reading is therefore held back: the last accepted value is shown
    until the counter recovers, and a drop is accepted only after it has lasted
    COUNTER_DROP_HOLD_S (a real reset or inverter replacement).
    """

    def __init__(
        self, coordinator: SolsidusCoordinator, description: TelemetrySensorDescription
    ) -> None:
        super().__init__(coordinator, description)
        self._accepted: float | None = None
        self._drop_since: int | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # Survive Home Assistant restarts: a low first reading after a
        # restart must not be accepted as the new baseline.
        if (last := await self.async_get_last_sensor_data()) is not None:
            try:
                self._accepted = float(last.native_value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                self._accepted = None
        self._accept_reading()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._accept_reading()
        super()._handle_coordinator_update()

    def _accept_reading(self) -> None:
        point = self._point()
        if point is None:
            return
        value = point.get(self.entity_description.field)
        if value is None:
            return
        value = float(value)
        point_time = int(point.get("time", 0))
        if self._accepted is None or value >= self._accepted:
            self._accepted = value
            self._drop_since = None
            return
        if self._drop_since is None:
            self._drop_since = point_time
        elif point_time - self._drop_since >= COUNTER_DROP_HOLD_S:
            self._accepted = value
            self._drop_since = None

    @property
    def native_value(self) -> float | None:
        return None if self._point() is None else self._accepted


class StatusSensor(SolsidusEntity, SensorEntity):
    entity_description: StatusSensorDescription

    def __init__(
        self, coordinator: SolsidusCoordinator, description: StatusSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self.entity_description.unit_fn is not None:
            return self.entity_description.unit_fn(self.coordinator.data)
        return self.entity_description.native_unit_of_measurement

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
