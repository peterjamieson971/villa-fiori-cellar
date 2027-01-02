"""Tests for the heating app, against a pretend Home Assistant. Run: python3 tests/test_heating.py"""
import asyncio
import os
import sys
import tempfile
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
tmp = tempfile.mkdtemp()
os.environ.update(HEATING_HA_MOCK="1", HEATING_DB=os.path.join(tmp, "h.db"), HEATING_NO_LOOP="1",
                  HEATING_OPTIONS=os.path.join(tmp, "options.json"), HEATING_NGINX_SNIPPET=os.path.join(tmp, "share", "x.conf"))

from fastapi.testclient import TestClient  # noqa: E402

from app import control, db, ha  # noqa: E402
from app.main import app, controller  # noqa: E402

fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


clock = [time.time()]
controller.now = lambda: clock[0]


def calls(service=None):
    return [c for c in ha.mock_calls if service is None or c["service"] == service]


def hive(**kw):
    a = {"current_temperature": 21.0, "temperature": 19.0, "preset_mode": "none", "hvac_action": "idle",
         "hvac_modes": ["auto", "heat", "off"], "friendly_name": "Thermostat 1"}
    a.update(kw.pop("attrs", {}))
    ha.mock_set("climate.thermostat_1", kw.get("state", "auto"), **a)


hive()
ha.mock_set("sensor.snug_snug_room_temperature", 18.0, device_class="temperature", friendly_name="Snug room temperature")
ha.mock_set("sensor.pod_pod_temperature", 9.7, device_class="temperature", friendly_name="Pod temperature")
ha.mock_set("sensor.dullatur_road_cpu_temperature_2", 55, device_class="temperature")
ha.mock_set("input_select.house_mode", "Home")

today = datetime.fromtimestamp(clock[0]).weekday()
db.put("strategy", "thermometer")      # the first tests cover the one-thermometer way

with TestClient(app) as c:
    # --- schedule: every day 20° from midnight
    for d in range(7):
        r = c.put(f"/api/schedule/{d}", json={"points": [{"at": "00:00", "temp": 20}]})
    check(r.status_code == 200, "schedule saved")
    check(c.put("/api/schedule/0", json={"points": [{"at": "07:00", "temp": 20}, {"at": "07:00", "temp": 18}]}).status_code == 400,
          "two changes at the same time refused")
    check(c.put("/api/schedule/0", json={"points": [{"at": "25:00", "temp": 20}]}).status_code == 422, "impossible time refused")
    c.put("/api/schedule/0", json={"points": [{"at": "00:00", "temp": 20}]})

    # --- thermometers
    th = c.get("/api/thermometers").json()["thermometers"]
    ids = [t["entity_id"] for t in th]
    check("sensor.snug_snug_room_temperature" in ids and "climate.thermostat_1" in ids, "room thermometers listed (Snug, Hive)")
    check("sensor.dullatur_road_cpu_temperature_2" not in ids, "processor temperature left out")
    check(th[0]["primary"] and th[0]["entity_id"] == "sensor.snug_snug_room_temperature", "Snug is the default primary, listed first")

    # --- watch mode: works it out, never touches the Hive
    st = c.post("/api/check").json()
    check(st["mode"] == "watch" and st["demand"] is True and st["temp"] == 18.0 and st["target"] == 20.0, "watch: 18° vs 20° → heat wanted")
    check(calls() == [], "watch: no Hive calls")
    check(any("watching only" in e["message"] for e in c.get("/api/events").json()["events"]), "watch: logged what it would do")

    # --- control mode: takes charge and boosts
    st = c.post("/api/settings", json={"mode": "control"}).json()
    check([x["service"] for x in calls()] == ["set_hvac_mode", "set_temperature", "boost_heating_on"],
          f"control: manual heat, floor, boost → {[x['service'] for x in calls()]}")
    check(calls("set_temperature")[0]["data"]["temperature"] == 15.0, "control: safety floor 15°")
    b = calls("boost_heating_on")[0]["data"]
    check(b["temperature"] == 25.0 and b["time_period"] == "00:30:00" and b["entity_id"] == "climate.thermostat_1", "control: 30-min boost at 25°")

    # boost renewed only after 10 min
    n = len(calls("boost_heating_on"))
    clock[0] += 120; c.post("/api/check")
    check(len(calls("boost_heating_on")) == n, "boost not resent within 10 minutes")
    clock[0] += 9 * 60; c.post("/api/check")
    check(len(calls("boost_heating_on")) == n + 1, "boost renewed after 10 minutes")

    # warm: but min run not passed yet? (11 min passed, min_on 6) → off
    ha.mock_set("sensor.snug_snug_room_temperature", 20.3, device_class="temperature", friendly_name="Snug room temperature")
    st = c.post("/api/check").json()
    check(st["demand"] is False and len(calls("boost_heating_off")) == 1, "20.3° vs 20° → boost cancelled")

    # cools quickly: minimum rest holds it off
    ha.mock_set("sensor.snug_snug_room_temperature", 19.5, device_class="temperature", friendly_name="Snug room temperature")
    clock[0] += 60
    st = c.post("/api/check").json()
    check(st["demand"] is False and "Waiting" in st["reason"], "minimum rest: doesn't restart within 6 minutes")
    clock[0] += 6 * 60
    st = c.post("/api/check").json()
    check(st["demand"] is True, "after the rest, heat again")

    # stale primary → backup (Hive hall 21°) → warm enough
    ha.mock_set("sensor.snug_snug_room_temperature", 19.5, age_s=3 * 3600, device_class="temperature", friendly_name="Snug room temperature")
    clock[0] = time.time() + 30 * 60   # move on so the minimum run doesn't hold it
    controller.changed_at = 0
    st = c.post("/api/check").json()
    check(st["source"] == "climate.thermostat_1" and st["note"] and "hasn't reported" in st["note"], "stale Snug → backup Hive reading used")
    ha.mock_set("sensor.snug_snug_room_temperature", 18.0, device_class="temperature", friendly_name="Snug room temperature")
    clock[0] = time.time()

    # a steady reading still counts as reporting (last_reported moves, last_updated doesn't)
    ha.mock_set("sensor.snug_snug_room_temperature", 18.0, age_s=3 * 3600, device_class="temperature", friendly_name="Snug room temperature")
    ha.mock_states["sensor.snug_snug_room_temperature"]["last_reported"] = ha._now_iso(60)
    th = {t["entity_id"]: t for t in c.get("/api/thermometers").json()["thermometers"]}
    check(th["sensor.snug_snug_room_temperature"]["fresh"] and th["sensor.snug_snug_room_temperature"]["age_min"] <= 2, "steady but reporting → not quiet")
    ha.mock_set("sensor.snug_snug_room_temperature", 18.0, device_class="temperature", friendly_name="Snug room temperature")

    # boost from the app (override)
    st = c.post("/api/boost", json={"temp": 22, "minutes": 60}).json()
    check(st["target"] == 22 and "Boost" in st["target_why"], "app boost: target 22° for an hour")
    st = c.delete("/api/boost").json()
    check(st["target"] == 20, "back to the schedule")
    st = c.post("/api/boost", json={"temp": 21}).json()
    check(st["target"] == 21 and st["override"]["until"] > time.time(), "warmer until the next change")
    c.delete("/api/boost")

    # Away
    ha.mock_set("input_select.house_mode", "Away")
    st = c.post("/api/check").json()
    check(st["target"] == 15 and st["target_why"] == "House is set to Away", "Away → 15°")
    ha.mock_set("input_select.house_mode", "Home")

    # primary choice
    st = c.post("/api/settings", json={"primary": "climate.thermostat_1"}).json()
    check(st["primary"] == "climate.thermostat_1", "primary switched to the Hive")
    st = c.get("/api/state").json()
    check(st["source"] == "climate.thermostat_1" and st["temp"] == 21.0, "now following the hall")

    # leave control → Hive handed back
    ha.mock_calls.clear()
    hive(state="heat", attrs={"preset_mode": "boost", "temperature": 25})
    c.post("/api/settings", json={"mode": "watch"})
    svc = [x["service"] for x in calls()]
    check(svc == ["boost_heating_off", "set_hvac_mode"] and calls("set_hvac_mode")[0]["data"]["hvac_mode"] == "auto",
          f"back to watch → boost off, Hive auto → {svc}")

    # hiding a thermometer
    c.post("/api/settings", json={"hidden": ["sensor.pod_pod_temperature"]})
    th = {t["entity_id"]: t for t in c.get("/api/thermometers").json()["thermometers"]}
    check(th["sensor.pod_pod_temperature"]["shown"] is False and th["sensor.snug_snug_room_temperature"]["shown"], "Pod hidden, others still shown")
    ha.mock_set("sensor.new_zigbee_temperature", 19.9, device_class="temperature", friendly_name="New one")
    th = {t["entity_id"]: t for t in c.get("/api/thermometers").json()["thermometers"]}
    check(th["sensor.new_zigbee_temperature"]["shown"], "a new thermometer shows up by itself")

    # settings validation
    check(c.post("/api/settings", json={"mode": "chaos"}).status_code == 400, "unknown mode refused")
    check(c.post("/api/settings", json={"floor": 25}).status_code == 422, "silly safety net refused")

    # schedule maths: the target in force walks back to the previous day
    for d in range(7):
        c.put(f"/api/schedule/{d}", json={"points": []})
    c.put(f"/api/schedule/{(today - 1) % 7}", json={"points": [{"at": "22:00", "temp": 16.5}]})
    sch = controller.scheduled()
    check(sch["temp"] == 16.5, "yesterday's last change still in force today")
    check(sch["next"] and sch["next"]["temp"] == 16.5, "next change found up to a week ahead")

    # copy
    c.put("/api/schedule/0", json={"points": [{"at": "06:30", "temp": 20}, {"at": "22:30", "temp": 16}]})
    r = c.post("/api/schedule/0/copy", json={"days": [1, 2, 3, 4]}).json()
    check(all(len(d["points"]) == 2 for d in r["days"][:5]), "Monday copied to the weekdays")

    # history and page
    check(len(c.get("/api/history").json()["samples"]) > 5, "history recorded")
    check(c.get("/").status_code == 200 and "app.js" in c.get("/").text, "page served")
    check(c.get("/static/app.js").status_code == 200, "script served")

