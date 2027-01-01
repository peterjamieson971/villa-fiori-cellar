"""Claude's heating reviews.

A few times a day (and whenever someone taps "Ask Claude now") the app gathers what it knows,
asks Claude through Home Assistant's AI task (ai_task.generate_data), and keeps what comes back:
what Claude noticed, what it decided, suggestions for changes and jobs for Peter.

Claude never changes anything itself. A suggestion only takes effect when someone applies it;
a job is acknowledged, marked done, or dismissed with a reason. Every reason is shown to Claude
at the next review, so it learns what not to raise again.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime
from typing import Any

from . import db, energy, ha

log = logging.getLogger("heating.review")

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, trigger TEXT NOT NULL, question TEXT,
    headline TEXT, thinking TEXT, decision TEXT, answer TEXT, looked_at TEXT, ok INTEGER NOT NULL DEFAULT 1, error TEXT, ms INTEGER
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, review_id INTEGER, kind TEXT NOT NULL,
    title TEXT NOT NULL, why TEXT, change TEXT, priority TEXT, status TEXT NOT NULL DEFAULT 'open',
    reason TEXT, resolved_ts REAL
);
"""

OPEN = ("open", "acknowledged")

# What a suggestion may change, and the allowed range. Anything else stays a plain suggestion.
NUM_KEYS = {
    "main_day": (14, 23), "main_night": (12, 21), "other_day": (14, 22), "other_night": (12, 20),
    "guest_empty": (10, 20), "room_off_temp": (10, 20), "minor_floor": (0, 18), "minor_floor_night": (0, 18),
    "min_minor_rooms": (1, 4),
}
TIME_KEYS = ("day_from", "night_from")
LABELS = {"main_day": "Main rooms by day", "main_night": "Main rooms at night", "other_day": "Other rooms by day",
          "other_night": "Other rooms at night", "guest_empty": "Empty guest rooms", "room_off_temp": "Rooms with heating off",
          "minor_floor": "Day frost floor for smaller rooms", "minor_floor_night": "Night frost floor for smaller rooms",
          "min_minor_rooms": "Smaller rooms needed to fire the boiler", "day_from": "Day starts", "night_from": "Night starts"}
ROOM_SETTINGS = {"off": (True, False), "kind": ("main", "minor", "floor"), "profile": ("main", "standard", "guest", "primary"), "manual": (False,)}

_running = False


def init() -> None:
    with db.tx() as c:
        c.executescript(SCHEMA)


# ---------------------------------------------------------------------------- storage
def _row(r) -> dict[str, Any]:
    d = dict(r)
    for k in ("thinking", "change", "looked_at"):
        if k in d and d[k]:
            try:
                d[k] = json.loads(d[k])
            except ValueError:
                pass
    return d


def reviews(limit: int = 20) -> list[dict[str, Any]]:
    with db._lock:
        return [_row(r) for r in db.conn().execute("SELECT * FROM reviews ORDER BY id DESC LIMIT ?", (limit,))]


def items(statuses: tuple[str, ...] | None = None, limit: int = 100) -> list[dict[str, Any]]:
    with db._lock:
        if statuses:
            q = f"SELECT * FROM items WHERE status IN ({','.join('?' * len(statuses))}) ORDER BY id DESC LIMIT ?"
            rows = db.conn().execute(q, (*statuses, limit))
        else:
            rows = db.conn().execute("SELECT * FROM items ORDER BY id DESC LIMIT ?", (limit,))
        return [_row(r) for r in rows]


def item(item_id: int) -> dict[str, Any] | None:
    with db._lock:
        r = db.conn().execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    return _row(r) if r else None


def set_status(item_id: int, status: str, reason: str | None = None) -> dict[str, Any]:
    with db.tx() as c:
        c.execute("UPDATE items SET status=?, reason=?, resolved_ts=? WHERE id=?",
                  (status, reason, None if status in OPEN else time.time(), item_id))
    return item(item_id)


# ---------------------------------------------------------------------------- validation
def clean_change(ch: Any, rooms: set[str]) -> dict[str, Any] | None:
    """Keep a suggested change only if the app knows how to make it, within safe limits."""
    if not isinstance(ch, dict):
        return None
    key, val, room = ch.get("setting"), ch.get("value"), ch.get("room")
    if room:
        if room not in rooms or key not in ROOM_SETTINGS or val not in ROOM_SETTINGS[key]:
            return None
        return {"room": room, "setting": key, "value": val}
    if key in NUM_KEYS:
        try:
            v = float(val)
        except (TypeError, ValueError):
            return None
        lo, hi = NUM_KEYS[key]
        if not lo <= v <= hi:
            return None
        v = round(v * 2) / 2 if key != "min_minor_rooms" else int(v)
        return {"setting": key, "value": v}
    if key in TIME_KEYS and isinstance(val, str) and re.fullmatch(r"([01]\d|2[0-3]):(00|15|30|45)", val):
        return {"setting": key, "value": val}
    return None


