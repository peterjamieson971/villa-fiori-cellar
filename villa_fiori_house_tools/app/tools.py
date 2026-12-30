"""The tools that look things up. None of these change anything (see actions.py for the ones that do)."""
from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from . import ha, privacy

ROOM_NAMES = {"living room": "Majlis", "lounge": "Majlis", "snug room": "Snug", "sunroom": "Snug", "comms rom": "Comms room",
              "bedroom": "Primary suite", "guest room": "Guest room 1", "stagger inn": "Stagger Inn", "bar": "Stagger Inn"}
SAME = {"tv": ["television"], "heating": ["radiator", "climate", "thermostat"], "valve": ["radiator"], "blind": ["cover"],
        "roof": ["cover", "velux"], "window": ["cover", "velux"], "light": ["lights", "lamp", "spots"], "lamp": ["light"],
        "speaker": ["media_player", "sonos"], "music": ["media_player", "sonos"], "door": ["cover", "gd"],
        "garage": ["gd"], "alarm": ["perimeter"], "washer": ["washing", "beast"], "majlis": ["living_room", "living"],
        "snug": ["sunroom"], "bar": ["stagger"], "office": ["peter"], "battery": ["batteries"], "gas": ["octopus"]}
MAIN = {"light": 6, "climate": 6, "cover": 6, "media_player": 5, "switch": 3, "input_boolean": 3, "input_select": 3,
        "binary_sensor": 2, "sensor": 2, "automation": 1, "script": 1, "person": 4, "weather": 4, "todo": 4}


TV_SETS = {"samsungtv", "webostv", "braviatv", "philips_js", "panasonic_viera", "vizio"}   # connections to the TV itself
CASTING = {"music_assistant", "cast", "dlna_dmr", "dlna_dms", "soundtouch", "webostv", "androidtv", "androidtv_remote", "apple_tv"}


class ToolError(Exception):
    """Something to tell the assistant in plain words."""


# ------------------------------------------------------------------ helpers
async def _tz() -> ZoneInfo:
    try:
        return ZoneInfo((await ha.config()).get("time_zone") or "Europe/London")
    except Exception:  # noqa: BLE001
        return ZoneInfo("Europe/London")


def _parse(ts: Any) -> datetime | None:
    if ts in (None, "", "unknown", "unavailable"):
        return None
    try:
        if isinstance(ts, (int, float)):
            return datetime.fromtimestamp(ts, timezone.utc)
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _when(ts: Any, tz: ZoneInfo) -> str:
    d = _parse(ts)
    if not d:
        return "unknown time"
    d, now = d.astimezone(tz), datetime.now(tz)
    days = (now.date() - d.date()).days
    day = {0: "", 1: "yesterday ", -1: "tomorrow "}.get(days)
    return (d.strftime("%a %-d %b ") if day is None else day) + d.strftime("%H:%M")


def _num(v: Any) -> float | None:
    try:
        f = float(v)
        return f if f == f and abs(f) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _name(s: dict[str, Any]) -> str:
    return str((s.get("attributes") or {}).get("friendly_name") or s["entity_id"])


def _room(area: str) -> str:
    return ROOM_NAMES.get(area.strip().lower(), area)


def _value(s: dict[str, Any]) -> str:
    a = s.get("attributes") or {}
    st, domain = str(s.get("state")), s["entity_id"].split(".", 1)[0]
    if domain == "climate" and st not in ("unavailable", "unknown"):
        return (f"{a.get('current_temperature')}°, set to {a.get('temperature')}°, "
                f"{'heating' if a.get('hvac_action') == 'heating' else 'not heating'}" + (" (off)" if st == "off" else ""))
    if domain == "light" and st == "on" and a.get("brightness") is not None:
        return f"on at {round(a['brightness'] / 2.55)}%"
    if domain == "cover" and a.get("current_position") is not None:
        return f"{st} ({a['current_position']}% open)"
    if domain == "media_player" and st in ("playing", "paused", "on"):
        what = a.get("media_title") or a.get("source") or a.get("app_name")
        by = f" by {a['media_artist']}" if a.get("media_artist") and a.get("media_title") else ""
        return st + (f": {what}{by}" if what else "")
    if a.get("device_class") == "timestamp":
        return st
    unit = a.get("unit_of_measurement")
    return f"{st}{'' if unit in ('%', '°C') else ' '}{unit}" if unit else st