# ---------------------------------------------------------------- rooms in use (watch only)
async def _rooms_test():
    c2 = control.Controller()
    ev = datetime.fromtimestamp(time.time()).replace(hour=19, minute=0, second=0, microsecond=0).timestamp()
    t = [ev]
    c2.now = lambda: t[0]
    s = db.all_settings()
    st = [{"entity_id": "light.majlis_spots_scaled", "state": "on", "attributes": {"friendly_name": "Majlis spots"}},
          {"entity_id": "media_player.majlis_tv", "state": "off", "attributes": {}},
          {"entity_id": "media_player.kitchen", "state": "paused", "attributes": {}}]
    r = {x["room"]: x for x in await c2.occupancy(s, st)}
    check(r["Majlis"]["in_use"] and r["Majlis"]["on"] == ["Majlis spots"], "a light on puts the Majlis in use")
    check(not r["Kitchen"]["in_use"], "paused music doesn't count as in use")
    st[0]["state"] = "off"
    t[0] += 30 * 60
    r = {x["room"]: x for x in await c2.occupancy(s, st)}
    check(not r["Majlis"]["set_back"], "30 min with nothing on: not yet empty")
    t[0] += 11 * 60
    r = {x["room"]: x for x in await c2.occupancy(s, st)}
    check(r["Majlis"]["set_back"] and any("Majlis: nothing on for 41 min" in e["message"] for e in db.events(20)),
          "41 min with nothing on in the evening: logs it would turn the Majlis down")
    st[1]["state"] = "on"
    r = {x["room"]: x for x in await c2.occupancy(s, st)}
    check(not r["Majlis"]["set_back"] and any("Majlis in use again" in e["message"] for e in db.events(20)),
          "TV back on: logs the Majlis is in use again")
    day = datetime.fromtimestamp(ev).replace(hour=11).timestamp()
    t[0] = day
    st[1]["state"] = "off"
    c3 = control.Controller(); c3.now = lambda: t[0]
    await c3.occupancy(s, st)
    t[0] += 90 * 60
    r = {x["room"]: x for x in await c3.occupancy(s, st)}
    check(not r["Majlis"]["set_back"], "daytime with nothing on: no turn-down (the schedule decides)")

asyncio.run(_rooms_test())


