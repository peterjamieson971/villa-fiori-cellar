"""Reading Home Assistant from inside the add-on (REST for states and history, WebSocket for the rest).

READ_COMMANDS is the whole list of WebSocket messages this version may send. Anything else is refused here,
so a mistake in a tool can't change the house.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any, Callable

import httpx
import websockets

TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
BASE = os.environ.get("TOOLS_HA_BASE", "http://supervisor/core/api")
WS = os.environ.get("TOOLS_HA_WS", "ws://supervisor/core/websocket")
HEATING = "http://02d840c2-villa-fiori-heating:8099"

READ_COMMANDS = {
    "config/entity_registry/list", "config/device_registry/list", "config/area_registry/list",
    "logbook/get_events", "trace/list", "trace/get", "automation/config", "script/config",
    "repairs/list_issues", "system_log/list", "recorder/statistics_during_period",
}
READ_SERVICES = {("weather", "get_forecasts"), ("todo", "get_items"), ("calendar", "get_events")}

fake: Callable[..., Any] | None = None     # tests: fake(kind, *args) -> answer
_cache: dict[str, tuple[float, Any]] = {}


class HAError(Exception):
    pass


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


async def _get(path: str, params: dict[str, Any] | None = None, timeout: float = 20) -> Any:
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.get(f"{BASE}/{path}", headers=_headers(), params=params)
            r.raise_for_status()
            return r.json()
    except httpx.HTTPError as e:
        raise HAError(f"Home Assistant didn't answer ({type(e).__name__})") from e


async def states() -> list[dict[str, Any]]:
    return fake("states") if fake else await _get("states")


async def config() -> dict[str, Any]:
    if fake:
        return fake("config")
    return await cached("config", 3600, lambda: _get("config"))


async def history(entity_id: str, start_iso: str, end_iso: str) -> list[dict[str, Any]]:
    if fake:
        return fake("history", entity_id, start_iso, end_iso)
    res = await _get(f"history/period/{start_iso}", {
        "filter_entity_id": entity_id, "end_time": end_iso, "minimal_response": "", "no_attributes": "",
        "significant_changes_only": "0"}, timeout=40)
    return res[0] if res else []


async def ws(command: str, **fields: Any) -> Any:
    """One read over the WebSocket."""
    if command not in READ_COMMANDS:
        raise HAError(f"{command} isn't on the read-only list")
    if fake:
        return fake("ws", command, fields)
    return await _ws({"type": command, **fields})


async def ask(domain: str, service: str, entity_id: str, data: dict[str, Any] | None = None) -> Any:
    """A service that only returns information (weather forecast, list items)."""
    if (domain, service) not in READ_SERVICES:
        raise HAError(f"{domain}.{service} isn't on the read-only list")
    if fake:
        return fake("ask", domain, service, entity_id, data or {})
    res = await _ws({"type": "call_service", "domain": domain, "service": service, "service_data": data or {},
                     "target": {"entity_id": entity_id}, "return_response": True})
    return (res.get("response") or {}).get(entity_id) or {}


async def _ws(message: dict[str, Any]) -> Any:
    try:
        async with asyncio.timeout(25):
            async with websockets.connect(WS, max_size=64 * 1024 * 1024) as sock:
                await sock.recv()
                await sock.send(json.dumps({"type": "auth", "access_token": TOKEN}))
                if json.loads(await sock.recv()).get("type") != "auth_ok":
                    raise HAError("Home Assistant refused the connection")
                await sock.send(json.dumps({"id": 1, **message}))
                while True:
                    m = json.loads(await sock.recv())
                    if m.get("id") == 1 and m.get("type") == "result":
                        if not m.get("success"):
                            raise HAError(str((m.get("error") or {}).get("message") or "Home Assistant said no")[:200])
                        return m.get("result")
    except (OSError, TimeoutError, websockets.WebSocketException) as e:
        raise HAError(f"Home Assistant didn't answer ({type(e).__name__})") from e


async def heating(path: str) -> Any:
    """Read the heating app."""
    if fake:
        return fake("heating", path)
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(f"{HEATING}/api/{path}")
            r.raise_for_status()
            return r.json()
    except httpx.HTTPError as e:
        raise HAError(f"The heating app didn't answer ({type(e).__name__})") from e


async def cached(key: str, seconds: float, get: Callable[[], Any]) -> Any:
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < seconds:
        return hit[1]
    val = await get()
    _cache[key] = (time.time(), val)
    return val


async def registry() -> dict[str, dict[str, Any]]:
    """Every entity with its area, device and platform."""
    async def load() -> dict[str, dict[str, Any]]:
        ents, devs, areas = await asyncio.gather(ws("config/entity_registry/list"), ws("config/device_registry/list"),
                                                 ws("config/area_registry/list"))
        names = {a["area_id"]: a["name"] for a in areas}
        dev = {d["id"]: d for d in devs}
        out = {}
        for e in ents:
            d = dev.get(e.get("device_id")) or {}
            out[e["entity_id"]] = {
                "area": names.get(e.get("area_id") or d.get("area_id")) or "",
                "device": d.get("name_by_user") or d.get("name") or "", "device_id": e.get("device_id") or "", "platform": e.get("platform") or "",
                "extra": bool(e.get("entity_category") or e.get("hidden_by")), "unique_id": e.get("unique_id")}
        return out
    return await cached("registry", 300, load)
