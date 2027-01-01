"""The live floor plan: room shapes, what's in each room, and the live state of it all.

Room shapes come from the 3D mockup (pixel units on a plan roughly 1px = 2cm). Each room may name:
  slugs  - heating-app rooms (valve and/or thermostat) that belong to it, first match wins
  temp   - a thermometer to show when the room has no heating-app room yet
  lights - lights and plugs that can be switched from the plan
  media  - TVs and speakers (shown, not controlled)
  covers - Velux windows, garage door (shown, not controlled)
"""
from __future__ import annotations

from typing import Any

from . import ha

FLOORS: list[dict[str, Any]] = [
    {"id": "ground", "name": "Ground floor", "w": 682, "h": 672, "slabW": 710, "slabH": 523, "garden": True, "rooms": [
        {"id": "bar", "name": "Bar", "x": 0, "y": 38, "w": 143, "h": 147, "slugs": ["bar", "stagger_inn"], "rad": True,
         "note": "The Stagger Inn",
         "lights": [["switch.bar_lights", "Bar lights"]],
         "media": [["media_player.bar_tv", "Bar TV"], ["media_player.staggerinn_jukebox", "Jukebox"]]},
        {"id": "majlis", "name": "Majlis", "x": 0, "y": 185, "w": 155, "h": 195, "slugs": ["majlis"], "rad": True,
         "note": "Main room",
         "lights": [["light.majlis_spots_scaled", "Spots"], ["switch.majlislp1", "Lamp"]],
         "media": [["media_player.majlis_tv", "Majlis TV"], ["media_player.living_room", "Sonos"]]},
        {"id": "comms", "name": "Comms", "short": "C", "x": 143, "y": 2, "w": 52, "h": 33, "rad": False,
         "note": "Network cupboard"},
        {"id": "wc", "name": "Guest WC", "short": "WC", "x": 245, "y": 2, "w": 65, "h": 33, "rad": True,
         "note": "Radiator without a smart valve"},
        {"id": "hall", "name": "Hall", "x": 143, "y": 35, "w": 162, "h": 150, "slugs": ["hall"], "rad": True,
         "note": "Double height, open to the Library above",
         "lights": [["switch.hall_standing_light", "Standing light"]]},
        {"id": "office", "name": "Office", "x": 305, "y": 35, "w": 150, "h": 100, "slugs": ["office", "peter_s_office"],
         "rad": True, "note": "Peter's office"},
        {"id": "kitchen", "name": "Kitchen", "x": 305, "y": 135, "w": 150, "h": 165, "slugs": ["kitchen"], "rad": True,
         "note": "",
         "media": [["media_player.kitchen", "Sonos"]]},
        {"id": "dining", "name": "Dining", "x": 155, "y": 185, "w": 150, "h": 115, "slugs": ["dining", "dining_room"],
         "rad": True, "note": "Open to the Snug"},
        {"id": "snug", "name": "Snug", "x": 155, "y": 300, "w": 145, "h": 195, "slugs": ["snug"], "rad": True,
         "roof": "glass", "note": "Glass roof, log burner",
         "lights": [["light.snug_switch_1", "Spots (x3)"], ["light.snug_switch", "Spots (x2)"], ["switch.snuglp1", "Lamp 1"],
                    ["switch.snuglp2", "Lamp 2"], ["switch.snugtree", "Tree"], ["switch.snug_xmas_tree", "Xmas tree"]],
         "media": [["media_player.snug_tv", "Snug TV"], ["media_player.snug", "Sonos"]],
         "covers": [["cover.snug_snug_roof_1", "Velux 1"], ["cover.snug_snug_roof_2", "Velux 2"]]},
        {"id": "utility", "name": "Utility", "short": "Util.", "x": 455, "y": 170, "w": 43, "h": 130, "slugs": ["utility"],
         "rad": True, "note": ""},
        {"id": "cloaks", "name": "Cloaks", "short": "Clk", "x": 498, "y": 235, "w": 54, "h": 140, "rad": False,
         "note": "No radiator"},
        {"id": "garage", "name": "Garage", "x": 552, "y": 168, "w": 130, "h": 207, "rad": False, "roof": "tile",
         "temp": "sensor.dullatur_main_gd_temperature", "note": "Not heated",
         "lights": [["light.garage", "Inside lights"], ["light.garage_1", "Side lights"]],
         "covers": [["cover.dullatur_main_gd", "Garage door"]]},
        {"id": "pod", "name": "Pod", "x": 452, "y": 572, "w": 128, "h": 84, "rad": False, "roof": "flat",
         "temp": "sensor.pod_pod_temperature", "note": "Garden room, electric heater, not on the boiler",
         "media": [["media_player.pod_samsung", "Pod TV"]],
         "covers": [["cover.pod_pod_roof", "Velux"]]},
    ]},
    {"id": "first", "name": "First floor", "w": 443, "h": 452, "slabW": 471, "slabH": 480, "void": True, "rooms": [
        {"id": "aoffice", "name": "Alison's office", "short": "Alison", "x": 0, "y": 80, "w": 143, "h": 92,
         "slugs": ["alison_s_office", "alisons_office", "alison_office"], "rad": True, "note": "",
         "media": [["media_player.alisons_office_samsung", "TV"], ["media_player.bedroom", "Speaker"]]},
        {"id": "primary", "name": "Primary suite", "short": "Primary", "x": 0, "y": 172, "w": 143, "h": 245,
         "slugs": ["primary_suite", "primary_bedroom"], "rad": True, "note": "",
         "lights": [["light.primary_suite_lights", "Spots"], ["light.primary_suite_lights_1", "Overhead"]],
         "media": [["media_player.primary_bedroom_lg", "Bedroom TV"]]},
        {"id": "balcony", "name": "Balcony", "x": 188, "y": 0, "w": 93, "h": 42, "rad": False, "outdoor": True,
         "note": "Outside"},
        {"id": "library", "name": "Library", "x": 143, "y": 42, "w": 178, "h": 235, "slugs": ["library", "landing"],
         "rad": True, "note": "Gallery landing over the hall",
         "lights": [["light.landing_lights", "Landing spots"], ["light.landing_lights_1", "Stair light"],
                    ["switch.libary_lamp", "Lamp"], ["switch.pod_heater", "Christmas tree"]]},
        {"id": "pensuite", "name": "Primary en-suite", "short": "En-suite", "x": 143, "y": 277, "w": 65, "h": 175,
         "slugs": ["primary_en_suite", "en_suite"], "rad": True, "note": ""},
        {"id": "bath", "name": "Bathroom", "x": 208, "y": 277, "w": 83, "h": 175, "slugs": ["bathroom"], "rad": True,
         "note": "Family bathroom"},
        {"id": "guest2", "name": "Guest room 2", "short": "Guest 2", "x": 321, "y": 80, "w": 122, "h": 84,
         "slugs": ["guest_room_2"], "rad": True, "note": ""},
        {"id": "jj", "name": "Shower room", "short": "Shower", "x": 321, "y": 164, "w": 122, "h": 68,
         "slugs": ["shower_room", "jack_and_jill"], "rad": True, "note": "Shared by the guest rooms"},
        {"id": "guest1", "name": "Guest room 1", "short": "Guest 1", "x": 321, "y": 232, "w": 122, "h": 160,
         "slugs": ["guest_room_1"], "rad": True, "note": "",
         "media": [["media_player.guest_room_samsung", "Guest TV"]]},
    ]},
]


