"""Tests for House Tools, against a pretend house. Run: python3 tests/test_tools.py"""
import asyncio
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
tmp = tempfile.mkdtemp()
os.environ.update(TOOLS_DB=os.path.join(tmp, "t.db"), TOOLS_OPTIONS=os.path.join(tmp, "o.json"), TOOLS_SIDEBAR="testclient", TOOLS_NO_LISTEN="1")

from fastapi.testclient import TestClient  # noqa: E402

from app import ha, main, privacy, store, tools  # noqa: E402

fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


NOW = datetime.now(timezone.utc)


def ago(h):
    return (NOW - timedelta(hours=h)).isoformat()


def st(eid, state, name=None, h=2.0, **a):
    return {"entity_id": eid, "state": state, "attributes": {"friendly_name": name or eid, **a}, "last_changed": ago(h), "last_updated": ago(h)}


STATES = [
    st("light.snug_switch", "on", "Snug lights", brightness=128), st("light.majlis_spots", "off", "Majlis spots"),
    st("cover.main_gd", "closed", "Garage door"), st("switch.hall_standing_light", "on", "Hall standing light"),
    st("climate.snug_radiator", "heat", "Snug Radiator", current_temperature=20.3, temperature=20, hvac_action="heating"),
    st("sensor.office_thermostat_temperature", "19.6", "Office Thermostat Temperature", unit_of_measurement="°C", device_class="temperature"),
    st("sensor.snug_battery", "9", "Snug Radiator Battery", unit_of_measurement="%", device_class="battery"),
    st("input_text.advanced_pin", "4821", "Advanced PIN"), st("input_text.new_code", "9911", "Code box", mode="password"),
    st("sensor.guest_wifi", "3", "Guest Wi-Fi", password="blue-otter-lamp", clients=["Ryan phone"], blocked=False),
    st("image.apj_guest_qr_code", "x", "Guest QR"), st("camera.driveway", "recording", "Driveway", access_token="abcdef"),
    st("device_tracker.ryan_phone", "home", "Ryan phone"),
    st("binary_sensor.guest_room_1_motion", "on", "Guest room 1 motion", device_class="motion"),
    st("media_player.guest_room_1_tv", "playing", "Guest TV", media_title="A film"),
    st("input_boolean.guest_room_1_occupied", "on", "Guest room 1 occupied"), st("input_select.house_mode", "Home", "House mode"),
    st("person.peter", "home", "Peter", latitude=55.9, longitude=-4.0),
    st("automation.hall_light_at_dusk", "on", "Hall light at dusk", id="hall1", last_triggered=ago(3)),
    st("weather.home", "cloudy", "Home", temperature=3.1, humidity=90, wind_speed=12, wind_speed_unit="mph"),
    st("todo.shopping_list", "2", "Shopping List"), st("switch.unifi_network_stagger_inn_closed", "on", "Stagger Inn closed"),
    st("sensor.dead_a", "unavailable", "Dead A"), st("sensor.dead_b", "unavailable", "Dead B"),
    st("light.copy", "unavailable", "Hall light copy"), st("media_player.cast", "unavailable", "Bar TV"), st("media_player.cast2", "off", "Pod TV"),
    st("media_player.snug_set", "on", "Snug TV Snug TV", source="HDMI"), st("media_player.guest_set", "on", "Guest Room TV"),
    st("media_player.hub_bar", "on", "Bar TV output", source="CCTV"),
    st("update.valve", "on", "Valve update"),
]
sent = []


