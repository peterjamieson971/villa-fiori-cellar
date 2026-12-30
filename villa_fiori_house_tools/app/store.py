"""The activity log and the private address, kept in /data."""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import time
from typing import Any

PATH = os.environ.get("TOOLS_DB", "/data/house_tools.db")
KEEP = 3000
_db: sqlite3.Connection | None = None


def conn() -> sqlite3.Connection:
    global _db
    if _db is None:
        _db = sqlite3.connect(PATH, check_same_thread=False)
        _db.row_factory = sqlite3.Row
        _db.executescript(
            "CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);"
            "CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY, ts REAL, who TEXT, tool TEXT, args TEXT,"
            " outcome TEXT, detail TEXT, ms INTEGER);")
        _db.commit()
    return _db


def door_key() -> str:
    """A long random part of the tools' address, so nothing else on the add-on network can use them."""
    row = conn().execute("SELECT v FROM kv WHERE k='door_key'").fetchone()
    if row:
        return row["v"]
    key = secrets.token_urlsafe(32)
    conn().execute("INSERT INTO kv VALUES ('door_key', ?)", (key,))
    conn().commit()
    return key


def get(key: str) -> str | None:
    row = conn().execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
    return row["v"] if row else None


def put(key: str, value: str) -> None:
    conn().execute("INSERT INTO kv VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, value))
    conn().commit()


def log(who: str, tool: str, args: dict[str, Any], outcome: str, detail: str = "", ms: int = 0) -> None:
    c = conn()
    c.execute("INSERT INTO activity (ts, who, tool, args, outcome, detail, ms) VALUES (?,?,?,?,?,?,?)",
              (time.time(), who, tool, json.dumps(args)[:600], outcome, detail[:400], ms))
    c.execute("DELETE FROM activity WHERE id <= (SELECT MAX(id) FROM activity) - ?", (KEEP,))
    c.commit()


def activity(limit: int = 200) -> list[dict[str, Any]]:
    return [dict(r) for r in conn().execute("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,))]
