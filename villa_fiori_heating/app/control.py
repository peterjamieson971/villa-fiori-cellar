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
"""
from __future__ import annotations

import asyncio
import logging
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


def is_room_thermometer(st: dict[str, Any]) -> bool:
    eid = st["entity_id"]
    a = st.get("attributes", {})
    if eid.startswith("climate."):
        return a.get("current_temperature") is not None
    if not eid.startswith("sensor.") or a.get("device_class") != "temperature":
        return False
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
    async def thermometers(self) -> list[dict[str, Any]]:
        s = db.all_settings()
        names = s.get("names") or {}
        stale = float(s["stale_minutes"]) * 60
        out = []
        for st in await ha.states():
            if not is_room_thermometer(st):
                continue
            t, upd = reading(st)
            age = (self.now() - upd) if upd else None
            out.append({"entity_id": st["entity_id"], "name": names.get(st["entity_id"]) or st.get("attributes", {}).get("friendly_name") or st["entity_id"],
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

    # ------------------------------------------------------------------ one decision
    async def tick(self) -> dict[str, Any]:
        s = db.all_settings()
        now = self.now()
        therm = await self.thermometers()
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

        # Demand, with a dead band and minimum on/off times so the boiler doesn't short-cycle.
        want = self.demand
        reason = ""
        if temp is None:
            want, reason = False, "No reading, so leaving it to the Hive's own safety setting"
        elif not self.demand and temp <= target - float(s["hysteresis"]):
            want, reason = True, f"{temp:.1f}° is below {target:.1f}°"
        elif self.demand and temp >= target + float(s["overshoot"]):
            want, reason = False, f"{temp:.1f}° has reached {target:.1f}°"
        if want != self.demand:
            held = now - self.changed_at
            limit = (float(s["min_on"]) if self.demand else float(s["min_off"])) * 60
            if self.changed_at and held < limit and temp is not None:
                reason = f"Waiting {round((limit - held) / 60)} min before switching (protects the boiler)"
                want = self.demand
            else:
                self.demand, self.changed_at = want, now
                verb = "Heat needed" if want else "Warm enough"
                db.log_event("demand", f"{verb}: {reason}" + ("" if s["mode"] == "control" else " (watching only, the Hive wasn't changed)"))

        rooms = await self.occupancy(s)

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
