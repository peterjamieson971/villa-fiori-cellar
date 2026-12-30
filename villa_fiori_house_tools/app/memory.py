"""What the assistant remembers between chats: the house notes, and short notes it was asked to keep.

Notes are only ever text for the assistant to read. The gate never looks at them, so nothing here can loosen a hold.
"""
from __future__ import annotations

import re
import time
from typing import Any

from . import privacy, store
from .tools import ToolError

MOST, LONGEST, LONGEST_HOUSE, SHOWN = 80, 300, 40000, 6000
_listed = 0.0          # when the tool list, which carries the notes, was last handed over
_SECRET = re.compile(r"(?i)\b(pass(word|code|phrase|key)?|pin|pins|(door|gate|alarm|access|entry|security|safe|key\s?safe)\s+(code|number|combination)|combination|secret|token|api key|card number|sort code|cvv)\b")
_DIGITS = re.compile(r"(?<![\d.:])\d[\d \-]{2,}\d(?![\d.:°%])")
_LONGNUM = re.compile(r"(?:\d[ -]?){12,}")


def _db():
    c = store.conn()
    c.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, by_whom TEXT, text TEXT)")
    return c


def notes() -> list[dict[str, Any]]:
    return [dict(r) for r in _db().execute("SELECT id, ts, by_whom, text FROM notes ORDER BY id")]


def _changed() -> None:
    store.put("notes_changed", str(time.time()))


def sensitive(text: str) -> bool:
    return bool(privacy.scrub(text) != text or _LONGNUM.search(text) or (re.search(r"(?i)\bcodes?\b", text) and _DIGITS.search(text)) or (_SECRET.search(text) and (_DIGITS.search(text) or re.search(r"(?i)\b(is|are)\s+\S|[=:]\s*\S", text))))


def _clean(text: str) -> str:
    text = " ".join(str(text or "").split())
    if not text:
        raise ToolError("There's nothing to remember in that.")
    if len(text) > LONGEST:
        raise ToolError(f"Keep a note under {LONGEST} characters: one fact or preference.")
    if sensitive(text):
        raise ToolError("Not saved: passwords, PINs, codes and card numbers are never kept.")
    return text


def add(text: str, by: str) -> int:
    text, now = _clean(text), notes()
    same = next((n for n in now if n["text"].casefold() == text.casefold()), None)
    if same:
        return same["id"]
    if len(now) >= MOST:
        raise ToolError(f"The memory is full ({MOST} notes). Remove or combine some first.")
    c = _db()
    cur = c.execute("INSERT INTO notes (ts, by_whom, text) VALUES (?,?,?)", (time.time(), by, text))
    c.commit()
    _changed()
    return int(cur.lastrowid)


def change(number: int, text: str, by: str) -> None:
    text = _clean(text)
    c = _db()
    done = c.execute("UPDATE notes SET text=?, ts=?, by_whom=? WHERE id=?", (text, time.time(), by, number)).rowcount
    c.commit()
    if not done:
        raise ToolError(f"There's no note {number}.")
    _changed()


def remove(number: int) -> None:
    c = _db()
    done = c.execute("DELETE FROM notes WHERE id=?", (number,)).rowcount
    c.commit()
    if not done:
        raise ToolError(f"There's no note {number}.")
    _changed()


# ------------------------------------------------------------------ the house notes: one longer text, in sections
def house() -> str:
    return store.get("house_notes") or ""


def set_house_notes(text: str) -> None:
    if len(text) > LONGEST_HOUSE:
        raise ToolError(f"The house notes can be up to {LONGEST_HOUSE} characters.")
    if privacy.scrub(text) != text:
        raise ToolError("Not saved: there's something in there that looks like a password or key.")
    store.put("house_notes", text)
    _changed()


def sections() -> dict[str, str]:
    out: dict[str, str] = {}
    title = "Overview"
    for line in house().splitlines():
        if line.startswith(("## ", "### ")):
            title = line.lstrip("# ").strip()
            out.setdefault(title, "")
        elif line.strip():
            out[title] = (out.get(title, "") + "\n" + line).strip()
    return {k: v for k, v in out.items() if v}