async def _load() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    states, reg = await asyncio.gather(ha.states(), ha.registry())
    guests = privacy.guests_in(states)
    return [s for s in states if privacy.visible(s, reg.get(s["entity_id"], {}).get("area", ""), guests)], reg


def _words(q: str) -> list[str]:
    drop = {"the", "a", "an", "in", "on", "of", "is", "are", "my", "our", "to", "and", "room", "s"}
    return [w for w in re.findall(r"[a-z0-9]+", q.lower().replace("'s", "")) if w not in drop]


def _score(words: list[str], s: dict[str, Any], r: dict[str, Any]) -> float:
    eid = s["entity_id"]
    name = _name(s).lower()
    hay = f"{name} {eid.replace('_', ' ').replace('.', ' ')} {r.get('area', '').lower()} {_room(r.get('area', '')).lower()}"
    where = f"{r.get('device', '').lower()} {(s.get('attributes') or {}).get('device_class') or ''}"
    total = 0.0
    for w in words:
        alts = [w, w.rstrip("s")] + SAME.get(w.rstrip("s"), [])
        if re.search(rf"\b{re.escape(w)}\b", hay):
            total += 3
        elif any(x and x in hay.replace(" ", "_") + " " + hay for x in alts):
            total += 2
        elif any(x and x in where for x in alts):
            total += 1.2
        else:
            total -= 2.2
    if total <= 0:
        return 0
    total += MAIN.get(eid.split(".", 1)[0], 0) * 0.15
    if r.get("extra"):
        total -= 1.2
    if s.get("state") in ("unavailable", "unknown"):
        total -= 1.5
    return total


def _best(query: str, states: list[dict[str, Any]], reg: dict[str, dict[str, Any]], kind: str = "", n: int = 12) -> list[dict[str, Any]]:
    kind = kind.strip().lower().rstrip(".")
    pool = [s for s in states if not kind or s["entity_id"].split(".", 1)[0] == kind]
    exact = [s for s in pool if s["entity_id"] == query.strip()]
    if exact:
        return exact
    words = _words(query)
    if not words:
        return pool[:n] if kind else []
    ranked = sorted(((_score(words, s, reg.get(s["entity_id"], {})), s["entity_id"], s) for s in pool), key=lambda x: (-x[0], x[1]))
    top = ranked[0][0] if ranked else 0
    return [s for sc, _, s in ranked[:n] if sc > 0 and sc >= top * 0.45]


async def _one(thing: str) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    if privacy.is_secret(thing):
        raise ToolError("That holds a password, PIN or key, so it can't be shown.")
    states, reg = await _load()
    hits = _best(thing, states, reg, n=5)
    if not hits:
        raise ToolError(f"Nothing in Home Assistant matches '{thing}'. Try find_things with other words.")
    return hits[0], hits[1:], reg


def _line(s: dict[str, Any], reg: dict[str, dict[str, Any]], tz: ZoneInfo, since: bool = True) -> str:
    area = _room(reg.get(s["entity_id"], {}).get("area", ""))
    t = f", since {_when(s.get('last_changed'), tz)}" if since else ""
    note = ""
    if s["entity_id"].startswith("media_player."):
        platform = reg.get(s["entity_id"], {}).get("platform")
        note = {"mhub": "; this is an HDMI matrix output, not the TV, and says nothing about whether the TV is on",
                "music_assistant": "; a music-app copy, not the device's own state", "cast": "; the casting link, not the device's own state",
                "smartthings": "; a cloud copy"}.get(platform or "", "; the TV itself" if platform in TV_SETS else "")
    return f"- {_name(s)}{f' [{area}]' if area else ''}: {_value(s)}{t}{note} ({s['entity_id']})"


