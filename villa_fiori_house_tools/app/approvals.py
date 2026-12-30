"""Asking Peter: a message to his iPhone with Approve and Deny, and nothing happens unless he approves in time."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from . import ha, store
from .gate import Permit

log = logging.getLogger("tools.approvals")
MINUTES = 5
MOST_WAITING = 4
AGAIN = 15                     # seconds: asked twice this quickly is one request, later is "send it again"

notify_service = ""            # e.g. notify.mobile_app_...; set in the add-on's options
listening = False
page_url = ""                  # this add-on's page in Home Assistant, opened by tapping the message


@dataclass
class Request:
    key: str
    title: str
    why: str
    run: Callable[[], Awaitable[str]]
    who: str
    made: float = field(default_factory=time.time)
    status: str = "waiting"
    result: str = ""


waiting: dict[str, Request] = {}
past: list[Request] = []


class CantAsk(PermissionError):
    """Approval is needed but can't be asked for."""


def _tidy() -> None:
    for k, r in list(waiting.items()):
        if time.time() - r.made > MINUTES * 60:
            waiting.pop(k)
            r.status = "ran out of time"
            _done(r)


def _done(r: Request) -> None:
    past.insert(0, r)
    del past[30:]
    store.log(r.who, "approval", {"request": r.title}, r.status, r.result)


async def _message(data: dict[str, Any]) -> None:
    """The one message House Tools sends without a decision from the gate: to Peter's own phone, set by him in the options."""
    domain, _, service = notify_service.partition(".")
    if domain != "notify" or not service.startswith("mobile_app_"):
        raise CantAsk("House Tools hasn't been told which phone to ask.")
    await ha.act(Permit(Permit._KEY, domain, service, data), domain, service, data)


async def ask(title: str, why: str, run: Callable[[], Awaitable[str]], who: str) -> Request:
    _tidy()
    if not listening:
        raise CantAsk("House Tools can't hear back from Peter's iPhone at the moment, so it can't ask for approval.")
    for r in waiting.values():
        if r.title == title and time.time() - r.made < AGAIN:
            return r
    for k, r in list(waiting.items()):
        if r.title == title:                                 # asked for again: a new message, and the old one stops counting
            waiting.pop(k)
    if len(waiting) >= MOST_WAITING:
        raise CantAsk("There are already several requests waiting on Peter's iPhone.")
    key = secrets.token_hex(16)
    r = Request(key, title, why, run, who)
    waiting[key] = r
    try:
        await _message({"title": "Approve this?", "message": f"{title}\n{why[0].upper() + why[1:] if why else ''}\nTap to open, or press and hold for Approve and Deny.".replace("\n\n", "\n"), "data": {
            "tag": _tag(title), "group": "house-tools", **({"url": page_url, "clickAction": page_url} if page_url else {}), "push": {"interruption-level": "time-sensitive"},
            "actions": [{"action": f"HOUSETOOLS_YES_{key}", "title": "Approve", "authenticationRequired": True, "destructive": True},
                        {"action": f"HOUSETOOLS_NO_{key}", "title": "Deny", "authenticationRequired": False}]}})
    except (ha.HAError, CantAsk):
        waiting.pop(key, None)
        raise
    store.log(who, "approval", {"request": title}, "asked", why)
    return r


def _tag(title: str) -> str:
    return "house-tools-" + hashlib.sha256(title.encode()).hexdigest()[:10]


def open_requests() -> list[dict[str, Any]]:
    """What's waiting, for the page."""
    _tidy()
    return [{"key": r.key, "title": r.title, "why": r.why, "left": max(0, int(MINUTES * 60 - (time.time() - r.made)))} for r in waiting.values()]


async def from_page(key: str, yes: bool) -> str:
    """Approve or Deny pressed on the page, by the person allowed to."""
    r = waiting.get(key)
    await answered({"action": f"HOUSETOOLS_{'YES' if yes else 'NO'}_{key}"})
    if not r or r.status == "waiting" or r.status == "ran out of time":
        return "That request has run out. Ask again."
    try:
        await _message({"message": "clear_notification", "data": {"tag": _tag(r.title)}})
    except (ha.HAError, CantAsk):
        pass
    return f"{r.title}: {r.status}." + (f" {r.result}." if r.result and r.result != r.title else "")


async def answered(data: dict[str, Any]) -> None:
    """A button was tapped on a phone."""
    _tidy()
    action = str(data.get("action") or "")
    for verdict in ("YES", "NO"):
        head = f"HOUSETOOLS_{verdict}_"
        if action.startswith(head):
            r = waiting.pop(action[len(head):], None)        # taken out first, so it can only ever work once
            if not r:
                return
            if verdict == "NO":
                r.status = "denied"
            else:
                try:
                    r.result = await r.run()
                    r.status = "approved and done"
                except (ha.HAError, PermissionError) as e:
                    r.status, r.result = "approved but it didn't work", str(e)
                    try:
                        await _message({"title": "That didn't work", "message": f"{r.title}: {e}"[:300]})
                    except (ha.HAError, CantAsk):
                        pass
            _done(r)


def _status(ok: bool) -> None:
    global listening
    if ok != listening:
        log.info("Listening for approvals" if ok else "Not listening for approvals")
    listening = ok


def start() -> asyncio.Task[None]:
    return asyncio.create_task(ha.listen("mobile_app_notification_action", answered, _status))


def summary() -> str:
    _tidy()
    lines = [f"- Waiting for Peter's answer ({int(MINUTES - (time.time() - r.made) / 60) + 1} minutes left at most): {r.title}" for r in waiting.values()]
    lines += [f"- {r.title}: {r.status}{'. ' + r.result if r.result else ''}" for r in copy.copy(past)[:6]]
    return "\n".join(lines) or "No approvals have been asked for lately."
