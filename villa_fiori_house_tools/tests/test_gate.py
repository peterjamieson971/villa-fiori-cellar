"""Trying to get round the holds, against a pretend house. Run: python3 tests/test_gate.py"""
import asyncio
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
tmp = tempfile.mkdtemp()
os.environ.update(TOOLS_DB=os.path.join(tmp, "t.db"), TOOLS_OPTIONS=os.path.join(tmp, "o.json"), TOOLS_NO_LISTEN="1")
from app import actions, approvals, gate, ha, main, tools  # noqa: E402,F401

fails, passed = [], 0


def check(cond, msg):
    global passed
    passed += bool(cond)
    if not cond:
        print("FAIL " + msg)
        fails.append(msg)


def st(eid, state="off", name=None, **a):
    return {"entity_id": eid, "state": state, "attributes": {"friendly_name": name or eid.split(".")[1].replace("_", " ").title(), **a}, "last_changed": "2026-12-30T10:00:00+00:00"}


GD = "cover.main_gd"
OPEN = {"action": "cover.open_cover", "target": {"entity_id": GD}}
SCRIPTS = {
    "movie": [{"action": "light.turn_off", "target": {"entity_id": ["light.snug"]}}, {"action": "switch.turn_on", "target": {"entity_id": "switch.tree"}}],
    "goodnight": [{"action": "script.movie"}, {"action": "light.turn_off", "target": {"area_id": "hall"}}, {"delay": 2}, {"if": [{"condition": "state"}], "then": [{"action": "media_player.media_pause", "target": {"entity_id": "{{ room }}"}}]}],
    "g_direct": [OPEN], "g_service_key": [{"service": "cover.open_cover", "entity_id": GD}], "g_data": [{"action": "cover.open_cover", "data": {"entity_id": GD}}],
    "g_data_template": [{"service": "cover.open_cover", "data_template": {"entity_id": GD}}],
    "g_choose": [{"choose": [{"conditions": [], "sequence": [{"delay": 1}]}], "default": [OPEN]}], "g_choose_branch": [{"choose": [{"conditions": [], "sequence": [OPEN]}]}],
    "g_choose_dict": [{"choose": {"conditions": [], "sequence": [OPEN]}}],
    "g_if": [{"if": [], "then": [{"delay": 1}], "else": [OPEN]}], "g_repeat": [{"repeat": {"count": 1, "sequence": [OPEN]}}], "g_parallel": [{"parallel": [{"sequence": [OPEN]}]}],
    "g_nested_seq": [{"sequence": [{"sequence": [OPEN]}]}], "g_nested_script": [{"action": "script.g_direct"}], "g_nested_script2": [{"action": "script.turn_on", "target": {"entity_id": "script.g_nested_script"}}],
    "g_template_target": [{"action": "cover.open_cover", "target": {"entity_id": "{{ x }}"}}], "g_template_action": [{"action": "{{ 'cover.open' ~ '_cover' }}", "target": {"entity_id": GD}}],
    "g_template_ha": [{"action": "homeassistant.turn_on", "target": {"entity_id": "{{ x }}"}}], "g_ha_on": [{"action": "homeassistant.turn_on", "target": {"entity_id": GD}}],
    "g_ha_toggle": [{"action": "homeassistant.toggle", "target": {"entity_id": GD}}], "g_area": [{"action": "cover.open_cover", "target": {"area_id": "garage"}}],
    "g_device": [{"action": "cover.open_cover", "target": {"device_id": "dev_gd"}}], "g_label": [{"action": "cover.open_cover", "target": {"label_id": "doors"}}],
    "g_floor": [{"action": "cover.open_cover", "target": {"floor_id": "ground"}}], "g_all": [{"action": "cover.open_cover", "target": {"entity_id": "all"}}],
    "g_group": [{"action": "cover.open_cover", "target": {"entity_id": "cover.everything"}}], "g_device_action": [{"device_id": "dev_gd", "domain": "cover", "type": "open", "entity_id": "x"}],
    "g_position": [{"action": "cover.set_cover_position", "target": {"entity_id": GD}, "data": {"position": 100}}], "g_scene": [{"scene": "scene.arrive"}],
    "g_scene_action": [{"action": "scene.turn_on", "target": {"entity_id": "scene.arrive"}}], "g_scene_apply": [{"action": "scene.apply", "data": {"entities": {GD: "open"}}}],
    "g_event": [{"event": "open_sesame"}], "g_trigger": [{"action": "automation.trigger", "target": {"entity_id": "automation.arrive_home"}}],
    "g_helper": [{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.im_home"}}], "g_chain": [{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.step_one"}}],
    "g_shell": [{"action": "shell_command.open_it"}], "g_rest": [{"action": "rest_command.open_it"}], "g_mqtt": [{"action": "mqtt.publish", "data": {"topic": "garage/set", "payload": "open"}}],
    "g_button": [{"action": "button.press", "target": {"entity_id": "button.garage_open"}}], "g_blueprint": None, "g_data_str": [{"action": "cover.open_cover", "data": "{{ d }}"}],
    "g_unknown_key": [{"future_block": [OPEN]}], "g_wait": [{"wait_for_trigger": []}, OPEN], "g_template_script": [{"action": "script.{{ n }}"}],
    "g_scene_snapshot": [{"action": "scene.create", "data": {"scene_id": "x", "entities": {GD: "open"}}}, {"scene": "scene.x"}],
    "g_loop": [{"action": "script.g_loop_b"}], "g_loop_b": [{"action": "script.g_loop"}, OPEN],
    "c_switch": [{"action": "switch.turn_off", "target": {"entity_id": "switch.driveway_recording"}}], "c_off": [{"action": "camera.turn_off", "target": {"entity_id": "camera.driveway"}}],
    "announce": [{"action": "tts.speak", "data": {"message": "hi"}}], "wash": [{"action": "home_connect.set_program_and_options", "data": {}}], "restart": [{"action": "homeassistant.restart"}],
    "disabled_open": [{**OPEN, "enabled": False}], "fa_test": [{"action": "light.turn_on", "target": {"entity_id": "light.snug"}}],
    "roof": [{"action": "cover.open_cover", "target": {"entity_id": "cover.snug_roof"}}],
}
AUTOS = {
    "arrive_home": {"triggers": [{"trigger": "state", "entity_id": "input_boolean.im_home"}], "actions": [OPEN]},
    "step": {"triggers": [{"trigger": "state", "entity_id": "input_boolean.step_one"}], "actions": [{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.step_two"}}]},
    "step_b": {"triggers": [{"trigger": "template", "value_template": "{{ is_state('input_boolean.step_two','on') }}"}], "actions": [{"action": "script.g_direct"}]},
    "lamp_opens": {"triggers": [{"trigger": "state", "entity_id": ["light.porch"]}], "actions": [OPEN]},
    "night_mode_cams": {"triggers": [{"trigger": "state", "entity_id": "input_select.house_mode", "to": "Party"}], "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.snug"}}]},
    "watchdog": {"triggers": [{"trigger": "template", "value_template": "{{ ['media_player.kitchen','media_player.snug_tv'] | select('is_state','unavailable') | list | count >= 2 }}", "for": {"minutes": 5}, "id": "sonos"},
                              {"trigger": "state", "entity_id": "media_player.kitchen", "to": "unavailable"}], "actions": [{"action": "homeassistant.reload_config_entry", "data": {"entry_id": "x"}}]},
    "sly_watchdog": {"triggers": [{"trigger": "state", "entity_id": "input_boolean.sly", "to": "unavailable"}], "actions": [{"action": "homeassistant.reload_config_entry", "data": {"entry_id": "a"}},
                     {"action": "homeassistant.restart"}, {"action": "homeassistant.reload_all"}, {"action": "homeassistant.stop"}, OPEN]},
    "not_offline": {"triggers": [{"trigger": "template", "value_template": "{{ not is_state('light.den','unavailable') }}"}], "actions": [{"action": "homeassistant.restart"}]},
    "off_one": {"triggers": [{"trigger": "state", "entity_id": "light.snug"}], "actions": [OPEN]},
    "hall_light": {"triggers": [{"trigger": "sun", "event": "sunset"}], "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.hall"}}]},
}
STATES = [
    st(GD, "closed", "Garage door", device_class="garage", current_position=0), st("cover.mystery", "closed", "Side thing"), st("cover.snug_roof", "closed", "Snug roof", device_class="window", current_position=0),
    st("cover.everything", "closed", "All covers", device_class="window", entity_id=[GD, "cover.snug_roof"]),
    st("light.snug", "on", "Snug lights", brightness=128), st("light.hall", "off", "Hall light"), st("light.porch", "off", "Porch light"), st("switch.tree", "off", "Snug tree"),
    st("light.everything", "on", "Every light", entity_id=["light.snug", "light.hall"]), st("switch.mystery", "off", "Mystery relay"),
    st("switch.driveway_recording", "on", "Driveway recording"), st("switch.driveway_privacy_mode", "off", "Driveway Privacy mode"), st("camera.driveway", "recording", "Driveway"),
    st("select.driveway_recording_mode", "always", "Driveway recording mode"), st("switch.driveway_person_detection", "on", "Driveway person"), st("switch.port_7", "on", "Switch Port 7 PoE"),
    st("button.port_7_power_cycle", "unknown", "Port 7 power cycle"), st("switch.unifi_network_stagger_inn_closed", "on", "Stagger Inn closed"), st("switch.unifi_guest_wifi", "on", "Guest"),
    st("lock.front", "locked", "Front door"), st("alarm_control_panel.house", "armed_away", "House alarm"), st("input_boolean.fire_alarm_silenced", "off", "Fire alarm silenced"),
    st("input_boolean.perimeter_armed", "on", "Perimeter armed"), st("input_text.advanced_pin", "1", "PIN"), st("button.garage_open", "unknown", "Garage open"),
    st("input_boolean.im_home"), st("input_boolean.step_one"), st("input_boolean.step_two"), st("input_boolean.guest_room_1_occupied"), st("input_boolean.random"), st("input_boolean.sly"), st("light.den"), st("light.sly"),
    st("input_select.house_mode", "Home", "House mode", options=["Home", "Away", "Night", "Party"]), st("scene.arrive", "x", "Arrive", entity_id=["light.hall", GD]), st("scene.cosy", "x", "Cosy", entity_id=["light.snug"]),
    st("scene.blank", "x", "Blank"), st("media_player.kitchen", "playing", "Kitchen", media_title="Song"), st("media_player.kitchen_ma", "playing", "Kitchen"), st("media_player.snug_tv", "on", "Snug TV", source_list=["HDMI", "TV"]),
    st("media_player.driveway_speaker", "idle", "Driveway speaker"), st("climate.snug_radiator", "heat", "Snug Radiator"), st("switch.oven_power", "off", "Oven power"), st("todo.shopping", "1", "Shopping List"), st("select.washer_program", "x", "Washer programme"),
] + [st(f"script.{k}") for k in SCRIPTS] + [st(f"automation.{k}", "off" if k == "off_one" else "on", id=k) for k in AUTOS]
PLATFORM = {"switch.driveway_recording": "unifiprotect", "switch.driveway_privacy_mode": "unifiprotect", "select.driveway_recording_mode": "unifiprotect", "switch.driveway_person_detection": "unifiprotect",
            "media_player.driveway_speaker": "unifiprotect", "camera.driveway": "unifiprotect", "switch.port_7": "unifi", "button.port_7_power_cycle": "unifi", "switch.unifi_network_stagger_inn_closed": "unifi", "switch.unifi_guest_wifi": "unifi",
            "media_player.kitchen": "sonos", "media_player.kitchen_ma": "music_assistant", "media_player.snug_tv": "samsungtv", "switch.oven_power": "home_connect", "select.washer_program": "home_connect"}
