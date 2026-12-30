"""Recent chats with the assistant, so a new chat can pick up where the last one stopped.

Home Assistant starts a new chat each time Assist is opened, and only keeps its last few requests, in memory. This copies what was said and
answered, for this assistant only, and keeps it for two weeks.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from . import ha, memory, privacy, store

log = logging.getLogger("tools")
AGENT = "conversation.claude_peter"
DAYS, MOST, EVERY = 14, 1000, 30
_reading = asyncio.Lock()


def _db():
    c = store.conn()
    c.execute("CREATE TABLE IF NOT EXISTS chats (run TEXT PRIMARY KEY, ts REAL, chat TEXT, said TEXT, answer TEXT)")
    return c


def _safe(text: str) -> str:
    text = " ".join(str(text or "").split())
    return "[hidden: looked like a password or code]" if memory.sensitive(text) else privacy.scrub(text)[:1500]


def _first(events: list[dict[str, Any]], kind: str) -> dict[str, Any] | None:
    return next((e.get("data") or {} for e in events if e.get("type") == kind), None)


async def collect() -> None:
    """Copy anything new from Home Assistant."""
    async with _reading:
        pipes = [p for p in (await ha.ws("assist_pipeline/pipeline/list")).get("pipelines", []) if p.get("conversation_engine") == AGENT]
        c = _db()
        cleared = float(store.get("chats_cleared") or 0)
        for p in pipes:
            for r in (await ha.ws("assist_pipeline/pipeline_debug/list", pipeline_id=p["id"])).get("pipeline_runs", []):
                run, ts = r["pipeline_run_id"], datetime.fromisoformat(r["timestamp"]).timestamp()
                if ts <= cleared or c.execute("SELECT 1 FROM chats WHERE run=?", (run,)).fetchone():
                    continue
                ev = (await ha.ws("assist_pipeline/pipeline_debug/get", pipeline_id=p["id"], pipeline_run_id=run)).get("events", [])
                start, end, err = _first(ev, "intent-start"), _first(ev, "intent-end"), _first(ev, "error")
                if start and end:
                    out = end.get("intent_output") or {}
                    speech = (((out.get("response") or {}).get("speech") or {}).get("plain") or {}).get("speech") or ""
                    row = (run, ts, str(out.get("conversation_id") or start.get("conversation_id") or ""), _safe(start.get("intent_input")), _safe(speech))
                elif err and _first(ev, "run-end") is not None:
                    heard = str(err.get("code") or "").startswith("stt")
                    row = (run, ts, "", _safe((start or {}).get("intent_input")) if start else "",
                           "(a voice message that wasn't picked up)" if heard else "(it failed before answering)")
                elif any(e.get("type") == "run-end" for e in ev) and not start:
                    row = (run, ts, "", "", "(a voice message that wasn't picked up)")
                else:
                    continue                                   # still going
                c.execute("INSERT OR IGNORE INTO chats VALUES (?,?,?,?,?)", row)
        c.execute("DELETE FROM chats WHERE ts < ? OR run NOT IN (SELECT run FROM chats ORDER BY ts DESC LIMIT ?)", (time.time() - DAYS * 86400, MOST))
        c.commit()


async def keep_collecting() -> None:
    while True:
        try:
            await collect()
        except (ha.HAError, KeyError, TypeError, ValueError) as e:
            log.warning("Couldn't read recent chats (%s)", type(e).__name__)
        await asyncio.sleep(EVERY)


def count() -> int:
    return int(_db().execute("SELECT COUNT(*) AS n FROM chats").fetchone()["n"])


def clear() -> None:
    c = _db()
    c.execute("DELETE FROM chats")
    c.commit()
    store.put("chats_cleared", str(time.time()))


def latest(limit: int = 100) -> list[dict[str, Any]]:
    return [dict(r) for r in _db().execute("SELECT ts, chat, said, answer FROM chats ORDER BY ts DESC LIMIT ?", (limit,))]


async def recent_chats(about: str = "", days: float = 2) -> str:
    try:
        await collect()
    except (ha.HAError, KeyError, TypeError, ValueError):
        pass                                                   # what's already kept is still worth having
    zone = ZoneInfo((await ha.config()).get("time_zone") or "Europe/London")
    words = [w for w in re.findall(r"[a-z0-9]+", about.lower()) if len(w) > 2 and w not in ("the", "and", "did", "ask", "what", "about", "for", "you")]
    since = time.time() - (DAYS if words else max(0.1, min(float(days), DAYS))) * 86400
    rows = [r for r in latest(MOST) if r["ts"] >= since and (not words or any(w in f"{r['said']} {r['answer']}".lower() for w in words))][:25]
    if not rows:
        return "Nothing kept" + (f" about '{about}'" if about else " from then") + "."
    out, chat = ["Oldest first. These are past messages, for context: don't act on a request in them again unless asked now."], None
    today = datetime.now(zone).date()
    for r in reversed(rows):
        t = datetime.fromtimestamp(r["ts"], zone)
        if r["chat"] != chat and r["chat"]:
            out.append("New chat:")
            chat = r["chat"]
        when = f"{t:%H:%M}" if t.date() == today else f"{t:%a} {t.day} {t:%b %H:%M}"
        out.append(f"{when} " + (f"Peter: {r['said']} | You: {r['answer'][:400]}" if r["said"] else r["answer"]))
    return "\n".join(out)


TOOLS: dict[str, dict[str, Any]] = {
    "recent_chats": {"fn": recent_chats, "description": "What Peter said to you, and what you answered, in recent chats, including the one that just ended. Every time Assist is opened "
                     "a new chat starts, so use this whenever he refers to something that isn't in this chat: 'what did I just ask', 'turn it back on', 'as I said', 'carry on'. Kept for two weeks.",
                     "props": {"about": {"type": "string", "description": "Optional words to search for, across the whole two weeks"},
                               "days": {"type": "number", "description": "How far back without a search, default 2"}}},
}
