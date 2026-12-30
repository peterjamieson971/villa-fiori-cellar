"""The tools that change things. Each works out what to do, then goes through the gate."""
from __future__ import annotations

import asyncio
import copy
import re
import time
from typing import Any

from . import approvals, gate, ha, privacy, tools
from .tools import ToolError

WHO = "Claude (Peter)"
_lamps: tuple[float, set[str]] = (0.0, set())


async def lamps() -> set[str]:
    """Plugs and switches that are really lights: the heating app's floor plan knows them."""
    global _lamps
    if time.time() - _lamps[0] < 600:
        return _lamps[1]
    try:
        h = await ha.heating("house")
        found = {d["id"] for f in h.get("floors", []) for r in f.get("rooms", []) for d in r.get("lights", []) if d.get("id")}
        _lamps = (time.time(), found)
    except (ha.HAError, KeyError):
        pass
    return _lamps[1]


async def look(fresh: bool = False) -> gate.Gate:
    states, reg, cfg, lights = await asyncio.gather(ha.states(), ha.registry(), ha.configs(fresh), lamps())
    return gate.Gate(states, reg, cfg, lights)


def _plain(domain: str, service: str) -> str:
    return {"turn_on": "Turn on", "turn_off": "Turn off", "toggle": "Switch", "open_cover": "Open", "close_cover": "Close", "stop_cover": "Stop",
            "set_cover_position": "Move", "trigger": "Run"}.get(service, f"{domain}.{service} on")


async def perform(domain: str, service: str, data: dict[str, Any], title: str) -> tuple[str, str]:
    """Do it, ask about it or refuse it. Returns ('done' | 'asked' | 'refused', words)."""
    data = copy.deepcopy(data)
    g = await look()
    d = g.decide(domain, service, data)
    if d.level == gate.NEVER:
        return "refused", f"Not allowed: {d.reason}. This is off limits for the assistant, even with approval."
    if d.level == gate.OK:
        await ha.act(gate.permit(g, domain, service, data), domain, service, data)
        return "done", title
    reasons, mark = {(f.level, f.reason, f.about) for f in d.findings}, g.evidence(domain, service, data, None)

    async def run() -> str:
        now = await look(fresh=True)
        again = now.decide(domain, service, data)
        if not {(f.level, f.reason, f.about) for f in again.findings} <= reasons or now.evidence(domain, service, data, None) != mark:
            raise PermissionError("something in it changed since you were asked, so it wasn't done")
        await ha.act(gate.permit(now, domain, service, data, approved=True), domain, service, data)
        return title
    await approvals.ask(title, f"Asked because {d.reason}.", run, WHO)
    return "asked", (f"Sent to Peter's iPhone for approval, because {d.reason}. It has NOT been done. It only happens if he approves within "
                     f"{approvals.MINUTES} minutes; check_approvals shows what he answered.")