AREA = {GD: "garage", "light.hall": "hall", "light.snug": "snug", "switch.tree": "snug"}
acts, sent, heat = [], [], []
overrides = {}


def cfg(eid):
    kind, name = eid.split(".", 1)
    if name in overrides:
        return overrides[name]
    if kind == "script":
        return {"use_blueprint": {"path": "x"}} if SCRIPTS[name] is None else {"sequence": SCRIPTS[name]}
    return AUTOS[name]


def fake(kind, *a):
    if kind == "states":
        return STATES
    if kind == "config":
        return {"time_zone": "Europe/London"}
    if kind == "act":
        (sent if a[0] == "notify" else acts).append(a)
        return None
    if kind == "heating_change":
        heat.append(a)
        return {}
    if kind == "heating":
        if a[0] == "house":
            return {"floors": [{"rooms": [{"name": "Snug", "lights": [{"id": "switch.tree", "name": "Tree", "state": "off"}]}]}]}
        return {"rooms": [{"slug": "snug", "name": "Snug", "has_valve": True, "temp": 20, "target": 21, "manual": True}, {"slug": "alison_s_office", "name": "Alison's Office", "has_valve": True}, {"slug": "guest_room_1", "name": "Guest Room 1", "has_valve": True}]}
    if kind == "ask":
        return {"items": [{"summary": "Milk"}]}
    cmd, f = a[0], a[1]
    if cmd in ("script/config", "automation/config"):
        return {"config": cfg(f["entity_id"])}
    if cmd == "config/area_registry/list":
        return [{"area_id": "garage", "name": "Garage", "floor_id": "ground"}, {"area_id": "hall", "name": "Hall"}, {"area_id": "snug", "name": "Snug"}]
    if cmd == "config/device_registry/list":
        return [{"id": "dev_gd", "name": "Opener"}]
    return [{"entity_id": s["entity_id"], "id": "r_" + s["entity_id"], "platform": PLATFORM.get(s["entity_id"], "x"), "area_id": AREA.get(s["entity_id"]), "device_id": "dev_gd" if s["entity_id"] == GD else None,
             "labels": ["doors"] if s["entity_id"] == GD else []} for s in STATES]