# ------------------------------------------------------------------ tools
async def house_status() -> str:
    """The whole house at a glance."""
    tz = await _tz()
    states, reg = await _load()
    by = {s["entity_id"]: s for s in states}
    guests = privacy.guests_in(states)
    out = [f"The time is {datetime.now(tz).strftime('%A %-d %B %Y, %H:%M')}."]
    mode = by.get("input_select.house_mode")
    if mode:
        out.append(f"House mode: {mode['state']} since {_when(mode.get('last_changed'), tz)}.")
    rooms = [_name(s) for s in states if re.match(r"input_boolean\.guest_room_\d_occupied$", s["entity_id"]) and s["state"] == "on"]
    out.append("Guest rooms in use: " + (", ".join(r.replace(" occupied", "") for r in rooms) or "none") + ".")
    bar = by.get("switch.unifi_network_stagger_inn_closed")
    if bar and bar["state"] in ("on", "off"):
        out.append(f"The Stagger Inn is {'closed' if bar['state'] == 'on' else 'open'}.")
    try:
        house = await ha.heating("house")
        lights, media, covers = [], [], []
        for f in house.get("floors", []):
            for r in f.get("rooms", []):
                lights += [f"{r['name']} {d['name']}" for d in r.get("lights", []) if d.get("state") == "on"]
                if not (guests and privacy.is_guest_space(r["name"])):
                    media += [f"{r['name']} {d['name']} ({d['state']}{': ' + d['title'] if d.get('title') else ''})"
                              for d in r.get("media", []) if d.get("state") in ("on", "playing")
                              and not re.search(r"\btv\b", str(d.get("name")), re.I)]
                covers += [f"{r['name']} {d['name']} ({d['state']})" for d in r.get("covers", []) if d.get("state") not in ("closed", "missing", None)]
        out += ["Lights and lamps on: " + (", ".join(lights) or "none") + ".",
                "TVs on: " + (", ".join(_tvs(states, reg, tz)) or "none") + ".",
                "Music playing: " + (", ".join(media) or "none") + ".",
                "Roof windows, blinds or garage doors not closed: " + (", ".join(covers) or "none") + "."]
        temps = [f"{r['name']} {r['temp']}°" for f in house.get("floors", []) for r in f.get("rooms", [])
                 if r.get("heat") and r.get("temp") is not None]
        out.append("Temperatures: " + ", ".join(temps) + f". Outside {house.get('outside')}°.")
        out.append(("The boiler is on" if house.get("firing") else "The boiler is off")
                   + (f"; rooms wanting heat: {', '.join(house.get('rooms_wanting') or [])}." if house.get("rooms_wanting") else "."))
    except ha.HAError as e:
        on = [_name(s) for s in states if s["entity_id"].startswith("light.") and s["state"] == "on"]
        out += [f"(The heating app isn't answering, so this is a shorter summary: {e}.)", "Lights on: " + (", ".join(on) or "none") + "."]
    people = [s for s in states if s["entity_id"].startswith("person.")]
    if people:
        out.append("Phones say: " + ", ".join(f"{_name(s)} {s['state'].replace('_', ' ')}" for s in people)
                   + ". This tracking isn't reliable, so don't state it as fact.")
    low = _low(states)
    if low:
        out.append("Low batteries: " + ", ".join(low[:8]) + ".")
    return "\n".join(out)


def _tvs(states: list[dict[str, Any]], reg: dict[str, dict[str, Any]], tz: ZoneInfo) -> list[str]:
    """TVs that are on, asked from the TVs themselves (never the HDMI matrix or casting copies)."""
    out = []
    for s in states:
        r = reg.get(s["entity_id"], {})
        if s["entity_id"].startswith("media_player.") and r.get("platform") in TV_SETS and s["state"] in ("on", "playing", "paused", "idle"):
            src = (s.get("attributes") or {}).get("source")
            out.append(f"{r.get('device') or _name(s)} (since {_when(s.get('last_changed'), tz)}{', on ' + str(src) if src else ''})")
    return out


def _low(states: list[dict[str, Any]]) -> list[str]:
    out = []
    for s in states:
        a = s.get("attributes") or {}
        v = _num(s.get("state"))
        if a.get("device_class") == "battery" and s["entity_id"].startswith("sensor.") and v is not None and v <= 15:
            out.append(f"{_name(s)} {v:g}%")
        elif a.get("device_class") == "battery" and s["entity_id"].startswith("binary_sensor.") and s["state"] == "on":
            out.append(_name(s))
    return out


