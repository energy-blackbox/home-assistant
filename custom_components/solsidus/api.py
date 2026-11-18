"""Read-only client for the Solsidus box local HTTP API.

Only open GET routes are used. The integration never logs in and never
writes to the box or the inverter (ADR-0072 V1 is observational).
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import aiohttp

from .const import REQUEST_TIMEOUT_S, TELEMETRY_WINDOW_S


class SolsidusError(Exception):
    """The box could not be reached or answered unexpectedly."""


class SolsidusClient:
    """Small async client for one box."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        self._session = session
        self.host = host

    @property
    def base_url(self) -> str:
        return f"http://{self.host}"

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT_S):
                async with self._session.get(url, params=params) as response:
                    if response.status != 200:
                        raise SolsidusError(f"{path} returned HTTP {response.status}")
                    return await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise SolsidusError(f"{path}: {err}") from err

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