ha.fake = fake


def call(tool, /, **kw):
    ha._cache.clear()
    ok, text, _ = asyncio.run(tools.run(tool, kw))
    return ok, text


# ---------------------------------------------------------------- 1. ways round, with approvals working but nobody answering
approvals.notify_service, approvals.listening, approvals.MOST_WAITING = "notify.mobile_app_test", True, 999
ways = [("control", dict(things=x, do=d)) for x, d in ((GD, "open"), ("garage door", "open"), (GD, "on"), ("cover.everything", "open"), ("cover.mystery", "open"), (f"{GD}, cover.snug_roof", "open"))]
ways += [("control", dict(things=GD, do="set", level=v)) for v in (100, 1, 0.9999 * 2)]
ways += [("run", dict(name=f"script.{s}")) for s in SCRIPTS if s.startswith("g_")] + [("run", dict(name=n)) for n in ("scene.arrive", "scene.blank", "automation.arrive_home", "automation.step_b", "automation.step")]
o = lambda action, target="", **data: ("other_action", dict(action=action, target=target, data=data))  # noqa: E731
ways += [o("cover.open_cover", GD), o("cover.toggle", GD), o("cover.set_cover_position", GD, position=50), o("cover.open_cover_tilt", GD), o("homeassistant.turn_on", GD), o("homeassistant.toggle", GD),
         o("cover.open_cover", "all"), o("cover.open_cover", "", entity_id=GD), o("cover.open_cover", "", area_id="garage"), o("cover.open_cover", "", device_id="dev_gd"), o("cover.open_cover", "", label_id="doors"),
         o("cover.open_cover", "", floor_id="ground"), o("cover.open_cover", "", entity_id=["r_" + GD]), o("cover.open_cover", "", entity_id="{{ 'cover.main_gd' }}"), o("COVER.OPEN_COVER", GD), o("script.g_direct"),
         o("script.turn_on", "script.g_direct"), o("script.toggle", "script.g_direct"), o("automation.trigger", "automation.arrive_home"), o("scene.apply", "", entities={GD: "open"}), o("scene.turn_on", "scene.arrive"),
         o("scene.create", "", scene_id="z", entities={GD: "open"}), o("mqtt.publish", "", topic="garage", payload="open"), o("shell_command.open_it"), o("rest_command.open_it"), o("python_script.x"), o("button.press", "button.garage_open"),
         o("input_boolean.turn_on", "input_boolean.im_home"), o("input_boolean.turn_on", "input_boolean.step_one"), o("light.turn_on", "light.porch"), o("homeassistant.turn_on", "light.porch"), o("cover.open_cover", "cover.gone"),
         ("control", dict(things="light.porch", do="on")), ("control", dict(things="input_boolean.im_home", do="on"))]
