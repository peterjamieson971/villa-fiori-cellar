"""SQLite storage: settings, the weekly schedule, minute-by-minute samples and an activity log."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

DB_PATH = os.environ.get("HEATING_DB", "/data/heating.db")
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS schedule (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day INTEGER NOT NULL,          -- 0 = Monday … 6 = Sunday
    at TEXT NOT NULL,              -- "HH:MM", the time this target starts
    temp REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS schedule_day ON schedule(day, at);
CREATE TABLE IF NOT EXISTS samples (
    ts REAL PRIMARY KEY,
    temp REAL, target REAL, demand INTEGER, boiler INTEGER, source TEXT, temps TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL, message TEXT NOT NULL
);
"""

# A sensible UK starting point: warm mornings and evenings, cooler days and nights.
WEEKDAY = [("06:30", 20.0), ("08:30", 18.0), ("16:30", 20.5), ("22:30", 16.0)]
WEEKEND = [("07:30", 20.0), ("23:00", 16.0)]

DEFAULTS: dict[str, Any] = {
    "mode": "watch",                    # off | watch | control
    "primary": "sensor.snug_snug_room_temperature",
    "fallback": "climate.thermostat_1",
    "hidden": [],                       # thermometers hidden from the Rooms list (new ones show up by themselves)
    "names": {},                        # entity id -> friendly name chosen in the app
    "boiler": "climate.thermostat_1",   # the Hive thermostat that switches the boiler
    "house_mode": "input_select.house_mode",
    "hysteresis": 0.3,                  # °C below target before the heat comes on
    "overshoot": 0.2,                   # °C above target before it goes off
    "min_on": 6,                        # minutes: once on, stay on at least this long
    "min_off": 6,                       # minutes: once off, stay off at least this long
    "boost_temp": 25.0,                 # what the Hive is asked for while we want heat
    "floor": 15.0,                      # the Hive's own setting while we don't (also the safety net)
    "valve_opens_at": -0.4,             # °C from target at which a radiator valve opens; kept there, as updates reset it. None: leave alone
    "away_temp": 15.0,                  # target when the house is set to Away
    "stale_minutes": 90,                # a thermometer quieter than this is ignored
    "room_stale_minutes": 240,          # a room whose thermostat and valve have both shown no change for this long stops counting
    "override": None,                   # {"temp": 21, "until": ts, "label": "..."}
    # Room-in-use watching (logged only for now): a room counts as in use while any of its lights or media is on.
    "rooms": {
        "Majlis": ["light.majlis_spots_scaled", "switch.majlislp1", "media_player.majlis_tv",
                   "media_player.home_theater", "media_player.living_room"],
        "Snug": ["light.snug_switch_1", "light.snug_switch", "switch.snuglp1", "switch.snuglp2",
                 "switch.snugtree", "media_player.snug"],
        "Bar": ["media_player.bar_tv", "media_player.stagger_inn", "switch.handheld_screen"],
        "Kitchen": ["media_player.kitchen"],
    },
    # 0.3: rooms decide. Each room with a valve asks for heat on its own; the boiler fires when a main room
    # asks, or when enough of the smaller rooms do. The thermometer above is only the backup.
    "strategy": "rooms",                # rooms | thermometer
    "room_kinds": {},                   # room slug -> "main" | "minor" | "floor" (only when below minor_floor) (otherwise guessed from the name)
    "minor_floor": 14.0,
    "minor_floor_night": 10.0,          # the same, overnight (night_from to day_from); None = use minor_floor                # a smaller room colder than this turns the boiler on by itself
    "min_minor_rooms": 2,               # smaller rooms that must be asking before they fire the boiler on their own
    "room_hysteresis": 0.3,             # °C below a room's target before it asks for heat
    "room_overshoot": 0.2,              # °C above a room's target before it stops asking
    # 0.4: the comfort plan. Rooms are kept comfortable all day and allowed to cool overnight; in control mode the
    # app sets each radiator to its room's plan, and a change made by hand (or by a guest) holds until the next change.
    "plan_on": True,
    "day_from": "06:00",
    "night_from": "21:30",
    "main_day": 20.5, "main_night": 17.0,       # Majlis, office, snug, dining
    "other_day": 19.0, "other_night": 16.0,     # everywhere else
    # Guest rooms (and their shower room) only heat while guests are staying; otherwise they sit low.
    "guests_entity": "input_boolean.guests_staying",
    "guest_empty": 16.0,
    "rooms_off": [],                    # rooms whose heating is switched off: they never ask for heat and sit at room_off_temp
    "room_off_temp": 16.0,
    "rooms_manual": [],                 # rooms held by hand: the plan doesn't touch them until handed back
    "gas_entity": "",                   # cumulative gas meter in kWh (blank: found automatically)
    "review_on": True,                  # Claude reviews the heating at these hours (and on request)
    "review_hours": [7, 13, 18, 22],
    "review_entity": "ai_task.claude_heating_review",   # Home Assistant AI task used for the reviews
    "guest_room_entities": {"guest_room_1": "input_boolean.guest_room_1_occupied",
                            "guest_room_2": "input_boolean.guest_room_2_occupied"},  # per-room occupancy switches
    # The primary suite: a warm-up in the morning, otherwise kept cool.
    "primary_morning_from": "06:00", "primary_morning_to": "08:30",
    "primary_morning": 19.0, "primary_day": 17.0, "primary_night": 16.0,
    "room_profiles": {},
    # Rooms with a thermometer but no valve yet still ask for heat against their plan (their radiator is always open).
    "count_sensor_rooms": True,
    # Extra thermometers to use as a room's thermostat until it has its own: room slug -> entity id.
    "room_sensors": {"snug": "sensor.snug_snug_room_temperature"},                        # room slug -> main | standard | guest | primary (otherwise guessed)
    "empty_after": 40,                  # minutes with nothing on before an evening room counts as empty
    "setback": 2.0,                     # °C an empty room would drop by
    "evening_from": "17:00",            # only treat "nothing on" as empty in the evening:
    "evening_to": "23:30",              # in daylight people sit with the lights off
}


