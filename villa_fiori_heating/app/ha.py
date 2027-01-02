"""Talking to Home Assistant from inside the add-on.

The Supervisor gives the add-on a token and a proxy at http://supervisor/core/api.
Outside Home Assistant (local testing) set HEATING_HA_MOCK=1: states come from
`mock_states` and service calls are recorded in `mock_calls` instead of being sent.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any

import httpx

log = logging.getLogger("heating.ha")

TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
BASE = os.environ.get("HEATING_HA_BASE", "http://supervisor/core/api")
MOCK = os.environ.get("HEATING_HA_MOCK") == "1" or not TOKEN

mock_states: dict[str, dict[str, Any]] = {}
mock_calls: list[dict[str, Any]] = []
mock_response: Any = None    # tests: a function (domain, service, data) -> service response


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}


def _now_iso(age_s: float = 0) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - age_s))


def mock_set(entity_id: str, state: Any, age_s: float = 0, **attributes: Any) -> None:
    mock_states[entity_id] = {"entity_id": entity_id, "state": str(state), "attributes": attributes,
                              "last_updated": _now_iso(age_s), "last_changed": _now_iso(age_s),
                              "last_reported": _now_iso(age_s)}


async def states() -> list[dict[str, Any]]:
    if MOCK:
        return list(mock_states.values())
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(f"{BASE}/states", headers=_headers())
        r.raise_for_status()
        return r.json()


async def state(entity_id: str) -> dict[str, Any] | None:
    if MOCK:
        return mock_states.get(entity_id)
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(f"{BASE}/states/{entity_id}", headers=_headers())
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()


async def call_service(domain: str, service: str, data: dict[str, Any]) -> None:
    if MOCK:
        mock_calls.append({"domain": domain, "service": service, "data": data})
        log.info("MOCK %s.%s %s", domain, service, data)
        # Keep the fake Hive roughly in step so the controller sees its own changes.
        ents = data.get("entity_id")
        for ent in (ents if isinstance(ents, list) else [ents]):
            st = mock_states.get(ent) if isinstance(ent, str) else None
            if not st:
                continue
            a = st["attributes"]
            if service == "boost_heating_on":
                a["preset_mode"] = "boost"
                a["temperature"] = data.get("temperature")
            elif service == "boost_heating_off":
                a["preset_mode"] = "none"
            elif service == "set_hvac_mode":
                st["state"] = data["hvac_mode"]
            elif service == "set_temperature":
                a["temperature"] = data["temperature"]
            elif domain == "number" and service == "set_value":
                st["state"] = str(data["value"])
            elif domain in ("switch", "input_boolean") and service in ("turn_on", "turn_off"):
                st["state"] = "on" if service == "turn_on" else "off"
        return
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(f"{BASE}/services/{domain}/{service}", headers=_headers(), json=data)
        r.raise_for_status()


async def history(entity_ids: list[str], start_iso: str, end_iso: str, attributes: bool = True) -> list[list[dict[str, Any]]]:
    """State history from the recorder, one list per entity. Empty when testing."""
    if MOCK:
        return []
    params = {"filter_entity_id": ",".join(entity_ids), "end_time": end_iso, "significant_changes_only": "0"}
    if not attributes:
        params["minimal_response"] = ""
        params["no_attributes"] = ""
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.get(f"{BASE}/history/period/{start_iso}", headers=_headers(), params=params)
        r.raise_for_status()
        return r.json()


async def call_service_response(domain: str, service: str, data: dict[str, Any], timeout: float = 180) -> Any:
    """Call a service that returns data (e.g. ai_task.generate_data) and return its response."""
    if MOCK:
        mock_calls.append({"domain": domain, "service": service, "data": data})
        return mock_response(domain, service, data) if mock_response else None
    async with httpx.AsyncClient(timeout=timeout) as c:
        r = await c.post(f"{BASE}/services/{domain}/{service}?return_response", headers=_headers(), json=data)
        r.raise_for_status()
        body = r.json()
        return body.get("service_response") if isinstance(body, dict) else body