# ---------------------------------------------------------------- radiators (0.2)
async def _radiators_test():
    def valve(slug, name, cur, tgt, action="idle", state="heat"):
        ha.mock_set(f"climate.{slug}_radiator", state, friendly_name=name, current_temperature=cur, temperature=tgt,
                    hvac_action=action, hvac_modes=["off", "auto", "heat"])
        ha.mock_set(f"sensor.{slug}_radiator_local_temperature", cur + 3, device_class="temperature", friendly_name=f"{name} Local temperature")
        ha.mock_set(f"sensor.{slug}_radiator_battery", 100, device_class="battery")
    def thermo(slug, name, t, hum=45, batt=100):
        ha.mock_set(f"sensor.{slug}_thermostat_temperature", t, device_class="temperature", friendly_name=f"{name} Temperature")
        ha.mock_set(f"sensor.{slug}_thermostat_humidity", hum, device_class="humidity")
        ha.mock_set(f"sensor.{slug}_thermostat_battery", batt, device_class="battery")
    valve("kitchen", "Kitchen Radiator", 21.8, 19)
    thermo("kitchen", "Kitchen Thermostat", 21.8)
    ha.mock_set("select.kitchen_radiator_temperature_sensor_select", "remote_temperature")
    valve("hall", "Hall Radiator", 22.1, 25)
    thermo("bar", "Bar Thermostat", 24.8, batt=12)
    c4 = control.Controller()
    rads = {r["slug"]: r for r in await c4.radiators()}
    check(set(rads) == {"kitchen", "hall", "bar", "snug"}, f"rooms found from valves and thermostats (snug via its Velux sensor) → {sorted(rads)}")
    check(rads["snug"]["name"] == "Snug" and rads["snug"]["sensor_only"] and rads["snug"]["borrowed"] == "sensor.snug_snug_room_temperature",
          "snug: a room from its Velux sensor, no valve yet")
    k = rads["kitchen"]
    check(k["name"] == "Kitchen" and k["where"] == "thermostat" and k["humidity"] == 45 and k["linked"] and k["target"] == 19,
          "kitchen: named, reads the room thermostat, linked, target 19")
    check(rads["hall"]["where"] == "radiator" and not rads["hall"]["has_thermostat"], "hall: valve only, read at the radiator")
    check(not rads["bar"]["has_valve"] and rads["bar"]["low_battery"] == ["thermo"], "bar: thermostat only, low battery flagged")
    check(any("Bar thermostat battery is low" in e["message"] for e in db.events(30)), "low battery logged")
    th = {t["entity_id"] for t in await c4.thermometers()}
    check("climate.kitchen_radiator" not in th and "sensor.kitchen_radiator_local_temperature" not in th
          and "sensor.kitchen_thermostat_temperature" in th, "valves and valve-side readings left out of Thermometers")
    valve("kitchen", "Kitchen Radiator", 18.2, 19, action="heating")
    rads = {r["slug"]: r for r in await c4.radiators()}
    check(rads["kitchen"]["heating"] and any("Kitchen radiator is calling for heat" in e["message"] for e in db.events(30)),
          "valve opening is logged as calling for heat")
    ha.mock_calls.clear()
    await c4.set_room_target("kitchen", 20.5)
    sc = calls("set_temperature")
    check(sc and sc[-1]["data"] == {"entity_id": "climate.kitchen_radiator", "temperature": 20.5}, "setting a room's target sets its valve")
    try:
        await c4.set_room_target("bar", 20)
        check(False, "a room with no valve refuses a target")
    except KeyError:
        check(True, "a room with no valve refuses a target")

asyncio.run(_radiators_test())

with TestClient(app) as c:
    r = c.get("/api/radiators").json()
    check(any(x["slug"] == "kitchen" for x in r["rooms"]), "radiators API lists rooms")
    check(c.post("/api/radiators/kitchen/target", json={"temp": 21}).status_code == 200, "radiators API sets a target")
    check(c.post("/api/radiators/bar/target", json={"temp": 21}).status_code == 404, "radiators API refuses a room with no valve")
    check(c.post("/api/radiators/kitchen/target", json={"temp": 45}).status_code == 422, "silly radiator target refused")
    st = c.post("/api/check").json()
    check("radiators" in st and "Kitchen" in st["calling"], "state carries the radiators and who's calling")


