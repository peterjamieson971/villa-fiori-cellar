"""Unit test for the Home Assistant role drop-down sync (no server needed)."""
import asyncio
import os
import sys
import tempfile

tmp = tempfile.mkdtemp()
os.environ["CELLAR_DATA_DIR"] = tmp
os.environ["CELLAR_MEDIA_DIR"] = tmp
os.environ["CELLAR_HA_MOCK"] = "1"
sys.path.insert(0, "/home/claude/villa-fiori-cellar/villa_fiori_cellar")

from app import db, ha, main  # noqa: E402

db.init()
with db.tx() as c:
    c.execute("INSERT INTO displays (key, pair_code, created_at, name, kind, role, home_role, claimed) VALUES ('k1','P1',0,'Handheld','fully','bar_service','bar_service',1)")
    c.execute("INSERT INTO displays (key, pair_code, created_at, name, kind, role, home_role, claimed) VALUES ('k2','P2',0,'Guest Room Tablet','fully','guest_room','guest_room',1)")

ha_states = {"input_select.display_role_handheld": "Bar – service", "input_select.display_role_guest_room_tablet": "Standby"}
calls = []


async def fake_state(e):
    return {"entity_id": e, "state": ha_states[e]} if e in ha_states else None


async def fake_call(domain, service, data, *a, **k):
    calls.append((domain, service, data))
    if domain == "input_select":
        ha_states[data["entity_id"]] = data["option"]


async def fake_usable(k):
    return None


async def fake_apply(d):
    calls.append(("apply", d["name"], d["role"]))

ha.state = fake_state
ha.call_service = fake_call
main.check_role_usable = fake_usable
main.apply_role = fake_apply
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


role = lambda name: db.row("SELECT role FROM displays WHERE name=?", (name,))["role"]

check(main.ha_role_entity("Guest Room Tablet") == "input_select.display_role_guest_room_tablet", "entity name from display name")
check(main.ha_role_entity("Bar  iPad!") == "input_select.display_role_bar_ipad", "odd characters collapse")

asyncio.run(main.ha_role_sync_once())
check(role("Guest Room Tablet") == "guest_room", "first look trusts the Cellar: display unchanged")
check(ha_states["input_select.display_role_guest_room_tablet"] == "Guest room", "first look sets the drop-down to the Cellar role")
check(role("Handheld") == "bar_service", "matching drop-down leaves the handheld alone")

ha_states["input_select.display_role_guest_room_tablet"] = "Bar – guest menu"
calls.clear()
asyncio.run(main.ha_role_sync_once())
check(role("Guest Room Tablet") == "bar_guest", "HA change moves the display to bar_guest")
check(("apply", "Guest Room Tablet", "bar_guest") in calls, "the new role is applied to the tablet")

with db.tx() as c:
    c.execute("UPDATE displays SET role='kitchen' WHERE name='Handheld'")
asyncio.run(main.ha_role_sync_once())
check(ha_states["input_select.display_role_handheld"] == "Kitchen", "Cellar change moves the drop-down")
check(role("Handheld") == "kitchen", "and the display keeps the Cellar's choice")

calls.clear()
asyncio.run(main.ha_role_sync_once())
check(not [x for x in calls if x[0] in ("apply", "input_select")], "steady state does nothing")

ha_states["input_select.display_role_handheld"] = "Not a role"
asyncio.run(main.ha_role_sync_once())
check(role("Handheld") == "kitchen", "unknown option ignored for the display")
check(ha_states["input_select.display_role_handheld"] == "Kitchen", "unknown option put back to the Cellar role")

print("\n%d failures" % len(fails))
sys.exit(1 if fails else 0)
