"""Talking to Home Assistant from inside the add-on.

Inside Home Assistant the Supervisor gives the add-on a token and a proxy at
http://supervisor/core/api, so no user credentials are needed. Outside it
(local testing), set CELLAR_HA_MOCK=1 and calls are logged instead of sent.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx

log = logging.getLogger("cellar.ha")

TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
BASE = os.environ.get("CELLAR_HA_BASE", "http://supervisor/core/api")
MOCK = os.environ.get("CELLAR_HA_MOCK") == "1" or not TOKEN

# Calls made in mock mode, newest last, so tests can check them.
mock_calls: list[dict[str, Any]] = []


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}


async def call_service(domain: str, service: str, data: dict[str, Any],
                       return_response: bool = False, timeout: float = 20) -> Any:
    if MOCK:
        mock_calls.append({"domain": domain, "service": service, "data": data})
        log.info("MOCK service %s.%s %s", domain, service, json.dumps(data))
        if domain == "ai_task":
            return {"service_response": {"data": _mock_wine()}}
        return []
    url = f"{BASE}/services/{domain}/{service}"
    if return_response:
        url += "?return_response"
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(url, headers=_headers(), json=data)
        r.raise_for_status()
        return r.json() if r.content else None


async def render_template(template: str) -> str:
    if MOCK:
        return "[]"
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(f"{BASE}/template", headers=_headers(), json={"template": template})
        r.raise_for_status()
        return r.text


async def fully_devices() -> list[dict[str, str]]:
    """Fully Kiosk tablets Home Assistant knows about: device id and name."""
    if MOCK:
        return [{"device_id": "mock-fully-1", "name": "Dullatur's Tab A9+"}]
    tpl = (
        "{% set ns = namespace(out=[]) %}"
        "{% for d in integration_entities('fully_kiosk') | map('device_id') | unique | list %}"
        "{% if d %}{% set ns.out = ns.out + [{'device_id': d, 'name': device_attr(d, 'name_by_user') or device_attr(d, 'name')}] %}{% endif %}"
        "{% endfor %}{{ ns.out | tojson }}"
    )
    try:
        return json.loads(await render_template(tpl))
    except Exception as e:  # noqa: BLE001
        log.warning("Could not list Fully Kiosk devices: %s", e)
        return []


async def fully_entity(device_id: str, suffix: str, domain: str) -> str | None:
    """Find an entity of a Fully Kiosk device, e.g. the screen switch or battery sensor."""
    if MOCK:
        return f"{domain}.mock_{suffix}"
    tpl = (
        "{{ device_entities('%s') | select('match', '%s\\.') | select('search', '%s') | first | default('') }}"
        % (device_id, domain, suffix)
    )
    try:
        e = (await render_template(tpl)).strip()
        return e or None
    except Exception:  # noqa: BLE001
        return None


async def state(entity_id: str) -> dict[str, Any] | None:
    if MOCK:
        return {"entity_id": entity_id, "state": "87"}
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{BASE}/states/{entity_id}", headers=_headers())
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()


async def notify(service: str, message: str, title: str = "Cellar") -> None:
    """`service` is a notify service such as notify.mobile_app_my_phone; empty = no alerts."""
    if not service or "." not in service:
        return
    domain, name = service.split(".", 1)
    try:
        await call_service(domain, name, {"title": title, "message": message})
    except Exception as e:  # noqa: BLE001
        log.warning("Notify failed: %s", e)


WINE_STRUCTURE = {
    "producer": {"description": "Producer or winery", "selector": {"text": {}}},
    "name": {"description": "Wine name or cuvée, without producer or vintage", "selector": {"text": {}}},
    "vintage": {"description": "Vintage year, or NV", "selector": {"text": {}}},
    "colour": {"description": "One of: red, white, rosé, sparkling, sweet, fortified", "selector": {"text": {}}},
    "country": {"description": "Country", "selector": {"text": {}}},
    "region": {"description": "Region and appellation", "selector": {"text": {}}},
    "grapes": {"description": "Grape varieties, comma separated", "selector": {"text": {}}},
    "abv": {"description": "Alcohol by volume, e.g. 13.5%", "selector": {"text": {}}},
    "tasting_notes": {"description": "Two or three sentences of tasting notes", "selector": {"text": {}}},
    "food_pairing": {"description": "A short list of food that suits it", "selector": {"text": {}}},
    "drink_from": {"description": "Year the drinking window opens", "selector": {"text": {}}},
    "drink_to": {"description": "Year the drinking window closes", "selector": {"text": {}}},
    "confidence": {"description": "high, medium or low: how sure you are of the identification", "selector": {"text": {}}},
}

WINE_INSTRUCTIONS = (
    "Identify the wine in the attached photo of its label. Read the producer, wine name, "
    "vintage, region and anything else printed. Fill in grapes, typical tasting notes, food "
    "pairing and a drinking window from your knowledge of this wine, producer and vintage. "
    "Use British English. If something isn't on the label and you can't be reasonably sure "
    "of it, return an empty string for that field: never write placeholders such as "
    "'unknown' or 'not visible'. Confidence must be exactly one word: high, medium or low."
)


async def identify_wine(media_content_id: str, ai_task_entity: str, barcode: str = "") -> dict[str, Any]:
    instructions = WINE_INSTRUCTIONS
    if barcode:
        instructions += f" The bottle's barcode is {barcode}."
    resp = await call_service(
        "ai_task", "generate_data",
        {
            "task_name": "Identify wine label",
            "entity_id": ai_task_entity,
            "instructions": instructions,
            "structure": WINE_STRUCTURE,
            "attachments": [{"media_content_id": media_content_id, "media_content_type": "image/jpeg"}],
        },
        return_response=True, timeout=90,
    )
    data = (resp or {}).get("service_response", {}).get("data") or {}
    out = {}
    for k, v in data.items():
        v = "" if v is None else str(v).strip()
        if k != "confidence" and _is_placeholder(v):
            v = ""
        out[k] = v
    conf = out.get("confidence", "").lower()
    out["confidence"] = next((w for w in ("high", "medium", "low") if conf.startswith(w)), "medium" if conf else "")
    return out


_PLACEHOLDERS = ("unknown", "not visible", "not shown", "not stated", "n/a", "none", "unclear",
                 "not specified", "not legible", "cannot", "can't")


def _is_placeholder(v: str) -> bool:
    low = v.lower()
    return any(low.startswith(p) or f"({p}" in low for p in _PLACEHOLDERS)


def _mock_wine() -> dict[str, str]:
    return {
        "producer": "Château Musar", "name": "Château Musar", "vintage": "2016",
        "colour": "red", "country": "Lebanon", "region": "Bekaa Valley",
        "grapes": "Cabernet Sauvignon, Cinsault, Carignan", "abv": "14%",
        "tasting_notes": "Dried cherry, fig and cedar with a savoury, spiced finish.",
        "food_pairing": "Lamb, aubergine, aged cheese", "drink_from": "2024",
        "drink_to": "2040", "confidence": "high",
    }
