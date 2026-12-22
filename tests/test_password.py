"""Box password (ADR-0181, firmware 1.9.0): sign-in, session expiry, re-auth."""

import copy
from http.cookies import SimpleCookie
import time

from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)

from custom_components.solsidus.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType

from .test_solsidus import FIRMWARE, HOST, STATUS, TELEMETRY, ZEROCONF

PASSWORD = "correct horse battery"


class FakeBox:
    """A box that answers like firmware 1.9.0, or like older firmware.

    requires_session=False is firmware before 1.9.0: reads need no session.
    password=None is a box without a password.
    """

    def __init__(self, aioclient_mock, password=PASSWORD, requires_session=True):
        self.mock = aioclient_mock
        self.password = password
        self.requires_session = requires_session
        self.sessions: set[str] = set()
        self.logins = 0
        self.locked = False
        aioclient_mock.clear_requests()
        # inverter/live and pv/live answer 404, like firmware before 1.5.0.
        for path in ("status", "firmware", "telemetry", "identity", "inverter/live", "pv/live"):
            aioclient_mock.get(f"http://{HOST}/api/{path}", side_effect=self._read)
        aioclient_mock.post(f"http://{HOST}/api/auth/login", side_effect=self._login)

    def _answer(self, method, url, status=200, **kwargs):
        return AiohttpClientMockResponse(method, url, status=status, **kwargs)

    async def _read(self, method, url, data):
        path = url.path
        if path == "/api/identity" and self.requires_session:
            return self._answer(
                method,
                url,
                json={"schema": 1, "device_id": STATUS["device"]["device_id"]},
            )
        if self.requires_session:
            if self.password is None:
                return self._answer(method, url, 403, json={"error": "password_required"})
            headers = self.mock.mock_calls[-1][3] or {}
            cookie = SimpleCookie(headers.get("Cookie", ""))
            token = cookie["ebb_session"].value if "ebb_session" in cookie else None
            if token not in self.sessions:
                return self._answer(method, url, 401, json={"error": "unauthorized"})
        if path == "/api/status":
            return self._answer(method, url, json=STATUS)
        if path == "/api/firmware":
            return self._answer(method, url, json=FIRMWARE)
        if path == "/api/telemetry":
            telemetry = copy.deepcopy(TELEMETRY)
            telemetry["points"][-1]["time"] = int(time.time()) - 30
            return self._answer(method, url, json=telemetry)
        return self._answer(method, url, 404, json={"error": "not_found"})

    async def _login(self, method, url, data):
        self.logins += 1
        if self.locked:
            return self._answer(
                method, url, 429, json={"error": "locked_out"}, headers={"Retry-After": "60"}
            )
        if self.password is None:
            return self._answer(method, url, 409, json={"error": "password_not_set"})
        if (data or {}).get("password") != self.password:
            return self._answer(method, url, 401, json={"error": "invalid_credentials"})
        token = f"session-{self.logins}"
        self.sessions.add(token)
        return self._answer(
            method, url, json={"state": "authenticated"}, cookies={"ebb_session": token}
        )


async def add_box(hass, password):
    result = await hass.config_entries.flow.async_init(
        "solsidus", context={"source": config_entries.SOURCE_USER}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST, "password": password}
    )


async def added_entry(hass, password=PASSWORD):
    result = await add_box(hass, password)
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()
    return result["result"]


async def refresh(hass, entry):
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def battery(hass):
    return hass.states.get("sensor.solsidus_battery").state


async def test_signs_in_and_keeps_the_session(hass, aioclient_mock):
    box = FakeBox(aioclient_mock)
    entry = await added_entry(hass)
    assert entry.data["password"] == PASSWORD
    assert entry.state is ConfigEntryState.LOADED
    assert battery(hass) == str(TELEMETRY["points"][-1]["soc"])
    # The flow's sign-in checks the password; its session is kept for the entry.
    assert box.logins == 1
    assert entry.data["session"] in box.sessions

    await refresh(hass, entry)
    await refresh(hass, entry)
    assert box.logins == 1
    assert battery(hass) != "unavailable"


async def test_expired_session_signs_in_again_once(hass, aioclient_mock):
    box = FakeBox(aioclient_mock)
    entry = await added_entry(hass)
    logins = box.logins

    box.sessions.clear()  # expired, or replaced by newer sign-ins
    await refresh(hass, entry)
    assert box.logins == logins + 1
    assert entry.runtime_data.last_update_success
    assert battery(hass) != "unavailable"


