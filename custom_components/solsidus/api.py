"""Read-only client for the Solsidus box local HTTP API.

The integration only reads and never writes to the box or the inverter
(ADR-0072 V1 is observational). From firmware 1.9.0 every read needs a
session (ADR-0181): the client signs in with the box password the first
time a read answers 401, keeps the session cookie and signs in again when
the box no longer accepts it. Older firmware answers reads without a
session, so the client never signs in there.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import time
from typing import Any

import aiohttp

from .const import REQUEST_TIMEOUT_S, TELEMETRY_WINDOW_S

SESSION_COOKIE = "ebb_session"
DEFAULT_RETRY_AFTER_S = 60


class SolsidusError(Exception):
    """The box could not be reached or answered unexpectedly."""


class SolsidusAuthError(SolsidusError):
    """The box needs a password and the stored one is missing or wrong."""


class SolsidusPasswordNotSetError(SolsidusError):
    """The box has no password yet; the owner sets one on the box page."""


class SolsidusLockedOutError(SolsidusError):
    """Too many sign-in attempts; the box refuses sign-in for a while."""


class SolsidusNotSupportedError(SolsidusError):
    """The box firmware does not have this endpoint (HTTP 404)."""


async def _error_code(response: aiohttp.ClientResponse) -> str:
    """The machine code of a JSON error body, or an empty string."""
    try:
        body = await response.json(content_type=None)
    except (aiohttp.ClientError, ValueError):
        return ""
    return str(body.get("error") or "") if isinstance(body, dict) else ""


def _retry_after(response: aiohttp.ClientResponse) -> int:
    try:
        return max(1, int(response.headers.get("Retry-After", "")))
    except ValueError:
        return DEFAULT_RETRY_AFTER_S


class SolsidusClient:
    """Small async client for one box."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        password: str | None = None,
        token: str | None = None,
        on_sign_in: Callable[[str], None] | None = None,
    ) -> None:
        self._session = session
        self.host = host
        self._password = password or None
        # A saved session is tried first, so a restart needs no new sign-in.
        self._token = token or None
        self._on_sign_in = on_sign_in
        self._sign_in_after = 0.0

    @property
    def session_token(self) -> str | None:
        """The current session cookie value, if signed in."""
        return self._token

    @property
    def base_url(self) -> str:
        return f"http://{self.host}"

    async def login(self) -> None:
        """POST /api/auth/login and keep the session cookie."""
        if self._password is None:
            raise SolsidusAuthError("The box asks for a password and none is stored")
        if time.monotonic() < self._sign_in_after:
            # Honour the box's Retry-After instead of adding failed attempts.
            raise SolsidusLockedOutError("Sign-in is locked on the box; waiting")
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT_S):
                async with self._session.post(
                    f"{self.base_url}/api/auth/login",
                    json={"password": self._password},
                ) as response:
                    if response.status == 200:
                        cookie = response.cookies.get(SESSION_COOKIE)
                        if cookie is None or not cookie.value:
                            raise SolsidusError("Sign-in returned no session")
                        self._token = cookie.value
                        if self._on_sign_in is not None:
                            self._on_sign_in(cookie.value)
                        return
                    code = await _error_code(response)
                    if response.status == 429:
                        retry_after = _retry_after(response)
                        self._sign_in_after = time.monotonic() + retry_after
                        raise SolsidusLockedOutError(
                            f"Too many sign-in attempts; retry in {retry_after} s"
                        )
                    if response.status == 409 and code == "password_not_set":
                        raise SolsidusPasswordNotSetError("The box has no password yet")
                    if response.status == 401:
                        raise SolsidusAuthError("The box password is wrong")
                    raise SolsidusError(f"Sign-in returned HTTP {response.status}")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SolsidusError(f"Sign-in: {err}") from err

    async def _request(self, path: str, params: dict[str, Any] | None) -> tuple[int, Any]:
        headers = {"Cookie": f"{SESSION_COOKIE}={self._token}"} if self._token else None
        url = f"{self.base_url}{path}"
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT_S):
                async with self._session.get(url, params=params, headers=headers) as response:
                    if response.status == 200:
                        return 200, await response.json(content_type=None)
                    return response.status, await _error_code(response)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise SolsidusError(f"{path}: {err}") from err

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        status, body = await self._request(path, params)
        if status == 401:
            # No session yet or it expired: sign in once and retry once.
            self._token = None
            await self.login()
            status, body = await self._request(path, params)
        if status == 200:
            return body
        if status == 403 and body in ("password_required", "password_setup_required"):
            raise SolsidusPasswordNotSetError("The box has no password yet")
        if status == 404:
            raise SolsidusNotSupportedError(f"{path} is not in this firmware")
        raise SolsidusError(f"{path} returned HTTP {status}")

    async def identity(self) -> dict[str, Any]:
        """GET /api/identity: open on firmware 1.9.0 and later."""
        data = await self._get("/api/identity")
        if not isinstance(data, dict):
            raise SolsidusError("/api/identity: unexpected body")
        return data

    async def status(self) -> dict[str, Any]:
        """GET /api/status: aggregate built from in-memory snapshots."""
        data = await self._get("/api/status")
        if not isinstance(data, dict) or "device" not in data:
            raise SolsidusError("/api/status: unexpected body")
        return data

    async def latest_telemetry(self) -> dict[str, Any] | None:
        """Newest one-minute telemetry point, or None when the box has none."""
        now = int(time.time())
        data = await self._get(
            "/api/telemetry",
            {"from": now - TELEMETRY_WINDOW_S, "to": now + 120, "res": "1m"},
        )
        points = data.get("points") if isinstance(data, dict) else None
        if not points:
            return None
        return max(points, key=lambda point: point.get("time", 0))

    async def firmware(self) -> dict[str, Any]:
        """GET /api/firmware: running version and update state."""
        data = await self._get("/api/firmware")
        if not isinstance(data, dict):
            raise SolsidusError("/api/firmware: unexpected body")
        return data

    async def inverter_live(self) -> dict[str, Any]:
        """GET /api/inverter/live (firmware 1.12.2): what the box last read.

        Built on the box from in-memory copies; it never reads the inverter.
        Any value may be null.
        """
        data = await self._get("/api/inverter/live")
        if not isinstance(data, dict):
            raise SolsidusError("/api/inverter/live: unexpected body")
        return data

    async def pv_live(self) -> dict[str, Any]:
        """GET /api/pv/live (firmware 1.5.0): newest reading of each MPPT."""
        data = await self._get("/api/pv/live")
        if not isinstance(data, dict) or not isinstance(data.get("mppt"), list):
            raise SolsidusError("/api/pv/live: unexpected body")
        return data