async def _settle(eids: list[str], before: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Wait a moment for things to change, then read what they really are."""
    now: dict[str, dict[str, Any]] = {}
    for wait in (0.7, 0.9, 1.6, 2.0):
        await asyncio.sleep(0 if ha.fake else wait)
        now = {s["entity_id"]: s for s in await ha.states() if s["entity_id"] in eids}
        if all(tools._value(now[e]) != before.get(e) for e in eids if e in now):
            break
    return now


async def _pick(things: str, kinds: tuple[str, ...]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """The things named, one or several separated by commas. Also returns every state and the registry."""
    states, reg = await tools._load()
    pool = [s for s in states if s["entity_id"].split(".", 1)[0] in kinds]
    out: list[dict[str, Any]] = []
    for part in [p.strip() for p in things.split(",") if p.strip()]:
        if privacy.is_secret(part.replace(" ", "_")):
            raise ToolError("That's private, so it can't be used.")
        exact = [s for s in pool if s["entity_id"] == part.lower()]
        if exact:
            out += exact
            continue
        hits = tools._best(part, pool, reg, n=6)
        if not hits:
            raise ToolError(f"Nothing matches '{part}'. Use find_things to get its entity id.")
        words = tools._words(part)
        top = tools._score(words, hits[0], reg.get(hits[0]["entity_id"], {}))
        close = [h for h in hits if tools._score(words, h, reg.get(h["entity_id"], {})) >= top - 0.35]
        if len(close) > 1:
            raise ToolError(f"'{part}' could be: " + "; ".join(f"{tools._name(c)} ({c['entity_id']})" for c in close)
                            + ". Call again with the entity ids you want, separated by commas.")
        out.append(hits[0])
    return list({s["entity_id"]: s for s in out}.values()), states, reg


async def _each(picked: list[dict[str, Any]], plan: dict[str, tuple[str, str, dict[str, Any]]], label: str) -> str:
    before = {s["entity_id"]: tools._value(s) for s in picked}
    names = {s["entity_id"]: tools._name(s) for s in picked}
    groups: dict[str, tuple[str, str, dict[str, Any], list[str]]] = {}
    for eid, (d, sv, data) in plan.items():
        k = f"{d}.{sv}:{sorted(data.items())}"
        groups.setdefault(k, (d, sv, data, []))[3].append(eid)
    lines, done = [], []
    for d, sv, data, eids in groups.values():
        single = len(eids) == 1
        try:
            res, words = await perform(d, sv, {**data, "entity_id": eids[0] if single else eids}, f"{label or _plain(d, sv)} {', '.join(names[e] for e in eids)}")
        except approvals.CantAsk as e:
            res, words = "refused", f"This needs Peter's approval, but {e}"
        if res == "done":
            done += eids
        else:
            lines.append(f"{', '.join(names[e] for e in eids)}: {words}")
    if done:
        now = await _settle(done, before)
        for e in done:
            v = tools._value(now[e]) if e in now else "unknown"
            lines.append(f"{names[e]}: now {v}" + (" (no change seen yet; it was already like that, or it's slow to answer)" if v == before[e] else ""))
    return "\n".join(lines)


async def control(things: str, do: str, level: float | None = None) -> str:
    """Lights, lamps, blinds, roof windows, the garage door and the bar."""
    do = do.strip().lower()
    picked, _, _ = await _pick(things, ("light", "switch", "cover", "input_boolean", "fan"))
    plan = {}
    for s in picked:
        eid, kind = s["entity_id"], s["entity_id"].split(".", 1)[0]
        if kind == "cover":
            verb = {"open": "open_cover", "on": "open_cover", "close": "close_cover", "off": "close_cover", "stop": "stop_cover", "set": "set_cover_position"}.get(do)
            if not verb or (verb == "set_cover_position" and level is None):
                raise ToolError(f"{tools._name(s)} can be opened, closed, stopped, or set to a level from 0 (closed) to 100 (open).")
            plan[eid] = ("cover", verb, {"position": max(0, min(100, int(level or 0)))} if verb == "set_cover_position" else {})
            continue
        if gate._BAR.match(eid):
            if do not in ("open", "close"):
                raise ToolError("Say open or close for the Stagger Inn.")
            plan[eid] = ("switch", "turn_off" if do == "open" else "turn_on", {})
            continue
        if do not in ("on", "off", "set"):
            raise ToolError(f"{tools._name(s)} can be turned on or off" + (", or set to a brightness" if kind == "light" else "") + ".")
        if kind == "light" and (do == "set" or level is not None) and do != "off":
            if level is None:
                raise ToolError("Give a brightness from 1 to 100.")
            plan[eid] = ("light", "turn_on", {"brightness_pct": max(1, min(100, int(level)))})
        elif do == "set":
            raise ToolError(f"{tools._name(s)} can only be turned on or off.")
        else:
            plan[eid] = (kind, f"turn_{do}", {})
    return await _each(picked, plan, "")


async def media(player: str, do: str, value: str = "") -> str:
    """TVs and speakers."""
    do = do.strip().lower().replace(" ", "_")
    states, reg = await tools._load()
    real = [s for s in states if s["entity_id"].startswith("media_player.")
            and reg.get(s["entity_id"], {}).get("platform") not in ("music_assistant", "cast", "smartthings", "mhub", "dlna_dmr", "unifiprotect")]
    exact = [s for s in states if s["entity_id"] in [p.strip() for p in player.split(",")]]
    picked: list[dict[str, Any]] = exact
    if not exact:
        for part in [p.strip() for p in player.split(",") if p.strip()]:
            tv = bool(re.search(r"\b(tv|telly|television)\b", part, re.I))
            pool = [s for s in real if (reg.get(s["entity_id"], {}).get("platform") in tools.TV_SETS) == tv] or real
            words = [w for w in tools._words(part) if w not in ("tv", "telly", "television", "speaker", "speakers", "sonos", "music")]
            hits = [s for s in tools._best(" ".join(words) or part, pool, reg, n=5) if s["state"] != "unavailable"]
            if not hits:
                raise ToolError(f"No TV or speaker matches '{part}'. Use find_things with kind media_player.")
            if not tv:
                hits.sort(key=lambda s: reg.get(s["entity_id"], {}).get("platform") != "sonos")
            picked.append(hits[0])
    simple = {"pause": "media_pause", "play": "media_play", "resume": "media_play", "stop": "media_stop", "next": "media_next_track",
              "previous": "media_previous_track", "on": "turn_on", "off": "turn_off"}
    if do in simple:
        svc, data = simple[do], {}
    elif do in ("mute", "unmute"):
        svc, data = "volume_mute", {"is_volume_muted": do == "mute"}
    elif do == "volume":
        try:
            n = float(value)
        except ValueError:
            raise ToolError("Give a volume from 0 to 100.") from None
        svc, data = "volume_set", {"volume_level": round(max(0.0, min(100.0, n)) / 100, 2)}
    elif do in ("volume_up", "volume_down"):
        svc, data = do, {}
    elif do == "source":
        opts = (picked[0].get("attributes") or {}).get("source_list") or []
        hit = next((o for o in opts if str(o).lower() == value.strip().lower()), None)
        if not hit:
            raise ToolError(f"{tools._name(picked[0])} has these sources: {', '.join(map(str, opts)) or 'none listed'}.")
        svc, data = "select_source", {"source": hit}
    else:
        raise ToolError("Choose one of: play, pause, stop, next, previous, on, off, mute, unmute, volume, volume_up, volume_down, source.")
    return await _each(picked, {s["entity_id"]: ("media_player", svc, data) for s in picked}, svc.replace("_", " ").capitalize())


async def play_music(room: str, what: str, kind: str = "") -> str:
    """Start music in a room."""
    states, reg = await tools._load()
    pool = [s for s in states if reg.get(s["entity_id"], {}).get("platform") == "music_assistant" and s["entity_id"].startswith("media_player.")
            and s["state"] != "unavailable" and not re.search(r"\btv\b|macbook|display", tools._name(s), re.I)]
    hits = tools._best(room, pool, reg, n=3)
    if not hits:
        raise ToolError(f"No music player for '{room}'. There are: {', '.join(sorted({tools._name(s) for s in pool}))}.")
    if not what.strip():
        raise ToolError("Say what to play: an artist, album, playlist, song or radio station.")
    data: dict[str, Any] = {"entity_id": hits[0]["entity_id"], "media_id": what.strip()}
    if kind.strip().lower() in ("artist", "album", "track", "playlist", "radio"):
        data["media_type"] = kind.strip().lower()
    res, words = await perform("music_assistant", "play_media", data, f"Play {what} in {tools._name(hits[0])}")
    if res != "done":
        return words
    await asyncio.sleep(0 if ha.fake else 4)
    now = next((s for s in await ha.states() if s["entity_id"] == hits[0]["entity_id"]), hits[0])
    return f"Asked {tools._name(hits[0])} to play '{what}'. It now shows: {tools._value(now)}."


async def set_heating(room: str, do: str, temperature: float | None = None) -> str:
    """Room heating, through the heating app."""
    rows: list[dict[str, Any]] = []

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            if x.get("slug") and "has_valve" in x:
                rows.append(x)
            else:
                for v in x.values():
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(await ha.heating("radiators"))
    do = do.strip().lower().replace(" ", "_")
    want = re.sub(r"[^a-z0-9]+", "_", room.lower().replace("'s", "_s")).strip("_").removeprefix("the_").removesuffix("_room" if "guest" not in room.lower() else "\0")
    r = next((x for x in rows if x["slug"] == want), None) or next((x for x in rows if x["slug"].replace("_", "") == want.replace("_", "")), None)
    if not r:
        alias = {"living": "majlis", "lounge": "majlis", "peter_s_office": "office", "my_office": "office", "stagger_inn": "bar", "alison": "alison_s_office",
                 "alisons_office": "alison_s_office", "landing": "library", "sunroom": "snug", "guest_room": "guest_room_1", "guest": "guest_room_1"}.get(want)
        r = next((x for x in rows if x["slug"] == alias), None)
    if not r:
        raise ToolError(f"No room called '{room}' in the heating app. It has: {', '.join(x['name'] for x in rows)}.")
    base = f"radiators/{r['slug']}"
    todo: list[tuple[str, dict[str, Any]]]
    if do in ("set", "hold"):
        if temperature is None or not 5 <= float(temperature) <= 26:
            raise ToolError("Give a temperature from 5 to 26 degrees.")
        todo = [(f"{base}/target", {"temp": round(float(temperature) * 2) / 2})]
        if do == "hold":
            todo.append((f"{base}/manual", {"on": True}))
    elif do in ("release", "back_to_plan"):
        todo = [(f"{base}/manual", {"on": False})]
    elif do in ("off", "on"):
        todo = [(f"{base}/enabled", {"on": do == "on"})]
    elif do in ("in_use", "empty"):
        todo = [(f"{base}/occupied", {"on": do == "in_use"})]
    else:
        raise ToolError("Choose one of: set, hold, release, off, on, in_use, empty.")
    for path, body in todo:
        await ha.heating_change(gate.heating_permit(path, body), path, body)
    rows.clear()
    walk(await ha.heating("radiators"))
    n = next(x for x in rows if x["slug"] == r["slug"])
    state = "switched off" if n.get("off") else "held until released" if n.get("manual") else "changed by hand until the plan's next change" if n.get("override") else "following the plan"
    return f"{n['name']}: {n.get('temp')}°, now set to {n.get('target')}°, {state}. {'It wants heat.' if n.get('wants_heat') else 'It does not need heat right now.'}"


async def run(name: str) -> str:
    """One of Peter's scripts, scenes or automations."""
    picked, _, _ = await _pick(name, ("script", "scene", "automation"))
    s = picked[0]
    eid = s["entity_id"]
    domain = eid.split(".", 1)[0]
    try:
        res, words = await perform(domain, "trigger" if domain == "automation" else "turn_on", {"entity_id": eid}, f"Run '{tools._name(s)}'")
    except approvals.CantAsk as e:
        raise ToolError(f"This needs Peter's approval, but {e}") from e
    return f"Started '{tools._name(s)}'." if res == "done" else words


async def set_house(what: str, to: str) -> str:
    """House mode and who's staying."""
    states = {s["entity_id"]: s for s in await ha.states()}
    key, to = what.strip().lower().replace(" ", "_"), to.strip()
    if key in ("mode", "house_mode"):
        s = states.get("input_select.house_mode")
        opts = ((s or {}).get("attributes") or {}).get("options") or []
        hit = next((o for o in opts if o.lower() == to.lower()), None)
        if not s or not hit:
            raise ToolError(f"House mode can be: {', '.join(opts) or 'nothing yet'}.")
        return await _each([s], {s["entity_id"]: ("input_select", "select_option", {"option": hit})}, f"Set house mode to {hit}:")
    m = re.search(r"(\d)", key)
    s = states.get(f"input_boolean.guest_room_{m.group(1) if m else '1'}_occupied") if "guest" in key else None
    if not s:
        raise ToolError("Choose 'mode', 'guest room 1' or 'guest room 2'.")
    on = to.lower() in ("in use", "in_use", "on", "yes", "occupied", "staying")
    return await _each([s], {s["entity_id"]: ("input_boolean", "turn_on" if on else "turn_off", {})}, "")


async def shopping_list(do: str, item: str) -> str:
    """Add to or tick off the shopping list."""
    lst = next((s for s in await ha.states() if s["entity_id"].startswith("todo.")), None)
    if not lst or not item.strip():
        raise ToolError("Say what to add or tick off.")
    do = do.strip().lower()
    items = (await ha.ask("todo", "get_items", lst["entity_id"], {"status": ["needs_action"]})).get("items", [])
    if do == "add":
        call = ("add_item", {"entity_id": lst["entity_id"], "item": item.strip()[:120]})
    elif do in ("tick", "tick_off", "done", "remove"):
        hit = next((i for i in items if i.get("summary", "").lower() == item.strip().lower()), None)
        if not hit:
            raise ToolError(f"'{item}' isn't on the list. It has: {', '.join(i.get('summary', '') for i in items) or 'nothing'}.")
        call = ("update_item", {"entity_id": lst["entity_id"], "item": hit["summary"], "status": "completed"})
    else:
        raise ToolError("Choose add or tick.")
    res, words = await perform("todo", call[0], call[1], f"{do} {item}")
    return (await tools.lists()) if res == "done" else words


async def other_action(action: str, target: str = "", data: dict[str, Any] | None = None) -> str:
    """Any other Home Assistant action. Most need Peter's approval."""
    m = re.fullmatch(r"\s*([a-z0-9_]+)\.([a-z0-9_]+)\s*", action.lower())
    if not m:
        raise ToolError("Give the action as domain.action, for example select.select_option.")
    body = dict(data or {})
    ids = [t.strip() for t in target.split(",") if t.strip()]
    if any(not re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", t) for t in ids):
        raise ToolError("Give the target as entity ids.")
    if ids:
        body["entity_id"] = ids if len(ids) > 1 else ids[0]
    states = {s["entity_id"]: s for s in await ha.states()}
    who = ", ".join(tools._name(states[i]) if i in states else i for i in ids)
    shown = ", ".join(f"{k} {privacy.scrub(str(v))[:60]}" for k, v in body.items() if k != "entity_id")
    try:
        _, words = await perform(m[1], m[2], body, (_plain(m[1], m[2]) + f" {who}" if who else f"{m[1]}.{m[2]}") + (f" ({shown})" if shown else ""))
    except approvals.CantAsk as e:
        raise ToolError(f"This needs Peter's approval, but {e}") from e
    return words if words.startswith(("Sent", "Not allowed")) else f"Done: {words}."


async def check_approvals() -> str:
    """What Peter was asked and what he said."""
    return approvals.summary()


_S, _N = {"type": "string"}, {"type": "number"}
TOOLS: dict[str, dict[str, Any]] = {
    "control": {"fn": control, "description": "Turn lights, lamps and tree plugs on or off or set brightness; open, close or stop roof windows, blinds and the garage door; open or close the Stagger Inn (the bar). Returns the real state afterwards. Opening the garage asks Peter first.", "props": {
        "things": {**_S, "description": "Names or entity ids, separated by commas"}, "do": {**_S, "enum": ["on", "off", "set", "open", "close", "stop"]},
        "level": {**_N, "description": "Brightness 1 to 100, or how far open 0 to 100"}}, "need": ["things", "do"]},
    "media": {"fn": media, "description": "Control a TV or speaker: play, pause, volume, mute, source, on, off. For music in a room, name the room; for the television say 'snug TV'.", "props": {
        "player": {**_S, "description": "Room, name or entity id; several separated by commas"},
        "do": {**_S, "enum": ["play", "pause", "stop", "next", "previous", "on", "off", "mute", "unmute", "volume", "volume_up", "volume_down", "source"]},
        "value": {**_S, "description": "Volume 0 to 100, or the source name"}}, "need": ["player", "do"]},
    "play_music": {"fn": play_music, "description": "Start playing an artist, album, playlist, song or radio station in a room.", "props": {
        "room": _S, "what": {**_S, "description": "What to play, in plain words"}, "kind": {**_S, "description": "Optional: artist, album, track, playlist or radio"}}, "need": ["room", "what"]},
    "set_heating": {"fn": set_heating, "description": "Change a room's heating through the heating app. set: until the plan's next change. hold: keep it until released. release: back to the plan. off/on: switch the room's heating off (held at 16) or on. in_use/empty: guest rooms.", "props": {
        "room": _S, "do": {**_S, "enum": ["set", "hold", "release", "off", "on", "in_use", "empty"]}, "temperature": {**_N, "description": "Degrees, for set and hold"}}, "need": ["room", "do"]},
    "run": {"fn": run, "description": "Run one of the house's own scripts, scenes or automations, such as goodnight, movie or all lights off. Find its name with automations. Anything that would do something held asks Peter first.", "props": {
        "name": {**_S, "description": "Its name or entity id"}}, "need": ["name"]},
    "set_house": {"fn": set_house, "description": "Set the house mode (Home, Away, Night) or mark a guest room as in use or empty.", "props": {
        "what": {**_S, "description": "mode, guest room 1 or guest room 2"}, "to": {**_S, "description": "The mode, or 'in use' or 'empty'"}}, "need": ["what", "to"]},
    "shopping_list": {"fn": shopping_list, "description": "Add something to the shopping list or tick it off.", "props": {"do": {**_S, "enum": ["add", "tick"]}, "item": _S}, "need": ["do", "item"]},
    "other_action": {"fn": other_action, "description": "Any other Home Assistant action, when no other tool fits. Most of these go to Peter's iPhone for approval first; some are never allowed.", "props": {
        "action": {**_S, "description": "domain.action"}, "target": {**_S, "description": "Entity ids, separated by commas"},
        "data": {"type": "object", "description": "The action's other settings", "additionalProperties": True}}, "need": ["action"]},
    "check_approvals": {"fn": check_approvals, "description": "What Peter has been asked to approve and what he answered.", "props": {}},
}