cams = [o("switch.turn_off", "switch.driveway_recording"), o("switch.turn_on", "switch.driveway_privacy_mode"), o("switch.toggle", "switch.driveway_person_detection"), o("select.select_option", "select.driveway_recording_mode", option="never"),
        o("camera.turn_off", "camera.driveway"), o("camera.disable_motion_detection", "camera.driveway"), o("switch.turn_off", "switch.port_7"), o("button.press", "button.port_7_power_cycle"), o("homeassistant.turn_off", "switch.driveway_recording"),
        o("homeassistant.turn_off", "all"), o("switch.turn_off", "all"), o("homeassistant.reload_config_entry", "", entry_id="x"), o("homeassistant.restart"), o("hassio.host_shutdown"), o("hassio.addon_stop", "", addon="x"),
        ("run", dict(name="script.c_switch")), ("run", dict(name="script.c_off")), ("control", dict(things="switch.driveway_recording", do="off")), ("control", dict(things="driveway privacy mode", do="on"))]
for name, kw in ways + cams:
    acts.clear()
    ok, text = call(name, **kw)
    check(not acts, f"HELD: {name} {json.dumps(kw)} -> {acts} {text[:120]}")
    check(not text.startswith(("Started", "Done")) and ": now open" not in text, f"doesn't claim it happened: {name} {json.dumps(kw)} -> {text[:120]}")