async def find_things(query: str, kind: str = "") -> str:
    """Find devices, sensors, scripts or automations."""
    if privacy.is_secret(query.replace(" ", "_")):
        raise ToolError("Passwords, PINs and keys can't be shown.")
    tz = await _tz()
    states, reg = await _load()
    hits = _best(query, states, reg, kind, 15)
    if not hits:
        return f"Nothing matches '{query}'" + (f" of kind '{kind}'" if kind else "") + "."
    return "\n".join(_line(s, reg, tz) for s in hits)


async def details(thing: str) -> str:
    """Everything known about one thing right now."""
    tz = await _tz()
    s, others, reg = await _one(thing)
    r = reg.get(s["entity_id"], {})
    out = [_line(s, reg, tz)[2:], f"Last update {_when(s.get('last_reported') or s.get('last_updated'), tz)}. Comes from {r.get('platform') or 'Home Assistant'}"
           + (f", device '{r['device']}'" if r.get("device") else "") + "."]
    skip = {"friendly_name", "icon", "supported_features", "supported_color_modes", "attribution", "unit_of_measurement"}
    for k, v in privacy.attributes(s.get("attributes") or {}).items():
        if k in skip or v in (None, "", [], {}):
            continue
        text = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
        out.append(f"{k}: {privacy.scrub(text[:220])}{'…' if len(text) > 220 else ''}")
        if len(out) > 34:
            break
    if others:
        out.append("Other close matches: " + ", ".join(f"{_name(o)} ({o['entity_id']})" for o in others))
    return "\n".join(out)


async def history(thing: str, hours: float = 24) -> str:
    """How something changed over time."""
    tz = await _tz()
    hours = max(0.5, min(float(hours), 24 * 14))
    s, _, _ = await _one(thing)
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)
    rows = await ha.history(s["entity_id"], start.isoformat(), end.isoformat())
    pts = [(_parse(r.get("last_changed") or r.get("last_updated")), r.get("state")) for r in rows]
    pts = [(t, v) for t, v in pts if t]
    head = f"{_name(s)} ({s['entity_id']}), last {hours:g} hours. Now: {_value(s)}."
    if not pts:
        return head + " No history is kept for it."
    nums = [(t, _num(v)) for t, v in pts if _num(v) is not None]
    unit = (s.get("attributes") or {}).get("unit_of_measurement") or ""
    if len(nums) >= max(2, len(pts) * 0.6) and not s["entity_id"].startswith(("binary_sensor.", "switch.", "light.")):
        lo, hi = min(nums, key=lambda x: x[1]), max(nums, key=lambda x: x[1])
        out = [head, f"Lowest {lo[1]:g}{unit} at {_when(lo[0].isoformat(), tz)}, highest {hi[1]:g}{unit} at {_when(hi[0].isoformat(), tz)}, "
                     f"started at {nums[0][1]:g}{unit}."]
        step = max(hours / 24, 0.25)
        cur, i, line = start, 0, []
        last = nums[0][1]
        while cur <= end:
            while i < len(nums) and nums[i][0] <= cur:
                last = nums[i][1]
                i += 1
            line.append(f"{cur.astimezone(tz).strftime('%a %H:%M' if hours > 24 else '%H:%M')} {last:g}")
            cur += timedelta(hours=step)
        return "\n".join(out + ["Readings: " + ", ".join(line)])
    changes = []
    for i, (t, v) in enumerate(pts):
        if changes and changes[-1][1] == v:
            continue
        changes.append((t, v))
    total: dict[str, float] = {}
    for i, (t, v) in enumerate(changes):
        nxt = changes[i + 1][0] if i + 1 < len(changes) else end
        total[str(v)] = total.get(str(v), 0) + max(0, (nxt - max(t, start)).total_seconds())
    out = [head, "Time in each state: " + ", ".join(f"{k} {v / 3600:.1f} h" for k, v in sorted(total.items(), key=lambda x: -x[1])[:6]) + "."]
    if len(changes) > 40:
        out.append(f"{len(changes)} changes; the latest 40:")
    out += [f"- {_when(t.isoformat(), tz)}: {v}" for t, v in changes[-40:]]
    return "\n".join(out)


