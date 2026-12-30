"""The gate. Every change goes through decide(), and nothing changes without a Permit it hands out.

Three answers: OK (do it), ASK (only if Peter approves on his phone) and NEVER.
The rule of thumb is that anything not known to be safe is ASK. Scripts, scenes and automations are opened up and
judged by what's inside them; anything inside that can't be read counts as unsafe.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

OK, ASK, NEVER = 0, 1, 2
# Reasons that stay serious even when reached through a knock-on effect (a helper that sets off an automation).
SERIOUS = {"garage", "camera", "restart", "alarm", "lock", "network", "secret"}

WORDS = {
    "garage": "opens the garage or a door", "camera": "could turn off, blind or cut power to a camera", "restart": "restarts or reloads part of Home Assistant",
    "alarm": "touches the alarm, fire or perimeter system", "lock": "works a lock", "network": "changes the network, Wi-Fi or firewall",
    "secret": "touches a password, PIN or key", "delete": "deletes something", "appliance": "works an appliance", "announce": "makes an announcement or a loud sound",
    "message": "sends a message to someone", "unknown": "isn't on the known-safe list", "unreadable": "has a part that can't be checked in advance",
}

_CAMERA = re.compile(r"camera|(^|_)cam(_|$)|recording|privacy|detection|detect_|doorbell|protect|nvr|cctv", re.I)
_ALARM = re.compile(r"fire_|(^|_)fa_|alarm|perimeter|lockdown|(^|_)sec_|security|intruder|siren|smoke|panic|tamper|deterren", re.I)
_FIRE = re.compile(r"fire_alarm|fire_open|(^|_)fa_|smoke|intruder|panic|tamper|sec_lockdown", re.I)   # never touched directly
_CLOCK = re.compile(r"guest_room_alarm", re.I)            # the guest bedside alarm clock
_NET = re.compile(r"wifi|wi_fi|firewall|vpn|(^|_)poe(_|$)|(^|_)port_|unifi|wlan|ssid", re.I)
_DOOR = re.compile(r"garage|(^|_)gd(_|$)|gate|door", re.I)
_BAR = re.compile(r"^switch\.unifi_network_stagger_inn_closed$")
_SPEECH = re.compile(r"tts|announce|speak|google_translate|media-source://(tts|media_source)", re.I)
_ID = re.compile(r"\b[a-z_]+\.[a-z0-9_]+\b")

SAFE_COVER_CLASS = {"window", "blind", "shade", "shutter", "curtain", "awning", "damper"}
PLAYER = {"media_play", "media_pause", "media_stop", "media_play_pause", "media_next_track", "media_previous_track", "media_seek",
          "volume_set", "volume_up", "volume_down", "volume_mute", "select_source", "select_sound_mode", "turn_on", "turn_off", "toggle",
          "join", "unjoin", "clear_playlist", "shuffle_set", "repeat_set"}
SWITCHING = {"turn_on", "turn_off", "toggle"}
# Harmless inside one of Peter's own scripts, though the assistant can't call them freely.
QUIET_INSIDE = {"wake_on_lan.send_magic_packet", "ai_task.generate_data", "timer.start", "timer.cancel", "timer.pause", "timer.finish",
                "counter.increment", "counter.decrement", "counter.reset", "cast.show_lovelace_view", "fully_kiosk.load_url",
                "browser_mod.navigate", "browser_mod.popup"}
# Harmless whatever they're aimed at.
QUIET = {"logbook.log", "homeassistant.update_entity", "weather.get_forecasts", "todo.add_item", "todo.update_item", "todo.get_items", "calendar.get_events", "music_assistant.play_media", "music_assistant.search", "music_assistant.get_library",
         "music_assistant.get_queue", "music_assistant.transfer_queue"}
HELPER = {"input_boolean", "input_select", "input_number", "input_text", "input_datetime", "input_button"}
# Helpers the assistant may set directly. Everything else it can only set through one of Peter's scripts, or with approval.
OPEN_HELPERS = re.compile(r"^(input_select\.house_mode|input_boolean\.guest(s_staying|_room_\d+_occupied)|input_boolean\.quiet_mode)$")
NEVER_DOMAIN = {"lock": "lock", "alarm_control_panel": "alarm", "shell_command": "unknown", "python_script": "unknown", "pyscript": "unknown",
                "hassio": "restart", "mqtt": "unknown", "zha": "unknown", "auth": "secret", "unifi": "network", "unifi_network": "network",
                "command_line": "unknown", "rest_command": "unknown", "ssh_command": "unknown", "update": "restart"}


@dataclass
class Finding:
    level: int
    reason: str
    about: str

    def words(self) -> str:
        return f"{self.about} {WORDS.get(self.reason, self.reason)}"


@dataclass
class Decision:
    level: int
    findings: list[Finding] = field(default_factory=list)

    @property
    def reason(self) -> str:
        top = [f for f in self.findings if f.level == self.level] or self.findings
        seen: list[str] = []
        for f in top:
            if f.words() not in seen:
                seen.append(f.words())
        return "; ".join(seen[:3])


class Permit:
    """Leave to do one exact thing, once."""
    __slots__ = ("_mark", "_used")
    _KEY = object()

    def __init__(self, key: object, domain: str, service: str, data: dict[str, Any]):
        if key is not Permit._KEY:
            raise PermissionError("Only the gate gives permits")
        self._mark, self._used = fingerprint(domain, service, data), False

    def use(self, domain: str, service: str, data: dict[str, Any]) -> bool:
        if self._used or self._mark != fingerprint(domain, service, data):
            return False
        self._used = True
        return True


def fingerprint(domain: str, service: str, data: Any) -> str:
    return hashlib.sha256(json.dumps([domain, service, data], sort_keys=True, default=str).encode()).hexdigest()


def as_list(v: Any) -> list[Any]:
    if v is None:
        return []
    if isinstance(v, str):
        return [x.strip() for x in v.split(",") if x.strip()] if "{" not in v else [v]
    return list(v) if isinstance(v, (list, tuple, set)) else [v]


def templated(v: Any) -> bool:
    return any("{{" in t or "{%" in t for t in _strings(v))


def _strings(v: Any) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [t for k, x in v.items() for t in [str(k)] + _strings(x)]
    if isinstance(v, (list, tuple)):
        return [t for x in v for t in _strings(x)]
    return []


def as_triggers(v: Any) -> list[Any]:
    out: list[Any] = []
    for t in v if isinstance(v, list) else [v] if v else []:
        nested = t.get("triggers") if isinstance(t, dict) else None
        out += as_triggers(nested) if nested else [t]
    return out


_OFFLINE = {"unavailable", "unknown"}


def goes_offline(trig: Any) -> bool:
    """True only for a trigger that plainly means 'this has gone offline'. Anything unusual counts as no."""
    if not isinstance(trig, dict):
        return False
    kind = trig.get("trigger") or trig.get("platform")
    if kind == "state":
        to = as_list(trig.get("to"))
        return bool(to) and set(map(str, to)) <= _OFFLINE and "attribute" not in trig
    if kind != "template" or not isinstance(trig.get("value_template"), str):
        return False
    t = trig["value_template"]
    if re.search(r"\bnot\b|!=|==|<|\breject|\belse\b|\bif\b|{%|state_attr|is_state_attr", t):
        return False
    words = {w for pair in re.findall(r"'([^']*)'|\"([^\"]*)\"", t) for w in pair if w}
    words = {w for w in words if not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", w) and w != "is_state"}
    return bool(words) and words <= _OFFLINE


class Gate:
    """One look at the house: states, registry and what the scripts do, all from the same moment."""

    def __init__(self, states: list[dict[str, Any]], registry: dict[str, dict[str, Any]], configs: dict[str, Any], lamps: set[str] | None = None):
        self.states = {s["entity_id"]: s for s in states}
        self.reg, self.configs, self.lamps = registry, configs, lamps or set()
        self._auto: list[tuple[str, list[tuple[str, bool, bool]], list[Finding]]] | None = None

    # ---------------------------------------------------------------- what is being aimed at
    def expand(self, target: dict[str, Any], domain: str) -> tuple[set[str], bool]:
        """Entity ids behind a target. The second value says whether part of it couldn't be read."""
        found: set[str] = set()
        blind = False
        for key in ("entity_id", "area_id", "device_id", "label_id", "floor_id"):
            for v in as_list(target.get(key)):
                if not isinstance(v, str) or templated(v):
                    blind = True
                elif key == "entity_id":
                    if v == "all":
                        found |= {e for e in self.states if domain in ("homeassistant", e.split(".", 1)[0])}
                    elif "." in v:
                        found.add(v)
                    else:                                     # a registry id
                        hit = next((e for e, r in self.reg.items() if r.get("id") == v), None)
                        found.add(hit) if hit else None
                        blind = blind or not hit
                else:
                    f = {"area_id": "area_id", "device_id": "device_id", "floor_id": "floor_id"}.get(key)
                    hits = {e for e, r in self.reg.items() if (v in r.get("labels", []) if key == "label_id" else r.get(f) == v)}
                    found |= {e for e in hits if domain in ("homeassistant", e.split(".", 1)[0])}
        unknown = {k for k in target if k not in ("entity_id", "area_id", "device_id", "label_id", "floor_id")}
        todo, done = list(found), set()
        while todo:                                           # groups hide their members
            e = todo.pop()
            if e in done:
                continue
            done.add(e)
            members = (self.states.get(e, {}).get("attributes") or {}).get("entity_id")
            if members and e.split(".", 1)[0] != "scene":
                todo += [m for m in as_list(members) if isinstance(m, str)]
        return done, blind or bool(unknown)

    def _name(self, eid: str) -> str:
        return str((self.states.get(eid, {}).get("attributes") or {}).get("friendly_name") or eid)

    def _text(self, eid: str) -> str:
        r = self.reg.get(eid, {})
        return f"{eid.split('.', 1)[-1]} {self._name(eid)} {r.get('device', '')}".replace(" ", "_")

    # ---------------------------------------------------------------- one entity
    def entity(self, domain: str, service: str, eid: str, data: dict[str, Any]) -> Finding | None:
        """What's wrong with doing this to this entity; None when nothing is."""
        name, kind = self._name(eid), eid.split(".", 1)[0]
        platform = self.reg.get(eid, {}).get("platform", "")
        cls = (self.states.get(eid, {}).get("attributes") or {}).get("device_class")
        text = self._text(eid)
        from . import privacy
        if privacy.is_secret(eid) or (self.states.get(eid, {}).get("attributes") or {}).get("mode") == "password":
            return Finding(NEVER, "secret", name)
        if kind == "lock":
            return Finding(NEVER, "lock", name)
        if kind in ("alarm_control_panel",):
            return Finding(NEVER, "alarm", name)
        if kind == "siren":
            return Finding(ASK, "announce", name)
        if _BAR.match(eid):
            return None if service in SWITCHING and service != "toggle" else Finding(ASK, "unknown", name)
        if kind == "camera" or platform == "unifiprotect":
            return Finding(ASK, "camera", name)
        if platform in ("unifi", "unifi_network", "unifi_access"):
            return Finding(NEVER, "network", name)
        if kind == "cover":
            closing = service in ("close_cover", "stop_cover", "close_cover_tilt", "stop_cover_tilt", "turn_off") or \
                (service == "set_cover_position" and data.get("position") in (0, "0"))
            if closing:
                return None
            if cls in SAFE_COVER_CLASS and not _DOOR.search(text):
                return None
            return Finding(ASK, "garage", name)
        if eid not in self.states:
            return Finding(ASK, "unreadable", f"'{eid}' doesn't exist here, so it")
        if _ALARM.search(text) and not _CLOCK.search(text):
            return Finding(ASK, "alarm", name)
        if kind in ("light", "media_player"):
            return None
        if kind == "climate":
            return Finding(ASK, "unknown", f"{name} is run by the heating app; changing it directly")
        if kind == "switch":
            if _CAMERA.search(text):
                return Finding(ASK, "camera", name)
            if _NET.search(text):
                return Finding(NEVER, "network", name)
            if eid in self.lamps:
                return None
            return Finding(ASK, "unknown", name)
        if _CAMERA.search(text):
            return Finding(ASK, "camera", name)
        if kind in HELPER:
            return None if OPEN_HELPERS.match(eid) else Finding(ASK, "unknown", name)
        if platform in ("home_connect", "smartthings", "lg_thinq", "miele"):
            return Finding(ASK, "appliance", name)
        return Finding(ASK, "unknown", name)

    # ---------------------------------------------------------------- one action
    def call(self, domain: str, service: str, data: dict[str, Any], target: dict[str, Any] | None = None, *, inside: str = "",
             seen: frozenset[str] = frozenset()) -> list[Finding]:
        """Everything of note about one action. `inside` names the script it's part of; then it's Peter's own work, so ordinary
        helpers and templated lights and players are fine, but the holds are exactly the same."""
        domain, service = domain.lower().strip(), service.lower().strip()
        data = data or {}
        full = f"{domain}.{service}"
        what = f"{inside + ': ' if inside else ''}{full}"
        tgt = dict(target or {})
        for k in ("entity_id", "area_id", "device_id", "label_id", "floor_id"):
            if k in data:
                tgt[k] = as_list(tgt.get(k)) + as_list(data[k])
        if domain == "script" and service not in ("turn_on", "turn_off", "toggle", "reload"):
            return self.script(f"script.{service}", seen)
        if domain in ("homeassistant",) and service in ("turn_on", "turn_off", "toggle"):
            ids, blind = self.expand(tgt, "homeassistant")
            out = [Finding(ASK, "unreadable", what)] if blind or not ids else []
            for e in sorted(ids):
                kind = e.split(".", 1)[0]
                verb = {"turn_on": "open_cover", "turn_off": "close_cover", "toggle": "toggle"}[service] if kind == "cover" else service
                out += self.call(kind, verb, {k: v for k, v in data.items() if k not in tgt}, {"entity_id": e}, inside=inside, seen=seen)
            return out
        if full == "scene.create":
            members = list(data.get("entities") or {}) if isinstance(data.get("entities") or {}, dict) else ["{{"]
            members += as_list(data.get("snapshot_entities"))
            if any(templated(m) for m in members):
                return [Finding(ASK, "unreadable", what)]
            return [f for m in members for f in self._scene_member(str(m)) if f.reason in SERIOUS]
        if full in QUIET or (inside and full in QUIET_INSIDE):
            if full == "music_assistant.play_media" and data.get("announce"):
                return [Finding(ASK, "announce", what)]
            return []
        if domain in NEVER_DOMAIN:
            # Inside one of Peter's own scripts these need his approval; asked for directly they're refused.
            net = "network" if _NET.search(json.dumps(data, default=str) + service) else NEVER_DOMAIN[domain]
            level = NEVER if not inside or net in ("network", "lock", "secret") or domain in ("lock", "alarm_control_panel", "auth", "hassio") else ASK
            return [Finding(level, net, what)]
        if domain == "homeassistant" or service in ("reload", "restart", "stop", "reload_all", "reload_config_entry", "reload_core_config"):
            return [Finding(ASK, "restart", what)]
        if re.search(r"delete|remove|purge|clear_(?!playlist)|erase|wipe|reset", service):
            return [Finding(ASK, "delete", what)]
        if domain in ("tts", "assist_satellite", "chime_tts") or full in ("notify.google_assistant_sdk", "google_assistant_sdk.send_text_command", "media_player.announce"):
            return [Finding(ASK, "announce", what)]
        if domain == "notify":
            return [Finding(ASK, "message", what)]
        if domain in ("home_connect", "smartthings"):
            return [Finding(ASK, "appliance", what)]
        ids, blind = self.expand(tgt, domain)
        if domain == "script":
            if service == "turn_off":
                return [Finding(ASK, "alarm", self._name(e)) for e in sorted(ids) if _ALARM.search(self._text(e)) and not _CLOCK.search(self._text(e))]
            out = [Finding(ASK, "unreadable", what)] if blind or not ids else []
            for e in sorted(ids):
                out += self.script(e, seen)
            return out
        if domain == "automation":
            if blind or not ids:
                return [Finding(ASK, "unreadable", what)]
            out = []
            for e in sorted(ids):
                if service == "trigger":
                    out += self.script(e, seen)
                else:
                    out.append(Finding(ASK, "camera" if _CAMERA.search(self._text(e)) else "alarm" if _ALARM.search(self._text(e)) else "unknown", self._name(e)))
            return out
        if domain == "scene":
            out = [Finding(ASK, "unreadable", what)] if service not in ("turn_on", "apply") or blind else []
            if service == "apply":
                for e, v in (data.get("entities") or {}).items() if isinstance(data.get("entities"), dict) else []:
                    out += self._scene_member(e)
                return out or [Finding(ASK, "unreadable", what)] if not isinstance(data.get("entities"), dict) else out
            for e in sorted(ids):
                members = (self.states.get(e, {}).get("attributes") or {}).get("entity_id")
                if not members:
                    # A script may put back a snapshot it has just taken itself.
                    if not inside:
                        out.append(Finding(ASK, "unreadable", self._name(e)))
                    continue
                for m in as_list(members):
                    out += self._scene_member(m)
            return out
        if domain == "media_player":
            if service == "play_media":
                speech = data.get("announce") or _SPEECH.search(json.dumps([data.get("media_content_id"), data.get("media_content_type"), data.get("media")], default=str))
                if speech:
                    return [Finding(ASK, "announce", what)]
            elif service not in PLAYER:
                return [Finding(ASK, "unknown", what)]
        elif domain == "light":
            if service not in SWITCHING:
                return [Finding(ASK, "unknown", what)]
        elif domain == "switch":
            if service not in SWITCHING:
                return [Finding(ASK, "unknown", what)]
        elif domain == "cover":
            pass
        elif domain == "remote" and service in ("send_command", "turn_on", "turn_off"):
            ids = set()
            if not inside:
                return [Finding(ASK, "unknown", what)]
            return []
        elif domain in HELPER:
            if inside:
                # A script setting a helper: judged by its name and by what that helper sets off.
                out = [f for e in sorted(ids) for f in [self._helper(e)] if f]
                return out + self.knock_on(ids)
        elif domain not in ("climate", "number", "select", "button", "fan", "vacuum", "humidifier", "water_heater", "valve", "input_button", "timer", "counter"):
            return [Finding(ASK, "unknown", what)]
        out = []
        if blind or not ids:
            if not (inside and domain in ("light", "media_player")):
                out.append(Finding(ASK, "garage" if domain == "cover" else "unreadable", what))
        for e in sorted(ids):
            f = self.entity(domain, service, e, data)
            if f and inside and f.reason == "unknown" and e.split(".", 1)[0] in ("switch", "climate", "number", "select", "input_boolean") and f.level == ASK:
                f = None if domain in ("switch", "climate") else f
            if f:
                out.append(f)
        return out + self.knock_on(ids)

    def _helper(self, eid: str) -> Finding | None:
        from . import privacy
        if privacy.is_secret(eid):
            return Finding(NEVER, "secret", self._name(eid))
        t = eid.split(".", 1)[-1]
        if _ALARM.search(t) and not _CLOCK.search(t):
            return Finding(ASK, "alarm", self._name(eid))
        return None

    def _scene_member(self, eid: str) -> list[Finding]:
        kind = eid.split(".", 1)[0]
        f = self.entity(kind, "open_cover" if kind == "cover" else "turn_off" if kind != "light" else "turn_on", eid, {})
        return ([f] if f else []) + self.knock_on({eid})

    # ---------------------------------------------------------------- scripts and automations
    def script(self, eid: str, seen: frozenset[str] = frozenset()) -> list[Finding]:
        name = self._name(eid)
        if eid in seen:
            return []
        if len(seen) > 8:
            return [Finding(ASK, "unreadable", name)]
        out: list[Finding] = []
        t = self._text(eid)
        if _ALARM.search(t) and not _CLOCK.search(t):
            out.append(Finding(ASK, "alarm", name))
        cfg = self.configs.get(eid)
        if not cfg:
            return out + [Finding(ASK, "unreadable", name)]
        if cfg.get("use_blueprint"):
            return out + [Finding(ASK, "unreadable", name)]
        steps = cfg.get("sequence") or cfg.get("actions") or cfg.get("action")
        return out + self.steps(steps, name, seen | {eid})

    def steps(self, node: Any, name: str, seen: frozenset[str]) -> list[Finding]:
        out: list[Finding] = []
        if isinstance(node, list):
            for x in node:
                out += self.steps(x, name, seen)
            return out
        if isinstance(node, str) or node is None:             # a bare template in a sequence is only ever a condition
            return []
        if not isinstance(node, dict):
            return [Finding(ASK, "unreadable", name)]
        if node.get("enabled") is False:
            return []
        act = node.get("action") or node.get("service")
        if isinstance(act, (list, dict)):                     # an old-style nested block, not an action name
            return self.steps(act, name, seen)
        if act is not None:
            if templated(act) or "." not in str(act):
                return [Finding(ASK, "unreadable", name)]
            d, s = str(act).split(".", 1)
            data = {**(node.get("data") or {}), **(node.get("data_template") or {})} if not isinstance(node.get("data"), str) else {}
            if isinstance(node.get("data"), str) or isinstance(node.get("target"), str):
                return [Finding(ASK, "unreadable", name)]
            target = dict(node.get("target") or {})
            if "entity_id" in node:
                target["entity_id"] = as_list(target.get("entity_id")) + as_list(node["entity_id"])
            return self.call(d, s, data, target, inside=name, seen=seen)
        if "scene" in node and isinstance(node["scene"], str):
            return self.call("scene", "turn_on", {}, {"entity_id": node["scene"]}, inside=name, seen=seen)
        if "event" in node:
            return [Finding(ASK, "unreadable", name)]
        if "device_id" in node and ("type" in node or "domain" in node):
            kind, typ = str(node.get("domain")), str(node.get("type"))
            if kind == "cover" and typ not in ("close", "stop"):
                return [Finding(ASK, "garage", name)]
            if kind == "light" and typ in ("turn_on", "turn_off", "toggle"):
                return []
            return [Finding(ASK, "unreadable", name)]
        for key in ("sequence", "then", "else", "default", "parallel"):
            if key in node:
                out += self.steps(node[key], name, seen)
        if "repeat" in node:
            out += self.steps((node["repeat"] or {}).get("sequence"), name, seen)
        for branch in as_list(node.get("choose")):
            out += self.steps(branch.get("sequence"), name, seen) if isinstance(branch, dict) else [Finding(ASK, "unreadable", name)]
        known = {"sequence", "then", "else", "default", "parallel", "repeat", "choose", "if", "delay", "wait_template", "wait_for_trigger", "timeout",
                 "continue_on_timeout", "condition", "conditions", "variables", "stop", "error", "alias", "enabled", "response_variable", "set_conversation_response",
                 "continue_on_error", "id", "metadata", "value_template", "entity_id", "state", "above", "below", "after", "before", "weekday", "for", "attribute",
                 "match", "note", "and", "or", "not", "zone", "trigger", "platform"}
        if set(node) - known:
            out.append(Finding(ASK, "unreadable", name))
        return out

    # ---------------------------------------------------------------- knock-on effects
    def knock_on(self, ids: set[str]) -> list[Finding]:
        """Automations that a change would set off, when they do something serious."""
        if self._auto is None:
            self._auto = []
            live = [(e, c) for e, c in self.configs.items() if e.startswith("automation.") and c and self.states.get(e, {}).get("state") != "off"]
            for _ in range(6):                                # again until nothing new, so chains of automations are followed
                found = []
                for eid, cfg in live:
                    hits = {(f.level, f.reason): f for f in self.script(eid) if f.reason in SERIOUS and not (f.reason == "alarm" and f.level == ASK)}
                    if hits:
                        found.append((eid, [self._trigger(t) for t in as_triggers(cfg.get("triggers") or cfg.get("trigger"))], list(hits.values())))
                same = {(x[0], frozenset(f.reason for f in x[2])) for x in found} == {(x[0], frozenset(f.reason for f in x[2])) for x in self._auto}
                self._auto = found
                if same:
                    break
        out = []
        for eid, trigs, hits in self._auto:
            hit = [lost for text, opaque, lost in trigs if opaque or any(self._mentions(text, i) for i in ids)]
            if hit:
                # A watchdog that reloads something once it's gone offline isn't set off by using that thing normally.
                only_lost = all(hit)
                out += [Finding(f.level, f.reason, f"this sets off '{self._name(eid)}', which") for f in hits if not (only_lost and f.reason == "restart")]
        return out

    def _trigger(self, trig: Any) -> tuple[str, bool, bool]:
        """One trigger: its text, whether what it watches can't be told, and whether it only fires when something goes offline."""
        text = json.dumps(trig, default=str)
        opaque = ("{{" in text or "{%" in text) and "states" in text and not any(e in text for e in self.states)
        return text, opaque, goes_offline(trig)

    def _mentions(self, trig: str, i: str) -> bool:
        rid = self.reg.get(i, {}).get("id")
        return bool(re.search(rf"\b{re.escape(i)}\b", trig) or (rid and rid in trig))

    # ---------------------------------------------------------------- the answer
    def decide(self, domain: str, service: str, data: dict[str, Any], target: dict[str, Any] | None = None) -> Decision:
        if not re.fullmatch(r"[a-z0-9_]+", domain or "") or not re.fullmatch(r"[a-z0-9_]+", service or ""):
            return Decision(NEVER, [Finding(NEVER, "unknown", "That action")])
        if templated(data) or templated(target or {}):
            return Decision(NEVER, [Finding(NEVER, "unreadable", "A request with a template in it")])
        found = self.call(domain, service, data, target)
        aimed, _ = self.expand({**(target or {}), **{k: v for k, v in (data or {}).items() if k.endswith("_id") and k in (
            "entity_id", "area_id", "device_id", "label_id", "floor_id")}}, "homeassistant")
        if domain == "script" and service not in ("turn_on", "turn_off", "toggle", "reload"):
            aimed.add(f"script.{service}")
        for e in sorted(aimed):
            if not e.startswith(("light.", "media_player.")) and _FIRE.search(e.split(".", 1)[-1]):
                found.append(Finding(NEVER, "alarm", self._name(e)))
        return Decision(max((f.level for f in found), default=OK), found)

    def evidence(self, domain: str, service: str, data: dict[str, Any], target: dict[str, Any] | None) -> str:
        """A mark of the scripts this would run, so an approval stops counting if one of them is edited."""
        ids, _ = self.expand({**(target or {}), **{k: v for k, v in data.items() if k == "entity_id"}}, domain)
        if domain == "script" and service not in ("turn_on", "turn_off", "toggle", "reload"):
            ids = {f"script.{service}"}
        mark, todo, done = [], [i for i in ids if i.startswith(("script.", "automation."))], set()
        while todo:
            e = todo.pop()
            if e in done:
                continue
            done.add(e)
            cfg = json.dumps(self.configs.get(e), sort_keys=True, default=str)
            mark.append((e, cfg))
            todo += [m for m in re.findall(r"script\.[a-z0-9_]+", cfg)]
        return fingerprint("", "", sorted(mark))


def permit(gate: Gate, domain: str, service: str, data: dict[str, Any], approved: bool = False) -> Permit:
    """A permit, if the gate says OK now, or if it says ASK and Peter has approved exactly this."""
    d = gate.decide(domain, service, copy.deepcopy(data))
    if d.level == OK or (d.level == ASK and approved):
        return Permit(Permit._KEY, domain, service, data)
    raise PermissionError(d.reason or "not allowed")


def heating_permit(path: str, body: dict[str, Any]) -> Permit:
    """The heating app's own room controls are always fine; nothing else in it is reachable."""
    if not re.fullmatch(r"radiators/[a-z0-9_]+/(target|manual|enabled|occupied)|boost", path):
        raise PermissionError("That isn't one of the heating controls")
    return Permit(Permit._KEY, "heating_app", path, body)