def fake(kind, *a):
    sent.append((kind, *a))
    if kind == "states":
        return STATES
    if kind == "config":
        return {"time_zone": "Europe/London"}
    if kind == "history":
        if a[0].startswith("sensor."):
            return [{"state": str(v), "last_changed": ago(h)} for h, v in ((20, 23.0), (10, 21.5), (4, 20.0), (1, 19.6))]
        return [{"state": v, "last_changed": ago(h)} for h, v in ((20, "off"), (3, "on"))]
    if kind == "ask":
        if a[0] == "todo":
            return {"items": [{"summary": "Milk"}, {"summary": "Bread"}]}
        return {"forecast": [{"datetime": ago(-h), "condition": "rainy", "temperature": 4, "templow": 1, "precipitation": 2, "wind_speed": 20} for h in range(1, 4)]}
    if kind == "heating":
        if a[0] == "state":
            return {"mode": "control", "reason": "Utility wants heat", "boiler": {"firing": True}, "min_minor_rooms": 2, "minor_floor": 12, "minor_floor_night": 10}
        if a[0] == "radiators":
            return {"rooms": [{"slug": "snug", "name": "Snug", "has_valve": True, "temp": 20.3, "target": 20, "plan": 20, "kind": "main", "wants_heat": False, "valve_ok": True, "manual": True}]}
        if a[0] == "events":
            return {"events": [{"ts": time.time() - 600, "message": "Snug radiator is warm enough"}]}
        if a[0] == "energy":
            return {"today": {"gas_kwh": 93, "outside": 3.1, "boiler_h": 14.6}, "days": [{"label": "Tue 29 Dec", "gas_kwh": 97.5, "outside": 5, "kwh_per_hdd": 10.2, "partial": False}, {"label": "Wed", "gas_kwh": 93, "partial": True}]}
        return {"outside": 3.1, "firing": True, "rooms_wanting": ["Utility"], "floors": [{"rooms": [
            {"name": "Snug", "temp": 20.3, "heat": {"slug": "snug"}, "lights": [{"name": "Overhead", "state": "on"}], "media": [{"name": "Snug TV", "state": "off"}, {"name": "Sonos", "state": "playing", "title": "Song"}], "covers": [{"name": "Roof", "state": "open"}]},
            {"name": "Guest room 1", "temp": 19, "heat": {"slug": "g"}, "lights": [], "media": [{"name": "Guest TV", "state": "playing", "title": "A film"}], "covers": []}]}]}
    cmd = a[0]
    if cmd == "config/area_registry/list":
        return [{"area_id": "s", "name": "Snug Room"}, {"area_id": "h", "name": "Hall"}, {"area_id": "l", "name": "Living Room"}]
    if cmd == "config/device_registry/list":
        return [{"id": "d6", "name": "Snug TV"}, {"id": "d7", "name": "Guest Room TV"}, {"id": "d8", "name": "MHUB"}, {"id": "d3", "name": "Hall light", "area_id": "h"}, {"id": "d4", "name": "Bar TV"}, {"id": "d5", "name": "Pod TV"}, {"id": "d1", "name": "Dead thing", "area_id": "h"}, {"id": "d2", "name": "Snug Radiator", "area_id": "s"}]
    if cmd == "config/entity_registry/list":
        r = {"light.snug_switch": ("s", None), "switch.hall_standing_light": ("h", None), "light.majlis_spots": ("l", None),
             "sensor.dead_a": (None, "d1"), "sensor.dead_b": (None, "d1"), "climate.snug_radiator": (None, "d2")}
        return [{"entity_id": k, "area_id": v[0], "device_id": v[1], "platform": "test"} for k, v in r.items()] + [
            {"entity_id": "light.copy", "device_id": "d3", "platform": "smartthings"}, {"entity_id": "media_player.cast", "device_id": "d4", "platform": "cast"},
            {"entity_id": "media_player.snug_set", "device_id": "d6", "platform": "samsungtv"},
            {"entity_id": "media_player.guest_set", "device_id": "d7", "platform": "samsungtv"}, {"entity_id": "media_player.hub_bar", "device_id": "d8", "platform": "mhub"},
            {"entity_id": "media_player.cast2", "device_id": "d5", "platform": "cast"}]
    if cmd == "logbook/get_events":
        return [{"when": time.time() - 7200, "state": "on", "context_entity_id": "automation.hall_light_at_dusk", "context_entity_id_name": "Hall light at dusk", "context_event_type": "automation_triggered", "context_source": "sunset"},
                {"when": time.time() - 600, "state": "off", "context_user_id": "abc"}]
    if cmd == "trace/list":
        return [{"timestamp": {"start": ago(3)}, "script_execution": "failed_conditions", "trigger": "sun set"}]
    if cmd == "automation/config":
        return {"config": {"alias": "Hall light at dusk", "actions": [{"action": "rest_command.x", "data": {"api_key": "sk-ant-REAL", "url": "https://u:pw@x.test/a"}}]}}
    if cmd == "repairs/list_issues":
        return {"issues": [{"domain": "octopus", "issue_id": "x", "translation_key": "manual_service"}]}
    if cmd == "system_log/list":
        return [{"name": "homeassistant.components.mqtt", "message": ["Bad login token=abc123secret for eyJabcdefghijk.aaaa.bbbb"], "level": "ERROR", "count": 5, "timestamp": time.time()}]
    raise AssertionError(cmd)