async def why(thing: str, hours: float = 12) -> str:
    """What caused something to change, or whether an automation ran."""
    tz = await _tz()
    hours = max(0.5, min(float(hours), 24 * 7))
    s, others, _ = await _one(thing)
    eid = s["entity_id"]
    end = datetime.now(timezone.utc)
    out = [f"{_name(s)} ({eid}): {_value(s)}, since {_when(s.get('last_changed'), tz)}."]
    if eid.startswith(("automation.", "script.")):
        domain = eid.split(".", 1)[0]
        a = s.get("attributes") or {}
        out.append(f"Last ran {_when(a.get('last_triggered'), tz)}." if a.get("last_triggered") else "It hasn't run since the last restart.")
        item = a.get("id") if domain == "automation" else eid.split(".", 1)[1]
        runs = await ha.ws("trace/list", domain=domain, item_id=str(item)) if item else []
        for r in sorted(runs, key=lambda x: x["timestamp"]["start"], reverse=True)[:8]:
            result = {"finished": "ran to the end", "failed_conditions": "was triggered, but its conditions weren't met",
                      "aborted": "was stopped", "error": "failed with an error", "failed_single": "was skipped because it was already running"}
            out.append(f"- {_when(r['timestamp']['start'], tz)}: {result.get(r.get('script_execution'), r.get('script_execution') or r.get('state'))}"
                       + (f"; triggered by {r['trigger']}" if r.get("trigger") else "")
                       + (f"; error: {privacy.scrub(str(r['error']))[:200]}" if r.get("error") else ""))
        if not runs:
            out.append("No recent runs are recorded.")
        return "\n".join(out)
    events = await ha.ws("logbook/get_events", start_time=(end - timedelta(hours=hours)).isoformat(), end_time=end.isoformat(),
                         entity_ids=[eid])
    for e in events[-25:]:
        cause = e.get("context_name") or e.get("context_entity_id_name")
        if e.get("context_event_type") == "automation_triggered" or str(e.get("context_entity_id") or "").startswith("automation."):
            cause = f"the automation '{e.get('context_entity_id_name') or cause}'" + (f" ({e['context_source']})" if e.get("context_source") else "")
        elif str(e.get("context_entity_id") or "").startswith("script."):
            cause = f"the script '{e.get('context_entity_id_name') or cause}'"
        elif e.get("context_user_id"):
            cause = "someone using a dashboard, the app or an assistant"
        elif e.get("context_service"):
            cause = f"the action {e.get('context_domain')}.{e['context_service']}"
        out.append(f"- {_when(e.get('when'), tz)}: {e.get('state') or e.get('message')}, " + (f"because of {cause}" if cause else
                   "with no cause recorded (the device itself, its own app or a wall switch)"))
    if not events:
        out.append(f"It hasn't changed in the last {hours:g} hours." if (end - (_parse(s.get("last_changed")) or end)) > timedelta(hours=hours)
                   else "Home Assistant keeps no log for it. Try history.")
    if others and len(events) < 1:
        out.append("Other close matches: " + ", ".join(o["entity_id"] for o in others))
    return "\n".join(out)