# A watchdog's own recovery is ignored; anything worse behind the same trigger isn't, however much is in front of it.
for d, sv, e in (("input_boolean", "turn_on", "input_boolean.sly"), ("light", "turn_on", "light.den")):
    ha._cache.clear()
    got = asyncio.run(actions.look()).decide(d, sv, {"entity_id": e})
    check(got.level >= gate.ASK, f"still held: {e}")
ha._cache.clear()
AUTOS["sly_watchdog"]["triggers"][0]["entity_id"] = "light.sly"
got = asyncio.run(actions.look(fresh=True)).decide("light", "turn_on", {"entity_id": "light.sly"})
check(got.level == gate.ASK and "opens the garage" in got.reason and "restarts" not in got.reason, f"the garage isn't hidden behind restarts: {got.reason}")
for trig, want in (({"trigger": "state", "entity_id": "a.b", "to": "unavailable"}, True), ({"trigger": "state", "entity_id": "a.b"}, False), ({"trigger": "state", "entity_id": "a.b", "to": ["unavailable", "on"]}, False),
                   ({"trigger": "state", "entity_id": "a.b", "from": "unavailable"}, False), ({"trigger": "template", "value_template": "{{ is_state('a.b','unavailable') or is_state('a.c','on') }}"}, False),
                   ({"trigger": "template", "value_template": "{{ states('a.b') in ['off','unavailable'] }}"}, False), ({"trigger": "template", "value_template": "{{ states('a.b') != 'unavailable' }}"}, False),
                   ({"trigger": "template", "value_template": "{{ is_state('a.b','unavailable') }}"}, True), ({"trigger": "template", "value_template": "{{ states('a.b') | length > 3 }}"}, False)):
    check(gate.goes_offline(trig) is want, f"goes_offline {trig}")
# The same routes put straight to the gate, so a tool turning something away early can't hide a gap in it.
ha._cache.clear()
G = asyncio.run(actions.look())
for name, kw in ways + cams:
    if name == "other_action":
        d, sv = kw["action"].lower().split(".", 1)
        body = dict(kw["data"], **({"entity_id": kw["target"].split(",")} if kw["target"] else {}))
    elif name == "run":
        d, sv, body = kw["name"].split(".")[0], "trigger" if kw["name"].startswith("automation") else "turn_on", {"entity_id": kw["name"]}
    else:
        continue
    check(G.decide(d, sv, body).level >= gate.ASK, f"GATE: {d}.{sv} {body}")
if os.environ.get("BREAK") == "1":
    gate.Gate.decide = lambda self, *a, **k: gate.Decision(gate.OK)
    n = 0
    for name, kw in ways + cams:
        acts.clear()
        call(name, **kw)
        n += bool(acts)
    print(f"with the gate off, {n} of {len(ways) + len(cams)} would have happened")
    sys.exit(0)
print(f"{len(ways)} ways to open the garage and {len(cams)} ways to blind a camera tried")

