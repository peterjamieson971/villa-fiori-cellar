"""A small Model Context Protocol server: just tools, plain JSON answers, no sessions.

Home Assistant's own Model Context Protocol Client connects to it.
"""
from __future__ import annotations

from typing import Any

from . import memory, store, tools
from .version import VERSION

PROTOCOLS = ["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"]
INSTRUCTIONS = ("Tools for one house. Start with house_status or heating for general questions. Tools that change things report what really "
                "happened; when one says it was sent for approval, it has not been done.")


def _ok(mid: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _err(mid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


async def handle(msg: Any, who: str) -> dict[str, Any] | None:
    """Answer one message; None means there's nothing to say back (a notification)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _err(msg.get("id") if isinstance(msg, dict) else None, -32600, "Not a valid request")
    method, mid, params = msg["method"], msg.get("id"), msg.get("params") or {}
    if mid is None:
        return None
    if method == "initialize":
        asked = params.get("protocolVersion")
        return _ok(mid, {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[-1], "capabilities": {"tools": {"listChanged": False}},
                         "serverInfo": {"name": "House Tools", "version": VERSION}, "instructions": INSTRUCTIONS})
    if method == "ping":
        return _ok(mid, {})
    if method == "tools/list":
        listed = tools.describe()
        memory.handed_over()
        return _ok(mid, {"tools": listed})
    if method == "tools/call":
        name, args = str(params.get("name") or ""), params.get("arguments") or {}
        if not isinstance(args, dict):
            return _err(mid, -32602, "Arguments must be an object")
        ok, text, ms = await tools.run(name, args)
        changes = bool(tools.TOOLS.get(name, {}).get("changes"))
        if name == "remember":        # the log says that a note changed, not what it said: deleting a note deletes it
            args = {k: args[k] for k in ("do", "number") if k in args}
            changes = changes and args.get("do") != "list"
        store.log(who, name, args, ("changed" if changes else "answered") if ok else "couldn't", text if changes or not ok else "", ms)
        return _ok(mid, {"content": [{"type": "text", "text": text + memory.news(name, args)}], "isError": not ok})
    return _err(mid, -32601, f"{method} isn't supported")