async def heating(days_of_gas: int = 0) -> str:
    """The heating: boiler, why, each room, and gas."""
    tz = await _tz()
    st, rads, events = await asyncio.gather(ha.heating("state"), ha.heating("radiators"), ha.heating("events"))
    b = st.get("boiler") or {}
    out = [f"Boiler: {'on' if b.get('firing') else 'off'}. {st.get('reason') or ''}".strip()]
    if st.get("note"):
        out.append(str(st["note"]))
    if st.get("override"):
        out.append(f"Override: {json.dumps(st['override'])[:200]}")
    out.append(f"The heating app is in '{st.get('mode')}' mode. Smaller rooms turn the boiler on when {st.get('min_minor_rooms')} are cold, "
               f"or one falls below {st.get('minor_floor')}° by day or {st.get('minor_floor_night')}° at night.")
    rows: list[dict[str, Any]] = []

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            if x.get("slug") and "has_valve" in x:
                rows.append(x)
            else:
                for v in x.values():
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(rads)
    for r in rows:
        bits = [f"{r.get('temp')}°, set to {r.get('target')}°"]
        if r.get("off"):
            bits.append("heating switched off for this room")
        elif r.get("manual"):
            bits.append("held by hand")
        elif r.get("override"):
            bits.append(f"changed by hand; plan is {r.get('plan')}°")
        if r.get("occupied") is False:
            bits.append("not in use")
        bits.append("wants heat" if r.get("wants_heat") else "warm enough")
        if r.get("valve_ok") is False:
            bits.append("valve not answering")
        if r.get("thermostat_fresh") is False:
            bits.append("thermometer hasn't reported lately")
        if r.get("low_battery"):
            bits.append("low battery")
        out.append(f"- {r.get('name')} ({'main room' if r.get('kind') == 'main' else 'smaller room'}): " + ", ".join(bits))
    ev = events.get("events", events) if isinstance(events, dict) else events
    if ev:
        out.append("Lately: " + "; ".join(f"{_when(e.get('ts'), tz)} {e.get('message')}" for e in ev[:8]) + ".")
    en = await ha.heating("energy")
    t = en.get("today") or {}
    if t.get("gas_kwh") is not None:
        out.append(f"Gas today so far: {t['gas_kwh']:g} kWh, boiler on {t.get('boiler_h')} h, average outside {t.get('outside')}°.")
    n = max(0, min(int(days_of_gas), 14))
    if n:
        out.append("Gas by day: " + "; ".join(
            f"{d['label']} {d['gas_kwh']:g} kWh (outside {d.get('outside')}°, {d.get('kwh_per_hdd')} kWh per cold degree)"
            for d in en.get("days", [])[-n - 1:] if d.get("gas_kwh") is not None and not d.get("partial")) + ".")
    return "\n".join(out)


async def automations(query: str = "", show: str = "") -> str:
    """List automations and scripts, or show how one works."""
    tz = await _tz()
    states, reg = await _load()
    if show:
        pool = [s for s in states if s["entity_id"].startswith(("automation.", "script."))]
        hits = _best(show, pool, reg, n=4)
        if not hits:
            raise ToolError(f"No automation or script matches '{show}'.")
        s = hits[0]
        domain = s["entity_id"].split(".", 1)[0]
        cfg = (await ha.ws(f"{domain}/config", entity_id=s["entity_id"])).get("config")
        text = json.dumps(privacy.scrub_config(cfg), ensure_ascii=False)
        a = s.get("attributes") or {}
        return (f"{_name(s)} ({s['entity_id']}), {'switched on' if s['state'] == 'on' else s['state']}, last ran "
                f"{_when(a.get('last_triggered'), tz) if a.get('last_triggered') else 'never since restart'}.\n{text[:7000]}"
                + ("… (cut short)" if len(text) > 7000 else "")
                + ("\nOther matches: " + ", ".join(h["entity_id"] for h in hits[1:]) if len(hits) > 1 else ""))
    pool = [s for s in states if s["entity_id"].startswith(("automation.", "script."))]
    hits = _best(query, pool, reg, n=30) if query else [s for s in pool if s["entity_id"].startswith("automation.")]
    lines = []
    for s in sorted(hits, key=lambda x: _name(x)) if not query else hits:
        lt = (s.get("attributes") or {}).get("last_triggered")
        lines.append(f"- {_name(s)}: {'on' if s['state'] == 'on' else s['state']}, last ran {_when(lt, tz) if lt else 'never'}"
                     + (f" ({s['entity_id']})" if query else ""))
    return f"{len(hits)} found.\n" + "\n".join(lines[:110]) if hits else f"No automation or script matches '{query}'."


