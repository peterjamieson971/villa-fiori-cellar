"""The heating brain: once a minute, decide whether the house needs heat and (in control mode) tell the Hive.

How the Hive is driven (control mode):
  * The Hive is put in manual heat at the "floor" temperature (15° by default). That's its own setting,
    so if this app ever stops, the house is held at the floor and never left heating flat out.
  * When a room needs heat, the Hive is asked for a 30-minute boost at 25°, renewed every 10 minutes while
    heat is still wanted. The boost makes the Hive fire the boiler whatever the hall says.
  * When the room is warm, the boost is cancelled and the Hive drops back to the floor.
  * Leaving control mode cancels any boost and puts the Hive back on its own schedule (auto).
Watch mode works everything out and logs what it would do, but never touches the Hive.

Rooms in use (watch only, for now): each room has a list of lights and media. A room is in use while any of them
is on (a TV on, music playing). In the evening, a room with nothing on for `empty_after` minutes counts as empty, and
the log says it would turn that room down by `setback` degrees; it says so again when the room is back in use.
This changes nothing yet: it builds a record to check the rule against how the rooms are really used.

Radiators (0.2): each room with a Zigbee valve ("<Room> Radiator", climate.<room>_radiator) and/or a room thermostat
("<Room> Thermostat", sensor.<room>_thermostat_temperature) is shown as a room. The valves keep their own room at its
target; the app shows them, lets you change a room's target, and logs which rooms are calling for heat (watch only:
the boiler still follows the chosen thermometer until room-by-room control is switched on).
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime, timedelta
from typing import Any, Callable

from . import db, ha

log = logging.getLogger("heating.control")

BOOST_MINUTES = 30
BOOST_RENEW_S = 10 * 60
REASSERT_S = 10 * 60
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _parse_ts(s: str | None) -> float | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def reading(st: dict[str, Any] | None) -> tuple[float | None, float | None]:
    """(temperature, last update time) from a sensor or climate entity."""
    if not st:
        return None, None
    if st["entity_id"].startswith("climate."):
        v = st.get("attributes", {}).get("current_temperature")
    else:
        v = st.get("state")
    try:
        t = float(v)
    except (TypeError, ValueError):
        return None, _seen(st)
    return t, _seen(st)


def _seen(st: dict[str, Any]) -> float | None:
    """When the device last reported. last_updated only moves when the value changes, so a thermometer
    sitting at a steady 20.0° would look silent; last_reported moves on every report."""
    ts = [t for t in (_parse_ts(st.get("last_reported")), _parse_ts(st.get("last_updated"))) if t]
    return max(ts) if ts else None


def _device_seen(st: dict[str, Any] | None, states: list[dict[str, Any]]) -> float | None:
    """When anything on the same Zigbee device last changed. Home Assistant ignores a repeated MQTT reading, so a
    thermostat at a steady 19.1° looks silent, but its humidity (or the valve's motor readings) still moves."""
    if not st:
        return None
    eid = st["entity_id"]
    m = re.match(r"^sensor\.(.+_thermostat)_temperature$", eid) or re.match(r"^climate\.(.+_radiator)$", eid)
    if not m:
        return _seen(st)
    dev = m.group(1)
    ts = [_seen(x) for x in states
          if (x["entity_id"].split(".", 1)[1] == dev or x["entity_id"].split(".", 1)[1].startswith(dev + "_"))
          and x.get("state") not in ("unavailable", "unknown")]
    return max((t for t in ts if t), default=None)


def is_room_thermometer(st: dict[str, Any]) -> bool:
    eid = st["entity_id"]
    a = st.get("attributes", {})
    if eid.startswith("climate."):
        # A radiator valve isn't a thermometer: it reports its room thermostat's reading (shown under Rooms instead).
        return a.get("current_temperature") is not None and not eid.endswith("_radiator")
    if not eid.startswith("sensor.") or a.get("device_class") != "temperature":
        return False
    if eid.endswith("_local_temperature"):
        return False            # the temperature right at a radiator valve, not the room
    # Leave out machinery: processors, disks, ovens, network kit, batteries, target temperatures.
    skip = ("cpu", "disk", "drive", "volume", "oven", "bridge", "switch_temp", "battery", "target", "nas", "sg_1",
            "processor", "chip", "boiler", "flow", "water")
    return not any(s in eid for s in skip)


def is_in_use(st: dict[str, Any]) -> bool:
    """A light or switch that's on, a TV that's on, music that's playing. Paused or idle doesn't count."""
    state = st.get("state")
    if st["entity_id"].startswith("media_player."):
        return state in ("playing", "on")
    return state == "on"


LOW_BATTERY = 20
VALVE_GRACE_S = 15 * 60      # a cold room's valve has this long to open before the boiler stops running for it
VALVE_ASK_S = 3 * 60         # shut this long while its room is cold: ask the valve itself, in case its last message was missed
VALVE_ASK_EVERY_S = 5 * 60
OPENS_AT_RETRY_S = 15 * 60   # putting a valve's opening point back: try again after this long
VALVE_DONE_S = 5 * 60        # a valve shut this long just short of its target: the room has had its heat
# Rooms that fire the boiler on their own when they ask for heat. Everything else is a "smaller" room.
# Peter's focus rooms (28 Dec 2026): the Majlis, his office, the snug and the dining room.
MAIN_ROOMS = ("majlis", "office", "snug", "dining", "living", "lounge")


def room_kind(slug: str, kinds: dict[str, str]) -> str:
    k = (kinds or {}).get(slug)
    if k in ("main", "minor", "floor"):      # floor: only turns the boiler on when it's below the minimum
        return k
    return "main" if any(m in slug for m in MAIN_ROOMS) and not any(x in slug for x in ("guest", "alison")) else "minor"


def _list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def room_profile(slug: str, profiles: dict[str, str], kinds: dict[str, str] | None = None) -> str:
    """Which comfort plan a room follows: main, standard, guest or primary."""
    p = (profiles or {}).get(slug)
    if p in ("main", "standard", "guest", "primary"):
        return p
    if "guest" in slug or "jack" in slug:
        return "guest"
    if "primary" in slug or "master" in slug:
        return "primary"
    return "main" if room_kind(slug, kinds or {}) == "main" else "standard"


def _period(ts: float, start_hhmm: str, end_hhmm: str) -> tuple[bool, datetime, datetime]:
    """Is ts inside the daily window [start, end)? Also the window (or gap) it is in, as datetimes."""
    dt = datetime.fromtimestamp(ts)
    midnight = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    a, b = _mins(start_hhmm), _mins(end_hhmm)
    for day in (-1, 0, 1):
        s0 = midnight + timedelta(days=day, minutes=a)
        e0 = midnight + timedelta(days=day, minutes=b)
        if e0 <= s0:
            e0 += timedelta(days=1)
        if s0 <= dt < e0:
            return True, s0, e0
    # Outside: the gap runs from the last end to the next start.
    ends = [midnight + timedelta(days=d, minutes=b) for d in (-1, 0, 1)]
    starts = [midnight + timedelta(days=d, minutes=a) for d in (-1, 0, 1, 2)]
    gs = max(e for e in ends if e <= dt)
    ge = min(x for x in starts if x > dt)
    return False, gs, ge


def room_plan(profile: str, s: dict[str, Any], ts: float, away: bool, guests: bool = False,
              empty_label: str = "no guests staying") -> dict[str, Any]:
    """The comfort plan for a room now: its temperature, which period it is, and when that period ends."""
    if away:
        return {"temp": float(s["away_temp"]), "period": "away", "key": "away", "until": None, "label": "away"}
    if profile == "guest" and not guests:
        return {"temp": float(s["guest_empty"]), "period": "empty", "key": "guest-empty", "until": None, "label": empty_label}
    if profile == "primary":
        morning, ms, me = _period(ts, s["primary_morning_from"], s["primary_morning_to"])
        if morning:
            return {"temp": float(s["primary_morning"]), "period": "morning", "key": f"morning:{ms:%Y-%m-%d}", "until": me.timestamp(), "label": "morning warm-up"}
    day, ps, pe = _period(ts, s["day_from"], s["night_from"])
    period = "day" if day else "night"
    if profile == "primary":
        temp = float(s[f"primary_{period}"])
        if day:   # the day period for the primary suite ends at night_from but starts after the morning warm-up
            _, _, pe = _period(ts, s["day_from"], s["night_from"])
        else:     # overnight ends when the morning warm-up starts
            _, _, pe = _period(ts, s["night_from"], s["primary_morning_from"])
    else:
        temp = float(s[f"{'main' if profile == 'main' else 'other'}_{period}"])
    return {"temp": temp, "period": period, "key": f"{period}:{ps:%Y-%m-%d %H%M}", "until": pe.timestamp(),
            "label": f"{period} comfort" if profile != "primary" else f"{period}, kept cool"}


_VALVE = re.compile(r"^climate\.(.+)_radiator$")
_THERMO = re.compile(r"^sensor\.(.+)_thermostat_temperature$")


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _strip(name: str, *ends: str) -> str:
    for e in ends:
        if name.lower().endswith(e.lower()):
            return name[: -len(e)].strip()
    return name


def find_rooms(states: list[dict[str, Any]], extra: dict[str, str] | None = None) -> dict[str, dict[str, Any]]:
    """slug -> {"valve": state, "thermo": state, ...} for every room with a radiator valve or room thermostat.
    `extra` maps a room to another thermometer to use until the room has its own thermostat (e.g. the snug's Velux)."""
    by_id = {st["entity_id"]: st for st in states}
    rooms: dict[str, dict[str, Any]] = {}
    for st in states:
        eid = st["entity_id"]
        for kind, rx in (("valve", _VALVE), ("thermo", _THERMO)):
            m = rx.match(eid)
            if m:
                rooms.setdefault(m.group(1), {})[kind] = st
    for slug, ent in (extra or {}).items():
        if ent in by_id and not rooms.get(slug, {}).get("thermo"):
            rooms.setdefault(slug, {})["thermo"] = by_id[ent]
            rooms[slug]["borrowed"] = ent
    for slug, r in rooms.items():
        r["humidity"] = by_id.get(f"sensor.{slug}_thermostat_humidity")
        r["valve_battery"] = by_id.get(f"sensor.{slug}_radiator_battery")
        r["thermo_battery"] = by_id.get(f"sensor.{slug}_thermostat_battery")
        r["sensor_select"] = by_id.get(f"select.{slug}_radiator_temperature_sensor_select")
        r["child_lock"] = by_id.get(f"switch.{slug}_radiator_child_lock")
    return rooms


class Controller:
    def __init__(self, now: Callable[[], float] = time.time):
        self.now = now
        self.demand = False
        self.changed_at = 0.0            # when demand last flipped (for minimum on/off times)
        self.last_boost = 0.0
        self.last_reassert = 0.0
        self.applied_mode: str | None = None
        self.status: dict[str, Any] = {}
        self.rooms: dict[str, dict[str, Any]] = {}   # per room: active, last_active, set_back
        self.calling: dict[str, bool] = {}            # radiator rooms: is the valve open, asking for heat
        self.low_battery: set[str] = set()            # devices already logged as low
        self.room_want: dict[str, bool] = {}          # rooms deciding: is this room asking for heat
        self.shut_since: dict[str, float] = {}        # rooms wanting heat with their valve shut, since when
        self.stuck: set[str] = set()                  # of those, the ones given up on (and logged)
        self.asked: dict[str, float] = {}             # valves asked what they're really doing, when
        self.opens_at_sent: dict[str, float] = {}     # valves whose opening point was put back, when
        self.opens_at_logged: dict[str, float] = {}
        self.minor_cold: set[str] = set()             # smaller rooms below their frost floor
        self.pushed: dict[str, tuple[str, float]] = {}  # comfort plan: (period key, temperature) last sent to each valve
        self._pushed_saved: dict[str, tuple[str, float]] | None = None  # what's on disk; None until it's been read back
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------------ schedule
    def scheduled(self, ts: float | None = None) -> dict[str, Any]:
        """The schedule's target now, when it started and the next change."""
        ts = self.now() if ts is None else ts
        dt = datetime.fromtimestamp(ts)
        sched = db.schedule()
        now_min = dt.hour * 60 + dt.minute
        current = None
        # Walk back from now to find the change point in force (up to a week back).
        for back in range(8):
            day = (dt.weekday() - back) % 7
            pts = sched.get(day, [])
            cands = [p for p in pts if back > 0 or _mins(p["at"]) <= now_min]
            if cands:
                p = cands[-1]
                current = {"temp": p["temp"], "at": p["at"], "day": day}
                break
        nxt = None
        for ahead in range(8):
            day = (dt.weekday() + ahead) % 7
            pts = sched.get(day, [])
            cands = [p for p in pts if ahead > 0 or _mins(p["at"]) > now_min]
            if cands:
                p = cands[0]
                when = (dt.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=ahead)
                        + timedelta(minutes=_mins(p["at"])))
                nxt = {"temp": p["temp"], "at": p["at"], "day": day, "ts": when.timestamp()}
                break
        return {"temp": current["temp"] if current else db.get("floor"), "since": current, "next": nxt}

    async def target(self) -> dict[str, Any]:
        s = db.all_settings()
        sch = self.scheduled()
        ov = s.get("override")
        if ov and ov.get("until", 0) > self.now():
            return {"temp": float(ov["temp"]), "why": ov.get("label") or "Boost", "until": ov["until"], "schedule": sch}
        if ov:
            db.put("override", None)
        hm = await ha.state(s["house_mode"]) if s.get("house_mode") else None
        if hm and hm.get("state") == "Away":
            return {"temp": float(s["away_temp"]), "why": "House is set to Away", "until": None, "schedule": sch}
        return {"temp": float(sch["temp"]), "why": "Schedule", "until": sch["next"]["ts"] if sch["next"] else None,
                "schedule": sch}

    # ------------------------------------------------------------------ thermometers
    async def thermometers(self, states: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        s = db.all_settings()
        names = s.get("names") or {}
        stale = float(s["stale_minutes"]) * 60
        out = []
        for st in (states if states is not None else await ha.states()):
            if not is_room_thermometer(st):
                continue
            t, upd = reading(st)
            age = (self.now() - upd) if upd else None
            fname = st.get("attributes", {}).get("friendly_name") or st["entity_id"]
            if _THERMO.match(st["entity_id"]):
                fname = _strip(fname, " Temperature")      # "Kitchen Thermostat Temperature" -> "Kitchen Thermostat"
            out.append({"entity_id": st["entity_id"], "name": names.get(st["entity_id"]) or fname,
                        "temp": t, "updated": upd, "age_min": round(age / 60) if age is not None else None,
                        "fresh": t is not None and age is not None and age <= stale,
                        "primary": st["entity_id"] == s["primary"], "fallback": st["entity_id"] == s["fallback"],
                        "shown": st["entity_id"] not in (s.get("hidden") or [])})
        out.sort(key=lambda r: (not r["primary"], not r["fallback"], r["name"].lower()))
        return out

    # ------------------------------------------------------------------ rooms in use
    async def occupancy(self, s: dict[str, Any], states: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        now = self.now()
        by_id = {st["entity_id"]: st for st in (states if states is not None else await ha.states())}
        dt = datetime.fromtimestamp(now)
        m = dt.hour * 60 + dt.minute
        start, end = _mins(s["evening_from"]), _mins(s["evening_to"])
        evening = start <= m < end if start <= end else (m >= start or m < end)
        empty_after = float(s["empty_after"]) * 60
        out = []
        for room, ents in (s.get("rooms") or {}).items():
            on = [by_id[e] for e in ents if e in by_id and is_in_use(by_id[e])]
            r = self.rooms.setdefault(room, {"active": False, "last_active": now, "set_back": False})
            if on:
                r["last_active"] = now
                if r["set_back"]:
                    what = on[0].get("attributes", {}).get("friendly_name") or on[0]["entity_id"]
                    db.log_event("room", f"{room} in use again ({what} on): would bring it back to its target")
                    r["set_back"] = False
            elif evening and not r["set_back"] and now - r["last_active"] >= empty_after:
                mins = round((now - r["last_active"]) / 60)
                db.log_event("room", f"{room}: nothing on for {mins} min, would turn it down {float(s['setback']):g}°")
                r["set_back"] = True
            if not evening:
                r["set_back"] = False      # daytime: the schedule decides
            r["active"] = bool(on)
            out.append({"room": room, "in_use": bool(on), "set_back": r["set_back"],
                        "idle_min": 0 if on else round((now - r["last_active"]) / 60),
                        "on": [o.get("attributes", {}).get("friendly_name") or o["entity_id"] for o in on]})
        return out

    # ------------------------------------------------------------------ looking after the valves
    async def _ask_valve(self, device: str) -> None:
        """Have a valve report what it's doing now. Its "open" message can get lost, leaving it looking shut for hours."""
        try:
            await ha.call_service("mqtt", "publish", {"topic": f"zigbee2mqtt/{device}/get", "payload": '{"running_state": ""}'})
        except Exception as e:  # noqa: BLE001  (only a question: the 15 minutes' grace still applies)
            log.warning("couldn't ask %s what it's doing: %s", device, e)

    async def _keep_opening_point(self, slug: str, name: str, states: list[dict[str, Any]], s: dict[str, Any], now: float) -> None:
        """How far below its target a room gets before its valve opens. Pairing a valve or updating its firmware
        puts this back to a full degree, which is too late for the boiler's own rule, so put it right."""
        want = _num(s.get("valve_opens_at"))
        ent = f"number.{slug}_radiator_temperature_accuracy"
        have = _num((next((x for x in states if x["entity_id"] == ent), None) or {}).get("state"))
        if want is None or have is None or abs(have - want) < 0.05 or now - self.opens_at_sent.get(slug, -1e9) < OPENS_AT_RETRY_S:
            return
        self.opens_at_sent[slug] = now
        try:
            await ha.call_service("number", "set_value", {"entity_id": ent, "value": want})
        except Exception as e:  # noqa: BLE001  (asleep or mid-update: it's tried again)
            log.warning("couldn't set %s: %s", ent, e)
            return
        if now - self.opens_at_logged.get(slug, -1e9) > 6 * 3600:
            self.opens_at_logged[slug] = now
            db.log_event("valve", f"{name} radiator valve was set to open {-have:.1f}° below target (a firmware update or pairing resets it). Put back to {-want:.1f}°")

    # ------------------------------------------------------------------ radiators (rooms with valves / thermostats)
    async def radiators(self, s: dict[str, Any] | None = None, states: list[dict[str, Any]] | None = None,
                        log_changes: bool = True) -> list[dict[str, Any]]:
        if self._pushed_saved is None:
            self._recall_pushed()
        s = s or db.all_settings()
        now = self.now()
        stale = float(s.get("room_stale_minutes") or 240) * 60
        names = s.get("names") or {}
        out = []
        states = states if states is not None else await ha.states()
        hm = next((x for x in states if x["entity_id"] == s.get("house_mode")), None)
        away = bool(hm and hm.get("state") == "Away")
        ge = next((x for x in states if x["entity_id"] == s.get("guests_entity")), None)
        guests = bool(ge and ge.get("state") == "on")
        controlling = s["mode"] == "control" and (s.get("strategy") or "rooms") == "rooms" and bool(s.get("plan_on", True))
        for slug, r in find_rooms(states, s.get("room_sensors") or {}).items():
            valve, thermo = r.get("valve"), r.get("thermo")
            va = (valve or {}).get("attributes", {})
            vname = va.get("friendly_name") or ""
            tname = ((thermo or {}).get("attributes", {}) or {}).get("friendly_name") or ""
            name = names.get(f"room:{slug}") or (slug.replace("_", " ").title() if r.get("borrowed") and not vname else None) \
                or (_strip(vname, " Radiator") if vname else
                                                 _strip(tname, " Thermostat Temperature", " Temperature", " Thermostat")) or slug.replace("_", " ").title()
            t_temp, t_seen = reading(thermo)[0], _device_seen(thermo, states)
            t_fresh = t_temp is not None and t_seen is not None and now - t_seen <= stale
            if t_fresh:
                temp, where = t_temp, "thermostat"
            else:
                temp, where = _num(va.get("current_temperature")), ("radiator" if valve else None)
            v_seen = _device_seen(valve, states)
            valve_ok = bool(valve) and valve.get("state") not in ("unavailable", "unknown")
            heating = valve_ok and va.get("hvac_action") == "heating"
            batt = {}
            for kind in ("valve", "thermo"):
                b = _num((r.get(f"{kind}_battery") or {}).get("state"))
                if b is not None:
                    batt[kind] = b
                    key = f"{slug}:{kind}"
                    if b <= LOW_BATTERY and key not in self.low_battery and log_changes:
                        self.low_battery.add(key)
                        db.log_event("battery", f"{name} {'radiator valve' if kind == 'valve' else 'thermostat'} battery is low ({b:.0f}%)")
                    elif b > LOW_BATTERY + 10 and log_changes:
                        self.low_battery.discard(key)
            if valve_ok and log_changes:
                was = self.calling.get(slug)
                if was is not None and was != heating:
                    tgt = _num(va.get("temperature"))
                    db.log_event("radiator", f"{name} radiator is {'calling for heat' if heating else 'warm enough'}"
                                 + (f" ({temp:.1f}° / {tgt:.1f}°)" if temp is not None and tgt is not None else ""))
                self.calling[slug] = heating
            sel = (r.get("sensor_select") or {}).get("state")
            # The comfort plan, and (in control) keeping the valve on it unless someone has changed it by hand.
            kind = room_kind(slug, s.get("room_kinds") or {})
            profile = room_profile(slug, s.get("room_profiles") or {}, s.get("room_kinds") or {})
            # A guest room with its own "occupied" switch follows that switch; others follow Guests staying.
            room_guests, empty_label = guests, "no guests staying"
            occ_id = (s.get("guest_room_entities") or {}).get(slug)
            occ = next((x for x in states if x["entity_id"] == occ_id), None) if occ_id else None
            if occ is not None:
                room_guests, empty_label = occ.get("state") == "on", "room not in use"
            plan = room_plan(profile, s, now, away, room_guests, empty_label)
            off = slug in (s.get("rooms_off") or [])
            manual = not off and slug in (s.get("rooms_manual") or [])
            if off and not away:
                plan = {"temp": float(s.get("room_off_temp") or 16.0), "period": "off", "key": "off", "until": None, "label": "heating off"}
            valve_t = _num(va.get("temperature")) if valve_ok else None
            override = False
            if manual:
                self.pushed.pop(slug, None)    # held by hand: the plan leaves this valve alone until it's handed back
            elif s.get("plan_on", True) and valve_ok:
                pushed = self.pushed.get(slug)
                if pushed and pushed[0] == plan["key"] and valve_t is not None and abs(valve_t - pushed[1]) > 0.05:
                    override = True        # changed by hand (or by a guest) since the plan set it: hold until the next change
                elif controlling and log_changes and (valve_t is None or abs(valve_t - plan["temp"]) > 0.05):
                    await ha.call_service("climate", "set_temperature", {"entity_id": valve["entity_id"], "temperature": plan["temp"]})
                    db.log_event("plan", f"{name} radiator set to {plan['temp']:g}° ({plan['label']})")
                    self.pushed[slug] = (plan["key"], plan["temp"])
                    valve_t = plan["temp"]
                elif controlling and log_changes:
                    self.pushed[slug] = (plan["key"], plan["temp"])
            # Rooms deciding: does this room want heat? Needs a valve, a target and a fresh reading.
            # Watching: judge rooms against the plan (what they'd be set to). In control: against the valve itself.
            sensor_only = not valve and bool(s.get("count_sensor_rooms", True)) and bool(s.get("plan_on", True))
            if sensor_only:
                tgt_v = plan["temp"]          # no valve yet: the radiator is always open, so judge the room against its plan
            elif not valve_ok:
                tgt_v = None
            elif manual or override or controlling or not s.get("plan_on", True):
                tgt_v = valve_t
            else:
                tgt_v = plan["temp"]
            v_fresh = v_seen is not None and now - v_seen <= stale
            counted = not off and ((sensor_only and t_fresh) or (valve_ok and tgt_v is not None and temp is not None and (t_fresh or v_fresh)
                                                   and valve.get("state") != "off"))
            want = self.room_want.get(slug, False)
            if counted:
                if not want and temp <= tgt_v - float(s["room_hysteresis"]):
                    want = True
                elif want and temp >= tgt_v + float(s["room_overshoot"]):
                    want = False
            else:
                want = False
            if log_changes and controlling and valve_ok:
                await self._keep_opening_point(slug, name, states, s, now)
            # A radiator whose valve is shut can't warm its room, so the boiler doesn't run for it.
            stuck, stuck_why = False, None
            shut_valve = not sensor_only and va.get("hvac_action") == "idle"     # only when the valve says so
            if want and shut_valve:
                shut = now - self.shut_since.get(slug, now)
                if temp > tgt_v - float(s["room_hysteresis"]):
                    want = shut < VALVE_DONE_S
                elif shut >= VALVE_GRACE_S:
                    stuck, want = True, False
                    late = _num((next((x for x in states if x["entity_id"] == f"number.{slug}_radiator_temperature_accuracy"), None) or {}).get("state"))
                    stuck_why = f"{name} is {temp:.1f}° and should be {tgt_v:g}°, but its radiator valve is shut"
                    if late is not None and -late > float(s["room_hysteresis"]) + 0.05:
                        stuck_why += f". The valve is set to open only when the room is {-late:.1f}° below its target"
            if log_changes:
                if (want or stuck) and shut_valve:
                    self.shut_since.setdefault(slug, now)
                    if controlling and now - self.shut_since[slug] >= VALVE_ASK_S and now - self.asked.get(slug, 0) >= VALVE_ASK_EVERY_S:
                        self.asked[slug] = now
                        await self._ask_valve(vname)
                else:
                    self.shut_since.pop(slug, None)
                    self.asked.pop(slug, None)
                if stuck and slug not in self.stuck:
                    self.stuck.add(slug)
                    db.log_event("valve", stuck_why + ". Not running the boiler for it")
                elif not stuck and slug in self.stuck:
                    self.stuck.discard(slug)
                    if heating:
                        db.log_event("valve", f"{name} radiator valve has opened")
                self.room_want[slug] = want or stuck
            out.append({
                "slug": slug, "name": name, "temp": temp, "where": where,
                "humidity": _num((r.get("humidity") or {}).get("state")),
                "has_valve": bool(valve), "has_thermostat": bool(thermo),
                "valve": valve["entity_id"] if valve else None, "valve_ok": valve_ok,
                "target": _num(va.get("temperature")) if valve_ok else None,
                "valve_mode": valve.get("state") if valve else None,
                "heating": heating, "linked": sel == "remote_temperature",
                "thermostat_fresh": t_fresh, "battery": batt,
                "low_battery": [k for k, b in batt.items() if b <= LOW_BATTERY],
                "valve_age_min": round((now - v_seen) / 60) if v_seen else None,
                "kind": kind, "counted": counted, "wants_heat": want, "stuck": stuck, "stuck_why": stuck_why,
                "plan": plan["temp"], "plan_period": plan["period"], "plan_until": plan["until"], "plan_label": plan["label"],
                "profile": profile, "sensor_only": sensor_only, "borrowed": r.get("borrowed"),
                "override": override, "judged_against": tgt_v,
                "off": off, "manual": manual, "occupied": (occ.get("state") == "on") if occ is not None else None,
                "occupied_entity": occ_id if occ is not None else None,
                "thermostat": thermo["entity_id"] if thermo else None,
                "lock_entity": (r.get("child_lock") or {}).get("entity_id"),
                "locked": None if not r.get("child_lock") or r["child_lock"].get("state") not in ("on", "off") else r["child_lock"]["state"] == "on",
            })
        if log_changes and self.pushed != self._pushed_saved:
            db.put("pushed", {k: list(v) for k, v in self.pushed.items()})
            self._pushed_saved = dict(self.pushed)
        out.sort(key=lambda x: x["name"].lower())
        return out

    def _recall_pushed(self) -> None:
        """After a restart, remember what the plan last set, so a temperature changed by hand is still seen as one."""
        saved = db.get("pushed") or {}
        self._pushed_saved = {k: (str(v[0]), float(v[1])) for k, v in saved.items() if isinstance(v, list) and len(v) == 2}
        self.pushed = {**self._pushed_saved, **self.pushed}

    async def set_room_target(self, slug: str, temp: float) -> dict[str, Any]:
        rooms = {r["slug"]: r for r in await self.radiators(log_changes=False)}
        r = rooms.get(slug)
        if not r or not r["has_valve"]:
            raise KeyError(slug)
        await ha.call_service("climate", "set_temperature", {"entity_id": r["valve"], "temperature": float(temp)})
        db.log_event("radiator", f"{r['name']} radiator set to {float(temp):g}°")
        return r | {"target": float(temp)}

    # ------------------------------------------------------------------ one decision
    async def tick(self) -> dict[str, Any]:
        s = db.all_settings()
        now = self.now()
        states = await ha.states()
        therm = await self.thermometers(states)
        by_id = {t["entity_id"]: t for t in therm}
        prim = by_id.get(s["primary"])
        fb = by_id.get(s["fallback"])
        if prim and prim["fresh"]:
            temp, source, note = prim["temp"], prim, None
        elif fb and fb["fresh"]:
            temp, source = fb["temp"], fb
            note = f"{prim['name'] if prim else s['primary']} hasn't reported, so using {fb['name']}"
        else:
            temp, source, note = None, None, "No thermometer is reporting"
        tgt = await self.target()
        target = tgt["temp"]

        rooms = await self.occupancy(s, states)
        rads = await self.radiators(s, states)
        calling = [r["name"] for r in rads if r["heating"]]
        counted = [r for r in rads if r["counted"]]
        wanting = [r for r in counted if r["wants_heat"]]
        main_w = [r["name"] for r in wanting if r["kind"] == "main"]
        minor_w = [r["name"] for r in wanting if r["kind"] == "minor"]
        floor_w = [r["name"] for r in wanting if r["kind"] == "floor"]
        stuck = [r["name"] for r in counted if r["stuck"]]
        strategy = s.get("strategy") or "rooms"
        using_rooms = strategy == "rooms" and bool(counted)

        # Demand, with a dead band and minimum on/off times so the boiler doesn't short-cycle.
        want = self.demand
        reason = ""
        if using_rooms:
            need = int(s["min_minor_rooms"])
            floor_t = float(s.get("minor_floor") or 0)
            night_floor = s.get("minor_floor_night")
            if night_floor is not None and _period(now, s["night_from"], s["day_from"])[0]:
                floor_t = float(night_floor or 0)
            cold = []
            for r in counted:
                if r["kind"] == "main" or r.get("temp") is None or not floor_t:
                    continue
                was = r["slug"] in self.minor_cold
                if r["temp"] < floor_t or (was and r["temp"] < floor_t + 0.5):
                    cold.append(r)
            if {r["slug"] for r in cold} - self.minor_cold:
                db.log_event("rooms", " and ".join(r["name"] for r in cold) + f" below {floor_t:.0f}°: heating on its own")
            self.minor_cold = {r["slug"] for r in cold}
            want = bool(main_w) or len(minor_w) >= need or bool(cold)
            if cold and not main_w and len(minor_w) < need:
                reason = " and ".join(r["name"] for r in cold) + f" {'is' if len(cold) == 1 else 'are'} below {floor_t:.0f}°, so the boiler comes on for {'it' if len(cold) == 1 else 'them'} alone"
            elif main_w or minor_w:
                names = main_w + minor_w
                listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
                if want:
                    reason = f"{listed} {'wants' if len(names) == 1 else 'want'} heat"
                else:
                    reason = f"{listed} {'wants' if len(names) == 1 else 'want'} heat, but the boiler waits until {['no', 'one', 'two', 'three', 'four', 'five', 'six'][need] if need <= 6 else need} smaller rooms are cold"
            elif floor_w:
                reason = f"{_list(floor_w)} {'wants' if len(floor_w) == 1 else 'want'} heat, but only {'turns' if len(floor_w) == 1 else 'turn'} the boiler on below {floor_t:.0f}°"
            elif stuck:
                reason = f"{_list(stuck)} {'is cold but its valve is' if len(stuck) == 1 else 'are cold but their valves are'} shut, so the boiler stays off"
            else:
                reason = f"All {len(counted)} rooms are warm enough"
        elif temp is None:
            want, reason = False, "No reading, so leaving it to the Hive's own safety setting"
        elif not self.demand and temp <= target - float(s["hysteresis"]):
            want, reason = True, f"{temp:.1f}° is below {target:.1f}°"
        elif self.demand and temp >= target + float(s["overshoot"]):
            want, reason = False, f"{temp:.1f}° has reached {target:.1f}°"
        if strategy == "rooms" and not counted:
            note = "No room is reporting, so the backup thermometer is deciding" + (f". {note}" if note else "")
        if want != self.demand:
            held = now - self.changed_at
            limit = (float(s["min_on"]) if self.demand else float(s["min_off"])) * 60
            if self.changed_at and held < limit and (temp is not None or using_rooms):
                reason = f"Waiting {round((limit - held) / 60)} min before switching (protects the boiler)"
                want = self.demand
            else:
                self.demand, self.changed_at = want, now
                verb = "Heat needed" if want else "Warm enough"
                db.log_event("demand", f"{verb}: {reason}" + ("" if s["mode"] == "control" else " (watching only, the Hive wasn't changed)"))

        boiler = await ha.state(s["boiler"])
        mode = s["mode"]
        await self.apply(mode, s, boiler)
        boiler = await ha.state(s["boiler"]) if mode == "control" else boiler
        b_attr = (boiler or {}).get("attributes", {})
        firing = b_attr.get("hvac_action") == "heating"

        self.status = {
            "ts": now, "mode": mode, "temp": temp, "target": target, "target_why": tgt["why"], "target_until": tgt["until"],
            "schedule": tgt["schedule"], "demand": self.demand, "reason": reason, "note": note,
            "source": source["entity_id"] if source else None, "source_name": source["name"] if source else None,
            "boiler": {"entity_id": s["boiler"], "state": (boiler or {}).get("state"), "action": b_attr.get("hvac_action"),
                       "setpoint": b_attr.get("temperature"), "preset": b_attr.get("preset_mode"),
                       "hall": b_attr.get("current_temperature"), "firing": firing},
            "override": s.get("override"), "rooms": rooms,
            "radiators": rads, "calling": calling,
            "strategy": strategy, "using_rooms": using_rooms, "rooms_counted": len(counted),
            "rooms_wanting": [r["name"] for r in wanting], "main_wanting": main_w, "minor_wanting": minor_w, "floor_wanting": floor_w, "stuck": stuck,
            "min_minor_rooms": int(s["min_minor_rooms"]), "minor_floor": float(s.get("minor_floor") or 0), "minor_floor_night": s.get("minor_floor_night"),
            "minor_cold": sorted(self.minor_cold),
            "guests": bool((next((x for x in states if x["entity_id"] == s.get("guests_entity")), None) or {}).get("state") == "on"),
            "guests_entity_found": any(x["entity_id"] == s.get("guests_entity") for x in states),
            "plan_on": bool(s.get("plan_on", True)),
        }
        db.add_sample({"ts": now, "temp": temp, "target": target, "demand": self.demand, "boiler": firing,
                       "source": source["entity_id"] if source else "", "temps": {t["entity_id"]: t["temp"] for t in therm if t["temp"] is not None}})
        return self.status

    # ------------------------------------------------------------------ driving the Hive
    async def apply(self, mode: str, s: dict[str, Any], boiler: dict[str, Any] | None) -> None:
        now = self.now()
        ent = s["boiler"]
        if mode != "control":
            if self.applied_mode == "control" and boiler:
                # Hand the Hive back to its own schedule.
                if boiler["attributes"].get("preset_mode") == "boost":
                    await ha.call_service("hive", "boost_heating_off", {"entity_id": ent})
                await ha.call_service("climate", "set_hvac_mode", {"entity_id": ent, "hvac_mode": "auto"})
                db.log_event("hive", "Handed the Hive back to its own schedule")
            self.applied_mode = mode
            return
        if not boiler:
            return
        a = boiler["attributes"]
        if self.applied_mode != "control" or now - self.last_reassert > REASSERT_S:
            # Baseline: manual heat at the floor. Only send what's different.
            if boiler.get("state") != "heat":
                await ha.call_service("climate", "set_hvac_mode", {"entity_id": ent, "hvac_mode": "heat"})
            if a.get("preset_mode") != "boost" and a.get("temperature") != float(s["floor"]):
                await ha.call_service("climate", "set_temperature", {"entity_id": ent, "temperature": float(s["floor"])})
            if self.applied_mode != "control":
                db.log_event("hive", f"Took charge of the Hive: manual heat at {float(s['floor']):g}° as the safety net")
            self.last_reassert = now
            self.applied_mode = "control"
        boosting = a.get("preset_mode") == "boost"
        if self.demand:
            if not boosting or now - self.last_boost > BOOST_RENEW_S:
                await ha.call_service("hive", "boost_heating_on", {"entity_id": ent, "time_period": f"00:{BOOST_MINUTES}:00",
                                                                    "temperature": float(s["boost_temp"])})
                if not boosting:
                    db.log_event("hive", "Asked the Hive for heat")
                self.last_boost = now
        elif boosting:
            await ha.call_service("hive", "boost_heating_off", {"entity_id": ent})
            db.log_event("hive", "Told the Hive to stop heating")
            self.last_boost = 0

    # ------------------------------------------------------------------ loop
    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception as e:  # keep going; the Hive's floor is the safety net
                log.exception("tick failed")
                db.log_event("error", f"Couldn't complete a check: {e}")
            await asyncio.sleep(60)

    def start(self) -> None:
        self._task = asyncio.get_event_loop().create_task(self.run())


def _mins(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)