ha.fake = fake


def call(name, **kw):
    ok, text, _ = asyncio.run(tools.run(name, kw))
    return ok, text


ok, t = call("house_status")
print(t, "\n")
check(ok and "Snug Overhead" in t and "Snug Roof (open)" in t, "status lists lights on and roofs open")
check("Utility" in t and "boiler is on" in t, "status explains the boiler")
check("A film" not in t and "Guest TV" not in t and "Guest Room TV" not in t, "status doesn't say what guests are watching")
check("TVs on: Snug TV (since" in t and "Bar TV" not in t and "Music playing: Snug Sonos" in t, "status asks the TVs themselves, not the HDMI matrix")
check("not the TV" in call("find_things", query="bar tv output")[1], "an HDMI output is labelled as one")
check("isn't reliable" in t, "status warns that phone tracking isn't reliable")
check("Snug Radiator Battery 9%" in t, "status lists low batteries")
check("closed" in t and "Stagger Inn" in t, "status knows the bar is closed")

ok, t = call("find_things", query="hall light")
check(t.splitlines()[0].startswith("- Hall standing light") or "Hall standing light" in t.splitlines()[0], "finds the hall light first: " + t.splitlines()[0])
ok, t = call("find_things", query="the lights in the Majlis")
check("Majlis spots" in t.splitlines()[0], "Majlis is understood though the area is called Living Room")
ok, t = call("find_things", query="garage door")
check("cover.main_gd" in t.splitlines()[0], "finds the garage door")
ok, t = call("find_things", query="zebra crossing")
check("Nothing matches" in t, "says so when nothing matches")

SECRETS = ["4821", "9911", "blue-otter-lamp", "abcdef", "sk-ant-REAL", "abc123secret", "eyJabc", "u:pw", "55.9", "Ryan"]
everything = []
for name, kws in {"house_status": [{}], "find_things": [{"query": q} for q in ("pin", "advanced", "guest", "wifi password", "driveway camera", "ryan phone", "code box", "motion", "peter", "qr code")],
                  "details": [{"thing": q} for q in ("input_text.advanced_pin", "sensor.guest_wifi", "camera.driveway", "input_text.new_code", "person.peter", "guest motion", "guest room tv", "device_tracker.ryan_phone")],
                  "history": [{"thing": q} for q in ("input_text.advanced_pin", "device_tracker.ryan_phone")],
                  "why": [{"thing": "hall standing light"}, {"thing": "advanced pin"}],
                  "automations": [{}, {"show": "hall light at dusk"}], "problems": [{}], "lists": [{}], "weather": [{}], "heating": [{"days_of_gas": 3}]}.items():
    for kw in kws:
        everything.append(call(name, **kw)[1])
blob = "\n".join(everything)
for s in SECRETS:
    check(s not in blob, f"'{s[:4]}…' never comes out of any tool")
check("Guest room 1 motion" not in blob and "A film" not in blob, "guest motion and guest TV never come out")
check("spin: 1400" in privacy.scrub("spin: 1400") and "Shopping: milk" in privacy.scrub("Shopping: milk"), "ordinary words aren't hidden by mistake")

check(store.door_key() not in privacy.scrub(f"GET /mcp/{store.door_key()}/peter failed"), "its own address is hidden from logs")

