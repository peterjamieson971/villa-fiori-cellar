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
    check(set(rads) == {"kitchen", "hall", "bar"}, f"rooms found from valves and thermostats → {sorted(rads)}")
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
        ha.mock_set(f"climate.{slug}_radiator", "heat", age_s=age, friendly_name=f"{name} Radiator", current_temperature=tv, temperature=tgt, hvac_action="idle")
        ha.mock_set(f"sensor.{slug}_thermostat_temperature", tv, age_s=age, device_class="temperature", friendly_name=f"{name} Thermostat Temperature")
    db.put("strategy", "rooms"); db.put("mode", "watch"); db.put("min_minor_rooms", 2); db.put("room_kinds", {})
    c6 = control.Controller(); c6.now = lambda: t[0]
    room("kitchen", "Kitchen", 20.5, 19); room("utility", "Utility", 19.5, 19); room("hall", "Hall", 21, 19)
    st = await c6.tick()
    check(st["using_rooms"] and not st["demand"] and "warm enough" in st["reason"], f"all rooms warm → no heat ({st['reason']})")
    room("utility", "Utility", 18.0, 19)
    t[0] += 600; st = await c6.tick()
    check(not st["demand"] and st["minor_wanting"] == ["Utility"] and "only fire the boiler when 2 ask" in st["reason"],
          f"one smaller room cold → waits for a second ({st['reason']})")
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
    db.put("room_kinds", {})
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

print(f"\n{len(fails)} failures")
sys.exit(1 if fails else 0)