def switchable() -> set[str]:
    return {e for f in FLOORS for r in f["rooms"] for e, _ in r.get("lights", [])}


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _outside(states: list[dict[str, Any]]) -> float | None:
    for st in states:
        if st["entity_id"].startswith("weather."):
            t = _num(st.get("attributes", {}).get("temperature"))
            if t is not None:
                return t
    return None


def build(states: list[dict[str, Any]], radiators: list[dict[str, Any]], status: dict[str, Any]) -> dict[str, Any]:
    by_id = {st["entity_id"]: st for st in states}
    rads = {r["slug"]: r for r in radiators}
    used: set[str] = set()
    outside = _outside(states)

    def dev(eid: str, label: str) -> dict[str, Any]:
        st = by_id.get(eid)
        if not st:
            return {"id": eid, "name": label, "state": "missing"}
        a = st.get("attributes", {})
        d = {"id": eid, "name": label, "state": st.get("state")}
        if eid.startswith("cover."):
            d["position"] = a.get("current_position")
        if eid.startswith("media_player."):
            d["title"] = a.get("media_title") or a.get("source") or a.get("app_name")
        return d

    floors = []
    for f in FLOORS:
        rooms = []
        for r in f["rooms"]:
            out = {k: r[k] for k in ("id", "name", "x", "y", "w", "h") if k in r}
            out.update({"short": r.get("short"), "note": r.get("note", ""), "roof": r.get("roof"),
                        "outdoor": bool(r.get("outdoor")), "rad": r.get("rad", True)})
            rr = next((rads[s] for s in r.get("slugs", []) if s in rads), None)
            if rr:
                used.add(rr["slug"])
                out["heat"] = {k: rr.get(k) for k in (
                    "slug", "temp", "target", "plan", "plan_label", "plan_until", "override", "judged_against",
                    "wants_heat", "stuck", "stuck_why", "heating", "has_valve", "has_thermostat", "valve_ok", "sensor_only", "kind",
                    "profile", "borrowed", "low_battery", "counted")}
                out["temp"] = rr.get("temp")
            elif r.get("outdoor"):
                out["temp"] = outside
            elif r.get("temp"):
                out["temp"] = _num((by_id.get(r["temp"]) or {}).get("state"))
            else:
                out["temp"] = None
            out["lights"] = [dev(e, n) for e, n in r.get("lights", [])]
            out["media"] = [dev(e, n) for e, n in r.get("media", [])]
            out["covers"] = [dev(e, n) for e, n in r.get("covers", [])]
            rooms.append(out)
        floors.append({k: f[k] for k in ("id", "name", "w", "h", "slabW", "slabH")} |
                      {"garden": bool(f.get("garden")), "void": bool(f.get("void")), "rooms": rooms})
    unplaced = [{"slug": r["slug"], "name": r["name"], "temp": r.get("temp")} for r in radiators if r["slug"] not in used]
    boiler = status.get("boiler") or {}
    return {
        "floors": floors, "unplaced": unplaced, "outside": outside,
        "mode": status.get("mode"), "demand": bool(status.get("demand")),
        "firing": bool(boiler.get("firing")), "rooms_wanting": status.get("rooms_wanting", []),
        "guests": status.get("guests"),
    }


async def toggle(eid: str) -> None:
    domain = eid.split(".", 1)[0]
    await ha.call_service(domain, "toggle", {"entity_id": eid})
