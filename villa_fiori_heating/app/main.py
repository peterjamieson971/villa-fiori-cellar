"""Villa Fiori Heating: the web app and its API."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db, energy, ha, house, review
from .control import DAYS, Controller
from .version import VERSION

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("heating")

STATIC = Path(__file__).parent / "static"
OPTIONS_FILE = os.environ.get("HEATING_OPTIONS", "/data/options.json")
NGINX_SNIPPET = os.environ.get("HEATING_NGINX_SNIPPET", "/share/nginx_proxy_default_villa_fiori_heating.conf")

controller = Controller()


def options() -> dict[str, Any]:
    try:
        return json.loads(Path(OPTIONS_FILE).read_text())
    except (OSError, ValueError):
        return {}


def write_nginx_snippet() -> None:
    """Let the NGINX SSL proxy serve this app at https://home.apj.me/heating/ (same origin as the tablet).

    The proxy reads nginx_proxy_default*.conf from /share inside its main server block; it picks this up
    the next time it restarts.
    """
    opts = options()
    path = (opts.get("proxy_path") or "").rstrip("/")
    upstream = (opts.get("proxy_upstream") or "").rstrip("/")
    if not path or not upstream or not os.path.isdir(os.path.dirname(NGINX_SNIPPET)):
        return
    body = (f"# Written by the Villa Fiori Heating add-on. Serves the heating app at {path}/\n"
            f"location {path}/ {{\n"
            f"    proxy_pass {upstream}/;\n"
            "    proxy_http_version 1.1;\n"
            "    proxy_set_header Host $host;\n"
            "    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            "    proxy_set_header X-Forwarded-Proto $scheme;\n"
            "}\n")
    try:
        old = Path(NGINX_SNIPPET).read_text() if os.path.exists(NGINX_SNIPPET) else ""
        if old != body:
            Path(NGINX_SNIPPET).write_text(body)
            log.info("Wrote %s (restart the NGINX proxy add-on to pick it up)", NGINX_SNIPPET)
    except OSError as e:
        log.warning("Couldn't write the NGINX snippet: %s", e)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.conn()
    review.init()
    write_nginx_snippet()
    db.log_event("app", f"Heating app {VERSION} started in {db.get('mode')} mode")
    if os.environ.get("HEATING_NO_LOOP") != "1":
        controller.start()
        asyncio.create_task(review.loop(controller))
    yield


app = FastAPI(title="Villa Fiori Heating", lifespan=lifespan)


@app.middleware("http")
async def no_cache(request, call_next):
    resp = await call_next(request)
    if request.url.path.endswith((".js", ".css", ".html")) or request.url.path in ("/", ""):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# --------------------------------------------------------------------------- state
@app.get("/api/version")
def version():
    return {"version": VERSION}


@app.get("/api/state")
async def state():
    if not controller.status:
        await controller.tick()
    return controller.status | {"version": VERSION}


@app.post("/api/check")
async def check_now():
    """Run a decision straight away (after a settings change) rather than waiting for the minute."""
    return await controller.tick()


@app.get("/api/thermometers")
async def thermometers():
    return {"thermometers": await controller.thermometers()}


@app.get("/api/radiators")
async def radiators():
    return {"rooms": await controller.radiators(log_changes=False), "calling": controller.status.get("calling", [])}


class RoomTargetIn(BaseModel):
    temp: float = Field(ge=5, le=30)


@app.post("/api/radiators/{slug}/target")
async def room_target(slug: str, body: RoomTargetIn):
    try:
        r = await controller.set_room_target(slug, body.temp)
    except KeyError:
        raise HTTPException(404, "That room has no radiator valve")
    return r


class OnIn(BaseModel):
    on: bool


class SensorIn(BaseModel):
    entity_id: str | None = None


async def _room(slug: str) -> dict:
    rooms = {r["slug"]: r for r in await controller.radiators(log_changes=False)}
    if slug not in rooms:
        raise HTTPException(404, "No such room")
    return rooms[slug]


@app.post("/api/radiators/{slug}/enabled")
async def room_enabled(slug: str, body: OnIn):
    r = await _room(slug)
    off = set(db.get("rooms_off") or [])
    (off.discard if body.on else off.add)(slug)
    db.put("rooms_off", sorted(off))
    controller.pushed.pop(slug, None)
    db.log_event("plan", f"{r['name']}: heating {'on' if body.on else 'off'}" + ("" if body.on else f" (held at {float(db.get('room_off_temp') or 16):g}°)"))
    await controller.tick()
    return {"ok": True, "rooms_off": db.get("rooms_off")}


@app.post("/api/radiators/{slug}/manual")
async def room_manual(slug: str, body: OnIn):
    r = await _room(slug)
    held = set(db.get("rooms_manual") or [])
    (held.add if body.on else held.discard)(slug)
    db.put("rooms_manual", sorted(held))
    controller.pushed.pop(slug, None)
    db.log_event("plan", f"{r['name']}: " + ("held manually, the plan won't change it" if body.on else "back to the plan"))
    await controller.tick()
    return {"ok": True, "rooms_manual": db.get("rooms_manual")}


@app.post("/api/radiators/{slug}/lock")
async def room_lock(slug: str, body: OnIn):
    r = await _room(slug)
    if not r.get("lock_entity"):
        raise HTTPException(404, "That room's valve has no dial lock")
    await ha.call_service("switch", "turn_on" if body.on else "turn_off", {"entity_id": r["lock_entity"]})
    db.log_event("rooms", f"{r['name']}: valve dial {'locked' if body.on else 'unlocked'}")
    return {"ok": True}


@app.post("/api/locks")
async def all_locks(body: OnIn):
    rooms = [r for r in await controller.radiators(log_changes=False) if r.get("lock_entity")]
    ents = [r["lock_entity"] for r in rooms]
    if ents:
        await ha.call_service("switch", "turn_on" if body.on else "turn_off", {"entity_id": ents})
    db.log_event("rooms", f"All valve dials {'locked' if body.on else 'unlocked'} ({len(ents)} radiators)")
    return {"ok": True, "count": len(ents)}


@app.post("/api/radiators/{slug}/occupied")
async def room_occupied(slug: str, body: OnIn):
    ent = (db.get("guest_room_entities") or {}).get(slug)
    if not ent:
        raise HTTPException(404, "That room has no occupied switch")
    r = await _room(slug)
    await ha.call_service("input_boolean", "turn_on" if body.on else "turn_off", {"entity_id": ent})
    controller.pushed.pop(slug, None)
    db.log_event("plan", f"{r['name']}: {'in use' if body.on else 'empty'}")
    await controller.tick()
    return {"ok": True}


@app.post("/api/radiators/{slug}/sensor")
async def room_sensor(slug: str, body: SensorIn):
    r = await _room(slug)
    rs = dict(db.get("room_sensors") or {})
    if body.entity_id:
        if not body.entity_id.startswith("sensor."):
            raise HTTPException(400, "Pick a temperature sensor")
        rs[slug] = body.entity_id
    else:
        rs.pop(slug, None)
    db.put("room_sensors", rs)
    label = "its own thermostat"
    if body.entity_id:
        st = next((x for x in await ha.states() if x["entity_id"] == body.entity_id), None)
        label = ((st or {}).get("attributes") or {}).get("friendly_name") or body.entity_id
    db.log_event("rooms", f"{r['name']} now judged by {label}")
    await controller.tick()
    return {"ok": True, "room_sensors": rs}


# --------------------------------------------------------------------------- Claude
class AskIn(BaseModel):
    question: str | None = Field(None, max_length=500)


class ItemIn(BaseModel):
    status: str
    reason: str | None = Field(None, max_length=300)


@app.get("/api/claude")
async def claude_state():
    rads = await controller.radiators(log_changes=False)
    names = {r["slug"]: r["name"] for r in rads}
    its = review.items(None, 120)
    for i in its:
        i["change_text"] = review.describe_change(i.get("change"), names)
    s = db.all_settings()
    return {"reviews": review.reviews(25), "items": its, "running": review.is_running(),
            "on": s.get("review_on", True), "hours": s.get("review_hours") or []}


@app.post("/api/claude/review")
async def claude_review(body: AskIn):
    if review.is_running():
        raise HTTPException(409, "Claude is already reviewing the heating")
    q = (body.question or "").strip() or None
    asyncio.create_task(_safe_review("asked" if q else "on request", q))
    return {"ok": True, "running": True}


async def _safe_review(trigger: str, q: str | None):
    try:
        await review.run(controller, trigger, q)
    except Exception as e:  # noqa: BLE001 - recorded as a failed review
        logging.getLogger("heating").warning("review: %s", e)


async def apply_change(ch: dict) -> str:
    if ch.get("room"):
        slug, key, val = ch["room"], ch["setting"], ch["value"]
        if key == "off":
            await room_enabled(slug, OnIn(on=not val))
        elif key == "manual":
            await room_manual(slug, OnIn(on=False))
        else:
            field = "room_kinds" if key == "kind" else "room_profiles"
            cur = dict(db.get(field) or {})
            cur[slug] = val
            await save_settings(SettingsIn(**{field: cur}))
    else:
        await save_settings(SettingsIn(**{ch["setting"]: ch["value"]}))
    return "applied"


@app.post("/api/claude/items/{item_id}")
async def claude_item(item_id: int, body: ItemIn):
    it = review.item(item_id)
    if not it:
        raise HTTPException(404, "No such item")
    if body.status not in ("acknowledged", "done", "dismissed", "applied", "open"):
        raise HTTPException(400, "Unknown status")
    if body.status == "dismissed" and not (body.reason or "").strip():
        raise HTTPException(400, "Say why, so Claude knows next time")
    if body.status == "applied":
        rads = await controller.radiators(log_changes=False)
        ch = review.clean_change(it.get("change"), {r["slug"] for r in rads})
        if not ch:
            raise HTTPException(400, "This suggestion can't be applied by the app; mark it done instead")
        await apply_change(ch)
        db.log_event("claude", f"Applied Claude's suggestion: {it['title']}")
    elif body.status == "dismissed":
        db.log_event("claude", f"Dismissed: {it['title']} ({body.reason.strip()})")
    elif body.status == "done":
        db.log_event("claude", f"Done: {it['title']}")
    return review.set_status(item_id, body.status, (body.reason or "").strip() or None)


@app.get("/api/energy")
async def energy_summary(days: int = 14):
    return await energy.summary(days)


class GuestsIn(BaseModel):
    staying: bool


@app.post("/api/guests")
async def guests(body: GuestsIn):
    ent = db.get("guests_entity")
    await ha.call_service("input_boolean", "turn_on" if body.staying else "turn_off", {"entity_id": ent})
    db.log_event("plan", "Guests staying: guest rooms heat to the normal plan" if body.staying else "No guests: guest rooms set back")
    controller.pushed.clear()
    return await controller.tick()


@app.get("/api/history")
def history(hours: float = 24):
    rows = db.samples(time.time() - hours * 3600)
    return {"samples": [{k: r[k] for k in ("ts", "temp", "target", "demand", "boiler")} for r in rows]}


@app.get("/api/events")
def events(limit: int = 60):
    return {"events": db.events(limit)}


# --------------------------------------------------------------------------- settings
class SettingsIn(BaseModel):
    mode: str | None = None
    primary: str | None = None
    fallback: str | None = None
    hidden: list[str] | None = None
    names: dict[str, str] | None = None
    hysteresis: float | None = Field(None, ge=0.1, le=2)
    overshoot: float | None = Field(None, ge=0, le=2)
    min_on: float | None = Field(None, ge=2, le=30)
    min_off: float | None = Field(None, ge=2, le=30)
    boost_temp: float | None = Field(None, ge=20, le=30)
    floor: float | None = Field(None, ge=7, le=19)
    away_temp: float | None = Field(None, ge=7, le=20)
    stale_minutes: float | None = Field(None, ge=15, le=240)
    room_stale_minutes: float | None = Field(None, ge=30, le=720)
    strategy: str | None = None
    room_kinds: dict[str, str] | None = None
    min_minor_rooms: int | None = Field(None, ge=1, le=6)
    minor_floor: float | None = Field(None, ge=0, le=18)
    minor_floor_night: float | None = Field(None, ge=0, le=18)
    room_hysteresis: float | None = Field(None, ge=0.1, le=2)
    room_overshoot: float | None = Field(None, ge=0, le=2)
    plan_on: bool | None = None
    day_from: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    night_from: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    main_day: float | None = Field(None, ge=10, le=25)
    main_night: float | None = Field(None, ge=7, le=25)
    other_day: float | None = Field(None, ge=10, le=25)
    other_night: float | None = Field(None, ge=7, le=25)
    guest_empty: float | None = Field(None, ge=7, le=20)
    guest_room_entities: dict[str, str] | None = None
    room_sensors: dict[str, str] | None = None
    rooms_off: list[str] | None = None
    rooms_manual: list[str] | None = None
    room_off_temp: float | None = Field(None, ge=5, le=20)
    gas_entity: str | None = None
    review_on: bool | None = None
    review_hours: list[int] | None = None
    review_entity: str | None = None
    primary_morning_from: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    primary_morning_to: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    primary_morning: float | None = Field(None, ge=10, le=25)
    primary_day: float | None = Field(None, ge=7, le=25)
    primary_night: float | None = Field(None, ge=7, le=25)
    room_profiles: dict[str, str] | None = None


@app.get("/api/settings")
def get_settings():
    return db.all_settings()


@app.post("/api/settings")
async def save_settings(body: SettingsIn):
    changes = body.model_dump(exclude_none=True)
    if "mode" in changes and changes["mode"] not in ("off", "watch", "control"):
        raise HTTPException(400, "Mode must be off, watch or control")
    if "strategy" in changes and changes["strategy"] not in ("rooms", "thermometer"):
        raise HTTPException(400, "Strategy must be rooms or thermometer")
    if "room_profiles" in changes and any(v not in ("main", "standard", "guest", "primary") for v in changes["room_profiles"].values()):
        raise HTTPException(400, "Unknown room plan")
    if "room_kinds" in changes and any(v not in ("main", "minor", "floor") for v in changes["room_kinds"].values()):
        raise HTTPException(400, "Each room must be main, smaller or only when very cold")
    if "room_sensors" in changes and any(not str(v).startswith("sensor.") for v in changes["room_sensors"].values()):
        raise HTTPException(400, "Room sensors must be sensor entities")
    before = db.all_settings()
    for k, v in changes.items():
        db.put(k, v)
    if "mode" in changes and changes["mode"] != before["mode"]:
        words = {"off": "Off: the Hive runs on its own schedule", "watch": "Watching: working out what to do, not touching the Hive",
                 "control": "In control: running the boiler" + (" from the rooms" if db.get("strategy") == "rooms" else " from the chosen thermometer")}
        db.log_event("mode", words[changes["mode"]])
    if "strategy" in changes and changes["strategy"] != before.get("strategy"):
        db.log_event("mode", "Rooms now decide when the boiler runs" if changes["strategy"] == "rooms"
                     else "One thermometer now decides when the boiler runs")
    plan_keys = ("plan_on", "day_from", "night_from", "main_day", "main_night", "other_day", "other_night", "guest_empty", "guest_room_entities",
                 "primary_morning_from", "primary_morning_to", "primary_morning", "primary_day", "primary_night", "room_profiles")
    if any(k in changes and changes[k] != before.get(k) for k in plan_keys):
        a = db.all_settings()
        db.log_event("plan", f"Comfort plan: {a['day_from']}–{a['night_from']} main rooms {float(a['main_day']):g}°, others {float(a['other_day']):g}°; "
                             f"overnight {float(a['main_night']):g}° / {float(a['other_night']):g}°" + ("" if a["plan_on"] else " (switched off)"))
        controller.pushed.clear()      # re-apply the plan on the next check
    if "room_sensors" in changes and changes["room_sensors"] != before.get("room_sensors"):
        db.log_event("rooms", "Borrowed room sensors: " + (", ".join(f"{k} uses {v}" for k, v in changes["room_sensors"].items()) or "none"))
    if "primary" in changes and changes["primary"] != before["primary"]:
        db.log_event("primary", f"The heating now follows {changes['primary']}")
    await controller.tick()
    return db.all_settings()


# --------------------------------------------------------------------------- schedule
class Point(BaseModel):
    at: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    temp: float = Field(ge=5, le=28)


class DayIn(BaseModel):
    points: list[Point]


class CopyIn(BaseModel):
    days: list[int]


@app.get("/api/schedule")
def get_schedule():
    sch = db.schedule()
    return {"days": [{"day": d, "name": DAYS[d], "points": sch[d]} for d in range(7)], "now": controller.scheduled()}


@app.put("/api/schedule/{day}")
async def put_day(day: int, body: DayIn):
    if not 0 <= day <= 6:
        raise HTTPException(404, "No such day")
    ats = [p.at for p in body.points]
    if len(ats) != len(set(ats)):
        raise HTTPException(400, "Two changes at the same time")
    db.set_day(day, [p.model_dump() for p in body.points])
    db.log_event("schedule", f"{DAYS[day]}'s schedule changed")
    await controller.tick()
    return get_schedule()


@app.post("/api/schedule/{day}/copy")
async def copy_day(day: int, body: CopyIn):
    pts = db.schedule()[day]
    for d in body.days:
        if 0 <= d <= 6 and d != day:
            db.set_day(d, pts)
    db.log_event("schedule", f"Copied {DAYS[day]} to {', '.join(DAYS[d] for d in body.days if d != day)}")
    await controller.tick()
    return get_schedule()


# --------------------------------------------------------------------------- boost
class BoostIn(BaseModel):
    temp: float = Field(ge=10, le=26)
    minutes: int | None = Field(None, ge=15, le=12 * 60)   # None: until the next schedule change


@app.post("/api/boost")
async def boost(body: BoostIn):
    if body.minutes:
        until, label = time.time() + body.minutes * 60, f"Boost to {body.temp:g}°"
    else:
        nxt = controller.scheduled()["next"]
        until, label = (nxt["ts"] if nxt else time.time() + 3 * 3600), f"{body.temp:g}° until the next change"
    db.put("override", {"temp": body.temp, "until": until, "label": label})
    db.log_event("boost", f"{label}, until {time.strftime('%H:%M', time.localtime(until))}")
    return await controller.tick()


@app.delete("/api/boost")
async def cancel_boost():
    if db.get("override"):
        db.put("override", None)
        db.log_event("boost", "Back to the schedule")
    return await controller.tick()


# --------------------------------------------------------------------------- the page
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/floorplan")
def floorplan_page():
    return FileResponse(STATIC / "floorplan.html")


@app.get("/api/house")
async def house_state():
    if not controller.status:
        await controller.tick()
    states = await ha.states()
    rads = await controller.radiators(states=states, log_changes=False)
    return house.build(states, rads, controller.status)


class ToggleIn(BaseModel):
    entity_id: str


@app.post("/api/house/toggle")
async def house_toggle(body: ToggleIn):
    if body.entity_id not in house.switchable():
        raise HTTPException(403, "That can't be switched from the floor plan")
    await house.toggle(body.entity_id)
    return {"ok": True}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.exception_handler(Exception)
async def oops(_req, exc):
    log.exception("error")
    return JSONResponse({"detail": str(exc)}, status_code=500)