# ---------------------------------------------------------------- rooms decide (0.3)
async def _rooms_decide_test():
    for k in list(ha.mock_states):
        if k.startswith(("climate.", "sensor.", "select.")) and k != "climate.thermostat_1":
            ha.mock_states.pop(k)
    hive()
    ha.mock_set("sensor.snug_snug_room_temperature", 21.0, device_class="temperature", friendly_name="Snug room temperature")
    t = [time.time()]
    def room(slug, name, tv, tgt):
        age = time.time() - t[0]
        ha.mock_set(f"climate.{slug}_radiator", "heat", age_s=age, friendly_name=f"{name} Radiator", current_temperature=tv, temperature=tgt, hvac_action="heating" if tv < tgt else "idle")
        ha.mock_set(f"sensor.{slug}_thermostat_temperature", tv, age_s=age, device_class="temperature", friendly_name=f"{name} Thermostat Temperature")
    db.put("strategy", "rooms"); db.put("mode", "watch"); db.put("min_minor_rooms", 2); db.put("room_kinds", {"kitchen": "main"}); db.put("plan_on", False)
    db.put("minor_floor_night", None)   # this test runs on the real clock: keep the day floor whatever the time
    c6 = control.Controller(); c6.now = lambda: t[0]
    room("kitchen", "Kitchen", 20.5, 19); room("utility", "Utility", 19.5, 19); room("hall", "Hall", 21, 19)
    st = await c6.tick()
    check(st["using_rooms"] and not st["demand"] and "warm enough" in st["reason"], f"all rooms warm → no heat ({st['reason']})")
    room("utility", "Utility", 18.0, 19)
    t[0] += 600; st = await c6.tick()
    check(not st["demand"] and st["minor_wanting"] == ["Utility"] and "waits until two smaller rooms are cold" in st["reason"],
          f"one smaller room cold → waits for a second ({st['reason']})")
    room("utility", "Utility", 13.5, 19)
    t[0] += 600; st = await c6.tick()
    check(st["demand"] and st["minor_cold"] == ["utility"] and "below 14°" in st["reason"],
          f"smaller room below its 14° floor → heat on its own ({st['reason']})")
    room("utility", "Utility", 14.2, 19)
    t[0] += 600; st = await c6.tick()
    check(st["demand"] and st["minor_cold"] == ["utility"], "frost floor holds until 0.5° above it")
    room("utility", "Utility", 18.0, 19)
    t[0] += 600; st = await c6.tick()
    check(not st["demand"] and st["minor_cold"] == [], f"back above the floor → waits for a second room again ({st['reason']})")
    # Night frost floor: make "now" fall inside the night window, then 12° is fine at night but not by day.
    from datetime import datetime as _dt
    hh = _dt.fromtimestamp(t[0]).hour
    db.put("night_from", f"{hh:02d}:00"); db.put("day_from", f"{(hh + 2) % 24:02d}:00"); db.put("minor_floor_night", 10.0)
    room("utility", "Utility", 12.0, 19)
    t[0] += 600; st = await c6.tick()
    check(not st["demand"] and st["minor_cold"] == [], f"12° at night is above the 10° night floor → no boiler ({st['reason']})")
    room("utility", "Utility", 9.5, 19)
    t[0] += 600; st = await c6.tick()
    check(st["demand"] and "below 10°" in st["reason"], f"below the night floor → heats on its own ({st['reason']})")
    db.put("night_from", f"{(hh + 3) % 24:02d}:00"); db.put("day_from", f"{(hh + 5) % 24:02d}:00")
    room("utility", "Utility", 12.0, 19)
    t[0] += 600; st = await c6.tick()
    check(st["demand"] and "below 14°" in st["reason"], f"by day the 14° floor applies again ({st['reason']})")
    db.put("night_from", "21:30"); db.put("day_from", "06:00")
    room("hall", "Hall", 18.2, 19)
    t[0] += 600; st = await c6.tick()
    check(st["demand"] and set(st["minor_wanting"]) == {"Utility", "Hall"}, f"two smaller rooms cold → heat ({st['reason']})")
    room("utility", "Utility", 19.5, 19); room("hall", "Hall", 19.5, 19)
    t[0] += 600; st = await c6.tick()
    check(not st["demand"], "smaller rooms warm again → off")
    room("kitchen", "Kitchen", 18.4, 19)
    t[0] += 600; st = await c6.tick()
    check(st["demand"] and st["main_wanting"] == ["Kitchen"], f"one main room cold → heat on its own ({st['reason']})")
    room("kitchen", "Kitchen", 19.3, 19)
    t[0] += 60; st = await c6.tick()
    check(st["demand"] and "protects the boiler" in st["reason"], f"minimum run time respected ({st['reason']})")
    t[0] += 600; st = await c6.tick()
    check(not st["demand"], "kitchen warm and minimum run passed → off")
    room("kitchen", "Kitchen", 18.4, 19)
    t[0] += 600; st = await c6.tick()
    room("kitchen", "Kitchen", 18.9, 19)
    t[0] += 600; st = await c6.tick()
    check(st["demand"], "dead band: kitchen at 18.9 keeps asking until it passes its target")
    room("kitchen", "Kitchen", 19.3, 19)
    t[0] += 600; st = await c6.tick()
    check(not st["demand"], "kitchen past its target → off")
    db.put("room_kinds", {"kitchen": "minor"})
    room("kitchen", "Kitchen", 18.0, 19)
    t[0] += 600; st = await c6.tick()
    check(not st["demand"] and st["minor_wanting"] == ["Kitchen"], f"kitchen marked as a smaller room no longer fires the boiler alone ({st['demand']}, {st['minor_wanting']}, {st['main_wanting']}, {st['reason']})")
    db.put("room_kinds", {"kitchen": "main"})
    for slug in ("kitchen", "utility", "hall"):
        ha.mock_states.pop(f"climate.{slug}_radiator"); ha.mock_states.pop(f"sensor.{slug}_thermostat_temperature")
    t[0] += 600; st = await c6.tick()
    check(not st["using_rooms"] and st["note"] and "backup thermometer" in st["note"], "no rooms reporting → backup thermometer decides")
    db.put("strategy", "thermometer")
    ha.mock_set("sensor.snug_snug_room_temperature", 21.0, device_class="temperature", friendly_name="Snug room temperature")
    t[0] = time.time() + 3600; c6.changed_at = 0
    ha.mock_set("sensor.snug_snug_room_temperature", 21.0, age_s=-3600, device_class="temperature", friendly_name="Snug room temperature")
    st = await c6.tick()
    check(not st["using_rooms"] and st["source"] == db.get("primary"), f"thermometer strategy still works ({st['source']}, {st['note']})")

asyncio.run(_rooms_decide_test())

