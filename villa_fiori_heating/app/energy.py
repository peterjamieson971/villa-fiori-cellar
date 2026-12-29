"""Is it saving gas? Daily gas use against outside temperature, and how long the boiler was asked for heat.

Gas comes from a cumulative kWh meter in Home Assistant (found automatically, or set as gas_entity).
Outside temperature comes from the first weather entity. Boiler time comes from the boiler's hvac_action.
Heating degree days use a 15.5° base: a 5° day is 10.5 degree days, so kWh per degree day lets days
of different weather be compared fairly.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Any

from . import db, ha

BASE_TEMP = 15.5
_cache: dict[str, Any] = {"at": 0.0, "key": None, "data": None}


def _f(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _ts(item: dict[str, Any]) -> float:
    t = item.get("last_updated") or item.get("last_changed")
    return datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()


def find_gas_entity(states: list[dict[str, Any]]) -> str | None:
    set_ = db.get("gas_entity")
    if set_:
        return set_
    best = None
    for st in states:
        a = st.get("attributes", {})
        eid = st["entity_id"]
        if not eid.startswith("sensor.") or "gas" not in eid:
            continue
        if a.get("unit_of_measurement") != "kWh" or a.get("state_class") != "total_increasing":
            continue
        if best is None or "current_total_consumption" in eid:
            best = eid
    return best


def find_weather(states: list[dict[str, Any]]) -> str | None:
    for st in states:
        if st["entity_id"].startswith("weather.") and _f(st.get("attributes", {}).get("temperature")) is not None:
            return st["entity_id"]
    return None


def _day_bounds(days: int) -> list[tuple[datetime, datetime]]:
    today = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for i in range(days - 1, -1, -1):
        start = today - timedelta(days=i)
        out.append((start, start + timedelta(days=1)))
    return out


def _value_at(series: list[tuple[float, float]], t: float) -> float | None:
    """Last value at or before t (or the first one after, if none before)."""
    before = [v for ts, v in series if ts <= t]
    if before:
        return before[-1]
    return series[0][1] if series else None


def _time_weighted(series: list[tuple[float, Any]], start: float, end: float, fn) -> float:
    """Seconds in [start, end) for which fn(value) is true, or the time-weighted sum of fn(value)."""
    total = 0.0
    for i, (ts, v) in enumerate(series):
        nxt = series[i + 1][0] if i + 1 < len(series) else time.time()
        a, b = max(ts, start), min(nxt, end)
        if b > a:
            total += (b - a) * fn(v)
    return total


async def summary(days: int = 14) -> dict[str, Any]:
    days = max(2, min(31, days))
    key = days
    if _cache["data"] is not None and _cache["key"] == key and time.time() - _cache["at"] < 600:
        return _cache["data"]
    states = await ha.states()
    gas_id = find_gas_entity(states)
    weather_id = find_weather(states)
    boiler_id = db.get("boiler")
    bounds = _day_bounds(days)
    start_iso = (bounds[0][0] - timedelta(hours=6)).isoformat()
    end_iso = datetime.now().astimezone().isoformat()

    gas: list[tuple[float, float]] = []
    if gas_id:
        for series in await ha.history([gas_id], start_iso, end_iso, attributes=False):
            for it in series:
                v = _f(it.get("state"))
                if v is not None:
                    gas.append((_ts(it), v))
    outside: list[tuple[float, float]] = []
    boiler: list[tuple[float, bool]] = []
    ids = [i for i in (weather_id, boiler_id) if i]
    if ids:
        for series in await ha.history(ids, start_iso, end_iso, attributes=True):
            for it in series:
                eid = it.get("entity_id") or (series[0].get("entity_id") if series else None)
                a = it.get("attributes") or {}
                if eid == weather_id:
                    t = _f(a.get("temperature"))
                    if t is not None:
                        outside.append((_ts(it), t))
                elif eid == boiler_id:
                    boiler.append((_ts(it), a.get("hvac_action") == "heating"))
    gas.sort(); outside.sort(); boiler.sort()

    rows = []
    now = time.time()
    for start, end in bounds:
        s, e = start.timestamp(), min(end.timestamp(), now)
        has_gas = bool(gas) and gas[0][0] <= s + 3600      # no reading before the day began: the meter wasn't there yet
        g0, g1 = (_value_at(gas, s), _value_at(gas, e)) if has_gas else (None, None)
        kwh = round(g1 - g0, 1) if g0 is not None and g1 is not None and g1 >= g0 else None
        span = _time_weighted(outside, s, e, lambda v: 1)
        mean = round(_time_weighted(outside, s, e, lambda v: v) / span, 1) if span > 600 else None
        hdd = round(max(0.0, BASE_TEMP - mean) * (e - s) / 86400, 1) if mean is not None else None
        on_s = _time_weighted(boiler, s, e, lambda v: 1 if v else 0) if boiler and boiler[0][0] <= s + 3600 else None
        rows.append({
            "date": start.strftime("%Y-%m-%d"), "label": start.strftime("%a %d %b"),
            "partial": e < end.timestamp(), "gas_kwh": kwh, "outside": mean, "hdd": hdd,
            "boiler_h": round(on_s / 3600, 1) if on_s is not None else None,
            "kwh_per_hdd": round(kwh / hdd, 1) if kwh and hdd and hdd >= 1 else None,
        })
    data = {"days": rows, "gas_entity": gas_id, "weather_entity": weather_id, "boiler_entity": boiler_id,
            "base_temp": BASE_TEMP, "today": rows[-1] if rows else None}
    _cache.update(at=time.time(), key=key, data=data)
    return data