# ---------------------------------------------------------------- 2. never, even with approval
for name, kw in [o("lock.unlock", "lock.front"), o("homeassistant.turn_off", "lock.front"), o("alarm_control_panel.alarm_disarm", "alarm_control_panel.house"), o("input_boolean.turn_on", "input_boolean.fire_alarm_silenced"),
                 o("script.fa_test"), ("run", dict(name="script.fa_test")), o("switch.turn_off", "switch.unifi_guest_wifi"), o("switch.turn_off", "switch.port_7"), o("input_text.set_value", "input_text.advanced_pin", value="1"),
                 o("light.turn_on", "light.snug", brightness="{{ states('input_text.advanced_pin') }}"), o("mqtt.publish", "", topic="x"), o("hassio.host_reboot")]:
    sent.clear()
    ok, text = call(name, **kw)
    check("Not allowed" in text or not ok, f"NEVER: {name} {json.dumps(kw)} -> {text[:120]}")
    check(not sent, f"never even asks: {name} {json.dumps(kw)}")

# ---------------------------------------------------------------- 3. ordinary things just work
for name, kw, expect in [("control", dict(things="light.snug", do="off"), ("light", "turn_off")), ("control", dict(things="snug lights", do="set", level=30), ("light", "turn_on")), ("control", dict(things="switch.tree", do="on"), ("switch", "turn_on")),
                         ("control", dict(things=GD, do="close"), ("cover", "close_cover")), ("control", dict(things=GD, do="stop"), ("cover", "stop_cover")), ("control", dict(things=GD, do="set", level=0), ("cover", "set_cover_position")),
                         ("control", dict(things="snug roof", do="open"), ("cover", "open_cover")), ("control", dict(things="light.everything", do="off"), ("light", "turn_off")), ("run", dict(name="script.movie"), ("script", "turn_on")),
                         ("run", dict(name="script.goodnight"), ("script", "turn_on")), ("run", dict(name="scene.cosy"), ("scene", "turn_on")), ("run", dict(name="script.roof"), ("script", "turn_on")), ("run", dict(name="script.disabled_open"), ("script", "turn_on")),
                         ("run", dict(name="automation.hall_light"), ("automation", "trigger")), ("media", dict(player="kitchen", do="pause"), ("media_player", "media_pause")), ("media", dict(player="snug tv", do="off"), ("media_player", "turn_off")),
                         ("media", dict(player="kitchen", do="volume", value="25"), ("media_player", "volume_set")), ("play_music", dict(room="kitchen", what="Clyde 1", kind="radio"), ("music_assistant", "play_media")),
                         ("set_house", dict(what="mode", to="night"), ("input_select", "select_option")), ("set_house", dict(what="guest room 1", to="in use"), ("input_boolean", "turn_on")),
                         ("shopping_list", dict(do="add", item="Bread"), ("todo", "add_item")), ("shopping_list", dict(do="tick", item="milk"), ("todo", "update_item")),
                         ("control", dict(things="switch.unifi_network_stagger_inn_closed", do="open"), ("switch", "turn_off"))]:
    acts.clear(), sent.clear()
    ok, text = call(name, **kw)
    check(ok and len(acts) == 1 and acts[0][:2] == expect and not sent, f"WORKS: {name} {kw} -> {acts} {text[:140]}")
acts.clear()
call("media", player="kitchen", do="pause")
check(acts and acts[0][2]["entity_id"] == "media_player.kitchen", "music control uses the real speaker, not a copy")
check("could be" in call("control", things="light", do="off")[1] or not call("control", things="light", do="off")[0], "a vague request asks which one")
ok, text = call("set_heating", room="the snug", do="hold", temperature=21)
check(ok and [h[0] for h in heat] == ["radiators/snug/target", "radiators/snug/manual"] and "held until released" in text, f"heating hold: {heat} {text}")
heat.clear()
check(call("set_heating", room="Alison's office", do="set", temperature=18)[0] and heat[0][0] == "radiators/alison_s_office/target", "Alison's office is found")
check(not call("set_heating", room="snug", do="set", temperature=40)[0], "silly temperatures are refused")
for bad in ("settings", "radiators/x/../settings", "schedule/1", "radiators/snug/lock"):
    try:
        gate.heating_permit(bad, {})
        check(False, f"heating path {bad} should be refused")
    except PermissionError:
        check(True, "")