async def test_wrong_password_starts_reauth(hass, aioclient_mock):
    box = FakeBox(aioclient_mock)
    entry = await added_entry(hass)
    logins = box.logins

    # The owner changed the password on the box: every session ends.
    box.password = "a new password here"
    box.sessions.clear()
    await refresh(hass, entry)
    assert box.logins == logins + 1
    assert entry.data["session"] == ""
    flows = [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["context"]["source"] == config_entries.SOURCE_REAUTH
    ]
    assert len(flows) == 1
    assert flows[0]["step_id"] == "reauth_confirm"

    # Polling stopped: no more sign-in attempts with the old password.
    await hass.async_block_till_done()
    assert box.logins == logins + 1

    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"password": "still wrong pw"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"password": "a new password here"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.data["password"] == "a new password here"
    assert entry.data["session"] in box.sessions
    assert entry.state is ConfigEntryState.LOADED
    assert battery(hass) != "unavailable"


async def test_locked_out_waits_for_retry_after(hass, aioclient_mock, freezer):
    box = FakeBox(aioclient_mock)
    entry = await added_entry(hass)
    logins = box.logins

    box.locked = True
    box.sessions.clear()
    await refresh(hass, entry)
    assert not entry.runtime_data.last_update_success
    assert box.logins == logins + 1
    assert entry.state is ConfigEntryState.LOADED  # no re-auth for a lockout

    # Within Retry-After the client does not try again.
    freezer.tick(30)
    await refresh(hass, entry)
    assert box.logins == logins + 1

    box.locked = False
    freezer.tick(31)
    await refresh(hass, entry)
    assert box.logins == logins + 2
    assert entry.runtime_data.last_update_success


async def test_old_firmware_reads_without_a_password(hass, aioclient_mock):
    box = FakeBox(aioclient_mock, password=None, requires_session=False)
    entry = await added_entry(hass, password="")
    assert entry.state is ConfigEntryState.LOADED
    await refresh(hass, entry)
    assert box.logins == 0
    assert battery(hass) != "unavailable"


async def test_old_firmware_with_a_password_never_needs_a_session(hass, aioclient_mock):
    box = FakeBox(aioclient_mock, requires_session=False)
    entry = await added_entry(hass)
    await refresh(hass, entry)
    # Only the flow's password check signs in; reads go without a session.
    assert box.logins == 1
    assert battery(hass) != "unavailable"


async def test_new_firmware_needs_the_password(hass, aioclient_mock):
    FakeBox(aioclient_mock)
    result = await add_box(hass, "")
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST, "password": PASSWORD}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_box_without_password_asks_to_set_one(hass, aioclient_mock):
    FakeBox(aioclient_mock, password=None)
    result = await add_box(hass, "")
    assert result["errors"] == {"base": "password_not_set"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST, "password": PASSWORD}
    )
    assert result["errors"] == {"base": "password_not_set"}


async def test_discovery_asks_for_the_password(hass, aioclient_mock):
    FakeBox(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        "solsidus", context={"source": config_entries.SOURCE_ZEROCONF}, data=ZEROCONF
    )
    assert result["step_id"] == "zeroconf_confirm"
    assert "password" in result["data_schema"].schema
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"password": "wrong password"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"password": PASSWORD}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == STATUS["device"]["device_id"]
    await hass.async_block_till_done()
    assert battery(hass) != "unavailable"


async def test_box_updated_to_1_9_0_asks_for_the_password(hass, aioclient_mock):
    """An entry added by 0.1.0 has no password; the box then updates to 1.9.0."""
    box = FakeBox(aioclient_mock, requires_session=False)
    entry = await added_entry(hass, password="")

    box.requires_session = True
    await refresh(hass, entry)
    assert box.logins == 0  # no password stored: nothing to try
    flows = [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["context"]["source"] == config_entries.SOURCE_REAUTH
    ]
    assert len(flows) == 1
    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"password": PASSWORD}
    )
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert battery(hass) != "unavailable"


async def test_restart_reuses_the_saved_session(hass, aioclient_mock):
    box = FakeBox(aioclient_mock)
    entry = await added_entry(hass)
    logins = box.logins

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert box.logins == logins
    assert battery(hass) != "unavailable"


async def test_saved_session_rejected_signs_in_once_and_saves(hass, aioclient_mock):
    box = FakeBox(aioclient_mock)
    entry = await added_entry(hass)
    old = entry.data["session"]
    logins = box.logins

    box.sessions.clear()  # replaced on the box by newer sign-ins
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert box.logins == logins + 1
    assert entry.data["session"] != old
    assert entry.data["session"] in box.sessions

    # The new session is used from now on, also after the next restart.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert box.logins == logins + 1


async def test_diagnostics_hide_password_and_session(hass, aioclient_mock):
    FakeBox(aioclient_mock)
    entry = await added_entry(hass)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["password"] == "**REDACTED**"
    assert diagnostics["entry"]["session"] == "**REDACTED**"
    assert PASSWORD not in str(diagnostics)
    assert entry.data["session"] not in str(diagnostics)