def connect() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


_conn: sqlite3.Connection | None = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = connect()
        _conn.executescript(SCHEMA)
        if not _conn.execute("SELECT 1 FROM schedule LIMIT 1").fetchone():
            for d in range(7):
                for at, t in (WEEKDAY if d < 5 else WEEKEND):
                    _conn.execute("INSERT INTO schedule(day, at, temp) VALUES (?,?,?)", (d, at, t))
        _conn.commit()
    return _conn


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    with _lock:
        c = conn()
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise


def get(key: str) -> Any:
    with _lock:
        r = conn().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(r["value"]) if r else DEFAULTS.get(key)


def all_settings() -> dict[str, Any]:
    out = dict(DEFAULTS)
    with _lock:
        for r in conn().execute("SELECT key, value FROM settings"):
            out[r["key"]] = json.loads(r["value"])
    return out


def put(key: str, value: Any) -> None:
    with tx() as c:
        c.execute("INSERT INTO settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, json.dumps(value)))


def schedule() -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = {d: [] for d in range(7)}
    with _lock:
        for r in conn().execute("SELECT day, at, temp FROM schedule ORDER BY day, at"):
            out[r["day"]].append({"at": r["at"], "temp": r["temp"]})
    return out


def set_day(day: int, points: list[dict[str, Any]]) -> None:
    with tx() as c:
        c.execute("DELETE FROM schedule WHERE day=?", (day,))
        for p in sorted(points, key=lambda p: p["at"]):
            c.execute("INSERT INTO schedule(day, at, temp) VALUES (?,?,?)", (day, p["at"], float(p["temp"])))


def log_event(kind: str, message: str) -> None:
    with tx() as c:
        c.execute("INSERT INTO events(ts, kind, message) VALUES (?,?,?)", (time.time(), kind, message))
        c.execute("DELETE FROM events WHERE id < (SELECT MAX(id) - 1000 FROM events)")


def events(limit: int = 60) -> list[dict[str, Any]]:
    with _lock:
        return [dict(r) for r in conn().execute("SELECT ts, kind, message FROM events ORDER BY id DESC LIMIT ?", (limit,))]


def add_sample(row: dict[str, Any]) -> None:
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO samples(ts, temp, target, demand, boiler, source, temps) VALUES (?,?,?,?,?,?,?)",
                  (row["ts"], row["temp"], row["target"], int(row["demand"]), int(row["boiler"]), row["source"],
                   json.dumps(row["temps"])))
        c.execute("DELETE FROM samples WHERE ts < ?", (time.time() - 8 * 86400,))


def samples(since: float) -> list[dict[str, Any]]:
    with _lock:
        rows = conn().execute("SELECT ts, temp, target, demand, boiler, source, temps FROM samples WHERE ts >= ? ORDER BY ts",
                              (since,)).fetchall()
    return [dict(r) | {"temps": json.loads(r["temps"] or "{}")} for r in rows]
