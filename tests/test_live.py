"""Live views: GET /api/inverter/live (firmware 1.12.2) and GET /api/pv/live (1.5.0)."""

import copy
import logging

import pytest

from custom_components.solsidus import live
from custom_components.solsidus.coordinator import SolsidusData
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er

from .test_solsidus import INVERTER_LIVE, STATUS, add_by_address, mock_box


def live_calls(aioclient_mock, path="/api/inverter/live"):
    return sum(1 for call in aioclient_mock.mock_calls if call[1].path == path)


async def test_live_entities(hass, aioclient_mock):
    mock_box(aioclient_mock)
    await add_by_address(hass)

    assert hass.states.get("sensor.solsidus_grid_voltage_l1").state == "231.2"
    assert hass.states.get("sensor.solsidus_grid_frequency").state == "50.01"
    assert hass.states.get("binary_sensor.solsidus_grid").state == "on"
    assert hass.states.get("sensor.solsidus_inverter_temperature").state == "41.3"
    assert hass.states.get("sensor.solsidus_inverter_state").state == "normal"

    faults = hass.states.get("binary_sensor.solsidus_inverter_faults")
    assert faults.state == "off"
    warnings = hass.states.get("binary_sensor.solsidus_inverter_warnings")
    assert warnings.state == "on"
    assert warnings.attributes["codes"] == ["W02"]

    assert hass.states.get("sensor.solsidus_work_mode").state == "zero_export_to_ct"
    assert hass.states.get("binary_sensor.solsidus_zero_export").state == "on"
    assert hass.states.get("sensor.solsidus_max_sell_power").state == "12000"
    tou = hass.states.get("sensor.solsidus_time_of_use")
    assert tou.state == "Week"
    assert tou.attributes["program"][0] == {
        "start": "00:00",
        "target_soc_pct": 100,
        "grid_charge": True,
    }

    assert hass.states.get("sensor.solsidus_battery_health").state == "99"
    assert hass.states.get("sensor.solsidus_pack_1_health").state == "99.0"
    assert hass.states.get("sensor.solsidus_pack_1_cell_spread").state == "11"
    registry = er.async_get(hass)
    level = registry.async_get("sensor.solsidus_pack_1_charge")
    assert level is not None and level.disabled_by is er.RegistryEntryDisabler.INTEGRATION

    assert hass.states.get("sensor.solsidus_pv1_power").state == "2410"
    assert hass.states.get("sensor.solsidus_pv2_voltage").state == "398.1"

    # The battery flags of the telemetry minute keep their entity IDs.
    assert hass.states.get("binary_sensor.solsidus_battery_fault") is not None


async def test_old_firmware_has_no_live_entities_and_stays_quiet(hass, aioclient_mock, caplog):
    caplog.set_level(logging.INFO)
    mock_box(aioclient_mock, inverter_live=None, pv_live=None)
    entry = await add_by_address(hass)
    coordinator = entry.runtime_data
    assert entry.state is ConfigEntryState.LOADED
    assert coordinator.last_update_success
    assert hass.states.get("sensor.solsidus_battery").state != "unavailable"
    assert hass.states.get("sensor.solsidus_grid_voltage_l1") is None
    assert hass.states.get("binary_sensor.solsidus_grid") is None

    # A 404 is not asked again while the firmware stays the same.
    for _ in range(3):
        await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert live_calls(aioclient_mock) == 1
    assert live_calls(aioclient_mock, "/api/pv/live") == 1
    assert not [
        r
        for r in caplog.records
        if r.name.startswith("custom_components.solsidus") and r.levelno >= logging.INFO
    ]

    # The box updates to 1.12.2: the live entities appear without a reload.
    status = copy.deepcopy(STATUS)
    status["device"]["firmware_version"] = "1.12.2"
    mock_box(aioclient_mock, status=status)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.solsidus_grid_voltage_l1").state == "231.2"
    assert hass.states.get("sensor.solsidus_pv1_power").state == "2410"


async def test_single_phase_has_no_l2_l3(hass, aioclient_mock):
    body = copy.deepcopy(INVERTER_LIVE)
    body["grid"].update(v_l2=None, v_l3=None)
    mock_box(aioclient_mock, inverter_live=body)
    await add_by_address(hass)
    assert hass.states.get("sensor.solsidus_grid_voltage_l1").state == "231.2"
    assert hass.states.get("sensor.solsidus_grid_voltage_l2") is None
    assert hass.states.get("binary_sensor.solsidus_grid").state == "on"


async def test_stale_section_is_unavailable(hass, aioclient_mock):
    mock_box(aioclient_mock)
    entry = await add_by_address(hass)
    body = copy.deepcopy(INVERTER_LIVE)
    body["grid"]["age_s"] = 3600  # the inverter went offline an hour ago
    mock_box(aioclient_mock, inverter_live=body)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.solsidus_grid_voltage_l1").state == "unavailable"
    assert hass.states.get("binary_sensor.solsidus_grid").state == "unavailable"
    assert hass.states.get("sensor.solsidus_inverter_temperature").state == "41.3"


def grid(v_l1, v_l2=None, v_l3=None, age_s=20):
    return SolsidusData(
        status={},
        telemetry=None,
        firmware=None,
        inverter_live={"grid": {"v_l1": v_l1, "v_l2": v_l2, "v_l3": v_l3, "age_s": age_s}},
    )


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (grid(231.0, 230.0, 229.0), True),
        (grid(0.0, 0.0, 0.0), False),  # power cut, inverter on battery
        (grid(0.0, 230.0, 230.0), True),  # one phase lost: the grid is still there
        (grid(230.0), True),  # single-phase inverter
        (grid(100.0), False),  # at the threshold counts as off
        (grid(None), None),  # profile reads no grid voltage
        (grid(230.0, age_s=3600), None),  # stale
    ],
)
def test_grid_on_rule(data, expected):
    assert live.grid_on(data) is expected


def test_problem_from_raw_words_without_codes():
    """Other brands give raw words only; any bit set is a problem."""
    data = SolsidusData(
        status={},
        telemetry=None,
        firmware=None,
        inverter_live={
            "status": {"fault_words": [0, 4, None, 0], "fault_codes": None, "age_s": 10}
        },
    )
    assert live.problem(data, "fault") is True
    assert live.problem(data, "warning") is None