async def problems() -> str:
    """What looks wrong: things offline, low batteries, errors, repairs and updates."""
    tz = await _tz()
    states, reg = await _load()
    out = []
    alive, dead = {}, {}
    for s in states:                      # one entry per device and connection
        r = reg.get(s["entity_id"], {})
        if r.get("device_id"):
            k = (r["device_id"], r["device"], r["platform"])
            (dead if s["state"] == "unavailable" else alive).setdefault(k, []).append(s)
    gone = {k: v for k, v in dead.items() if k not in alive}
    working = {k[2] for k in alive}
    answering = {k[1].strip().lower() for k in alive}
    down: dict[str, list[tuple[str, Any]]] = {}
    off, real = [], []
    for (_, name, platform), v in gone.items():
        since = max(str(x.get("last_changed")) for x in v)
        if platform not in working:
            down.setdefault(platform, []).append((name, since))
        elif platform in CASTING:
            off.append(name)
        elif name.strip().lower() not in answering:
            real.append(f"{name} (since {_when(since, tz)}, through {platform})")
    for platform, items in sorted(down.items()):
        out.append(f"The whole '{platform}' connection is down since {_when(max(i[1] for i in items), tz)}. It covers: {', '.join(sorted({i[0] for i in items}))}. "
                   "Some of these may still work through another connection, so check before calling the device itself broken.")
    out.append("Single devices not answering: " + (", ".join(sorted(real)[:30]) or "none") + ".")
    if off:
        out.append("Not showing up for casting or music, which usually just means switched off: " + ", ".join(sorted(set(off))[:20]) + ".")
    out.append("Low batteries: " + (", ".join(_low(states)) or "none") + ".")
    ups = [_name(s).replace(" Update", "").replace(" update", "") for s in states if s["entity_id"].startswith("update.") and s["state"] == "on"]
    out.append("Updates waiting: " + (", ".join(ups[:20]) or "none") + ".")
    issues, logs = await asyncio.gather(ha.ws("repairs/list_issues"), ha.ws("system_log/list"))
    live = [i for i in issues.get("issues", []) if not i.get("ignored")]
    out.append("Repairs Home Assistant suggests: " + (", ".join(f"{i['domain']} ({i.get('translation_key') or i['issue_id']})"[:90] for i in live) or "none") + ".")
    errs = sorted((x for x in logs if x.get("level") in ("ERROR", "CRITICAL")), key=lambda x: -x.get("count", 0))[:10]
    out.append("Errors in the log, most frequent first:" if errs else "No errors in the log.")
    for x in errs:
        msgs = x["message"] if isinstance(x.get("message"), list) else [str(x.get("message"))]
        msg = " | ".join(" ".join(str(m).split())[:130] for m in msgs[:3])
        out.append(f"- {x['name'].replace('homeassistant.components.', '')}, {x.get('count', 1)} times, last {_when(x.get('timestamp'), tz)}: "
                   f"{privacy.scrub(msg)[:400]}")
    return "\n".join(out)


async def weather(days: int = 3) -> str:
    """Weather now and the forecast."""
    tz = await _tz()
    w = next((s for s in await ha.states() if s["entity_id"].startswith("weather.")), None)
    if not w:
        raise ToolError("There's no weather service set up.")
    a = w["attributes"]
    out = [f"Now: {w['state']}, {a.get('temperature')}°, humidity {a.get('humidity')}%, wind {a.get('wind_speed')} {a.get('wind_speed_unit') or ''}."]
    daily, hourly = await asyncio.gather(ha.ask("weather", "get_forecasts", w["entity_id"], {"type": "daily"}),
                                         ha.ask("weather", "get_forecasts", w["entity_id"], {"type": "hourly"}))
    for f in daily.get("forecast", [])[:max(1, min(int(days), 7))]:
        d = _parse(f.get("datetime"))
        out.append(f"- {d.astimezone(tz).strftime('%A') if d else '?'}: {f.get('condition')}, high {f.get('temperature')}°, low {f.get('templow')}°, "
                   f"rain {f.get('precipitation')} mm, wind {f.get('wind_speed')}")
    hours = hourly.get("forecast", [])[:12]
    if hours:
        out.append("Next 12 hours: " + ", ".join(f"{_parse(h['datetime']).astimezone(tz).strftime('%H:%M')} {h.get('condition')} {h.get('temperature')}°"
                                                + (f" {h['precipitation']}mm" if h.get("precipitation") else "") for h in hours))
    return "\n".join(out)


async def lists() -> str:
    """The shopping list and any other lists."""
    states = [s for s in await ha.states() if s["entity_id"].startswith("todo.")]
    out = []
    for s in states:
        items = (await ha.ask("todo", "get_items", s["entity_id"], {"status": ["needs_action"]})).get("items", [])
        out.append(f"{_name(s)}: " + (", ".join(i.get("summary", "") for i in items) or "empty") + ".")
    return "\n".join(out) or "There are no lists."