# ---------------------------------------------------------------- comfort plan (0.4)
async def _plan_test():
    s = db.all_settings() | {"day_from": "06:00", "night_from": "21:30", "main_day": 20.5, "main_night": 17.0,
                             "other_day": 19.0, "other_night": 16.0, "away_temp": 15.0}
    base = datetime.fromtimestamp(time.time()).replace(hour=0, minute=0, second=0, microsecond=0)
    at = lambda h, m=0: (base.replace(hour=h, minute=m)).timestamp()
    p = control.room_plan("main", s, at(14), False)
    check(p["temp"] == 20.5 and p["period"] == "day" and datetime.fromtimestamp(p["until"]).strftime("%H:%M") == "21:30", "main room, afternoon: 20.5° until 21:30")
    p = control.room_plan("minor", s, at(23), False)
    check(p["temp"] == 16.0 and p["period"] == "night" and datetime.fromtimestamp(p["until"]).strftime("%H:%M") == "06:00", "other room, 23:00: 16° until 06:00")
    p1, p2 = control.room_plan("main", s, at(23), False), control.room_plan("main", s, at(3), False)
    check(p1["temp"] == 17.0 and p1["key"] != control.room_plan("main", s, at(14), False)["key"], "main room overnight: 17°")
    check(p2["temp"] == 17.0 and datetime.fromtimestamp(p2["until"]).strftime("%H:%M") == "06:00", "03:00 is still last night, until 06:00")
    check(control.room_plan("main", s, at(14), True)["temp"] == 15.0, "Away: away temperature")
    # guest rooms and the primary suite
    s2 = s | {"guest_empty": 14.0, "primary_morning_from": "06:00", "primary_morning_to": "08:30",
              "primary_morning": 19.0, "primary_day": 17.0, "primary_night": 16.0}
    check(control.room_profile("guest_room_1", {}) == "guest" and control.room_profile("jack_and_jill", {}) == "guest"
          and control.room_profile("primary_suite", {}) == "primary" and control.room_profile("majlis", {}) == "main"
          and control.room_profile("kitchen", {}) == "standard", "room plans guessed from names")
    g = control.room_plan("guest", s2, at(14), False, guests=False)
    check(g["temp"] == 14.0 and g["until"] is None, "guest room, nobody staying: 14°")
    check(control.room_plan("guest", s2, at(14), False, guests=True)["temp"] == 19.0, "guest room, guests staying: normal 19°")
    m = control.room_plan("primary", s2, at(7), False)
    check(m["temp"] == 19.0 and datetime.fromtimestamp(m["until"]).strftime("%H:%M") == "08:30", "primary suite 07:00: 19° warm-up until 08:30")
    d = control.room_plan("primary", s2, at(12), False)
    check(d["temp"] == 17.0 and datetime.fromtimestamp(d["until"]).strftime("%H:%M") == "21:30", "primary suite midday: 17° until 21:30")
    n = control.room_plan("primary", s2, at(23), False)
    check(n["temp"] == 16.0 and datetime.fromtimestamp(n["until"]).strftime("%H:%M") == "06:00", "primary suite overnight: 16° until the 06:00 warm-up")

    check(control.room_kind("majlis", {}) == "main" and control.room_kind("office", {}) == "main" and control.room_kind("dining_room", {}) == "main"
          and control.room_kind("kitchen", {}) == "minor" and control.room_kind("alisons_office", {}) == "minor", "main rooms: Majlis, office, snug, dining")

    # control mode: the plan is sent to the valve, a hand change holds, the next period resets it
    db.put("strategy", "rooms"); db.put("mode", "control"); db.put("plan_on", True); db.put("room_kinds", {})
    for k, v in (("day_from", "06:00"), ("night_from", "21:30"), ("main_day", 20.5), ("main_night", 17.0), ("other_day", 19.0), ("other_night", 16.0)):
        db.put(k, v)
    t = [at(14)]
    c7 = control.Controller(); c7.now = lambda: t[0]
    def setv(slug, tv, tgt):
        age = time.time() - t[0]
        ha.mock_set(f"climate.{slug}_radiator", "heat", age_s=age, friendly_name=f"{slug.title()} Radiator", current_temperature=tv, temperature=tgt, hvac_action="idle")
        ha.mock_set(f"sensor.{slug}_thermostat_temperature", tv, age_s=age, device_class="temperature", friendly_name=f"{slug.title()} Thermostat Temperature")
    setv("majlis", 20.0, 19)
    ha.mock_calls.clear()
    rads = {r["slug"]: r for r in await c7.radiators()}
    sc = [x for x in calls("set_temperature") if x["data"]["entity_id"] == "climate.majlis_radiator"]
    check(sc and sc[-1]["data"]["temperature"] == 20.5 and rads["majlis"]["judged_against"] == 20.5, "control: Majlis valve set to its 20.5° plan")
    setv("majlis", 20.0, 22.0)            # a person turns it up
    t[0] += 300; ha.mock_calls.clear()
    rads = {r["slug"]: r for r in await c7.radiators()}
    check(rads["majlis"]["override"] and not calls("set_temperature") and rads["majlis"]["judged_against"] == 22.0, "a hand change holds until the next change")
    c7b = control.Controller(); c7b.now = lambda: t[0]; ha.mock_calls.clear()
    rads = {r["slug"]: r for r in await c7b.radiators()}
    check(rads["majlis"]["override"] and not calls("set_temperature"), "a hand change is kept when the app restarts")
    t[0] = at(22); ha.mock_calls.clear()
    setv("majlis", 20.0, 22.0)
    rads = {r["slug"]: r for r in await c7.radiators()}
    sc = calls("set_temperature")
    check(sc and sc[-1]["data"]["temperature"] == 17.0 and not rads["majlis"]["override"], "at 21:30 the plan takes over again: 17° overnight")

    # manual hold: the plan leaves the valve alone across a plan change, until handed back
    t[0] = at(14); setv("majlis", 20.0, 23.0); db.put("rooms_manual", ["majlis"]); ha.mock_calls.clear()
    rads = {r["slug"]: r for r in await c7.radiators()}
    check(rads["majlis"]["manual"] and not calls("set_temperature") and rads["majlis"]["judged_against"] == 23.0, "held manually: the valve keeps 23°, judged against it")
    t[0] = at(22); ha.mock_calls.clear()
    rads = {r["slug"]: r for r in await c7.radiators()}
    check(not calls("set_temperature") and rads["majlis"]["manual"], "held manually: the 21:30 plan change doesn't touch it")
    db.put("rooms_manual", []); c7.pushed.pop("majlis", None); ha.mock_calls.clear()
    rads = {r["slug"]: r for r in await c7.radiators()}
    sc = calls("set_temperature")
    check(sc and sc[-1]["data"]["temperature"] == 17.0 and not rads["majlis"]["manual"], "back to plan: the valve goes straight to the 17° night plan")
    db.put("mode", "watch"); db.put("pushed", {})      # the app forgets what the plan last set when the mode changes
    c8 = control.Controller(); c8.now = lambda: t[0]; ha.mock_calls.clear()
    setv("majlis", 20.0, 22.0)
    rads = {r["slug"]: r for r in await c8.radiators()}
    check(not calls("set_temperature") and rads["majlis"]["judged_against"] == 17.0, "watching: valve left alone, room judged against the plan")
    for slug in ("majlis",):
        ha.mock_states.pop(f"climate.{slug}_radiator"); ha.mock_states.pop(f"sensor.{slug}_thermostat_temperature")
    # the snug, by its Velux sensor, asks for heat against its main-room plan and fires the boiler on its own
    t[0] = at(14)
    ha.mock_set("sensor.snug_snug_room_temperature", 18.0, age_s=time.time() - t[0], device_class="temperature", friendly_name="Snug room temperature")
    c9 = control.Controller(); c9.now = lambda: t[0]
    st = await c9.tick()
    sn = next(r for r in st["radiators"] if r["slug"] == "snug")
    check(sn["wants_heat"] and sn["judged_against"] == 20.5 and "Snug" in st["main_wanting"] and st["demand"],
          f"snug at 18° vs its 20.5° plan wants heat and fires the boiler ({st['reason']})")

asyncio.run(_plan_test())


# ---------------------------------------------------------------- per-room guest occupancy (0.5.3)
async def _guest_rooms_test():
    from datetime import datetime as _dt
    db.put("plan_on", True); db.put("guest_empty", 16.0); db.put("other_day", 19.0)
    db.put("day_from", "06:00"); db.put("night_from", "21:30")
    for slug, name in (("guest_room_1", "Guest Room 1 Radiator"), ("guest_room_2", "Guest Room 2 Radiator")):
        ha.mock_set(f"climate.{slug}_radiator", "heat", friendly_name=name, current_temperature=18.0, temperature=19,
                    hvac_action="idle", hvac_modes=["off", "auto", "heat"])
        ha.mock_set(f"sensor.{slug}_radiator_battery", 100, device_class="battery")
    ha.mock_set("input_boolean.guests_staying", "on")
    ha.mock_set("input_boolean.guest_room_1_occupied", "on")
    ha.mock_set("input_boolean.guest_room_2_occupied", "off")
    c = control.Controller()
    noon = _dt.now().replace(hour=14, minute=0, second=0, microsecond=0).timestamp()
    c.now = lambda: noon
    rads = {r["slug"]: r for r in await c.radiators(log_changes=False)}
    check(rads["guest_room_1"]["plan"] == 19.0, f"guest room 1 occupied → normal plan ({rads['guest_room_1']['plan']})")
    check(rads["guest_room_2"]["plan"] == 16.0 and rads["guest_room_2"]["plan_label"] == "room not in use",
          f"guest room 2 not in use → 16° even with guests staying ({rads['guest_room_2']['plan']}, {rads['guest_room_2']['plan_label']})")
    ha.mock_set("input_boolean.guest_room_2_occupied", "on")
    rads = {r["slug"]: r for r in await c.radiators(log_changes=False)}
    check(rads["guest_room_2"]["plan"] == 19.0, "guest room 2 marked occupied → normal plan")