def describe_change(ch: dict[str, Any] | None, names: dict[str, str]) -> str:
    if not ch:
        return ""
    if ch.get("room"):
        n = names.get(ch["room"], ch["room"])
        return {"off": f"{n}: heating {'off' if ch['value'] else 'on'}", "kind": f"{n}: " + {"main": "main room", "minor": "smaller room", "floor": "only when very cold"}.get(str(ch["value"]), ""),
                "profile": f"{n}: {ch['value']} plan", "manual": f"{n}: back to plan"}[ch["setting"]]
    v = ch["value"]
    label = LABELS.get(ch["setting"], ch["setting"].replace("_", " "))
    if isinstance(v, float):
        return f"{label} → {v:g}°"
    return f"{label} → {v}"


# ---------------------------------------------------------------------------- the brief
def _brief(status: dict[str, Any], rads: list[dict[str, Any]], s: dict[str, Any], en: dict[str, Any] | None,
           evs: list[dict[str, Any]], open_items: list[dict[str, Any]], closed: list[dict[str, Any]],
           past: list[dict[str, Any]], question: str | None, now: datetime) -> str:
    rooms = []
    for r in rads:
        bits = [f"{r['name']} ({r['slug']}): {r['temp'] if r['temp'] is not None else '?'}°"]
        if r.get("has_valve"):
            bits.append(f"valve set {r.get('target')}°" if r.get("valve_ok") else "valve not answering")
        else:
            bits.append("no valve")
        bits.append(f"plan {r.get('plan')}° ({r.get('plan_label')})")
        bits.append(f"{r.get('kind')} room, {r.get('profile')} plan")
        if r.get("stuck"):
            bits.append("COLD BUT ITS VALVE IS SHUT: " + str(r.get("stuck_why")))
        for flag, label in (("wants_heat", "WANTS HEAT"), ("heating", "valve open"), ("off", "heating switched off"),
                            ("manual", "held manually"), ("override", "changed by hand")):
            if r.get(flag):
                bits.append(label)
        if r.get("occupied") is False:
            bits.append("guest room empty")
        if r.get("borrowed"):
            bits.append(f"judged by {r['borrowed']}")
        if r.get("low_battery"):
            bits.append("LOW BATTERY " + "+".join(r["low_battery"]))
        if r.get("has_thermostat") and not r.get("thermostat_fresh"):
            bits.append("thermostat not reporting")
        rooms.append("- " + ", ".join(bits))
    b = status.get("boiler") or {}
    plan = {k: s.get(k) for k in ("day_from", "night_from", "main_day", "main_night", "other_day", "other_night",
                                  "guest_empty", "room_off_temp", "minor_floor", "minor_floor_night", "min_minor_rooms")}
    days = []
    for d in (en or {}).get("days", []):
        if d.get("gas_kwh") is not None:
            days.append(f"- {d['label']}{' (so far)' if d.get('partial') else ''}: gas {d['gas_kwh']} kWh, boiler {d.get('boiler_h')} h, "
                        f"outside {d.get('outside')}°, {d.get('kwh_per_hdd')} kWh per cold degree")
    ev = [f"- {datetime.fromtimestamp(e['ts']).strftime('%a %H:%M')} {e['message']}" for e in reversed(evs)]
    op = [f"- #{i['id']} [{i['kind']}, {i['status']}] {i['title']}" for i in open_items] or ["- none"]
    cl = [f"- [{i['kind']}] {i['title']}: {i['status']}" + (f", reason: {i['reason']}" if i.get("reason") else "") for i in closed] or ["- none yet"]
    pv = [f"- {datetime.fromtimestamp(p['ts']).strftime('%a %H:%M')}: {p.get('headline') or ''} {p.get('decision') or ''}".strip() for p in past] or ["- none yet"]
    q = f"\nPeter asks: {question}\nAnswer him directly in \"answer\" (two to four plain sentences), as well as doing the review.\n" if question else ""
    return f"""You are reviewing the heating at Villa Fiori, a four-bedroom house near Glasgow, for Peter (the owner).
The goal: use less gas while keeping the house comfortable. Evenings with the main rooms at 20 to 21 degrees feel right.
It is {now.strftime('%A %d %B %Y, %H:%M')}.

How the heating works: a heating app runs a Worcester Bosch combi boiler through a Hive thermostat (held at a 17.5 degree safety net
and boosted when rooms need heat). Each room has a radiator valve and usually its own thermometer. A cold main room turns the boiler
on by itself; smaller rooms only do when {s.get('min_minor_rooms')} are cold, or one falls below the frost floor; "floor" rooms never count towards that and only ask below the frost floor. A room whose valve is shut never runs the boiler
({s.get('minor_floor')} degrees by day, {s.get('minor_floor_night')} at night). Rooms switched off are held at {s.get('room_off_temp')} and never call for heat.
A change made by hand lasts until the next plan change; a room "held manually" keeps its setting until Peter hands it back.
Empty guest rooms hold {s.get('guest_empty')}. The snug and dining room are one open space.

Plan settings: {json.dumps(plan)}
App mode: {status.get('mode')}. Boiler right now: {'firing' if b.get('firing') else 'idle'}{', Hive boosting' if b.get('preset') == 'boost' else ''}.
Rooms wanting heat: {', '.join(status.get('rooms_wanting') or []) or 'none'}. App's reason: {status.get('reason') or ''}
Outside now: {status.get('outside') if status.get('outside') is not None else 'see the gas table'}.

Rooms now:
{chr(10).join(rooms)}

Gas, last two weeks (kWh per cold degree = gas divided by degrees below 15.5 outside; lower is better):
{chr(10).join(days) or '- no gas data'}

What the app did recently (oldest first):
{chr(10).join(ev[-60:])}

Your earlier reviews:
{chr(10).join(pv)}

Items already open for Peter (don't repeat these; close them in "resolve" if they're no longer needed):
{chr(10).join(op)}

How Peter answered earlier items (respect dismissals and their reasons; don't raise the same thing again unless something has clearly changed):
{chr(10).join(cl)}
{q}
Think like a careful heating engineer. Look for: rooms overshooting or never reaching their plan, the boiler running a lot for little
benefit, rooms calling for heat when nobody is using them, sensors or valves not reporting, low batteries, odd overnight runs, gas per
cold degree going up or down, and plan settings that could save gas without losing comfort. Quote the numbers you used. Say plainly
when everything looks fine; don't invent problems. Be specific to this house.

Reply with only a JSON object, no markdown, in exactly this shape:
{{"headline": "one plain sentence on how the heating is doing",
 "thinking": ["three to six short observations, each one sentence with the numbers behind it"],
 "decision": "one or two sentences: what you'd change now, or why no change is needed",
 "answer": "only if Peter asked a question, else empty",
 "suggestions": [{{"title": "short imperative", "why": "one or two sentences with numbers", "change": {{"setting": "<key>", "value": <number or HH:MM>}} }}],
 "todos": [{{"title": "a job for Peter to do in the house", "why": "one sentence", "priority": "high|normal|low"}}],
 "resolve": [{{"id": <open item number>, "note": "why it's no longer needed"}}]}}

Rules for "suggestions" (at most three; often none): "change" may set one of {', '.join(list(NUM_KEYS) + list(TIME_KEYS))}
(temperatures in 0.5 steps, times on the quarter hour), or a room: {{"room": "<slug>", "setting": "off", "value": true|false}},
{{"room": "<slug>", "setting": "kind", "value": "main|minor|floor"}}, {{"room": "<slug>", "setting": "profile", "value": "main|standard|guest|primary"}},
{{"room": "<slug>", "setting": "manual", "value": false}}. Use "change": null for advice the app can't apply itself.
Nothing is changed until Peter applies it. "todos" (at most three; often none) are physical jobs: batteries, draughts, a valve to check, a
thermostat to fit. Write in plain British English with no jargon."""