# ------------------------------------------------------------------ what the assistant is told about them
_S = {"type": "string"}
TOOLS: dict[str, dict[str, Any]] = {
    "house_status": {"fn": house_status, "description": "The whole house right now: time, house mode, guest rooms, bar, lights on, TVs that are on, music playing, roof windows and garage doors that aren't closed, temperatures, boiler. Use first for general questions.", "props": {}},
    "find_things": {"fn": find_things, "description": "Find devices, sensors, scripts or automations by everyday words (room, name, type) and see their state now.", "props": {
        "query": {**_S, "description": "Everyday words, e.g. 'snug lights' or 'washing machine'"},
        "kind": {**_S, "description": "Optional type: light, switch, sensor, binary_sensor, climate, cover, media_player, automation, script, person, update"}}, "need": ["query"]},
    "details": {"fn": details, "description": "Everything known about one device or sensor right now.", "props": {
        "thing": {**_S, "description": "Its name or entity id"}}, "need": ["thing"]},
    "history": {"fn": history, "description": "How a device or sensor changed over time: readings for numbers, changes and total time for on/off things. Up to 14 days, though detail may only go back about 10.", "props": {
        "thing": {**_S, "description": "Its name or entity id"}, "hours": {"type": "number", "description": "How far back, default 24"}}, "need": ["thing"]},
    "why": {"fn": why, "description": "What caused something to change (which automation, script or person), or whether an automation ran and what stopped it.", "props": {
        "thing": {**_S, "description": "Its name or entity id, e.g. 'hall standing light' or the automation's name"}, "hours": {"type": "number", "description": "How far back, default 12"}}, "need": ["thing"]},
    "heating": {"fn": heating, "description": "The heating: whether the boiler is on and why, every room's temperature, target and state, recent decisions, and gas used today. Always use this for heating questions.", "props": {
        "days_of_gas": {"type": "integer", "description": "Also list gas for this many past days (0 to 14)"}}},
    "automations": {"fn": automations, "description": "List automations and scripts, or show exactly how one works.", "props": {
        "query": {**_S, "description": "Words to search for; leave out to list all automations"}, "show": {**_S, "description": "Name or entity id of one to show in full"}}},
    "problems": {"fn": problems, "description": "What looks wrong: devices not answering, low batteries, errors, suggested repairs, updates waiting.", "props": {}},
    "weather": {"fn": weather, "description": "Weather now, the next 12 hours and the daily forecast.", "props": {
        "days": {"type": "integer", "description": "Days ahead, 1 to 7, default 3"}}},
    "lists": {"fn": lists, "description": "The shopping list and any other lists.", "props": {}},
}


def about(tool: dict[str, Any]) -> str:
    return tool["description"]() if callable(tool["description"]) else tool["description"]


def describe() -> list[dict[str, Any]]:
    return [{"name": n, "description": about(t),
             "inputSchema": {"type": "object", "properties": t["props"], "required": t.get("need", []), "additionalProperties": False},
             "annotations": {"readOnlyHint": not t.get("changes"), "destructiveHint": False, "openWorldHint": False}}
            for n, t in TOOLS.items()]


async def run(name: str, args: dict[str, Any]) -> tuple[bool, str, int]:
    """Run one tool. Returns (worked, text, milliseconds)."""
    t0 = time.monotonic()
    tool = TOOLS.get(name)
    if not tool:
        return False, f"There's no tool called {name}.", 0
    clean = {k: v for k, v in (args or {}).items() if k in tool["props"] and v not in (None, "")}
    missing = [k for k in tool.get("need", []) if k not in clean]
    try:
        if missing:
            raise ToolError("Missing: " + ", ".join(missing))
        text = await asyncio.wait_for(tool["fn"](**clean), 45)
        ok = True
    except (ToolError, ha.HAError, PermissionError) as e:
        ok, text = False, str(e)
    except TimeoutError:
        ok, text = False, "That took too long."
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        ok, text = False, f"House Tools hit a problem reading that ({type(e).__name__})."
        import logging
        logging.getLogger("tools").exception("%s failed", name)
    return ok, privacy.scrub(text), int((time.monotonic() - t0) * 1000)