asyncio.run(_guest_rooms_test())


async def _room_off_test():
    from datetime import datetime as _dt
    db.put("room_off_temp", 16.0); db.put("room_kinds", {"guest_room_1": "main"})
    noon = _dt.now().replace(hour=14, minute=0, second=0, microsecond=0).timestamp()
    ha.mock_set("climate.guest_room_1_radiator", "heat", age_s=time.time() - noon, friendly_name="Guest Room 1 Radiator", current_temperature=12.0,
                temperature=19, hvac_action="heating", hvac_modes=["off", "auto", "heat"])
    ha.mock_set("input_boolean.guest_room_1_occupied", "on")
    c = control.Controller()
    c.now = lambda: noon
    db.put("rooms_off", [])
    r = {x["slug"]: x for x in await c.radiators(log_changes=True)}["guest_room_1"]
    check(r["wants_heat"] and not r["off"], "cold room with heating on asks for heat")
    check(r["occupied"] is True and r["occupied_entity"] == "input_boolean.guest_room_1_occupied", "occupied switch reported")
    db.put("rooms_off", ["guest_room_1"])
    r = {x["slug"]: x for x in await c.radiators(log_changes=True)}["guest_room_1"]
    check(r["off"] and r["plan"] == 16.0 and r["plan_label"] == "heating off", f"room off → held at 16° ({r['plan']}, {r['plan_label']})")
    check(not r["counted"] and not r["wants_heat"], "room off never asks for heat, even when cold")
    db.put("rooms_off", [])

asyncio.run(_room_off_test())


def _energy_test():
    from app import energy
    ser = [(0, 100.0), (50, 110.0), (100, 130.0)]
    check(energy._value_at(ser, 60) == 110.0 and energy._value_at(ser, -5) == 100.0, "meter value at a time")
    on = [(0, True), (30, False), (60, True)]
    secs = energy._time_weighted(on, 0, 90, lambda v: 1 if v else 0)
    check(abs(secs - 60) < 0.01, f"boiler on-time adds up ({secs})")
    st = [{"entity_id": "sensor.octopus_gas_x_current_accumulative_consumption_kwh", "state": "1", "attributes": {"unit_of_measurement": "kWh", "state_class": "total_increasing"}},
          {"entity_id": "sensor.octopus_gas_x_current_total_consumption_kwh", "state": "1", "attributes": {"unit_of_measurement": "kWh", "state_class": "total_increasing"}},
          {"entity_id": "sensor.power", "state": "1", "attributes": {"unit_of_measurement": "kWh", "state_class": "total_increasing"}}]
    db.put("gas_entity", "")
    check(energy.find_gas_entity(st) == "sensor.octopus_gas_x_current_total_consumption_kwh", "finds the gas meter")

_energy_test()


def _claude_test():
    import json as _j
    from app import review
    review.init()
    seen = {}
    def fake(domain, service, data):
        seen["brief"] = data["instructions"]
        return {"data": "Here you go: " + _j.dumps({
            "headline": "Warm and steady; the utility is the outlier.",
            "thinking": ["Main rooms 20.2 to 20.9 degrees against a 20 degree plan.", "Utility at 13.8 degrees while set to 19."],
            "decision": "Lower the main-room day temperature by half a degree.",
            "answer": "",
            "suggestions": [{"title": "Main rooms 19.5 by day", "why": "They sit above plan.", "change": {"setting": "main_day", "value": 19.5}},
                            {"title": "Set main rooms to 35 degrees", "why": "bad", "change": {"setting": "main_day", "value": 35}},
                            {"title": "Switch the bar off", "why": "Not used midweek.", "change": {"room": "bar", "setting": "off", "value": True}}],
            "todos": [{"title": "Check the utility window for a draught", "why": "It loses 1 degree an hour.", "priority": "high"}],
            "resolve": []})}
    ha.mock_response = fake
    ha.mock_set("climate.bar_radiator", "heat", friendly_name="Bar Radiator", current_temperature=19.0, temperature=19, hvac_action="idle")
    client = TestClient(app)
    r = asyncio.run(review.run(controller, "on request", "Is the utility OK?"))
    check(r["ok"] == 1 and r["headline"].startswith("Warm"), "a review is stored with its headline")
    check("Peter asks: Is the utility OK?" in seen["brief"] and "Rooms now:" in seen["brief"], "the brief carries the rooms and Peter's question")
    its = {i["title"]: i for i in review.items(review.OPEN)}
    check(its["Main rooms 19.5 by day"]["change"] == {"setting": "main_day", "value": 19.5}, "a valid suggestion keeps its change")
    check(its["Set main rooms to 35 degrees"]["change"] is None, "an out-of-range change is dropped (advice only)")
    check(its["Check the utility window for a draught"]["kind"] == "todo" and its["Check the utility window for a draught"]["priority"] == "high", "a job for Peter is stored")
    asyncio.run(review.run(controller, "scheduled"))
    check(len([i for i in review.items(review.OPEN) if i["title"] == "Main rooms 19.5 by day"]) == 1, "the same suggestion isn't added twice")
    check("Main rooms 19.5 by day" in seen["brief"], "open items are shown to Claude next time")
    rr = client.post(f"/api/claude/items/{its['Check the utility window for a draught']['id']}", json={"status": "dismissed"})
    check(rr.status_code == 400, "dismissing needs a reason")
    rr = client.post(f"/api/claude/items/{its['Check the utility window for a draught']['id']}", json={"status": "dismissed", "reason": "Window is new; it's the extractor fan"})
    check(rr.status_code == 200 and rr.json()["status"] == "dismissed", "dismiss with a reason")
    rr = client.post(f"/api/claude/items/{its['Main rooms 19.5 by day']['id']}", json={"status": "applied"})
    check(rr.status_code == 200 and db.get("main_day") == 19.5, f"applying a suggestion changes the setting ({db.get('main_day')})")
    rr = client.post(f"/api/claude/items/{its['Switch the bar off']['id']}", json={"status": "applied"})
    check(rr.status_code == 200 and "bar" in (db.get("rooms_off") or []), "applying a room suggestion switches the room off")
    db.put("rooms_off", [])
    rr = client.post(f"/api/claude/items/{its['Set main rooms to 35 degrees']['id']}", json={"status": "applied"})
    check(rr.status_code == 400, "advice-only suggestions can't be applied")
    asyncio.run(review.run(controller, "scheduled"))
    check("extractor fan" in seen["brief"], "dismissal reasons are shown to Claude next time")
    st = client.get("/api/claude").json()
    check(len(st["reviews"]) == 3 and any(i["change_text"] for i in st["items"]), "the Claude screen gets reviews and items")
    ha.mock_response = lambda *a: {"data": "sorry, no JSON"}
    try:
        asyncio.run(review.run(controller, "scheduled")); bad = False
    except Exception:
        bad = True
    check(bad and review.reviews(1)[0]["ok"] == 0, "a broken reply is recorded as a failed review")
    ha.mock_response = None

