"""Reading GET /api/inverter/live and GET /api/pv/live.

/api/inverter/live (firmware 1.12.2, ebb-firmware docs/local-api.md) is what
the box last read from the inverter. Every value may be null: the inverter
profile does not read it, or it has not been read since the box started.
Each section carries age_s; a section older than LIVE_MAX_AGE_S is treated as
missing, so an entity shows unavailable instead of an old number.
"""

from __future__ import annotations

from datetime import datetime
import time
from typing import Any

from .const import GRID_ON_MIN_V, LIVE_MAX_AGE_S, PV_LIVE_MAX_AGE_S
from .coordinator import SolsidusData

GRID_PHASES = ("v_l1", "v_l2", "v_l3")


def section(data: SolsidusData, name: str) -> dict[str, Any] | None:
    """A fresh section of /api/inverter/live, or None."""
    live = data.inverter_live
    part = live.get(name) if isinstance(live, dict) else None
    if not isinstance(part, dict):
        return None
    age = part.get("age_s")
    if not isinstance(age, (int, float)) or age > LIVE_MAX_AGE_S[name]:
        return None
    return part


def value(data: SolsidusData, name: str, field: str) -> Any:
    part = section(data, name)
    return None if part is None else part.get(field)


def grid_on(data: SolsidusData) -> bool | None:
    """Whether the inverter sees the grid.

    On when any phase the inverter reports is above GRID_ON_MIN_V (100 V), off
    when every reported phase is at or below it, unknown when no phase is
    reported. A single-phase inverter reports only v_l1.
    """
    part = section(data, "grid")
    if part is None:
        return None
    volts = [part.get(phase) for phase in GRID_PHASES]
    volts = [float(v) for v in volts if isinstance(v, (int, float))]
    if not volts:
        return None
    return any(v > GRID_ON_MIN_V for v in volts)


def problem(data: SolsidusData, kind: str) -> bool | None:
    """Active inverter faults (kind "fault") or warnings (kind "warning").

    Deye profiles list the active codes; other brands give only the raw words,
    where any bit set counts. None when no word was read.
    """
    part = section(data, "status")
    if part is None:
        return None
    words = part.get(f"{kind}_words")
    words = [w for w in words if isinstance(w, int)] if isinstance(words, list) else []
    if not words:
        return None
    codes = part.get(f"{kind}_codes")
    if isinstance(codes, list):
        return bool(codes)
    return any(words)


def problem_attrs(data: SolsidusData, kind: str) -> dict[str, Any]:
    part = section(data, "status") or {}
    return {"codes": part.get(f"{kind}_codes"), "words": part.get(f"{kind}_words")}


def pack_id(pack: dict[str, Any]) -> tuple[int, int] | None:
    """(battery input, pack index) of one pack, as the box numbers them."""
    try:
        return int(pack.get("input") or 1), int(pack["index"])
    except (KeyError, TypeError, ValueError):
        return None


def pack_ids(data: SolsidusData) -> list[tuple[int, int]]:
    part = section(data, "battery") or {}
    packs = part.get("packs")
    if not isinstance(packs, list):
        return []
    return [pid for pack in packs if isinstance(pack, dict) and (pid := pack_id(pack))]


def pack(data: SolsidusData, wanted: tuple[int, int]) -> dict[str, Any] | None:
    part = section(data, "battery") or {}
    for item in part.get("packs") or []:
        if isinstance(item, dict) and pack_id(item) == wanted:
            return item
    return None


def pack_label(wanted: tuple[int, int]) -> str:
    """Pack 3 on the first battery input is "3"; on the second, "2.3"."""
    battery_input, index = wanted
    return str(index) if battery_input == 1 else f"{battery_input}.{index}"


def cell_spread(item: dict[str, Any]) -> int | None:
    low, high = item.get("cell_min_mv"), item.get("cell_max_mv")
    if not isinstance(low, (int, float)) or not isinstance(high, (int, float)):
        return None
    return int(high - low)


def _pv_fresh(data: SolsidusData) -> list[dict[str, Any]]:
    live = data.pv_live
    if not isinstance(live, dict):
        return []
    try:
        at = datetime.fromisoformat(str(live.get("ts"))).timestamp()
    except ValueError:
        return []
    if time.time() - at > PV_LIVE_MAX_AGE_S:
        return []
    return [m for m in live.get("mppt") or [] if isinstance(m, dict)]


def mppt_numbers(data: SolsidusData) -> list[int]:
    return [int(m["n"]) for m in _pv_fresh(data) if isinstance(m.get("n"), int)]


def mppt(data: SolsidusData, number: int) -> dict[str, Any] | None:
    for item in _pv_fresh(data):
        if item.get("n") == number:
            return item
    return None
