"""Sensors for the Solsidus box.

Live values come from the newest one-minute telemetry point (GET
/api/telemetry). Each telemetry field is shown only when the box marked it
valid and the point is fresh; otherwise the entity is unavailable, never a
stale or invented number. Sign conventions follow the telemetry dictionary:
grid power is positive when importing, battery power is positive when charging.

Grid voltage, temperatures, inverter state, settings and battery packs come
from GET /api/inverter/live (firmware 1.12.2), PV per MPPT from GET
/api/pv/live (1.5.0); see live.py. They are added once the box reports them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, UTC
from functools import cache
import re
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
    Platform,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import live
from .const import COUNTER_DROP_HOLD_S, CONTROLLER_STATES, TELEMETRY_MAX_AGE_S
from .coordinator import SolsidusConfigEntry, SolsidusCoordinator, SolsidusData
from .entity import Candidate, SolsidusEntity, async_add_when_reported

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


# Run states and work modes named by the firmware for Deye profiles.
RUN_STATES = ["standby", "self_check", "normal", "alarm", "fault"]
WORK_MODES = ["selling_first", "zero_export_to_load", "zero_export_to_ct"]


def _named(name: str, field: str, options: list[str]) -> Callable[[SolsidusData], Any]:
    def read(data: SolsidusData) -> str | None:
        found = live.value(data, name, field)
        return found if found in options else None

    return read


def _tou_attrs(data: SolsidusData) -> dict[str, Any]:
    table = live.section(data, "tou_program") or {}
    return {"program": table.get("rows"), "source": table.get("source")}


LIVE_SENSORS: tuple[StatusSensorDescription, ...] = (
    *(
        StatusSensorDescription(
            key=f"grid_voltage_{phase}",
            translation_key=f"grid_voltage_{phase}",
            device_class=SensorDeviceClass.VOLTAGE,
            native_unit_of_measurement=UnitOfElectricPotential.VOLT,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
            value_fn=lambda d, field=f"v_{phase}": live.value(d, "grid", field),
        )
        for phase in ("l1", "l2", "l3")
    ),
    StatusSensorDescription(
        key="grid_frequency",
        translation_key="grid_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda d: live.value(d, "grid", "hz"),
    ),
    StatusSensorDescription(
        key="inverter_temperature",
        translation_key="inverter_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: live.value(d, "temperatures", "inverter_c"),
    ),
    StatusSensorDescription(
        key="dc_transformer_temperature",
        translation_key="dc_transformer_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: live.value(d, "temperatures", "dc_transformer_c"),
    ),
    StatusSensorDescription(
        key="inverter_state",
        translation_key="inverter_state",
        device_class=SensorDeviceClass.ENUM,
        options=RUN_STATES,
        value_fn=_named("status", "run_state_name", RUN_STATES),
        attrs_fn=lambda d: {"code": live.value(d, "status", "run_state")},
    ),
    StatusSensorDescription(
        key="work_mode",
        translation_key="work_mode",
        device_class=SensorDeviceClass.ENUM,
        options=WORK_MODES,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_named("settings", "work_mode_name", WORK_MODES),
    ),
    StatusSensorDescription(
        key="max_sell_power",
        translation_key="max_sell_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: live.value(d, "settings", "max_sell_w"),
    ),
    StatusSensorDescription(
        key="time_of_use",
        translation_key="time_of_use",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: live.value(d, "settings", "tou_mode"),
        attrs_fn=_tou_attrs,
    ),
    StatusSensorDescription(
        key="program_2_source",
        translation_key="program_2_source",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: live.value(d, "settings", "prog2_source"),
    ),
    StatusSensorDescription(
        key="battery_health",
        translation_key="battery_health",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: live.value(d, "battery", "soh_pct"),
        attrs_fn=lambda d: {
            "packs": live.value(d, "battery", "pack_count"),
            "observed_at": _observed_at(live.value(d, "battery", "observed_at_epoch_s")),
        },
    ),
)


def _observed_at(epoch: Any) -> str | None:
    if not isinstance(epoch, (int, float)):
        return None
    return datetime.fromtimestamp(epoch, UTC).isoformat()


# Per battery pack: field -> (description fields, value from the pack).
PACK_FIELDS: dict[str, tuple[dict[str, Any], Callable[[dict[str, Any]], Any]]] = {
    "health": (
        {
            "native_unit_of_measurement": PERCENTAGE,
            "entity_registry_enabled_default": True,
            "entity_category": None,
        },
        lambda p: p.get("soh_pct"),
    ),
    "cell_spread": (
        {
            "device_class": SensorDeviceClass.VOLTAGE,
            "native_unit_of_measurement": UnitOfElectricPotential.MILLIVOLT,
            "entity_registry_enabled_default": True,
            "entity_category": None,
        },
        live.cell_spread,
    ),
    "level": (
        {"device_class": SensorDeviceClass.BATTERY, "native_unit_of_measurement": PERCENTAGE},
        lambda p: p.get("soc_pct"),
    ),
    "cycles": ({"state_class": SensorStateClass.TOTAL_INCREASING}, lambda p: p.get("cycles")),
    "cell_min": (
        {
            "device_class": SensorDeviceClass.VOLTAGE,
            "native_unit_of_measurement": UnitOfElectricPotential.MILLIVOLT,
        },
        lambda p: p.get("cell_min_mv"),
    ),
    "cell_max": (
        {
            "device_class": SensorDeviceClass.VOLTAGE,
            "native_unit_of_measurement": UnitOfElectricPotential.MILLIVOLT,
        },
        lambda p: p.get("cell_max_mv"),
    ),
    "temperature": (
        {
            "device_class": SensorDeviceClass.TEMPERATURE,
            "native_unit_of_measurement": UnitOfTemperature.CELSIUS,
        },
        lambda p: p.get("temperature_c"),
    ),
    "voltage": (
        {
            "device_class": SensorDeviceClass.VOLTAGE,
            "native_unit_of_measurement": UnitOfElectricPotential.VOLT,
            "suggested_display_precision": 2,
        },
        lambda p: p.get("voltage_v"),
    ),
    "current": (
        {
            "device_class": SensorDeviceClass.CURRENT,
            "native_unit_of_measurement": UnitOfElectricCurrent.AMPERE,
            "suggested_display_precision": 1,
        },
        lambda p: p.get("current_a"),
    ),
}
PACK_KEY = re.compile(r"pack_(\d+)_(\d+)_[a-z_]+")


@cache
def _pack_sensor(pack_id: tuple[int, int], field: str) -> StatusSensorDescription:
    """Sensor for one value of one pack.

    Health and cell spread are enabled; the rest are disabled diagnostics.

    The pack read runs about once a day, so these values are a daily snapshot,
    not a live reading: the observed_at attribute says when.
    """
    extra, read = PACK_FIELDS[field]
    options = {
        "state_class": SensorStateClass.MEASUREMENT,
        "entity_registry_enabled_default": False,
        "entity_category": EntityCategory.DIAGNOSTIC,
    } | extra

    def value(data: SolsidusData) -> Any:
        item = live.pack(data, pack_id)
        return None if item is None else read(item)

    return StatusSensorDescription(
        key=f"pack_{pack_id[0]}_{pack_id[1]}_{field}",
        translation_key=f"pack_{field}",
        translation_placeholders={"pack": live.pack_label(pack_id)},
        value_fn=value,
        attrs_fn=lambda d: {
            "observed_at": _observed_at(live.value(d, "battery", "observed_at_epoch_s"))
        },
        **options,
    )


# Per MPPT (GET /api/pv/live): field -> (description fields, JSON field).
MPPT_FIELDS: dict[str, tuple[dict[str, Any], str]] = {
    "power": (
        {"device_class": SensorDeviceClass.POWER, "native_unit_of_measurement": UnitOfPower.WATT},
        "w",
    ),
    "voltage": (
        {
            "device_class": SensorDeviceClass.VOLTAGE,
            "native_unit_of_measurement": UnitOfElectricPotential.VOLT,
            "suggested_display_precision": 1,
        },
        "v",
    ),
    "current": (
        {
            "device_class": SensorDeviceClass.CURRENT,
            "native_unit_of_measurement": UnitOfElectricCurrent.AMPERE,
            "suggested_display_precision": 1,
            "entity_registry_enabled_default": False,
        },
        "a",
    ),
}
MPPT_KEY = re.compile(r"pv(\d+)_(power|voltage|current)")


@cache
def _mppt_sensor(number: int, field: str) -> StatusSensorDescription:
    extra, json_field = MPPT_FIELDS[field]

    def value(data: SolsidusData) -> Any:
        item = live.mppt(data, number)
        return None if item is None else item.get(json_field)

    return StatusSensorDescription(
        key=f"pv{number}_{field}",
        translation_key=f"pv_{field}",
        translation_placeholders={"mppt": str(number)},
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=value,
        **extra,
    )


def _live_candidates(
    coordinator: SolsidusCoordinator,
) -> Callable[[SolsidusData, set[str]], list[Candidate]]:
    def candidates(data: SolsidusData, known: set[str]) -> list[Candidate]:
        descriptions = list(LIVE_SENSORS)
        packs = set(live.pack_ids(data))
        packs |= {(int(m[1]), int(m[2])) for k in known if (m := PACK_KEY.fullmatch(k))}
        descriptions += [_pack_sensor(p, f) for p in sorted(packs) for f in PACK_FIELDS]
        mppts = set(live.mppt_numbers(data))
        mppts |= {int(m[1]) for k in known if (m := MPPT_KEY.fullmatch(k))}
        descriptions += [_mppt_sensor(n, f) for n in sorted(mppts) for f in MPPT_FIELDS]
        return [
            (
                d.key,
                d.value_fn(data) is not None,
                lambda d=d: LiveSensor(coordinator, d),
            )
            for d in descriptions
        ]

    return candidates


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
    async_add_when_reported(
        hass, entry, Platform.SENSOR, async_add_entities, _live_candidates(coordinator)
    )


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


class LiveSensor(StatusSensor):
    """A value from the live views; unavailable while the box does not report it."""

    @property
    def available(self) -> bool:
        return super().available and self.native_value is not None