_claude_test()


def _lock_test():
    client = TestClient(app)
    for slug in ("kitchen", "majlis"):
        ha.mock_set(f"climate.{slug}_radiator", "heat", friendly_name=f"{slug.title()} Radiator", current_temperature=20.0, temperature=19, hvac_action="idle")
        ha.mock_set(f"switch.{slug}_radiator_child_lock", "off")
    rooms = {r["slug"]: r for r in client.get("/api/radiators").json()["rooms"]}
    check(rooms["kitchen"]["locked"] is False and rooms["kitchen"]["lock_entity"] == "switch.kitchen_radiator_child_lock", "dial lock state is reported")
    r = client.post("/api/locks", json={"on": True})
    rooms = {r["slug"]: r for r in client.get("/api/radiators").json()["rooms"]}
    check(r.json()["count"] >= 2 and rooms["kitchen"]["locked"] and rooms["majlis"]["locked"], "lock all locks every valve")
    client.post("/api/radiators/majlis/lock", json={"on": False})
    rooms = {r["slug"]: r for r in client.get("/api/radiators").json()["rooms"]}
    check(rooms["kitchen"]["locked"] and rooms["majlis"]["locked"] is False, "one room can be unlocked on its own")

_lock_test()


async def _steady_room_test():
    """Home Assistant doesn't move last_updated or last_reported when a Zigbee reading repeats, so a room at a
    steady temperature looked silent after 90 minutes and stopped counting (Snug, 30 Dec 2026)."""
    db.put("rooms_off", []); db.put("rooms_manual", []); db.put("room_sensors", {})
    db.put("stale_minutes", 90)
    c = control.Controller()
    def room(slug, temp_age, hum_age, valve_age):
        ha.mock_set(f"climate.{slug}_radiator", "heat", age_s=valve_age * 60, friendly_name=f"{slug.title()} Radiator",
                    current_temperature=18.0, temperature=20, hvac_action="idle")
        ha.mock_set(f"sensor.{slug}_thermostat_temperature", 18.0, age_s=temp_age * 60, device_class="temperature",
                    friendly_name=f"{slug.title()} Thermostat Temperature")
        ha.mock_set(f"sensor.{slug}_thermostat_humidity", 45, age_s=hum_age * 60)
    async def get(slug):
        return {x["slug"]: x for x in await c.radiators(log_changes=False)}[slug]
    room("steadya", 300, 17, 300)
    r = await get("steadya")
    check(r["thermostat_fresh"] and r["counted"] and r["where"] == "thermostat", "steady temperature, humidity still moving: the room counts")
    room("steadyb", 150, 150, 150)
    r = await get("steadyb")
    check(r["counted"] and r["wants_heat"], "everything steady for 2.5 hours: the room still counts")
    room("steadyc", 300, 300, 300)
    r = await get("steadyc")
    check(not r["counted"] and not r["wants_heat"], "nothing at all for 5 hours: the room stops counting")
    ha.mock_set("climate.steadya_radiator", "unavailable", friendly_name="Steadya Radiator")
    r = await get("steadya")
    check(not r["counted"], "an unavailable valve never counts")
    for k in [k for k in ha.mock_states if "steady" in k]:
        del ha.mock_states[k]

asyncio.run(_steady_room_test())


async def _shut_valve_test():
    """A cold room whose radiator valve is shut can't be warmed: don't run the boiler for it, and say so."""
    for k in list(ha.mock_states):
        if k.startswith(("climate.", "sensor.", "select.", "number.")) and k != "climate.thermostat_1":
            ha.mock_states.pop(k)
    hive()
    t = [time.time()]
    def room(slug, tv, tgt, action):
        age = time.time() - t[0]
        name = slug.replace("_", " ").title()
        ha.mock_set(f"climate.{slug}_radiator", "heat", age_s=age, friendly_name=f"{name} Radiator", current_temperature=tv, temperature=tgt, hvac_action=action)
        ha.mock_set(f"sensor.{slug}_thermostat_temperature", tv, age_s=age, device_class="temperature", friendly_name=f"{name} Thermostat Temperature")
    for k, v in {"strategy": "rooms", "mode": "watch", "min_minor_rooms": 2, "room_kinds": {}, "plan_on": False, "room_hysteresis": 0.4,
                 "room_overshoot": 0.2, "minor_floor": 14.0, "minor_floor_night": 14.0, "rooms_off": [], "rooms_manual": []}.items():
        db.put(k, v)
    k7 = control.Controller(); k7.now = lambda: t[0]
    get = lambda st, slug: next(r for r in st["radiators"] if r["slug"] == slug)  # noqa: E731
    def count(text): return sum(text in e["message"] for e in db.events(200))

    room("office", 19.3, 20, "idle"); room("hall", 21, 19, "idle")
    st = await k7.tick()
    check(st["demand"] and not get(st, "office")["stuck"], "a room that has just gone cold gets a few minutes for its valve to open")
    t[0] += 10 * 60; room("office", 19.3, 20, "heating"); st = await k7.tick()
    check(st["demand"] and not get(st, "office")["stuck"], "the valve opens: heat carries on")
    t[0] += 30 * 60; room("office", 19.3, 20, "idle"); st = await k7.tick()
    check(st["demand"], "the valve shuts while still cold: a few minutes' grace again")
    ha.mock_set("number.office_radiator_temperature_accuracy", -1.0)
    for _ in range(4):
        t[0] += 5 * 60; room("office", 19.3, 20, "idle"); st = await k7.tick()
    r = get(st, "office")
    check(not st["demand"] and r["stuck"] and not r["wants_heat"], f"still shut after that: no boiler for it ({st['reason']})")
    check("Office" in st["reason"] and "valve" in st["reason"] and st["stuck"] == ["Office"], "and the reason says which valve")
    check("1.0° below" in r["stuck_why"], f"it explains a valve set to open late ({r['stuck_why']})")
    n = count("Not running the boiler")
    t[0] += 60; room("office", 19.3, 20, "idle"); await k7.tick()
    check(n == 1 and count("Not running the boiler") == 1, "logged once, not every minute")
    check({x["slug"]: x for x in await k7.radiators(log_changes=False)}["office"]["stuck"], "the Rooms screen sees the same")
    t[0] += 6 * 60; room("office", 19.3, 20, "heating"); st = await k7.tick()
    check(st["demand"] and not get(st, "office")["stuck"] and st["stuck"] == [], "the valve opens after all: heat straight away")

    # nearly at its target and the valve has closed: that's warm enough, so don't hold out for the last fraction
    t[0] += 10 * 60; room("office", 19.9, 20, "idle"); await k7.tick()
    t[0] += 6 * 60; room("office", 19.9, 20, "idle"); st = await k7.tick()
    check(not st["demand"] and not get(st, "office")["stuck"], f"valve closed just short of the target: done, and not a fault ({st['reason']})")

    # a new plan period: the valve was shut for hours, but that was right until now
    t[0] += 5 * 3600; room("office", 17, 17, "idle"); await k7.tick()
    t[0] += 3 * 3600; room("office", 17, 20, "idle"); st = await k7.tick()
    check(st["demand"] and not get(st, "office")["stuck"], "the morning step up isn't mistaken for a stuck valve")
    for _ in range(4):
        t[0] += 5 * 60; room("office", 17, 20, "idle"); room("hall", 13, 19, "idle"); st = await k7.tick()
    check(st["demand"] and "below 14°" in st["reason"], "the frost floor still turns the boiler on, whatever the valve says")

    # a room that only asks when it's very cold
    db.put("room_kinds", {"utility": "floor"})
    room("office", 20.5, 20, "idle"); room("hall", 18, 19, "heating"); room("utility", 14.6, 19, "heating")
    for _ in range(4):
        t[0] += 10 * 60; room("office", 20.5, 20, "idle"); room("hall", 18, 19, "heating"); room("utility", 14.6, 19, "heating"); st = await k7.tick()
    check(not st["demand"] and st["minor_wanting"] == ["Hall"] and st["floor_wanting"] == ["Utility"], f"it doesn't count as one of the two cold rooms ({st['reason']})")
    t[0] += 10 * 60; room("hall", 20, 19, "idle"); room("utility", 14.6, 19, "heating"); st = await k7.tick()
    check(not st["demand"] and "Utility" in st["reason"] and "below 14°" in st["reason"], f"on its own it says when it would ({st['reason']})")
    t[0] += 10 * 60; room("hall", 20, 19, "idle"); room("utility", 13.8, 19, "heating"); st = await k7.tick()
    check(st["demand"] and st["minor_cold"] == ["utility"], "below the floor it turns the boiler on by itself")