ok, t = call("history", thing="office thermostat temperature", hours=24)
check("Lowest 19.6" in t and "highest 23" in t, "number history gives lowest and highest")
ok, t = call("history", thing="hall standing light", hours=24)
check("on 3.0 h" in t, "on/off history adds up the hours")
ok, t = call("why", thing="hall standing light")
check("automation 'Hall light at dusk'" in t and "someone using" in t, "why names the automation, and people only as 'someone'")
ok, t = call("why", thing="automation.hall_light_at_dusk")
check("conditions weren't met" in t, "why explains an automation that didn't run")
ok, t = call("heating", days_of_gas=2)
check("held by hand" in t and "97.5 kWh" in t and "Utility wants heat" in t, "heating gives reasons, holds and gas")
ok, t = call("problems")
check("Dead thing" in t and "octopus (manual_service)" in t, "problems lists dead devices and repairs")
check("whole 'smartthings' connection is down" in t and "Hall light" not in t.split("Single devices")[1].split("\n")[0], "a dead connection is named once, not as broken lights")
check("Bar TV" in t.split("casting or music")[1], "a TV that's only missing for casting isn't called broken")
ok, t = call("lists")
check("Milk, Bread" in t, "shopping list is read")
ok, t = call("weather")
check("rainy" in t, "weather has a forecast")
ok, t = call("details", thing="")
check(not ok and "Missing" in t, "a missing argument is explained")


async def refused(coro):
    try:
        await coro
    except ha.HAError:
        return True
    return False

for cmd in ("call_service", "config/entity_registry/update", "lovelace/config/save", "auth/long_lived_access_token", "supervisor/api"):
    check(asyncio.run(refused(ha.ws(cmd))), f"the reader refuses {cmd}")
for pair in (("cover", "open_cover"), ("homeassistant", "restart"), ("todo", "add_item"), ("light", "turn_on")):
    check(asyncio.run(refused(ha.ask(*pair, "x.y"))), f"the reader refuses {'.'.join(pair)}")
src = {f: open(os.path.join(HERE, "..", "app", f)).read().replace("@app.post(", "") for f in os.listdir(os.path.join(HERE, "..", "app")) if f.endswith(".py")}
check([f for f in src if ".post(" in src[f]] == ["ha.py"] and src["ha.py"].count(".post(") == 2, "only two places in the code can change anything")

# the web side
with TestClient(main.app) as c:
    key = store.door_key()
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
    check(c.post("/mcp/wrong/peter", json=init).status_code == 404, "a wrong address gets nothing")
    r = c.post(f"/mcp/{key}/peter", json=init).json()
    check(r["result"]["protocolVersion"] == "2025-06-18" and "tools" in r["result"]["capabilities"], "handshake works")
    check(c.post(f"/mcp/{key}/peter", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202, "notifications are accepted quietly")
    r = c.post(f"/mcp/{key}/peter", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()
    check(len(r["result"]["tools"]) == len(tools.TOOLS) and all(t["annotations"]["readOnlyHint"] == (t["name"] not in (set(main.actions.TOOLS) - {"check_approvals"}) | {"remember"}) for t in r["result"]["tools"]), "tools say honestly whether they change things")
    r = c.post(f"/mcp/{key}/peter", json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "lists", "arguments": {}}}).json()
    check("Milk" in r["result"]["content"][0]["text"], "a tool can be called")
    check(c.post(f"/mcp/{key}/peter", content="nope").status_code == 400, "rubbish is turned away")
    check(c.get(f"/mcp/{key}/peter").status_code == 405, "no open streams")
    j = c.get("/api/overview").json()
    check(j["activity"][0]["tool"] == "lists" and key not in json.dumps(j), "the page shows activity and not the address")
    check("House Tools" in c.get("/").text, "the page loads")
    main.SIDEBAR.clear()
    check([c.get(p).status_code for p in ("/", "/api/overview", "/api/address")] == [404] * 3, "only the sidebar can open the page")

# the real client Home Assistant uses
try:
    import uvicorn
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    srv = uvicorn.Server(uvicorn.Config(main.app, port=8791, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    time.sleep(1.5)

    async def real():
        async with streamable_http_client(f"http://127.0.0.1:8791/mcp/{store.door_key()}/peter") as streams:
            async with ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                names = [t.name for t in (await s.list_tools()).tools]
                return names, (await s.call_tool("heating", {})).content[0].text
    names, text = asyncio.run(real())
    check(len(names) == len(tools.TOOLS) and "Boiler: on" in text, "the official client connects, lists and calls tools")
    srv.should_exit = True
except ImportError as e:
    print("SKIP the official client isn't installed:", e)

print(f"\n{len(fails)} failures")
sys.exit(1 if fails else 0)
