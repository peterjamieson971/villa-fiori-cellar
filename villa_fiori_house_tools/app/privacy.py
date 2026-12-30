"""What the assistant is never shown: secrets, other people's movements, and what guests are doing."""
from __future__ import annotations

import re
from typing import Any

_SECRET_ID = re.compile(
    r"(^|[_.])(pin|passcode|password|passwd|pwd|secret|token|api_?key|psk|passphrase|credential)s?([_.]|$)"
    r"|(^|_)qr_?code|access_code|door_code", re.I)
_SECRET_ATTR = re.compile(r"token|password|passwd|secret|api_?key|entity_picture|psk|passphrase|credential|(^|_)pin$|ssid_key|"
                          r"latitude|longitude|gps|clients?$|connected_guests|ip_address|(^|_)mac(_|$)", re.I)
_SECRET_TEXT = [
    (re.compile(r"/mcp/[\w-]{20,}"), "/mcp/[hidden]"),
    (re.compile(r"eyJ[\w-]{8,}\.[\w-]+\.[\w-]+"), "[hidden]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[\w.~+/=-]{8,}"), r"\1 [hidden]"),
    (re.compile(r"(?i)([\"']?\b[\w-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|psk|(?<![A-Za-z])pin(?![A-Za-z])|authsig|signature)"
                r"[\w-]*\b[\"']?\s*[:=]\s*)([\"']?)[^\s\"',;&}]+"), r"\1\2[hidden]"),
    (re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1[hidden]@"),
    (re.compile(r"\b(?:sk|pk|ghp|gho|xox[abp])[-_][\w-]{12,}"), "[hidden]"),
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b"), "[hidden]"),
]
_GUEST_MOVES = {"motion", "occupancy", "presence", "door", "window", "opening", "moving", "sound", "vibration"}


def is_secret(entity_id: str) -> bool:
    return bool(_SECRET_ID.search(entity_id.split(".", 1)[-1]))


def is_guest_space(*names: str) -> bool:
    text = " ".join(names).lower().replace("_", " ")
    return "guest room" in text or "guest bedroom" in text or "guest tv" in text


def guests_in(states: list[dict[str, Any]]) -> bool:
    return any(s["entity_id"].startswith("input_boolean.guest") and s.get("state") == "on" for s in states)


def visible(state: dict[str, Any], area: str = "", guests: bool = True) -> bool:
    eid = state["entity_id"]
    domain = eid.split(".", 1)[0]
    attrs = state.get("attributes") or {}
    if domain in ("camera", "image", "device_tracker") or is_secret(eid) or attrs.get("mode") == "password":
        return False
    if is_guest_space(area, eid, str(attrs.get("friendly_name") or "")):
        if attrs.get("device_class") in _GUEST_MOVES or domain in ("event", "person"):
            return False
        if guests and domain in ("media_player", "remote"):
            return False
    return True


def attributes(attrs: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in attrs.items() if not _SECRET_ATTR.search(k)}


def scrub(text: str) -> str:
    for rx, sub in _SECRET_TEXT:
        text = rx.sub(sub, text)
    return text


def scrub_config(node: Any, key: str = "") -> Any:
    """An automation or script with anything secret taken out."""
    if isinstance(node, dict):
        return {k: ("[hidden]" if _SECRET_ATTR.search(str(k)) and not isinstance(v, (dict, list)) else scrub_config(v, str(k)))
                for k, v in node.items()}
    if isinstance(node, list):
        return [scrub_config(x, key) for x in node]
    return scrub(node) if isinstance(node, str) else node
