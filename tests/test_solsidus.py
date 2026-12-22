"""Smoke tests against payloads captured from a real box (identifiers replaced)."""

import copy
import dataclasses
from datetime import UTC, datetime
from ipaddress import ip_address
import json
from pathlib import Path
import time

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

FIXTURES = Path(__file__).parent / "fixtures"
HOST = "192.168.1.50"
STATUS = json.loads((FIXTURES / "status.json").read_text())
FIRMWARE = json.loads((FIXTURES / "firmware.json").read_text())
TELEMETRY = json.loads((FIXTURES / "telemetry.json").read_text())
INVERTER_LIVE = json.loads((FIXTURES / "inverter_live.json").read_text())
PV_LIVE = json.loads((FIXTURES / "pv_live.json").read_text())
DEVICE_ID = STATUS["device"]["device_id"]

ZEROCONF = ZeroconfServiceInfo(
    ip_address=ip_address(HOST),
    ip_addresses=[ip_address(HOST)],
    port=80,
    hostname="energy-blackbox.local.",
    type="_http._tcp.local.",
    name="Energy Black Box._http._tcp.local.",
    properties={"claimed": "true", "fw": "1.2.0", "hwid": "EBB-000000000000"},
)


def mock_box(
    aioclient_mock,
    host=HOST,
    status=STATUS,
    age_s=60,
    inverter_live=INVERTER_LIVE,
    pv_live=PV_LIVE,
    **point,
):
    """Serve the fixtures; the newest telemetry point is age_s old.

    inverter_live or pv_live None answers 404, like firmware without it.
    """
    aioclient_mock.clear_requests()
    telemetry = copy.deepcopy(TELEMETRY)
    newest = telemetry["points"][-1]
    newest["time"] = int(time.time()) - age_s
    newest.update(point)
    aioclient_mock.get(f"http://{host}/api/status", json=status)
    aioclient_mock.get(f"http://{host}/api/firmware", json=FIRMWARE)
    aioclient_mock.get(f"http://{host}/api/telemetry", json=telemetry)
    not_found = {"status": 404, "json": {"error": "not_found"}}
    if pv_live is not None:
        pv_live = copy.deepcopy(pv_live)
        pv_live["ts"] = datetime.fromtimestamp(time.time() - 20, UTC).isoformat()
    for path, body in (("inverter/live", inverter_live), ("pv/live", pv_live)):
        answer = not_found if body is None else {"json": body}
        aioclient_mock.get(f"http://{host}/api/{path}", **answer)


async def add_by_address(hass):
    result = await hass.config_entries.flow.async_init(
        "solsidus", context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()
    return result["result"]


async def test_discovery_adds_box_with_entities(hass, aioclient_mock):
    mock_box(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        "solsidus", context={"source": config_entries.SOURCE_ZEROCONF}, data=ZEROCONF
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "zeroconf_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.unique_id == DEVICE_ID
    await hass.async_block_till_done()

    entities = [
        e for e in er.async_get(hass).entities.values() if e.config_entry_id == entry.entry_id
    ]
    # 26 from status and telemetry, 32 from the live views (one pack, two MPPTs).
    assert len(entities) == 58
    enabled = [e for e in entities if not e.disabled]
    assert len(enabled) == 49
    for entity in enabled:
        state = hass.states.get(entity.entity_id)
        assert state is not None and state.state not in ("unavailable", "unknown"), entity.entity_id

    newest = TELEMETRY["points"][-1]
    assert hass.states.get("sensor.solsidus_battery").state == str(newest["soc"])
    grid_import = hass.states.get("sensor.solsidus_grid_import")
    assert float(grid_import.state) == newest["import_kwh"]
    assert grid_import.attributes["state_class"] == "total_increasing"
    assert hass.states.get("sensor.solsidus_control").state == STATUS["controller"]["state"]


async def test_box_at_new_address_updates_entry(hass, aioclient_mock):
    mock_box(aioclient_mock)
    entry = await add_by_address(hass)

    new_host = "192.168.1.77"
    mock_box(aioclient_mock, host=new_host)
    moved = dataclasses.replace(
        ZEROCONF, ip_address=ip_address(new_host), ip_addresses=[ip_address(new_host)]
    )
    result = await hass.config_entries.flow.async_init(
        "solsidus", context={"source": config_entries.SOURCE_ZEROCONF}, data=moved
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data["host"] == new_host


async def test_box_without_finished_setup_is_refused(hass, aioclient_mock):
    status = copy.deepcopy(STATUS)
    status["device"]["device_id"] = ""
    mock_box(aioclient_mock, status=status)
    result = await hass.config_entries.flow.async_init(
        "solsidus", context={"source": config_entries.SOURCE_ZEROCONF}, data=ZEROCONF
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_set_up"


async def test_stale_telemetry_is_unavailable(hass, aioclient_mock):
    mock_box(aioclient_mock, age_s=3600)
    await add_by_address(hass)
    assert hass.states.get("sensor.solsidus_battery").state == "unavailable"
    assert hass.states.get("sensor.solsidus_grid_import").state == "unavailable"
    # Status-based entities do not depend on telemetry.
    assert hass.states.get("sensor.solsidus_active_charge_target").state == str(
        STATUS["inverter"]["active_target_pct"]
    )


async def test_counter_drop_is_held_until_it_lasts(hass, aioclient_mock, freezer):
    mock_box(aioclient_mock, import_kwh=1000.0)
    entry = await add_by_address(hass)
    coordinator = entry.runtime_data

    async def reading(value, after_s):
        freezer.tick(after_s)
        mock_box(aioclient_mock, age_s=0, import_kwh=value)
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        return float(hass.states.get("sensor.solsidus_grid_import").state)

    # A short glitch to 0 is ignored, the recovery is accepted.
    assert await reading(0.0, 60) == 1000.0
    assert await reading(1000.5, 60) == 1000.5
    # A lasting drop (replaced inverter) is accepted after 10 minutes.
    assert await reading(5.0, 60) == 1000.5
    assert await reading(5.0, 300) == 1000.5
    assert await reading(5.1, 300) == 5.1
