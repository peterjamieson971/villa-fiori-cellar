"""Villa Fiori House Tools: the web side. Two doors only: the assistant's (a private address) and the sidebar page."""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import actions, approvals, chats, ha, mcp, memory, store, tools
from .version import VERSION

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("tools")
STATIC = Path(__file__).parent / "static"
# The Supervisor's address on the add-on network: only sidebar pages, already signed in, come from here.
SIDEBAR = set(os.environ.get("TOOLS_SIDEBAR", "172.30.32.2").split(","))

page_users: set[str] = set()       # Home Assistant user ids; set in the options


for _n, _t in actions.TOOLS.items():
    tools.TOOLS[_n] = {**_t, "changes": _n != "check_approvals"}
tools.TOOLS.update({**memory.TOOLS, **chats.TOOLS})


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        opts = json.loads(Path(os.environ.get("TOOLS_OPTIONS", "/data/options.json")).read_text())
        ha.HEATING = (opts.get("heating_url") or ha.HEATING).rstrip("/")
        approvals.notify_service = (opts.get("approver_notify") or "").strip()
        approvals.page_url = (opts.get("page_url") or "").strip()
        page_users.update(u.strip() for u in (opts.get("page_users") or "").split(",") if u.strip())
    except (OSError, ValueError):
        pass
    store.door_key()
    background = [] if os.environ.get("TOOLS_NO_LISTEN") == "1" else [approvals.start(), asyncio.create_task(chats.keep_collecting())]
    log.info("House Tools %s ready with %s tools", VERSION, len(tools.TOOLS))
    yield
    for task in background:
        task.cancel()


app = FastAPI(title="Villa Fiori House Tools", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def from_sidebar(request: Request) -> bool:
    """The page is for the people named in the options only. Home Assistant hides it from others, but doesn't stop them asking for it;
    the Supervisor says who is signed in, and removes that header from anything a browser sends itself."""
    if not (request.client and request.client.host in SIDEBAR):
        return False
    return not page_users or request.headers.get("x-remote-user-id", "") in page_users


def may_approve(request: Request) -> bool:
    return from_page(request) and bool(page_users)


@app.post("/mcp/{key}/peter")
async def assistant(key: str, request: Request):
    if not hmac.compare_digest(key.encode(), store.door_key().encode()):
        return Response(status_code=404)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Not JSON"}}, status_code=400)
    if isinstance(body, list):
        answers = [a for a in [await mcp.handle(m, "Claude (Peter)") for m in body[:20]] if a]
        return JSONResponse(answers) if answers else Response(status_code=202)
    answer = await mcp.handle(body, "Claude (Peter)")
    return JSONResponse(answer) if answer else Response(status_code=202)


@app.get("/")
async def page(request: Request):
    if not from_sidebar(request):
        return Response(status_code=404)
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/overview")
async def overview(request: Request):
    if not from_sidebar(request):
        return Response(status_code=404)
    return {"version": VERSION, "tools": [{"name": n, "about": tools.about(t).split("\n\n")[0]} for n, t in tools.TOOLS.items()], "activity": store.activity(),
            "notes": memory.notes(), "house_notes": len(memory.house()), "chats": chats.latest(60), "chats_total": chats.count(),
            "approvals": {"ready": approvals.listening and bool(approvals.notify_service), "text": approvals.summary(),
                          "waiting": approvals.open_requests(), "here": bool(page_users)}}


def from_page(request: Request) -> bool:
    """Changes only from the page's own script: another site can't add this header."""
    return from_sidebar(request) and request.headers.get("x-house-tools") == "page"


@app.get("/api/house-notes")
async def read_house_notes(request: Request):
    if not from_sidebar(request):
        return Response(status_code=404)
    return JSONResponse({"text": memory.house()}, headers={"Cache-Control": "no-store"})


@app.get("/api/whoami")
async def whoami(request: Request):
    """Whether the Supervisor says who's looking. Never says more than that."""
    if not from_sidebar(request):
        return Response(status_code=404)
    return {"known": bool(request.headers.get("x-remote-user-id")), "id": request.headers.get("x-remote-user-id", "")}


@app.post("/api/approve")
async def approve(request: Request):
    if not may_approve(request):
        return Response(status_code=404)
    try:
        b = await request.json()
        key, yes = str(b["key"]), b["yes"]
    except (KeyError, TypeError, ValueError):
        return JSONResponse({"error": "That didn't make sense."}, status_code=400)
    if yes is not True and yes is not False:
        return JSONResponse({"error": "That didn't make sense."}, status_code=400)
    return {"text": await approvals.from_page(key, yes)}


@app.post("/api/memory")
async def edit_memory(request: Request):
    """The page's side of the memory: add, change or remove a note, or save the house notes."""
    if not from_page(request):
        return Response(status_code=404)
    try:
        b = await request.json()
        do, text = b["do"], str(b.get("text") or "")
        if do == "add":
            memory.add(text, "Peter")
        elif do == "change":
            memory.change(int(b["id"]), text, "Peter")
        elif do == "remove":
            memory.remove(int(b["id"]))
        elif do == "clear_chats":
            chats.clear()
        elif do == "house":
            memory.set_house_notes(text)
        else:
            raise tools.ToolError("Unknown change.")
    except tools.ToolError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except (KeyError, TypeError, ValueError):
        return JSONResponse({"error": "That didn't make sense."}, status_code=400)
    return {"ok": True}


@app.get("/api/rules")
async def rules(request: Request):
    """How the gate judges every script, scene and automation, and every switch, blind and helper, right now."""
    if not from_sidebar(request):
        return Response(status_code=404)
    g = await actions.look(fresh=True)
    out = []
    for eid in sorted(g.states):
        kind = eid.split(".", 1)[0]
        for verb in {"script": ["turn_on"], "scene": ["turn_on"], "automation": ["trigger", "turn_off"], "cover": ["open_cover", "close_cover"],
                     "light": ["turn_on", "turn_off"], "switch": ["turn_on", "turn_off"], "input_boolean": ["turn_on", "turn_off"], "media_player": ["turn_on", "volume_set"],
                     "lock": ["unlock"], "button": ["press"], "select": ["select_option"], "input_select": ["select_option"], "camera": ["turn_off"]}.get(kind, []):
            d = g.decide(kind, verb, {"entity_id": eid})
            out.append({"id": eid, "do": verb, "level": ["ok", "ask", "never"][d.level], "why": d.reason})
    return out


@app.get("/api/address")
async def address(request: Request):
    """The private address, for setting up the connection. Sidebar only (administrators)."""
    if not from_sidebar(request):
        return Response(status_code=404)
    return JSONResponse({"path": f"/mcp/{store.door_key()}/peter"}, headers={"Cache-Control": "no-store"})
