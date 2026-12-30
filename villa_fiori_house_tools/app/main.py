"""Villa Fiori House Tools: the web side. Two doors only: the assistant's (a private address) and the sidebar page."""
from __future__ import annotations

import hmac
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import ha, mcp, store, tools
from .version import VERSION

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("tools")
STATIC = Path(__file__).parent / "static"
# The Supervisor's address on the add-on network: only sidebar pages, already signed in, come from here.
SIDEBAR = set(os.environ.get("TOOLS_SIDEBAR", "172.30.32.2").split(","))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        opts = json.loads(Path(os.environ.get("TOOLS_OPTIONS", "/data/options.json")).read_text())
        ha.HEATING = (opts.get("heating_url") or ha.HEATING).rstrip("/")
    except (OSError, ValueError):
        pass
    store.door_key()
    log.info("House Tools %s ready with %s tools (read only)", VERSION, len(tools.TOOLS))
    yield


app = FastAPI(title="Villa Fiori House Tools", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def from_sidebar(request: Request) -> bool:
    return bool(request.client and request.client.host in SIDEBAR)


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
    return {"version": VERSION, "tools": [{"name": n, "about": t["description"]} for n, t in tools.TOOLS.items()], "activity": store.activity()}


@app.get("/api/address")
async def address(request: Request):
    """The private address, for setting up the connection. Sidebar only (administrators)."""
    if not from_sidebar(request):
        return Response(status_code=404)
    return JSONResponse({"path": f"/mcp/{store.door_key()}/peter"}, headers={"Cache-Control": "no-store"})