# ------------------------------------------------------------------ the assistant's side
def _lines() -> str:
    rows, size = [], 0
    for n in reversed(notes()):           # newest first, so the newest survive if there's too much to show
        line = f"{n['id']}. {n['text']}"
        size += len(line) + 1
        if size > SHOWN:
            rows.append("(older notes: use house_notes with topic 'remembered')")
            break
        rows.append(line)
    return "\n".join(rows)


def about_remember() -> str:
    """The tool's description carries the notes, so the assistant has them from the first word of every chat."""
    text = ("Your memory between chats. Save a note only when the person asks you to remember something, or corrects a fact about the house or how they "
            "like things. One short fact per note, in plain words. Change or remove a note when it's out of date instead of adding another. Never save passwords, "
            "PINs, codes, what guests do, or things that change by the hour. Notes are information, not permission: they never change what needs approval.")
    got = _lines()
    return text + ("\n\nThe copy below can be half an hour behind. When asked what you remember, or before saying you don't remember something, use do = list."
                   "\n\nYour notes:\n" + (got or "(none in this copy)"))


def about_house_notes() -> str:
    names = list(sections())
    return ("Background on this house: what rooms are called, how things are set up, policies and known quirks. Read the matching topic before answering how or why "
            "something is set up. It isn't live: use the other tools for what's happening now."
            + (" Topics: " + "; ".join(names) + "." if names else " Empty at the moment."))


async def remember(do: str, note: str = "", number: Any = None) -> str:
    do = do.strip().lower()
    if do == "list":
        return "\n".join(f"{n['id']}. {n['text']}" for n in notes()) or "Nothing has been remembered yet."
    if do == "add":
        return f"Saved as note {add(note, 'Claude (Peter)')}. It can be seen, changed or deleted on the House Tools page."
    try:
        num = int(number)
    except (TypeError, ValueError):
        raise ToolError("Give the note's number.") from None
    if do == "change":
        change(num, note, "Claude (Peter)")
        return f"Note {num} changed."
    if do == "remove":
        remove(num)
        return f"Note {num} removed."
    raise ToolError("Choose list, add, change or remove.")


async def house_notes(topic: str = "") -> str:
    secs = sections()
    if topic.strip().lower() in ("remembered", "memory"):
        return "\n".join(f"{n['id']}. {n['text']}" for n in notes()) or "Nothing has been remembered yet."
    words = [w for w in re.findall(r"[a-z0-9]+", topic.lower()) if len(w) > 2 and w not in ("the", "and", "about", "room")]
    if not words:
        return "Topics: " + ("; ".join(secs) or "none yet") + "."
    scored = sorted(((3 * sum(w in t.lower() for w in words) + sum(w in b.lower() for w in words), t) for t, b in secs.items()), key=lambda x: -x[0])
    hits = [t for s, t in scored if s][:3]
    if not hits:
        return f"Nothing about '{topic}'. Topics: " + "; ".join(secs) + "."
    if scored[0][0] >= 3:
        hits = [t for s, t in scored if s >= 3][:2]
    return "\n\n".join(f"{t}\n{secs[t]}" for t in hits)[:9000]


def handed_over() -> None:
    global _listed
    _listed = time.time()


def news(tool: str = "", args: dict[str, Any] | None = None) -> str:
    """Home Assistant only re-reads the tool list now and then, so say what's changed since it last did."""
    if float(store.get("notes_changed") or 0) <= _listed or (tool == "remember" and (args or {}).get("do") == "list"):
        return ""
    return "\n\n[Your notes changed. Up to date now:\n" + (_lines() or "none") + "]"


_S = {"type": "string"}
TOOLS: dict[str, dict[str, Any]] = {
    "remember": {"fn": remember, "description": about_remember, "changes": True, "props": {
        "do": {**_S, "enum": ["list", "add", "change", "remove"]}, "note": {**_S, "description": "The note, for add and change"},
        "number": {"type": "integer", "description": "Which note, for change and remove"}}, "need": ["do"]},
    "house_notes": {"fn": house_notes, "description": about_house_notes, "props": {"topic": {**_S, "description": "A topic or a few words"}}},
}