asyncio.run(_shut_valve_test())

async def _valve_care_test():
    """A valve's lost "open" message, and the opening point a firmware update resets."""
    for k in list(ha.mock_states):
        if k.startswith(("climate.", "sensor.", "select.", "number.")) and k != "climate.thermostat_1":
            ha.mock_states.pop(k)
    hive()
    t = [time.time()]
    def room(tv, action, acc=None):
        age = time.time() - t[0]
        ha.mock_set("climate.office_radiator", "heat", age_s=age, friendly_name="Office Radiator", current_temperature=tv, temperature=20, hvac_action=action)
        ha.mock_set("sensor.office_thermostat_temperature", tv, age_s=age, device_class="temperature", friendly_name="Office Thermostat Temperature")
        if acc is not None:
            ha.mock_set("number.office_radiator_temperature_accuracy", acc, age_s=age)
    for k, v in {"mode": "control", "plan_on": True, "room_kinds": {"office": "main"}, "main_day": 20, "main_night": 20, "rooms_off": [], "rooms_manual": []}.items():
        db.put(k, v)
    k8 = control.Controller(); k8.now = lambda: t[0]
    asks = lambda: [c for c in ha.mock_calls if c["domain"] == "mqtt"]  # noqa: E731
    sets = lambda: [c for c in ha.mock_calls if c["domain"] == "number"]  # noqa: E731
    said = lambda: sum("Put back to 0.4°" in e["message"] for e in db.events(200))  # noqa: E731
    ha.mock_calls.clear()

    room(18, "idle", -0.4); await k8.tick()
    t[0] += 60; room(18, "idle"); await k8.tick()
    check(asks() == [] and sets() == [], "a valve gets a few minutes before it's asked; a right setting is left alone")
    t[0] += 3 * 60; room(18, "idle"); await k8.tick()
    check(len(asks()) == 1 and asks()[0]["data"]["topic"] == "zigbee2mqtt/Office Radiator/get" and "running_state" in asks()[0]["data"]["payload"], f"then it's asked what it's doing {asks()}")
    t[0] += 60; room(18, "idle"); await k8.tick()
    check(len(asks()) == 1, "not every minute")
    for _ in range(15):
        t[0] += 60; room(18, "idle"); st = await k8.tick()
    check(st["stuck"] == ["Office"] and len(asks()) >= 3, "no answer: it counts as shut, and is still asked")
    t[0] += 60; room(18, "heating"); st = await k8.tick(); n = len(asks())
    check(st["stuck"] == [] and st["demand"], "it answers: heat straight away")
    t[0] += 20 * 60; room(20.5, "idle"); await k8.tick(); t[0] += 20 * 60; room(20.5, "idle"); await k8.tick()
    check(len(asks()) == n, "a warm room's valve is right to be shut: not asked")

    room(20.5, "idle", -1.0); await k8.tick()
    check([c["data"] for c in sets()] == [{"entity_id": "number.office_radiator_temperature_accuracy", "value": -0.4}] and said() == 1, f"reset by an update: put back and logged {sets()}")
    room(20.5, "idle", -1.0); await k8.tick()
    check(len(sets()) == 1, "asleep and not taken yet: no nagging")
    t[0] += 16 * 60; room(20.5, "idle", -1.0); await k8.tick()
    check(len(sets()) == 2 and said() == 1, "tried again later, logged once")
    t[0] += 16 * 60; room(20.5, "idle", "unavailable"); await k8.tick()
    check(len(sets()) == 2, "nothing sent while the valve is offline")
    db.put("valve_opens_at", None); room(20.5, "idle", -1.0); await k8.tick()
    check(len(sets()) == 2, "the setting can be turned off"); db.put("valve_opens_at", -0.4)
    db.put("mode", "watch"); t[0] += 3600; room(18, "idle", -1.0)
    for _ in range(6):
        t[0] += 60; room(18, "idle", -1.0); await k8.tick()
    check(len(sets()) == 2 and len(asks()) == n, "only watching: valves aren't touched")

asyncio.run(_valve_care_test())
with TestClient(app) as c:
    check(c.post("/api/settings", json={"room_kinds": {"utility": "floor"}}).status_code == 200, "the new room type can be chosen")
    check(c.post("/api/settings", json={"room_kinds": {"utility": "attic"}}).status_code == 400, "an unknown one can't")

print(f"\n{len(fails)} failures")
sys.exit(1 if fails else 0)