def _parse(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        raise ValueError("Claude didn't send back a review")
    return json.loads(m.group(0))


# ---------------------------------------------------------------------------- one review
async def run(controller, trigger: str = "scheduled", question: str | None = None) -> dict[str, Any]:
    global _running
    if _running:
        raise RuntimeError("A review is already running")
    _running = True
    t0 = time.time()
    try:
        s = db.all_settings()
        status = controller.status or await controller.tick()
        rads = await controller.radiators(log_changes=False)
        try:
            en = await energy.summary(14)
        except Exception as e:  # noqa: BLE001 - energy is helpful, not essential
            log.warning("energy for review: %s", e)
            en = None
        evs = db.events(80)
        open_items = items(OPEN)
        closed = [i for i in items(None, 60) if i["status"] not in OPEN][:40]
        past = [r for r in reviews(4) if r.get("ok")]
        brief = _brief(status, rads, s, en, evs, open_items, closed, past, question, datetime.now())
        looked = {"rooms": len(rads), "gas_days": len([d for d in (en or {}).get("days", []) if d.get("gas_kwh") is not None]),
                  "events": len(evs), "open_items": len(open_items), "past_answers": len(closed)}
        resp = await ha.call_service_response("ai_task", "generate_data", {
            "task_name": "Villa Fiori heating review", "entity_id": s.get("review_entity") or "ai_task.claude_heating_review", "instructions": brief})
        out = _parse((resp or {}).get("data") if isinstance(resp, dict) else resp)
    except Exception as e:  # noqa: BLE001
        with db.tx() as c:
            c.execute("INSERT INTO reviews(ts, trigger, question, ok, error, ms) VALUES (?,?,?,?,?,?)",
                      (time.time(), trigger, question, 0, str(e)[:300], int((time.time() - t0) * 1000)))
        db.log_event("claude", f"Claude's review didn't work: {str(e)[:120]}")
        raise
    finally:
        _running = False

    slugs = {r["slug"] for r in rads}
    names = {r["slug"]: r["name"] for r in rads}
    open_titles = {re.sub(r"\W+", " ", i["title"].lower()).strip() for i in items(OPEN)}
    thinking = [str(x) for x in (out.get("thinking") or [])][:8]
    with db.tx() as c:
        cur = c.execute("INSERT INTO reviews(ts, trigger, question, headline, thinking, decision, answer, looked_at, ok, ms) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (time.time(), trigger, question, str(out.get("headline") or "")[:300], json.dumps(thinking),
                         str(out.get("decision") or "")[:600], str(out.get("answer") or "")[:900], json.dumps(looked), 1,
                         int((time.time() - t0) * 1000)))
        rid = cur.lastrowid
        added = 0
        for kind, key, cap in (("suggestion", "suggestions", 3), ("todo", "todos", 3)):
            for it in (out.get(key) or [])[:cap]:
                if not isinstance(it, dict) or not it.get("title"):
                    continue
                norm = re.sub(r"\W+", " ", str(it["title"]).lower()).strip()
                if norm in open_titles:
                    continue
                ch = clean_change(it.get("change"), slugs) if kind == "suggestion" else None
                pr = it.get("priority") if it.get("priority") in ("high", "normal", "low") else "normal"
                c.execute("INSERT INTO items(ts, review_id, kind, title, why, change, priority) VALUES (?,?,?,?,?,?,?)",
                          (time.time(), rid, kind, str(it["title"])[:160], str(it.get("why") or "")[:400],
                           json.dumps(ch) if ch else None, pr))
                open_titles.add(norm)
                added += 1
        for rs in (out.get("resolve") or []):
            try:
                iid = int(rs.get("id"))
            except (TypeError, ValueError, AttributeError):
                continue
            c.execute("UPDATE items SET status='resolved', reason=?, resolved_ts=? WHERE id=? AND status IN ('open','acknowledged')",
                      (("Claude: " + str(rs.get("note") or ""))[:300], time.time(), iid))
    db.log_event("claude", f"Claude reviewed the heating: {str(out.get('headline') or '')[:140]}" + (f" ({added} new for you)" if added else ""))
    return reviews(1)[0] | {"names": names}


# ---------------------------------------------------------------------------- schedule
async def loop(controller) -> None:
    """Run the scheduled reviews at the hours in settings (default 07, 13, 18 and 22)."""
    await asyncio.sleep(30)
    while True:
        try:
            s = db.all_settings()
            now = datetime.now()
            if s.get("review_on", True) and now.hour in (s.get("review_hours") or []) and now.minute >= 5:
                start = now.replace(minute=0, second=0, microsecond=0).timestamp()
                if not any(r["trigger"] == "scheduled" and r["ts"] >= start for r in reviews(6)) and not _running:
                    await run(controller, "scheduled")
        except Exception as e:  # noqa: BLE001
            log.warning("scheduled review: %s", e)
        await asyncio.sleep(60)


def is_running() -> bool:
    return _running