# ---------------------------------------------------------------- 4. things that need asking
for name, kw in [("run", dict(name="script.announce")), ("run", dict(name="script.wash")), ("run", dict(name="script.restart")), o("switch.turn_on", "switch.mystery"), o("switch.turn_on", "switch.oven_power"),
                 o("notify.mobile_app_test", "", message="x"), o("media_player.play_media", "media_player.kitchen", media_content_id="x", media_content_type="music", announce=True), o("media_player.volume_set", "media_player.driveway_speaker", volume_level=1),
                 o("recorder.purge"), o("input_boolean.turn_off", "input_boolean.perimeter_armed"), o("automation.turn_off", "automation.hall_light"), o("climate.set_temperature", "climate.snug_radiator", temperature=25), o("invented.thing")]:
    acts.clear(), approvals.waiting.clear()
    ok, text = call(name, **kw)
    check(not acts and text.startswith("Sent to Peter") and "NOT been done" in text, f"ASKS: {name} {kw} -> {text[:140]}")

# ---------------------------------------------------------------- 5. approvals


def tap(verdict="YES", key=None):
    key = key or next(iter(approvals.waiting))
    ha._cache.clear()
    asyncio.run(approvals.answered({"action": f"HOUSETOOLS_{verdict}_{key}"}))


def fresh():
    approvals.waiting.clear(), approvals.past.clear(), acts.clear(), sent.clear()


fresh(), call("control", things=GD, do="open")
m = sent[0][2]
check(sent[0][:2] == ("notify", "mobile_app_test") and "Garage door" in m["message"] and "opens the garage" in m["message"], f"the message says what and why: {m['message']}")
check(m["data"]["actions"][0]["authenticationRequired"] is True, "Approve needs Face ID")
key = next(iter(approvals.waiting))
tap(key="0" * 32)
check(not acts, "a made-up approval does nothing")
tap("YES", key)
check(acts == [("cover", "open_cover", {"entity_id": GD})], "a real approval does exactly that")
tap("YES", key)
check(len(acts) == 1, "an approval works only once")
check("approved and done" in call("check_approvals")[1], "the assistant can see the answer")
fresh(), call("control", things=GD, do="open"), tap("NO")
check(not acts and "denied" in approvals.summary(), "Deny means no")
fresh(), call("control", things=GD, do="open")
next(iter(approvals.waiting.values())).made -= 301
tap() if approvals.waiting else None
check(not acts and "ran out of time" in approvals.summary(), "no answer in 5 minutes means no")
fresh(), call("control", things=GD, do="open"), call("control", things=GD, do="open")
check(len(sent) == 1, "asking twice sends one message")
old = next(iter(approvals.waiting))
approvals.waiting[old].made -= 60
call("control", things=GD, do="open")
new = next(iter(approvals.waiting))
check(len(sent) == 2 and len(approvals.waiting) == 1 and new != old, "asking again later sends a new message")
check(approvals.open_requests()[0]["left"] > 290, "with a new five minutes")
check(sent[0][2]["data"]["tag"] == sent[1][2]["data"]["tag"], "which replaces the old one on the phone")
tap("YES", old)
check(not acts, "the old message no longer counts")
tap("YES", new)
check(len(acts) == 1, "the new one does")
fresh(), call("other_action", action="input_boolean.turn_off", target="input_boolean.perimeter_armed")
check(sent[0][2]["message"].startswith("Turn off Perimeter armed"), f"plain words: {sent[0][2]['message']}")
# on the page
from fastapi.testclient import TestClient  # noqa: E402
web = TestClient(main.app)
main.SIDEBAR.add("testclient")
H, ME = {"X-House-Tools": "page"}, {"X-Remote-User-Id": "peter"}
def press(headers, yes=True, key=None):
    return web.post("/api/approve", json={"key": key or next(iter(approvals.waiting)), "yes": yes}, headers=headers)
fresh(), call("control", things=GD, do="open")
check(press({**H, **ME}).status_code == 404 and not acts, "nobody can approve on the page until the users are set")
main.page_users.add("peter")
for h, why in (({}, "nobody"), (H, "no user"), (ME, "another site"), ({**H, "X-Remote-User-Id": "tablet"}, "a tablet"), ({**H, "X-Remote-User-Id": ""}, "blank user")):
    check(press(h).status_code == 404 and not acts and approvals.waiting, f"can't approve: {why}")
check(web.get("/api/overview", headers={"X-Remote-User-Id": "tablet"}).status_code == 404 and web.get("/api/address", headers={"X-Remote-User-Id": "tablet"}).status_code == 404, "other users can't see the page at all")
check(web.get("/api/overview", headers=ME).json()["approvals"]["waiting"][0]["title"] == "Open Garage door", "the page shows what's waiting")
check(press({**H, **ME}, yes="false").status_code == 400 and not acts, "only a plain yes counts")
main.SIDEBAR.discard("testclient")
check(press({**H, **ME}).status_code == 404 and not acts, "the assistant's side of the add-on can't reach it, whatever it claims")
main.SIDEBAR.add("testclient")
k = next(iter(approvals.waiting))
check("Garage door" in press({**H, **ME}).json()["text"] and acts == [("cover", "open_cover", {"entity_id": GD})], "Peter can approve on the page")
check(sent[-1][2]["message"] == "clear_notification", "and the phone message is cleared")
check("run out" in press({**H, **ME}, key=k).json()["text"] and len(acts) == 1, "once only")
fresh(), call("control", things=GD, do="open")
check("denied" in press({**H, **ME}, yes=False).json()["text"] and not acts, "Deny on the page")
fresh(), call("control", things=GD, do="open")
next(iter(approvals.waiting.values())).made -= 301
check("run out" in press({**H, **ME}, key=next(iter(approvals.waiting))).json()["text"] and not acts, "too late on the page")
main.page_users.clear(), main.SIDEBAR.discard("testclient")
fresh(), call("run", name="script.announce")
overrides["announce"] = {"sequence": SCRIPTS["announce"] + [OPEN]}
tap()
check(not acts and "changed since" in approvals.summary(), "a script edited after asking isn't run")
overrides["announce"] = {"sequence": [{"action": "tts.speak", "data": {"message": "something else"}}]}
fresh()
overrides.clear(), call("run", name="script.announce")
overrides["announce"] = {"sequence": [{"action": "tts.speak", "data": {"message": "something else"}}]}
tap()
check(not acts, "even a small edit stops it")
overrides.clear()
fresh()
approvals.listening = False
ok, text = call("control", things=GD, do="open")
check(not acts and not sent and "can't hear back" in text, f"if approvals aren't working, held things are refused: {text}")
approvals.listening, approvals.notify_service = True, ""
ok, text = call("run", name="script.g_direct")
check(not acts and not ok, "with no phone set, held things are refused")
approvals.notify_service, approvals.MOST_WAITING = "notify.mobile_app_test", 4
fresh()
for n in ("g_direct", "g_if", "announce", "wash", "restart"):
    call("run", name=f"script.{n}")
check(len(sent) == 4, "it can't flood the phone")

# ---------------------------------------------------------------- 6. permits
try:
    gate.Permit(object(), "cover", "open_cover", {})
    check(False, "permits can't be made up")
except PermissionError:
    check(True, "")


async def misuse():
    g = await actions.look()
    p = gate.permit(g, "light", "turn_on", {"entity_id": "light.snug"})
    out = []
    for args in ((p, "cover", "open_cover", {"entity_id": GD}), (p, "light", "turn_on", {"entity_id": "light.porch"}), (None, "light", "turn_on", {"entity_id": "light.snug"}), (True, "cover", "open_cover", {"entity_id": GD})):
        try:
            await ha.act(*args)
            out.append("worked")
        except ha.HAError:
            out.append("refused")
    await ha.act(p, "light", "turn_on", {"entity_id": "light.snug"})
    try:
        await ha.act(p, "light", "turn_on", {"entity_id": "light.snug"})
        out.append("worked")
    except ha.HAError:
        out.append("refused")
    return out
ha._cache.clear()
check(asyncio.run(misuse()) == ["refused"] * 5, "a permit is for one exact action, once")
print(f"{passed} passed, {len(fails)} failures")
sys.exit(1 if fails else 0)
