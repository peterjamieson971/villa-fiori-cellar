"""Villa Fiori Cellar: the web server.

Serves two kinds of client on the same port (8099 inside the add-on):
  * the admin and stock screens, through Home Assistant ingress or on the LAN;
  * displays (tablets, iPads, the bar handheld) that open the launcher at /d
    and follow whatever role the admin screen gives them.
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import sqlite3
import time
import uuid

import httpx
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import barcode, db, ha, phone, printing, receipts
from . import wine_types as wt
from .version import VERSION

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)   # the role sync asks Home Assistant every 3 s; keep those lines out of the log
log = logging.getLogger("cellar")

APP_DIR = Path(__file__).parent
STATIC = APP_DIR / "static"
MEDIA_DIR = Path(os.environ.get("CELLAR_MEDIA_DIR", "/media"))
LABEL_DIR = MEDIA_DIR / "cellar" / "labels"

ONLINE_SECONDS = 45          # a display not heard from for this long shows as offline
OFFLINE_ALERT_SECONDS = 600  # DSP-07: alert when a bar display is gone this long
ADMIN_SESSION_HOURS = 12
TIERS = ["house", "good", "special", "private"]


# --------------------------------------------------------------------------- options

def load_options() -> dict[str, Any]:
    path = Path(db.DATA_DIR) / "options.json"
    opts: dict[str, Any] = {}
    if path.exists():
        try:
            opts = json.loads(path.read_text())
        except Exception as e:  # noqa: BLE001
            log.warning("Could not read options.json: %s", e)
    return {
        "admin_pin": str(opts.get("admin_pin") or ""),
        "ha_url": str(opts.get("ha_url") or "http://homeassistant.local:8123").rstrip("/"),
        "app_url": str(opts.get("app_url") or "http://homeassistant.local:8765").rstrip("/"),
        "ai_task_entity": str(opts.get("ai_task_entity") or "ai_task.claude_ai_task"),
        "notify_service": str(opts.get("notify_service") or ""),
        # Wine research straight to Claude (with web search and cost tracking); empty = through Home Assistant.
        "anthropic_api_key": str(opts.get("anthropic_api_key") or "").strip(),
        "research_model": str(opts.get("research_model") or "claude-sonnet-5-5").strip(),
        "guest_ssid": str(opts.get("guest_ssid") or "Stagger Inn"),
        "guest_wifi_password": str(opts.get("guest_wifi_password") or ""),
        "guest_menu_url": str(opts.get("guest_menu_url") or "http://192.168.1.95:8766/").strip(),
        "guest_closed_switch": str(opts.get("guest_closed_switch") or ""),
        "guest_menu_name": str(opts.get("guest_menu_name") or "").strip(),   # e.g. stagger.inn (local DNS)
        "printer_url": str(opts.get("printer_url") or "ipp://192.168.1.225:631/ipp/print").strip(),
        # Where the screens open Home Assistant dashboards. https, so the tablet's live camera is allowed.
        "display_ha_url": str(opts.get("display_ha_url") or "https://home.apj.me").rstrip("/"),
        # Where the screens open this app (the handheld, the bar iPad): https through the proxy, for the camera.
        "display_app_url": str(opts.get("display_app_url") or "https://home.apj.me/cellar").rstrip("/"),
    }


OPTS = load_options()

app = FastAPI(title="Villa Fiori Cellar", docs_url=None, redoc_url=None)
# The role watcher runs on Home Assistant's own pages (another origin) and polls /api/watch.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"],
                   allow_headers=["*"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class _GuestDoor:
    """Port 8766 is the guest door for phones on the Stagger Inn Wi-Fi: only the menu and ordering.
    No admin login is honoured there, and / is the phone menu."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and phone.on_guest_door(scope):
            method, path = scope["method"], scope["path"]
            if method == "HEAD":
                method = "GET"
            if not phone.guest_allowed(method, path):
                await Response("Not here", status_code=404)(scope, receive, send)
                return
            scope = dict(scope)
            scope["headers"] = [(k, v) for k, v in scope["headers"] if k.lower() != b"x-admin-token"]
            qs = scope.get("query_string", b"").decode()
            scope["query_string"] = "&".join(p for p in qs.split("&") if p and not p.startswith("t=")).encode()
            if path == "/":
                scope["path"] = "/phone"
        await self.inner(scope, receive, send)


app.add_middleware(_GuestDoor)


@app.get("/phone", response_class=HTMLResponse)
def phone_page():
    return FileResponse(STATIC / "phone.html", headers={"Cache-Control": "no-cache"})


@app.middleware("http")
async def _fresh_static(request: Request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith("/static/") or request.url.path.endswith(".js"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


async def _pictures_for_new_soft() -> None:
    """After start-up: find a picture for the drinks added by the app itself (the colas) that have none."""
    await asyncio.sleep(90)
    for producer, name, style, _ in db.SEEDED_COLAS:
        w = db.row("SELECT * FROM wines WHERE producer=? AND name=? AND category='soft' AND label_image=''", (producer, name))
        if not w:
            continue
        try:
            got = await web_picture({"producer": producer, "name": name if name != producer else "", "style": style,
                                     "category": "soft"})
            with db.tx() as c:
                c.execute("UPDATE wines SET label_image=? WHERE id=?", (got["image"], w["id"]))
            log.info("Picture for %s %s from %s", producer, name, got.get("source"))
        except Exception as e:  # noqa: BLE001
            log.info("No picture for %s %s: %s", producer, name, getattr(e, "detail", e))


@app.on_event("startup")
async def startup() -> None:
    db.init()
    LABEL_DIR.mkdir(parents=True, exist_ok=True)
    asyncio.create_task(_offline_watch())
    asyncio.create_task(guest_wifi_follow_bar())
    asyncio.create_task(_pictures_for_new_soft())
    asyncio.create_task(_tidy_wine_list())
    from . import curate as _cur
    _cur.RESEARCH_CFG.update({"api_key": OPTS["anthropic_api_key"], "model": OPTS["research_model"], "label_dir": str(LABEL_DIR)})
    _reprice_old_runs()
    if not ha.MOCK:
        asyncio.create_task(_cur.scheduler(OPTS["ai_task_entity"], ""))   # morning summary on the admin screen only
    asyncio.create_task(_ha_role_sync())
    log.info("Cellar started. HA %s, app %s, mock=%s", OPTS["ha_url"], OPTS["app_url"], ha.MOCK)


# --------------------------------------------------------------------------- auth

def _admin_token(request: Request) -> str:
    return request.headers.get("x-admin-token") or request.query_params.get("t") or ""


def is_admin(request: Request) -> bool:
    if not OPTS["admin_pin"]:
        return True  # no PIN set yet: setup mode
    tok = _admin_token(request)
    if not tok:
        return False
    s = db.row("SELECT expires_at FROM admin_sessions WHERE token=?", (tok,))
    return bool(s and s["expires_at"] > time.time())


def require_admin(request: Request) -> None:
    if not is_admin(request):
        raise HTTPException(401, "Admin PIN needed")


def current_display(request: Request) -> Optional[dict]:
    key = request.headers.get("x-display-key") or request.query_params.get("k") or ""
    if not key:
        return None
    return db.row("SELECT * FROM displays WHERE key=?", (key,))


def require_display_or_admin(request: Request) -> Optional[dict]:
    d = current_display(request)
    if d and d["claimed"]:
        _touch(d["id"])
        return d
    if is_admin(request):
        return None
    raise HTTPException(401, "Not a known display")


class PinIn(BaseModel):
    pin: str


@app.post("/api/admin/login")
def admin_login(body: PinIn):
    if OPTS["admin_pin"] and body.pin != OPTS["admin_pin"]:
        time.sleep(1)  # slow down guessing
        raise HTTPException(401, "Wrong PIN")
    tok = db.new_token()
    with db.tx() as c:
        c.execute("DELETE FROM admin_sessions WHERE expires_at < ?", (time.time(),))
        c.execute("INSERT INTO admin_sessions(token, expires_at) VALUES (?,?)",
                  (tok, time.time() + ADMIN_SESSION_HOURS * 3600))
    return {"token": tok}


@app.get("/api/admin/status")
def admin_status(request: Request):
    return {"pin_set": bool(OPTS["admin_pin"]), "admin": is_admin(request), "version": VERSION}


# --------------------------------------------------------------------------- pages

@app.get("/", response_class=HTMLResponse)
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/board", response_class=HTMLResponse)
def board():
    """The kitchen tablet's Wine board: read-only, at a glance."""
    return FileResponse(STATIC / "board.html", headers={"Cache-Control": "no-cache"})


@app.get("/hub", response_class=HTMLResponse)
def hub():
    """The Kitchen Hub (Nest Hub Max) Wine page: touch only, no keyboard, sized for a dashboard frame."""
    return FileResponse(STATIC / "hub.html", headers={"Cache-Control": "no-cache"})


@app.get("/d", response_class=HTMLResponse)
def launcher():
    return FileResponse(STATIC / "launcher.html", headers={"Cache-Control": "no-cache"})


@app.get("/role-watcher.js")
def role_watcher():
    return FileResponse(STATIC / "role-watcher.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Access-Control-Allow-Origin": "*"})


# --------------------------------------------------------------------------- live events

class Hub:
    """Server-sent events to open launchers, one queue per connection."""

    def __init__(self) -> None:
        self.subs: dict[str, set[asyncio.Queue]] = {}

    def add(self, key: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=20)
        self.subs.setdefault(key, set()).add(q)
        return q

    def remove(self, key: str, q: asyncio.Queue) -> None:
        self.subs.get(key, set()).discard(q)

    loop: Optional[asyncio.AbstractEventLoop] = None

    def push(self, key: str, event: dict) -> None:
        # Most endpoints run in a worker thread. An asyncio.Queue isn't thread-safe: putting into it from
        # another thread doesn't wake the connection waiting on it, so hand the put to the event loop.
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if self.loop and running is not self.loop:
            self.loop.call_soon_threadsafe(self._put, key, event)
        else:
            self._put(key, event)

    def _put(self, key: str, event: dict) -> None:
        for q in list(self.subs.get(key, ())):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def push_all(self, event: dict) -> None:
        for key in list(self.subs):
            self.push(key, event)

    def connected(self, key: str) -> bool:
        return bool(self.subs.get(key))


hub = Hub()


@app.on_event("startup")
async def _hub_loop() -> None:
    hub.loop = asyncio.get_running_loop()


def _touch(display_id: int) -> None:
    with db.tx() as c:
        c.execute("UPDATE displays SET last_seen=? WHERE id=?", (time.time(), display_id))


# --------------------------------------------------------------------------- roles & displays

def roles_map() -> dict[str, dict]:
    return {r["key"]: r for r in db.rows("SELECT * FROM roles ORDER BY sort")}


def bar_open() -> bool:
    return db.get_setting("bar_open", "1") == "1"


def effective_role(d: dict) -> str:
    roles = roles_map()
    r = roles.get(d["role"]) or roles["standby"]
    if r["is_bar"] and not bar_open() and r["key"] != "bar_service":
        return "standby"
    return r["key"]


def role_target(d: dict) -> dict:
    """Where a display in its current role should be: a page of this app or an HA dashboard."""
    roles = roles_map()
    eff = effective_role(d)
    r = roles[eff]
    launcher_url = f"{OPTS['display_app_url']}/d?k={d['key']}"
    if r["kind"] == "dashboard":
        url = r["url"]
        if url.startswith("/"):
            url = OPTS["display_ha_url"] + url
        sep = "&" if "?" in url else "?"
        return {"role": eff, "name": r["name"], "kind": "dashboard",
                "url": f"{url}{sep}cellar_display={d['key']}", "launcher": launcher_url}
    return {"role": eff, "name": r["name"], "kind": r["kind"], "url": launcher_url,
            "launcher": launcher_url}


_dash_cache: dict[str, tuple[float, bool]] = {}


async def dashboard_exists(path: str) -> bool:
    """Home Assistant answers 404 for a dashboard that doesn't exist, and a screen sent
    there is stranded (no page, so no role watcher). Check before sending anyone."""
    if not path:
        return False
    url = path if path.startswith("http") else OPTS["ha_url"] + "/" + path.lstrip("/")
    hit = _dash_cache.get(url)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    if ha.MOCK:
        ok = not path.startswith("/guest-room")
    else:
        try:
            async with httpx.AsyncClient(timeout=6, follow_redirects=True) as client:
                ok = (await client.get(url)).status_code == 200
        except Exception as e:  # noqa: BLE001
            log.warning("Couldn't check dashboard %s: %s", url, e)
            ok = True  # can't tell; don't block
    _dash_cache[url] = (time.time(), ok)
    return ok


async def check_role_usable(role_key: str) -> None:
    r = roles_map().get(role_key)
    if r and r["kind"] == "dashboard" and not await dashboard_exists(r["url"]):
        where = r["url"] or "(no address set)"
        raise HTTPException(400, f"There's no Home Assistant dashboard at {where} yet. "
                                 f"Set the {r['name']} address under Settings first.")


async def _fully_apply(d: dict, target: dict) -> None:
    """Fully Kiosk displays are driven by Home Assistant directly, wherever they are."""
    if d["kind"] != "fully" or not d["fully_device"]:
        return
    try:
        screen = await ha.fully_entity(d["fully_device"], "screen", "switch")
        if target["kind"] == "off":
            if screen:
                await ha.call_service("switch", "turn_off", {"entity_id": screen})
            return
        if screen:
            await ha.call_service("switch", "turn_on", {"entity_id": screen})
        await ha.call_service("fully_kiosk", "load_url",
                              {"device_id": d["fully_device"], "url": target["url"]})
    except Exception as e:  # noqa: BLE001
        log.warning("Fully Kiosk control failed for %s: %s", d["name"], e)


async def apply_role(d: dict) -> None:
    target = role_target(d)
    hub.push(d["key"], {"type": "role", **target})
    await _fully_apply(d, target)


def _reprice_old_runs() -> None:
    """Runs before 0.1.98 were priced at $3/$15, not Sonnet 5.5's $2/$10: work them out again, once."""
    if db.get_setting("runs_repriced", "") == "1":
        return
    from . import curate
    try:
        runs = json.loads(db.get_setting("curate_runs", "[]") or "[]")
        for r in runs:
            if r.get("route") == "direct" and r.get("usage"):
                r["cost"] = curate.cost_of(r["usage"], "claude-sonnet-5-5")
        db.set_setting("curate_runs", json.dumps(runs))
        last = json.loads(db.get_setting("curate_last", "") or "null")
        if last and last.get("route") == "direct" and last.get("usage"):
            last["cost"] = curate.cost_of(last["usage"], "claude-sonnet-5-5")
            db.set_setting("curate_last", json.dumps(last))
        if db.get_setting("price_in", "") == "3" and db.get_setting("price_out", "") == "15":
            db.set_setting("price_in", "2")
            db.set_setting("price_out", "10")
        db.set_setting("runs_repriced", "1")
    except Exception as e:  # noqa: BLE001
        log.warning("Couldn't re-price old research runs: %s", e)


async def _tidy_wine_list() -> None:
    """Wine types and grapes for what's already in the cellar: by rule now, then Claude for the rest."""
    from . import curate
    try:
        curate.classify_by_rule()
        curate.apply_rule_windows()
        if not ha.MOCK:
            await asyncio.sleep(20)
            await curate.classify_with_claude(OPTS["ai_task_entity"])
    except Exception as e:  # noqa: BLE001
        log.warning("Tidying the wine list failed: %s", e)


def ha_role_entity(name: str) -> str:
    """The Home Assistant drop-down that mirrors a display's role: input_select.display_role_<name>."""
    slug = "".join(ch if ch.isalnum() else "_" for ch in (name or "").lower()).strip("_")
    while "__" in slug:
        slug = slug.replace("__", "_")
    return f"input_select.display_role_{slug}" if slug else ""


_ha_role_seen: dict[int, str] = {}


async def ha_role_sync_once() -> list[str]:
    """Keep each display's role and its Home Assistant drop-down in step, both ways.
    A change made in Home Assistant moves the display; a change made here moves the drop-down.
    The first look at a display trusts the Cellar, so a restart never changes a screen."""
    done: list[str] = []
    roles = roles_map()
    by_name = {r["name"]: k for k, r in roles.items()}
    for d in db.rows("SELECT * FROM displays WHERE claimed=1 AND phone=0"):
        ent = ha_role_entity(d["name"])
        if not ent:
            continue
        st = await ha.state(ent)
        if not st or st.get("state") in (None, "unknown", "unavailable"):
            continue
        chosen = st["state"]
        mine = roles.get(d["role"], {}).get("name", "")
        seen = _ha_role_seen.get(d["id"])
        wanted = by_name.get(chosen)
        if seen is not None and chosen != seen and wanted and wanted != d["role"]:
            try:
                await check_role_usable(wanted)
            except HTTPException as e:
                log.warning("HA asked for %s on %s but: %s", chosen, d["name"], e.detail)
                _ha_role_seen[d["id"]] = chosen
                continue
            with db.tx() as c:
                c.execute("UPDATE displays SET role=? WHERE id=?", (wanted, d["id"]))
            await apply_role(db.row("SELECT * FROM displays WHERE id=?", (d["id"],)))
            _ha_role_seen[d["id"]] = chosen
            done.append(f"{d['name']}: {mine} -> {chosen} (from Home Assistant)")
            log.info("Role of %s set to %s from Home Assistant", d["name"], chosen)
        elif chosen != mine and mine:
            await ha.call_service("input_select", "select_option", {"entity_id": ent, "option": mine})
            _ha_role_seen[d["id"]] = mine
            done.append(f"{d['name']}: drop-down set to {mine}")
        else:
            _ha_role_seen[d["id"]] = chosen
    return done


async def _ha_role_sync() -> None:
    if ha.MOCK:
        return
    while True:
        try:
            await ha_role_sync_once()
        except Exception as e:  # noqa: BLE001
            log.warning("Role sync with Home Assistant failed: %s", e)
        await asyncio.sleep(3)


async def guest_wifi_follow_bar() -> None:
    """Bar open: Stagger Inn gets internet. Bar closed: the UniFi "Stagger Inn closed" rule blocks it.
    A firewall rule lives on the gateway, so switching it doesn't disturb the house Wi-Fi."""
    sw = OPTS["guest_closed_switch"]
    if not sw:
        return
    try:
        await ha.call_service("switch", "turn_off" if bar_open() else "turn_on", {"entity_id": sw})
        log.info("Stagger Inn internet %s", "on (bar open)" if bar_open() else "off (bar closed)")
    except Exception as e:  # noqa: BLE001
        log.warning("Couldn't switch %s: %s", sw, e)


async def apply_all(bar_change: bool = False) -> None:
    """Send every screen where its role says. After the bar opens or closes, only screens whose role
    depends on the bar are touched: reloading the kitchen tablet's dashboard for nothing blanks it."""
    roles = roles_map()
    for d in db.rows("SELECT * FROM displays WHERE claimed=1"):
        r = roles.get(d["role"]) or {}
        # Only bar roles other than the service screen swap to standby and back with the bar.
        if bar_change and not (r.get("is_bar") and r.get("key") != "bar_service"):
            continue
        await apply_role(d)


def display_out(d: dict) -> dict:
    seen = d["last_seen"] or 0
    online = hub.connected(d["key"]) or (time.time() - seen) < ONLINE_SECONDS
    return {
        "id": d["id"], "name": d["name"], "kind": d["kind"], "role": d["role"],
        "home_role": d["home_role"], "effective_role": effective_role(d),
        "fully_device": d["fully_device"], "claimed": bool(d["claimed"]),
        "pair_code": d["pair_code"], "online": online, "last_seen": d["last_seen"],
        "user_agent": d["user_agent"], "offline_alert": bool(d.get("offline_alert")),
    }


class RegisterIn(BaseModel):
    key: str = ""
    user_agent: str = ""


@app.post("/api/displays/register")
def display_register(body: RegisterIn):
    """Called by the launcher on load. Unknown screens get a pairing code to show."""
    d = db.row("SELECT * FROM displays WHERE key=?", (body.key,)) if body.key else None
    if not d:
        key = db.new_token(18)
        with db.tx() as c:
            c.execute(
                "INSERT INTO displays(key, pair_code, user_agent, created_at, last_seen) "
                "VALUES (?,?,?,?,?)",
                (key, db.new_pair_code(), body.user_agent[:300], time.time(), time.time()),
            )
        d = db.row("SELECT * FROM displays WHERE key=?", (key,))
    else:
        with db.tx() as c:
            c.execute("UPDATE displays SET last_seen=?, user_agent=? WHERE id=?",
                      (time.time(), body.user_agent[:300] or d["user_agent"], d["id"]))
    return {"key": d["key"], "pair_code": d["pair_code"], "claimed": bool(d["claimed"]),
            "name": d["name"]}


@app.get("/api/displays/me")
def display_me(request: Request):
    d = current_display(request)
    if not d:
        raise HTTPException(404, "Unknown display")
    _touch(d["id"])
    out = display_out(d)
    out.update({"target": role_target(d) if d["claimed"] else None,
                "bar_open": bar_open(), "guest_level": db.get_setting("guest_level", "good")})
    return out


@app.get("/api/displays/me/events")
async def display_events(request: Request):
    d = current_display(request)
    if not d:
        raise HTTPException(404, "Unknown display")
    key = d["key"]
    q = hub.add(key)

    async def stream():
        try:
            first = db.row("SELECT * FROM displays WHERE key=?", (key,))
            if first and first["claimed"]:
                yield f"data: {json.dumps({'type': 'role', **role_target(first)})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {json.dumps(ev)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                cur = db.row("SELECT id FROM displays WHERE key=?", (key,))
                if not cur:
                    yield f"data: {json.dumps({'type': 'removed'})}\n\n"
                    break
                _touch(cur["id"])
        finally:
            hub.remove(key, q)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/watch")
def watch(k: str):
    """Polled by role-watcher.js on Home Assistant dashboards (iPad and other browsers)."""
    d = db.row("SELECT * FROM displays WHERE key=?", (k,))
    if not d or not d["claimed"]:
        return JSONResponse({"role": None}, headers={"Access-Control-Allow-Origin": "*"})
    _touch(d["id"])
    return JSONResponse(role_target(d), headers={"Access-Control-Allow-Origin": "*"})


@app.get("/api/displays", dependencies=[Depends(require_admin)])
async def displays_list():
    out = []
    for d in db.rows("SELECT * FROM displays WHERE phone=0 ORDER BY claimed DESC, name, id"):
        item = display_out(d)
        item["battery"] = None
        if d["kind"] == "fully" and d["fully_device"]:
            try:
                ent = await ha.fully_entity(d["fully_device"], "battery", "sensor")
                st = await ha.state(ent) if ent else None
                if st and st.get("state") not in (None, "unknown", "unavailable"):
                    item["battery"] = round(float(st["state"]))
            except Exception:  # noqa: BLE001
                pass
        out.append(item)
    return {"displays": out, "roles": list(roles_map().values()), "bar_open": bar_open()}


class DisplayPatch(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    role: Optional[str] = None
    home_role: Optional[str] = None
    fully_device: Optional[str] = None
    claimed: Optional[bool] = None
    offline_alert: Optional[bool] = None


@app.patch("/api/displays/{display_id}", dependencies=[Depends(require_admin)])
async def display_patch(display_id: int, body: DisplayPatch):
    d = db.row("SELECT * FROM displays WHERE id=?", (display_id,))
    if not d:
        raise HTTPException(404, "No such display")
    roles = roles_map()
    fields, args = [], []
    for name in ("name", "kind", "role", "home_role", "fully_device"):
        val = getattr(body, name)
        if val is None:
            continue
        if name in ("role", "home_role") and val not in roles:
            raise HTTPException(400, f"Unknown role {val}")
        if name == "role" and val != d["role"]:
            await check_role_usable(val)
        if name == "kind" and val not in ("fully", "browser"):
            raise HTTPException(400, "kind must be fully or browser")
        fields.append(f"{name}=?")
        args.append(val.strip() if name == "name" else val)
    if body.claimed is not None:
        fields.append("claimed=?")
        args.append(1 if body.claimed else 0)
    if body.offline_alert is not None:
        fields.append("offline_alert=?")
        args.append(1 if body.offline_alert else 0)
    if fields:
        with db.tx() as c:
            c.execute(f"UPDATE displays SET {', '.join(fields)} WHERE id=?", (*args, display_id))
    d = db.row("SELECT * FROM displays WHERE id=?", (display_id,))
    if d["claimed"]:
        await apply_role(d)
    return display_out(d)


class ActionIn(BaseModel):
    action: str
    value: Optional[float] = None


@app.post("/api/displays/{display_id}/action", dependencies=[Depends(require_admin)])
async def display_action(display_id: int, body: ActionIn):
    d = db.row("SELECT * FROM displays WHERE id=?", (display_id,))
    if not d:
        raise HTTPException(404, "No such display")
    if body.action == "reload":
        hub.push(d["key"], {"type": "reload"})
        await _fully_apply(d, role_target(d))
        return {"ok": True}
    if body.action == "home":
        with db.tx() as c:
            c.execute("UPDATE displays SET role=home_role WHERE id=?", (display_id,))
        await apply_role(db.row("SELECT * FROM displays WHERE id=?", (display_id,)))
        return {"ok": True}
    if d["kind"] != "fully" or not d["fully_device"]:
        raise HTTPException(400, "Only Fully Kiosk displays can be woken, slept or dimmed")
    if body.action in ("wake", "sleep"):
        screen = await ha.fully_entity(d["fully_device"], "screen", "switch")
        if not screen:
            raise HTTPException(400, "Screen switch not found for this tablet")
        await ha.call_service("switch", "turn_on" if body.action == "wake" else "turn_off",
                              {"entity_id": screen})
        return {"ok": True}
    if body.action == "brightness" and body.value is not None:
        ent = await ha.fully_entity(d["fully_device"], "screen_brightness", "number")
        if not ent:
            raise HTTPException(400, "Brightness control not found for this tablet")
        await ha.call_service("number", "set_value",
                              {"entity_id": ent, "value": max(0, min(255, body.value))})
        return {"ok": True}
    raise HTTPException(400, "Unknown action")


@app.delete("/api/displays/{display_id}", dependencies=[Depends(require_admin)])
def display_delete(display_id: int):
    with db.tx() as c:
        c.execute("DELETE FROM displays WHERE id=?", (display_id,))
    return {"ok": True}


@app.get("/api/fully-devices", dependencies=[Depends(require_admin)])
async def fully_devices():
    return {"devices": await ha.fully_devices()}


class RolePatch(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None


@app.patch("/api/roles/{key}", dependencies=[Depends(require_admin)])
async def role_patch(key: str, body: RolePatch):
    if key not in roles_map():
        raise HTTPException(404, "No such role")
    if body.url is not None and body.url.strip():
        _dash_cache.pop(body.url.strip(), None)
        if not await dashboard_exists(body.url.strip()):
            raise HTTPException(400, f"Home Assistant has no dashboard at {body.url.strip()}. Check the address.")
    with db.tx() as c:
        if body.name is not None:
            c.execute("UPDATE roles SET name=? WHERE key=?", (body.name.strip(), key))
        if body.url is not None:
            c.execute("UPDATE roles SET url=? WHERE key=?", (body.url.strip(), key))
    for d in db.rows("SELECT * FROM displays WHERE claimed=1 AND role=?", (key,)):
        await apply_role(d)
    return roles_map()[key]


# --------------------------------------------------------------------------- settings

class SettingsPatch(BaseModel):
    bar_open: Optional[bool] = None
    guest_level: Optional[str] = None
    level_alerts: Optional[bool] = None


def settings_out() -> dict:
    return {"bar_open": bar_open(), "guest_level": db.get_setting("guest_level", "good"),
            "level_alerts": db.get_setting("level_alerts", "1") == "1",
            "ha_url": OPTS["ha_url"], "app_url": OPTS["app_url"],
            "pin_set": bool(OPTS["admin_pin"]), "ai_task_entity": OPTS["ai_task_entity"],
            "order_sound": order_sound_info()}


@app.get("/api/settings")
def settings_get(request: Request):
    require_display_or_admin(request)
    return settings_out()


@app.patch("/api/settings", dependencies=[Depends(require_admin)])
async def settings_patch(body: SettingsPatch):
    if body.guest_level is not None:
        if body.guest_level not in ("house", "good", "special"):
            raise HTTPException(400, "Guest level must be house, good or special")
        db.set_setting("guest_level", body.guest_level)
        hub.push_all({"type": "menu"})
    if body.level_alerts is not None:
        db.set_setting("level_alerts", "1" if body.level_alerts else "0")
    if body.bar_open is not None and body.bar_open != bar_open():
        db.set_setting("bar_open", "1" if body.bar_open else "0")
        sessions.on_bar_change(body.bar_open)
        await apply_all(bar_change=True)
        await guest_wifi_follow_bar()
    return settings_out()


# --------------------------------------------------------------------------- new-order sound

# Your own sound for new orders, kept with the add-on's data (never in the app's code). Without one the
# screens play the built-in chime.
SOUND_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".m4a": "audio/mp4", ".aac": "audio/aac"}


def _order_sound_path() -> Optional[Path]:
    for ext in SOUND_TYPES:
        p = Path(db.DATA_DIR) / ("order-sound" + ext)
        if p.exists():
            return p
    return None


def order_sound_info() -> Optional[dict]:
    p = _order_sound_path()
    if not p:
        return None
    return {"name": db.get_setting("order_sound_name", "") or p.name, "version": str(int(p.stat().st_mtime))}


@app.get("/api/order-sound")
def order_sound_get():
    p = _order_sound_path()
    if not p:
        raise HTTPException(404, "No sound of your own: the screens use the built-in chime.")
    return FileResponse(p, media_type=SOUND_TYPES[p.suffix], headers={"Cache-Control": "no-cache"})


@app.post("/api/order-sound", dependencies=[Depends(require_admin)])
async def order_sound_put(sound: UploadFile = File(...)):
    ext = Path(sound.filename or "").suffix.lower()
    if ext not in SOUND_TYPES:
        raise HTTPException(400, "Use an MP3, WAV, OGG or M4A sound.")
    data = await sound.read()
    if not data or len(data) > 3 * 1024 * 1024:
        raise HTTPException(400, "The sound must be under 3 MB (a few seconds is plenty).")
    old = _order_sound_path()
    if old:
        old.unlink()
    (Path(db.DATA_DIR) / ("order-sound" + ext)).write_bytes(data)
    db.set_setting("order_sound_name", (sound.filename or "")[:120])
    hub.push_all({"type": "sound"})
    return settings_out()


@app.delete("/api/order-sound", dependencies=[Depends(require_admin)])
def order_sound_delete():
    p = _order_sound_path()
    if p:
        p.unlink()
    hub.push_all({"type": "sound"})
    return settings_out()


# --------------------------------------------------------------------------- depots & shelves

class DepotIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: str = "dry"
    room: str = ""
    notes: str = ""
    shelves: int = Field(default=0, ge=0, le=60)
    serve_first: bool = False


class DepotPatch(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    room: Optional[str] = None
    notes: Optional[str] = None
    sort: Optional[int] = None
    serve_first: Optional[bool] = None


def _depot_out(dep: dict) -> dict:
    shelves = db.rows(
        "SELECT s.*, (SELECT COUNT(*) FROM bottles b WHERE b.shelf_id=s.id AND b.status='in') AS bottles "
        "FROM shelves s WHERE depot_id=? ORDER BY position, id", (dep["id"],))
    dep = dict(dep)
    dep["shelves"] = shelves
    dep["bottles"] = sum(s["bottles"] for s in shelves)
    return dep


@app.get("/api/depots")
def depots_list(request: Request):
    require_display_or_admin(request)
    return {"depots": [_depot_out(d) for d in db.rows("SELECT * FROM depots ORDER BY sort, name")]}


def _add_shelves(c, depot_id: int, count: int, start: int) -> None:
    for i in range(count):
        n = start + i
        code = db.next_shelf_code()
        c.execute("INSERT INTO shelves(depot_id, name, position, code, created_at) VALUES (?,?,?,?,?)",
                  (depot_id, f"Shelf {n}", n, code, time.time()))


@app.post("/api/depots", dependencies=[Depends(require_admin)])
def depot_create(body: DepotIn):
    if body.kind not in ("fridge", "dry"):
        raise HTTPException(400, "A depot is fridge or dry storage")
    with db.tx() as c:
        cur = c.execute("INSERT INTO depots(name, kind, room, notes, sort, serve_first, created_at) VALUES (?,?,?,?,?,?,?)",
                        (body.name.strip(), body.kind, body.room.strip(), body.notes.strip(), 0, int(body.serve_first), time.time()))
        dep_id = cur.lastrowid
        _add_shelves(c, dep_id, body.shelves, 1)
    return _depot_out(db.row("SELECT * FROM depots WHERE id=?", (dep_id,)))


@app.patch("/api/depots/{depot_id}", dependencies=[Depends(require_admin)])
def depot_patch(depot_id: int, body: DepotPatch):
    if not db.row("SELECT 1 FROM depots WHERE id=?", (depot_id,)):
        raise HTTPException(404, "No such depot")
    if body.kind is not None and body.kind not in ("fridge", "dry"):
        raise HTTPException(400, "A depot is fridge or dry storage")
    with db.tx() as c:
        for name in ("name", "kind", "room", "notes", "sort", "serve_first"):
            val = getattr(body, name)
            if val is not None:
                c.execute(f"UPDATE depots SET {name}=? WHERE id=?",
                          (val.strip() if isinstance(val, str) else val, depot_id))
    return _depot_out(db.row("SELECT * FROM depots WHERE id=?", (depot_id,)))


@app.delete("/api/depots/{depot_id}", dependencies=[Depends(require_admin)])
def depot_delete(depot_id: int):
    n = db.row("SELECT COUNT(*) AS n FROM bottles b JOIN shelves s ON s.id=b.shelf_id "
               "WHERE s.depot_id=? AND b.status='in'", (depot_id,))["n"]
    if n:
        raise HTTPException(409, f"This depot still holds {n} bottles. Move them first.")
    with db.tx() as c:
        c.execute("DELETE FROM depots WHERE id=?", (depot_id,))
    return {"ok": True}


class ShelvesIn(BaseModel):
    count: int = Field(default=1, ge=1, le=30)


@app.post("/api/depots/{depot_id}/shelves", dependencies=[Depends(require_admin)])
def shelves_add(depot_id: int, body: ShelvesIn):
    if not db.row("SELECT 1 FROM depots WHERE id=?", (depot_id,)):
        raise HTTPException(404, "No such depot")
    top = db.row("SELECT COALESCE(MAX(position), 0) AS p FROM shelves WHERE depot_id=?", (depot_id,))["p"]
    with db.tx() as c:
        _add_shelves(c, depot_id, body.count, top + 1)
    return _depot_out(db.row("SELECT * FROM depots WHERE id=?", (depot_id,)))


class ShelfPatch(BaseModel):
    name: Optional[str] = None
    capacity: Optional[int] = None
    position: Optional[int] = None


@app.patch("/api/shelves/{shelf_id}", dependencies=[Depends(require_admin)])
def shelf_patch(shelf_id: int, body: ShelfPatch):
    if not db.row("SELECT 1 FROM shelves WHERE id=?", (shelf_id,)):
        raise HTTPException(404, "No such shelf")
    with db.tx() as c:
        if body.name is not None:
            c.execute("UPDATE shelves SET name=? WHERE id=?", (body.name.strip(), shelf_id))
        if body.capacity is not None:
            c.execute("UPDATE shelves SET capacity=? WHERE id=?", (body.capacity or None, shelf_id))
        if body.position is not None:
            c.execute("UPDATE shelves SET position=? WHERE id=?", (body.position, shelf_id))
    return db.row("SELECT * FROM shelves WHERE id=?", (shelf_id,))


@app.delete("/api/shelves/{shelf_id}", dependencies=[Depends(require_admin)])
def shelf_delete(shelf_id: int):
    n = db.row("SELECT COUNT(*) AS n FROM bottles WHERE shelf_id=? AND status='in'", (shelf_id,))["n"]
    if n:
        raise HTTPException(409, f"This shelf still holds {n} bottles. Move them first.")
    with db.tx() as c:
        c.execute("DELETE FROM shelves WHERE id=?", (shelf_id,))
    return {"ok": True}


@app.get("/api/barcode.svg")
def barcode_svg(code: str, module: float = 2.0, height: float = 60):
    try:
        return Response(barcode.svg(code, module=module, height=height), media_type="image/svg+xml",
                        headers={"Cache-Control": "max-age=86400"})
    except ValueError as e:
        raise HTTPException(400, str(e))


def _label_items(depot: Optional[int], shelves: str, taps: int) -> list[dict]:
    """The labels to print: the taps, chosen shelves, one depot's shelves, or every shelf."""
    if taps:
        items = [{"depot": t["name"], "name": "Scan to serve a slushy" if t["kind"] == "slushy" else "Scan to serve a draught",
                  "code": t["code"], "kind": "tap", "room": ""}
                 for t in db.rows("SELECT * FROM taps ORDER BY id")]
    elif shelves:
        ids = [int(x) for x in shelves.split(",") if x.strip().isdigit()]
        marks = ",".join("?" * len(ids)) or "NULL"
        items = db.rows(f"SELECT s.*, d.name AS depot, d.kind, d.room FROM shelves s JOIN depots d ON d.id=s.depot_id "
                        f"WHERE s.id IN ({marks}) ORDER BY d.name, s.position", tuple(ids))
    elif depot:
        items = db.rows("SELECT s.*, d.name AS depot, d.kind, d.room FROM shelves s JOIN depots d ON d.id=s.depot_id "
                        "WHERE d.id=? ORDER BY s.position", (depot,))
    else:
        items = db.rows("SELECT s.*, d.name AS depot, d.kind, d.room FROM shelves s JOIN depots d ON d.id=s.depot_id "
                        "ORDER BY d.name, s.position")
    for it in items:
        it["kind_label"] = {"fridge": "Fridge", "tap": "Draught"}.get(it["kind"], "Dry storage")
    return items


@app.get("/labels", response_class=HTMLResponse)
def labels(request: Request, depot: Optional[int] = None, shelves: str = "", size: str = "sheet", taps: int = 0):
    """A printable page of shelf labels. size=sheet (A4 grid) or size=50x30 (one label per page).
    taps=1: the standing label for the PerfectDraft, scanned to serve a draught."""
    require_admin(request)
    items = _label_items(depot, shelves, taps)
    cards = []
    for it in items:
        kind = {"fridge": "Fridge", "tap": "Draught"}.get(it["kind"], "Dry storage")
        cards.append(
            f'<div class="lab"><div class="t">{html.escape(it["depot"])}</div>'
            f'<div class="s">{html.escape(it["name"])}</div>'
            f'<div class="b">{barcode.svg(it["code"], module=1.6, height=46)}</div>'
            f'<div class="c">{html.escape(it["code"])} · {kind}'
            f'{(" · " + html.escape(it["room"])) if it["room"] else ""}</div></div>'
        )
    if size == "50x30":
        page_css = ("@page{size:50mm 30mm;margin:0}.grid{display:block;padding:0!important}"
                    ".lab{width:50mm;height:30mm;border:none;page-break-after:always;break-after:page;padding:1.5mm 2mm}"
                    ".lab:last-child{page-break-after:auto;break-after:auto}")
    else:
        # Three across on A4. Inline blocks rather than CSS grid: iPad Safari prints grids unreliably.
        page_css = ("@page{size:A4;margin:10mm}.grid{display:block;font-size:0;padding:0}"
                    ".lab{display:inline-flex;vertical-align:top;width:60mm;height:32mm;margin:0 3mm 4mm 0;"
                    "border:1px dashed #bbb;padding:2mm 3mm;break-inside:avoid;page-break-inside:avoid}")
    return HTMLResponse(f"""<!doctype html><html><head><meta charset="utf-8"><title>Shelf labels</title>
<style>
body{{font-family:-apple-system,Segoe UI,Roboto,sans-serif;margin:0;color:#000}}
.bar{{padding:10px 14px;background:#f2f2f2;border-bottom:1px solid #ddd;font-size:14px}}
.bar button{{font-size:14px;padding:6px 12px}}
.lab{{box-sizing:border-box;overflow:hidden;display:flex;flex-direction:column;align-items:center;justify-content:center}}
.t{{font-weight:700;font-size:11pt;line-height:1.1}} .s{{font-size:10pt}}
.b svg{{width:100%;max-width:46mm;height:auto;display:block;margin:1mm auto}}
.c{{font-size:7pt;color:#333}}
{page_css}
@media print{{.bar{{display:none}}}}
</style></head><body>
<div class="bar">{len(items)} labels · <button onclick="print()">Print</button>
 · <a href="?{'taps=1' if taps else 'depot=' + str(depot) if depot else 'shelves=' + html.escape(shelves)}&size={'sheet' if size == '50x30' else '50x30'}">
 {'A4 sheet' if size == '50x30' else 'One per 50×30 mm label'}</a></div>
<div class="grid">{''.join(cards) or '<p style="padding:20px">No shelves yet.</p>'}</div></body></html>""")


@app.get("/api/printer")
async def printer_status(request: Request):
    require_admin(request)
    try:
        return {"ok": True, **(await printing.printer_info(OPTS["printer_url"]))}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e) or e.__class__.__name__}


@app.post("/api/labels/print")
async def labels_print(request: Request, depot: Optional[int] = None, shelves: str = "", taps: int = 0):
    """Send an A4 sheet of labels straight to the office printer, no print dialog (admin, or the handheld)."""
    _require_stock_role(require_display_or_admin(request))
    items = _label_items(depot, shelves, taps)
    if not items:
        raise HTTPException(400, "No labels to print")
    try:
        return await printing.print_labels(OPTS["printer_url"], items)
    except Exception as e:  # noqa: BLE001
        log.warning("Printing to %s failed: %s", OPTS["printer_url"], e)
        raise HTTPException(502, f"Couldn't print: {e or e.__class__.__name__}")


# --------------------------------------------------------------------------- scanning

def _wine_summary(w: dict) -> dict:
    locs = db.rows(
        "SELECT s.id AS shelf_id, s.name AS shelf, d.id AS depot_id, d.name AS depot, d.kind, COUNT(*) AS n "
        "FROM bottles b JOIN shelves s ON s.id=b.shelf_id JOIN depots d ON d.id=s.depot_id "
        "WHERE b.wine_id=? AND b.status='in' GROUP BY s.id ORDER BY d.name, s.position", (w["id"],))
    unplaced = db.row("SELECT COUNT(*) AS n FROM bottles WHERE wine_id=? AND status='in' AND shelf_id IS NULL",
                      (w["id"],))["n"]
    opened = db.row("SELECT COUNT(*) AS n, COALESCE(SUM(level_ml), 0) AS ml FROM bottles "
                    "WHERE wine_id=? AND status='in' AND level_ml IS NOT NULL", (w["id"],))
    out = dict(w)
    out["in_stock"] = sum(l["n"] for l in locs) + unplaced
    out["locations"] = locs
    out["unplaced"] = unplaced
    out["opened"] = opened["n"]
    out["opened_ml"] = round(opened["ml"])
    return out


@app.get("/api/scan")
def scan(request: Request, code: str):
    """Work out what a scanned code is: one of our shelves, a known wine, or something new."""
    require_display_or_admin(request)
    code = code.strip()
    sh = db.row("SELECT s.*, d.name AS depot, d.kind, d.room FROM shelves s JOIN depots d ON d.id=s.depot_id "
                "WHERE s.code=?", (code.upper(),))
    if sh:
        bottles = db.rows(
            "SELECT w.id, w.producer, w.name, w.vintage, w.colour, COUNT(*) AS n FROM bottles b "
            "JOIN wines w ON w.id=b.wine_id WHERE b.shelf_id=? AND b.status='in' "
            "GROUP BY w.id ORDER BY w.producer, w.name", (sh["id"],))
        return {"type": "shelf", "shelf": sh, "wines": bottles,
                "checked_at": stockcheck.last_checked(sh["id"]),
                "where": f"{sh['depot']} · {sh['name']}"}
    t = db.row("SELECT * FROM taps WHERE code=?", (code.upper(),))
    if t:
        from .bar import tap_out
        return {"type": "tap", "tap": tap_out(t)}
    w = db.row("SELECT * FROM wines WHERE barcode=?", (code,))
    if w:
        return {"type": "wine", "wine": _wine_summary(w)}
    return {"type": "unknown", "code": code}


@app.get("/api/shelves/{shelf_id}/history")
def shelf_history(shelf_id: int, request: Request, limit: int = 40):
    """What's happened on one location, newest first: bottles added, moved in or out, finished, taken out.
    Rows for the same thing at the same moment (three bottles put away in one go) come back as one, with n."""
    require_display_or_admin(request)
    if not db.row("SELECT 1 FROM shelves WHERE id=?", (shelf_id,)):
        raise HTTPException(404, "No such location")
    rows = db.rows(
        "SELECT l.ts, l.kind, l.wine_id, l.shelf_id, l.from_shelf, l.backfilled, l.check_id, w.producer, w.name, w.vintage, w.category "
        "FROM stock_log l LEFT JOIN wines w ON w.id=l.wine_id "
        "WHERE l.shelf_id=? OR l.from_shelf=? ORDER BY l.ts DESC, l.id DESC LIMIT 600", (shelf_id, shelf_id))
    where = {r["id"]: f"{r['depot']} · {r['name']}" for r in db.rows(
        "SELECT s.id, s.name, d.name AS depot FROM shelves s JOIN depots d ON d.id=s.depot_id")}
    out: list[dict] = []
    for r in rows:
        kind = r["kind"]
        other = None
        if kind == "moved":
            if r["from_shelf"] == shelf_id:
                kind, other = "moved_out", where.get(r["shelf_id"], "no location")
            else:
                kind, other = "moved_in", where.get(r["from_shelf"], "no location")
        last = out[-1] if out else None
        if last and last["kind"] == kind and last["wine_id"] == r["wine_id"] and last["other"] == other \
                and last["check"] == bool(r["check_id"]) \
                and abs(last["_ts"] - r["ts"]) < 90:
            last["n"] += 1
            last["_ts"] = r["ts"]
            continue
        if len(out) >= limit:
            break
        out.append({"ts": r["ts"], "_ts": r["ts"], "kind": kind, "wine_id": r["wine_id"], "n": 1, "other": other,
                    "what": " ".join(x for x in (r["producer"], r["name"] if r["name"] != r["producer"] else "", r["vintage"]) if x) or "Something deleted",
                    "producer": r["producer"] or "", "name": r["name"] or "", "vintage": r["vintage"] or "",
                    "category": r["category"], "check": bool(r["check_id"]), "rebuilt": bool(r["backfilled"])})
    for o in out:
        o.pop("_ts")
    return {"events": out}


# --------------------------------------------------------------------------- wines & bottles

class WineIn(BaseModel):
    barcode: Optional[str] = None
    producer: str = ""
    name: str = ""
    vintage: str = ""
    colour: str = ""
    country: str = ""
    region: str = ""
    grapes: str = ""
    abv: str = ""
    tasting_notes: str = ""
    food_pairing: str = ""
    drink_from: str = ""
    drink_to: str = ""
    price: Optional[float] = None
    tier: Optional[str] = None
    label_image: str = ""
    category: str = "wine"
    style: str = ""
    size_ml: Optional[int] = None
    description: str = ""
    options: str = ""
    untracked: bool = False
    also_mixer: bool = False
    wine_type: str = ""
    main_grape: str = ""
    blend: str = ""
    grape_source: str = ""
    alcohol_free: Optional[Any] = None      # None: worked out from the ABV; Claude may send "yes" / "no"
    profile: Optional[Any] = ""
    about: str = ""
    peak_from: str = ""
    peak_to: str = ""
    starred: bool = False
    tom_verdict: str = ""                    # Tom Gilbey Wine Club: CLASS, PASS or ARSE
    tom_url: str = ""


WINE_FIELDS = ["barcode", "producer", "name", "vintage", "colour", "country", "region", "grapes", "abv",
               "tasting_notes", "food_pairing", "drink_from", "drink_to", "price", "tier", "label_image",
               "category", "style", "size_ml", "description", "options", "untracked", "also_mixer",
               "wine_type", "main_grape", "blend", "grape_source", "alcohol_free", "type_checked",
               "profile", "about", "peak_from", "peak_to", "starred", "tom_verdict", "tom_url"]


def _tidy_wine(data: dict, given: set[str]) -> dict:
    """Wine type, grapes and alcohol-free: standard spellings, and sensible values when not given."""
    from . import wine_types as wt
    data["wine_type"] = wt.normal_type(data.get("wine_type") or "")
    if isinstance(data.get("alcohol_free"), str):
        v = data["alcohol_free"].strip().lower()
        data["alcohol_free"] = None if v == "" else v in ("yes", "true", "1", "y")
    if isinstance(data.get("tom_verdict"), str):
        v = data["tom_verdict"].strip().upper()
        if v not in ("", "CLASS", "PASS", "ARSE"):
            raise HTTPException(400, "Tom Gilbey verdict must be CLASS, PASS or ARSE")
        data["tom_verdict"] = v
    if isinstance(data.get("tom_url"), str) and data["tom_url"].strip() and not data["tom_url"].strip().startswith("https://"):
        raise HTTPException(400, "Tom Gilbey link must start with https://")
    if isinstance(data.get("options"), str):
        data["options"] = ", ".join(o.strip() for o in data["options"].split(",") if o.strip())
    if data.get("wine_type") and data["wine_type"] not in wt.TYPES:
        raise HTTPException(400, "Wine type must be one of: " + ", ".join(wt.TYPES))
    if data.get("category") == "wine":
        if "wine_type" in given and data.get("wine_type"):
            data["type_checked"] = 1
        elif not data.get("wine_type"):
            t, sure = wt.classify(data)
            data["wine_type"], data["type_checked"] = t, 1 if sure else 0
        if data.get("wine_type") and not data.get("colour"):
            data["colour"] = wt.colour_for(data["wine_type"])      # after the type is worked out, so a Prosecco is "sparkling"
        if data.get("blend") is not None and "blend" in given:
            data["blend"] = ", ".join(wt.split_blend(data["blend"]))
        if "main_grape" in given and data.get("main_grape"):
            data["main_grape"] = wt.canonical_grape(data["main_grape"])
        if not data.get("main_grape") and data.get("grapes"):
            g = wt.split_blend(data["grapes"])
            if g:
                data["main_grape"] = g[0]
                if len(g) > 1 and not data.get("blend"):
                    data["blend"] = ", ".join(g)
                data.setdefault("grape_source", "label")
                if not data.get("grape_source"):
                    data["grape_source"] = "label"
    if "alcohol_free" not in given or data.get("alcohol_free") is None:
        data["alcohol_free"] = bool(wt.alcohol_free_from_abv(data.get("abv")))
    data["alcohol_free"] = 1 if data.get("alcohol_free") else 0
    data["profile"] = wt.parse_profile(data.get("profile"))
    for f in ("about", "peak_from", "peak_to"):
        data[f] = data.get(f) or ""
    data["starred"] = 1 if data.get("starred") else 0
    data.setdefault("type_checked", 0)
    data["type_checked"] = data.get("type_checked") or 0
    for f in ("wine_type", "main_grape", "blend", "grape_source"):
        data[f] = data.get(f) or ""
    return data


def tier_for_price(price: Optional[float]) -> str:
    if price is None:
        return "house"
    if price < 15:
        return "house"
    if price <= 40:
        return "good"
    return "special"


@app.get("/api/wines")
def wines_list(request: Request, q: str = "", stock: str = "any", category: str = "", nobarcode: int = 0):
    _require_stock_role(require_display_or_admin(request))
    sql = "SELECT * FROM wines WHERE 1=1"
    args: tuple = ()
    if nobarcode:
        # Always-available colas still have barcodes to link; tea, coffee and the like (items with choices) don't.
        sql += " AND barcode IS NULL AND NOT (untracked=1 AND options != '') AND category != 'keg'"
    if q.strip():
        like = f"%{q.strip()}%"
        sql += (" AND (producer LIKE ? OR name LIKE ? OR region LIKE ? OR grapes LIKE ? OR vintage LIKE ?"
                " OR style LIKE ? OR barcode=?)")
        args = (like, like, like, like, like, like, q.strip())
    if category in db.CATEGORIES:
        sql += " AND category=?"
        args = (*args, category)
    sql += " ORDER BY producer, name, vintage"
    out = [_wine_summary(w) for w in db.rows(sql, args)]
    if stock == "in":
        out = [w for w in out if w["in_stock"] > 0 or w.get("untracked")]   # always-available drinks count as in
    return {"wines": out}


@app.get("/api/wines/{wine_id}")
def wine_get(request: Request, wine_id: int):
    require_display_or_admin(request)
    w = db.row("SELECT * FROM wines WHERE id=?", (wine_id,))
    if not w:
        raise HTTPException(404, "No such wine")
    out = _wine_summary(w)
    out["last_bought"] = receipts.last_bought(wine_id)
    return out


def _check_wine(body: WineIn) -> dict:
    data = body.model_dump()
    if data.get("category") not in db.CATEGORIES:
        raise HTTPException(400, "Category must be one of: " + ", ".join(db.CATEGORIES))
    if not data.get("size_ml"):
        data["size_ml"] = db.DEFAULT_SIZE[data["category"]]
    data["barcode"] = (data.get("barcode") or "").strip() or None    # no barcode is NULL, never ""
    if data.get("tier") is None:
        data["tier"] = tier_for_price(data.get("price"))
    if data["tier"] not in TIERS:
        raise HTTPException(400, "Tier must be house, good, special or private")
    given = {k for k, v in body.model_dump(exclude_unset=True).items()}
    return _tidy_wine(data, given)


@app.post("/api/wines")
def wine_create(request: Request, body: WineIn):
    _require_stock_role(require_display_or_admin(request))
    data = _check_wine(body)
    def already(code: str):
        w = db.row("SELECT * FROM wines WHERE barcode=?", (code,))
        name = " ".join(x for x in (w["producer"], w["name"] if w["name"] != w["producer"] else "") if x) if w else "something else"
        return HTTPException(409, f"That barcode is already saved as {name}.")
    if data.get("barcode") and db.row("SELECT 1 FROM wines WHERE barcode=?", (data["barcode"],)):
        raise already(data["barcode"])
    t = time.time()
    cols = WINE_FIELDS + ["created_at", "updated_at"]
    vals = [data.get(f) for f in WINE_FIELDS] + [t, t]
    try:
        with db.tx() as c:
            cur = c.execute(f"INSERT INTO wines({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
            wid = cur.lastrowid
    except sqlite3.IntegrityError:
        # Two saves at once (a double tap): the first one won.
        raise already(data.get("barcode") or "")
    hub.push_all({"type": "menu"})
    return _wine_summary(db.row("SELECT * FROM wines WHERE id=?", (wid,)))


@app.patch("/api/wines/{wine_id}")
def wine_patch(request: Request, wine_id: int, body: dict):
    _require_stock_role(require_display_or_admin(request))   # the handheld adds pictures and notes after saving too
    before = db.row("SELECT * FROM wines WHERE id=?", (wine_id,))
    if not before:
        raise HTTPException(404, "No such wine")
    if request.query_params.get("by") == "you":
        # Typed on the admin screen: the nightly job never overwrites these.
        from . import curate
        def differs(f):
            if f == "alcohol_free":
                return (str(body[f]).lower() in ("yes", "true", "1")) != bool(before.get(f))
            return str(body[f] or "").strip() != str(before.get(f) or "").strip()
        mine = [f for f in curate.LOCKABLE if f in body and differs(f)]
        if any(f in body and str(body[f] or "") != str(before.get(f) or "") for f in ("drink_from", "drink_to")):
            mine += ["drink_from", "drink_to", "peak_from", "peak_to"]
            body = dict(body) | {"window_basis_you": True}
        if mine:
            curate.lock_fields(wine_id, mine)
    sets, args = [], []
    for f in WINE_FIELDS:
        if f in body:
            v = body[f]
            if f == "tier" and v not in TIERS:
                raise HTTPException(400, "Tier must be house, good, special or private")
            if f == "price":
                v = None if v in ("", None) else float(v)
            if f == "barcode":
                v = (v or "").strip() or None
            if f == "category" and v not in db.CATEGORIES:
                raise HTTPException(400, "Category must be one of: " + ", ".join(db.CATEGORIES))
            if f == "size_ml":
                v = int(v) if v not in ("", None) else None
            if f == "alcohol_free" and isinstance(v, str):
                v = v.strip().lower() in ("yes", "true", "1", "y")
            if f == "profile":
                from . import wine_types as wt
                v = wt.parse_profile(v)
            if f in ("untracked", "also_mixer", "alcohol_free", "type_checked", "starred"):
                v = 1 if v else 0
            if f == "tom_verdict":
                v = str(v or "").strip().upper()
                if v not in ("", "CLASS", "PASS", "ARSE"):
                    raise HTTPException(400, "Tom Gilbey verdict must be CLASS, PASS or ARSE")
            if f == "tom_url":
                v = str(v or "").strip()
                if v and not v.startswith("https://"):
                    raise HTTPException(400, "Tom Gilbey link must start with https://")
            if f == "grape_source" and v not in ("label", "region", "you", ""):
                v = ""
            if f == "wine_type":
                from . import wine_types as wt
                v = wt.normal_type(v or "")
                if v and v not in wt.TYPES:
                    raise HTTPException(400, "Wine type must be one of: " + ", ".join(wt.TYPES))
                if v and "type_checked" not in body:
                    sets.append("type_checked=?")
                    args.append(1)
            if f == "main_grape" and v:
                from . import wine_types as wt
                v = wt.canonical_grape(v)
            if f == "blend":
                from . import wine_types as wt
                v = ", ".join(wt.split_blend(v or ""))
            if f == "options":
                v = ", ".join(o.strip() for o in str(v or "").split(",") if o.strip())
            sets.append(f"{f}=?")
            args.append(v)
    if body.get("window_basis_you"):
        sets.append("window_basis=?")
        args.append("you")
    if "abv" in body and "alcohol_free" not in body:
        from . import wine_types as wt
        sets.append("alcohol_free=?")
        args.append(1 if wt.alcohol_free_from_abv(body["abv"]) else 0)
    if "grapes" in body and "main_grape" not in body:
        from . import wine_types as wt
        cur = db.row("SELECT main_grape, category FROM wines WHERE id=?", (wine_id,))
        g = wt.split_blend(body["grapes"] or "")
        if cur["category"] == "wine" and g and not cur["main_grape"]:
            sets += ["main_grape=?", "blend=?", "grape_source=?"]
            args += [g[0], ", ".join(g) if len(g) > 1 else "", "label"]
    if sets:
        sets.append("updated_at=?")
        args.append(time.time())
        with db.tx() as c:
            c.execute(f"UPDATE wines SET {', '.join(sets)} WHERE id=?", (*args, wine_id))
    hub.push_all({"type": "menu"})
    return _wine_summary(db.row("SELECT * FROM wines WHERE id=?", (wine_id,)))


# --------------------------------------------------------------------------- research and curation

@app.post("/api/wines/{wine_id}/research")
async def wine_research(request: Request, wine_id: int):
    """Research one wine now (the nightly job does the same for many)."""
    _require_stock_role(require_display_or_admin(request))
    from . import curate
    if not db.row("SELECT 1 FROM wines WHERE id=?", (wine_id,)):
        raise HTTPException(404, "No such wine")
    try:
        out = await curate.research_one(wine_id, OPTS["ai_task_entity"], "Research now")
    except Exception as e:  # noqa: BLE001
        log.warning("Research failed: %s", e)
        raise HTTPException(502, "Claude couldn't research this wine just now. Try again.")
    hub.push_all({"type": "menu"})
    return out | {"wine": _wine_summary(db.row("SELECT * FROM wines WHERE id=?", (wine_id,)))}


@app.get("/api/wines/{wine_id}/changes")
def wine_changes(request: Request, wine_id: int):
    require_display_or_admin(request)
    return {"changes": db.rows("SELECT * FROM wine_changes WHERE wine_id=? ORDER BY at DESC LIMIT 100", (wine_id,)),
            "suggestions": db.rows("SELECT * FROM wine_suggestions WHERE wine_id=? AND status='open'", (wine_id,))}


@app.post("/api/changes/{cid}/undo", dependencies=[Depends(require_admin)])
def change_undo(cid: int):
    from . import curate
    out = curate.undo_change(cid)
    hub.push_all({"type": "menu"})
    return out


@app.post("/api/suggestions/{sid}/{answer}", dependencies=[Depends(require_admin)])
def suggestion_answer(sid: int, answer: str):
    from . import curate
    if answer not in ("accept", "reject"):
        raise HTTPException(400, "accept or reject")
    out = curate.answer_suggestion(sid, answer == "accept")
    hub.push_all({"type": "menu"})
    return out


class CurateSettings(BaseModel):
    enabled: Optional[bool] = None
    limit: Optional[int] = Field(default=None, ge=1, le=200)
    hour: Optional[int] = Field(default=None, ge=0, le=23)
    notify: Optional[bool] = None
    price_in: Optional[float] = Field(default=None, ge=0)       # $ per million input tokens
    price_out: Optional[float] = Field(default=None, ge=0)      # $ per million output tokens
    price_search: Optional[float] = Field(default=None, ge=0)   # $ per 1,000 web searches
    deep: Optional[bool] = None                                 # the second, harder pass on unsure wines
    deep_limit: Optional[int] = Field(default=None, ge=0, le=50)
    deep_model: Optional[str] = Field(default=None, max_length=60)


@app.get("/api/curate")
def curate_status(request: Request):
    require_display_or_admin(request)
    from . import curate
    try:
        last = json.loads(db.get_setting("curate_last", "") or "null")
    except Exception:  # noqa: BLE001
        last = None
    return {"enabled": db.get_setting("curate_enabled", "1") == "1", "limit": int(db.get_setting("curate_limit", "25") or 25),
            "hour": int(db.get_setting("curate_hour", "2") or 2), "notify": db.get_setting("curate_notify", "0") == "1",
            "running": curate._running["busy"], "last": last, "waiting": len(curate.queue(1000)),
            "route": "direct" if OPTS["anthropic_api_key"] else "home_assistant", "model": OPTS["research_model"],
            "prices": {k: float(db.get_setting(k, d) or d) for k, d in (("price_in", "2"), ("price_out", "10"), ("price_search", "10"))},
            "model_prices": wt.MODEL_PRICES,
            "deep": db.get_setting("curate_deep", "1") == "1", "deep_limit": int(db.get_setting("curate_deep_limit", "5") or 5),
            "deep_model": curate.deep_model(), "deep_waiting": len(curate.deep_queue(1000)),
            "runs": json.loads(db.get_setting("curate_runs", "[]") or "[]")}


@app.get("/api/curate/changes")
def curate_changes(request: Request, days: int = 7):
    """Everything the research changed lately, newest first, for the report screen."""
    require_display_or_admin(request)
    since = time.time() - max(1, min(days, 90)) * 86400
    rows = db.rows("SELECT c.*, w.producer, w.name, w.vintage FROM wine_changes c JOIN wines w ON w.id=c.wine_id "
                   "WHERE c.at > ? ORDER BY c.at DESC LIMIT 500", (since,))
    return {"changes": rows}


@app.put("/api/curate", dependencies=[Depends(require_admin)])
def curate_set(body: CurateSettings):
    for k, v in (("curate_enabled", body.enabled), ("curate_limit", body.limit), ("curate_hour", body.hour), ("curate_notify", body.notify),
                 ("price_in", body.price_in), ("price_out", body.price_out), ("price_search", body.price_search),
                 ("curate_deep", body.deep), ("curate_deep_limit", body.deep_limit), ("research_model_deep", body.deep_model)):
        if v is not None:
            db.set_setting(k, ("1" if v else "0") if isinstance(v, bool) else str(v))
    return {"ok": True}


@app.post("/api/curate/run", dependencies=[Depends(require_admin)])
async def curate_run(limit: int = 5, deep: bool = False):
    """Run the nightly job now (a few wines), in the background; deep=1 runs only the second, harder pass."""
    from . import curate
    if curate._running["busy"]:
        return {"started": False, "busy": True}
    if deep:
        asyncio.create_task(curate.deep_only(OPTS["ai_task_entity"], max(1, min(limit, 50))))
    else:
        asyncio.create_task(curate.nightly(OPTS["ai_task_entity"], "", limit=max(1, min(limit, 200)), source="Run by hand"))
    return {"started": True}


@app.delete("/api/wines/{wine_id}", dependencies=[Depends(require_admin)])
def wine_delete(wine_id: int):
    with db.tx() as c:
        c.execute("DELETE FROM wines WHERE id=?", (wine_id,))
    hub.push_all({"type": "menu"})
    return {"ok": True}


class BottlesIn(BaseModel):
    wine_id: int
    shelf_id: Optional[int] = None
    count: int = Field(default=1, ge=1, le=120)


@app.post("/api/bottles")
def bottles_add(request: Request, body: BottlesIn):
    d = require_display_or_admin(request)
    _require_stock_role(d)
    if not db.row("SELECT 1 FROM wines WHERE id=?", (body.wine_id,)):
        raise HTTPException(404, "No such wine")
    if body.shelf_id and not db.row("SELECT 1 FROM shelves WHERE id=?", (body.shelf_id,)):
        raise HTTPException(404, "No such shelf")
    t = time.time()
    with db.tx() as c:
        for _ in range(body.count):
            c.execute("INSERT INTO bottles(wine_id, shelf_id, status, added_at) VALUES (?,?,?,?)",
                      (body.wine_id, body.shelf_id, "in", t))
    hub.push_all({"type": "menu"})
    levels.check()
    return _wine_summary(db.row("SELECT * FROM wines WHERE id=?", (body.wine_id,)))


class MoveIn(BaseModel):
    wine_id: int
    from_shelf: Optional[int] = None
    to_shelf: int
    count: int = Field(default=1, ge=1, le=120)


@app.post("/api/bottles/move")
def bottles_move(request: Request, body: MoveIn):
    d = require_display_or_admin(request)
    _require_stock_role(d)
    if not db.row("SELECT 1 FROM shelves WHERE id=?", (body.to_shelf,)):
        raise HTTPException(404, "No such shelf")
    cond = "shelf_id IS NULL" if body.from_shelf is None else "shelf_id=?"
    args = (body.wine_id,) if body.from_shelf is None else (body.wine_id, body.from_shelf)
    ids = [r["id"] for r in db.rows(
        f"SELECT id FROM bottles WHERE wine_id=? AND status='in' AND {cond} ORDER BY added_at LIMIT ?",
        (*args, body.count))]
    if len(ids) < body.count:
        raise HTTPException(409, f"Only {len(ids)} bottles there to move")
    with db.tx() as c:
        c.executemany("UPDATE bottles SET shelf_id=? WHERE id=?", [(body.to_shelf, i) for i in ids])
    levels.check()
    return _wine_summary(db.row("SELECT * FROM wines WHERE id=?", (body.wine_id,)))


class RemoveIn(BaseModel):
    wine_id: int
    shelf_id: Optional[int] = None
    count: int = Field(default=1, ge=1, le=120)
    status: str = "consumed"
    undo: bool = False      # taking back the last "add": the newest bottle goes, as if never added


@app.post("/api/bottles/remove")
def bottles_remove(request: Request, body: RemoveIn):
    d = require_display_or_admin(request)
    _require_stock_role(d)
    if body.status not in ("consumed", "removed"):
        raise HTTPException(400, "status must be consumed or removed")
    cond, args = "", (body.wine_id,)
    if body.shelf_id is not None:
        cond, args = " AND shelf_id=?", (body.wine_id, body.shelf_id)
    ids = [r["id"] for r in db.rows(
        f"SELECT id FROM bottles WHERE wine_id=? AND status='in'{cond} ORDER BY added_at LIMIT ?",
        (*args, body.count))]
    if body.undo:
        ids = [r["id"] for r in db.rows(
            f"SELECT id FROM bottles WHERE wine_id=? AND status='in' AND opened_at IS NULL{cond} ORDER BY added_at DESC, id DESC LIMIT ?",
            (*args, body.count))]
    if len(ids) < body.count:
        raise HTTPException(409, f"Only {len(ids)} bottles to take out")
    with db.tx() as c:
        if body.undo:
            c.executemany("DELETE FROM bottles WHERE id=?", [(i,) for i in ids])
        else:
            c.executemany("UPDATE bottles SET status=?, removed_at=? WHERE id=?",
                          [(body.status, time.time(), i) for i in ids])
    hub.push_all({"type": "menu"})
    levels.check()
    return _wine_summary(db.row("SELECT * FROM wines WHERE id=?", (body.wine_id,)))


class StockLoc(BaseModel):
    shelf_id: Optional[int] = None
    count: int = Field(ge=0, le=500)


class StockIn(BaseModel):
    locations: list[StockLoc]


@app.post("/api/wines/{wine_id}/stock")
def wine_stock_set(wine_id: int, body: StockIn, request: Request):
    """Set how many of an item are at each location, as counted. Bottles already in stock are moved
    where they can (an opened bottle keeps its level), new ones are added for the rest, and any left
    over are taken out as a correction ('removed', so they don't count as drunk)."""
    d = require_display_or_admin(request)
    _require_stock_role(d)
    if not db.row("SELECT 1 FROM wines WHERE id=?", (wine_id,)):
        raise HTTPException(404, "No such item")
    want: dict[Optional[int], int] = {}
    for loc in body.locations:
        if loc.shelf_id is not None and not db.row("SELECT 1 FROM shelves WHERE id=?", (loc.shelf_id,)):
            raise HTTPException(404, "No such shelf")
        want[loc.shelf_id] = want.get(loc.shelf_id, 0) + loc.count
    have: dict[Optional[int], list[int]] = {}
    # sealed bottles last in each list, newest last, so surplus comes off sealed-and-newest first
    for r in db.rows("SELECT id, shelf_id FROM bottles WHERE wine_id=? AND status='in' "
                     "ORDER BY (level_ml IS NULL), added_at, id", (wine_id,)):
        have.setdefault(r["shelf_id"], []).append(r["id"])
    spare: list[int] = []
    for shelf, ids in have.items():
        extra = len(ids) - want.get(shelf, 0)
        if extra > 0:
            spare += ids[len(ids) - extra:]
    t = time.time()
    moved = added = removed = 0
    with db.tx() as c:
        for shelf, n in want.items():
            short = n - len(have.get(shelf, []))
            while short > 0 and spare:
                c.execute("UPDATE bottles SET shelf_id=? WHERE id=?", (shelf, spare.pop()))
                short -= 1; moved += 1
            for _ in range(max(0, short)):
                c.execute("INSERT INTO bottles(wine_id, shelf_id, status, added_at) VALUES (?,?,?,?)",
                          (wine_id, shelf, "in", t))
                added += 1
        for i in spare:
            c.execute("UPDATE bottles SET status='removed', removed_at=? WHERE id=?", (t, i))
            removed += 1
    log.info("Stock count for item %s: %d moved, %d added, %d taken off", wine_id, moved, added, removed)
    hub.push_all({"type": "menu"})
    levels.check()
    out = _wine_summary(db.row("SELECT * FROM wines WHERE id=?", (wine_id,)))
    out["changes"] = {"moved": moved, "added": added, "removed": removed}
    return out


def _require_stock_role(d: Optional[dict]) -> None:
    """Displays may change stock only while in the bar service role; admins always may."""
    if d is None:
        return
    if effective_role(d) != "bar_service":
        raise HTTPException(403, "This screen can't change stock in its current role")


# --------------------------------------------------------------------------- label reading

@app.post("/api/label")
async def label_read(request: Request, image: UploadFile = File(...), barcode_value: str = Form(""),
                     category: str = Form("")):
    d = require_display_or_admin(request)
    _require_stock_role(d)
    data = await image.read()
    if len(data) > 12 * 1024 * 1024:
        raise HTTPException(413, "Photo too large")
    name = f"{uuid.uuid4().hex}.jpg"
    LABEL_DIR.mkdir(parents=True, exist_ok=True)
    (LABEL_DIR / name).write_bytes(data)
    media_id = f"media-source://media_source/local/cellar/labels/{name}"
    t0 = time.time()
    try:
        fields = await ha.read_label(media_id, OPTS["ai_task_entity"], barcode_value.strip(), category)
        if category in db.CATEGORIES:
            fields["category"] = category          # the person said what it is; trust that over the label
        log.info("Label read in %.1f s: %s %s %s", time.time() - t0, fields.get("producer"),
                 fields.get("name"), fields.get("vintage"))
    except Exception as e:  # noqa: BLE001
        log.warning("Label reading failed: %s", e)
        return {"label_image": name, "photo": name, "fields": {},
                "error": "Claude couldn't read this label. Fill it in by hand."}
    box = fields.pop("label_box", "")
    cropped = _crop_label(LABEL_DIR / name, box)
    return {"label_image": cropped or name, "photo": name, "fields": fields, "label_box": _box(box) or None}


def _box(box: str) -> Optional[list[float]]:
    """Claude's 'left, top, width, height' percentages, checked."""
    try:
        nums = [float(x) for x in str(box).replace("%", "").split(",")]
    except ValueError:
        return None
    if len(nums) != 4:
        return None
    left, top, width, height = nums
    if width < 5 or height < 5 or left < 0 or top < 0 or left + width > 100.5 or top + height > 100.5:
        return None
    return [left, top, width, height]


class CropIn(BaseModel):
    left: float
    top: float
    width: float
    height: float


@app.post("/api/labels/{name}/crop")
def label_crop(name: str, body: CropIn, request: Request):
    """Crop a label photo to the box the person dragged (percentages of the photo)."""
    import re
    d = require_display_or_admin(request)
    _require_stock_role(d)
    if not re.fullmatch(r"[0-9a-f]{32}\.jpg", name) or not (LABEL_DIR / name).exists():
        raise HTTPException(404, "Photo not found")
    box = f"{body.left},{body.top},{body.width},{body.height}"
    out = _crop_label(LABEL_DIR / name, box, pad=0, suffix="-crop-" + uuid.uuid4().hex[:6])
    if not out:
        raise HTTPException(400, "That crop is too small")
    return {"image": out}


@app.get("/api/labels/{name}/original")
def label_original(name: str, request: Request):
    """The full photo a picture was cropped from, if it's still here."""
    import re
    require_display_or_admin(request)
    m = re.fullmatch(r"([0-9a-f]{32})(?:-label|-crop-[0-9a-f]{6})?\.jpg", name)
    if not m or not (LABEL_DIR / (m.group(1) + ".jpg")).exists():
        return {"photo": None}
    return {"photo": m.group(1) + ".jpg"}


def _crop_label(path: Path, box: str, pad: float = 0.01, suffix: str = "-label") -> Optional[str]:
    """Cut the front label out of the photo using the box Claude gave (or the person dragged), tidy the contrast."""
    try:
        nums = _box(box)
        if not nums:
            return None
        left, top, width, height = nums
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            W, H = im.size
            x0 = max(0, (left / 100 - pad) * W)
            y0 = max(0, (top / 100 - pad) * H)
            x1 = min(W, ((left + width) / 100 + pad) * W)
            y1 = min(H, ((top + height) / 100 + pad) * H)
            if (x1 - x0) < 40 or (y1 - y0) < 40:
                return None
            out = ImageOps.autocontrast(im.crop((int(x0), int(y0), int(x1), int(y1))), cutoff=1)
            out.thumbnail((1200, 1200))
            name = path.stem + suffix + ".jpg"
            out.save(path.parent / name, "JPEG", quality=88)
            return name
    except Exception as e:  # noqa: BLE001
        log.info("No label crop (%s): %s", box, e)
        return None


BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                  "Version/17.0 Safari/605.1.15",
    "Accept-Language": "en-GB,en;q=0.9",
}


async def _page_image(page: str) -> str:
    """The product picture a web page advertises for link previews (og:image / twitter:image)."""
    import re
    from urllib.parse import urljoin
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True, headers=BROWSER_HEADERS) as client:
            r = await client.get(page)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return ""
        html_text = r.text[:400_000]
        for prop in ("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src"):
            m = re.search(r'<meta[^>]+(?:property|name)=["\']%s["\'][^>]*>' % re.escape(prop), html_text, re.I)
            if m:
                c = re.search(r'content=["\']([^"\']+)["\']', m.group(0), re.I)
                if c:
                    return urljoin(str(r.url), html.unescape(c.group(1)))
        m = re.search(r'"image"\s*:\s*"(https?://[^"]+)"', html_text)  # schema.org Product JSON-LD
        if m:
            return m.group(1).replace("\\/", "/")
    except Exception as e:  # noqa: BLE001
        log.info("Couldn't read %s for a picture: %s", page, e)
    return ""


class FieldsIn(BaseModel):
    producer: str = ""
    name: str = ""
    vintage: str = ""
    region: str = ""
    country: str = ""
    style: str = ""
    category: str = ""
    barcode: str = ""


@app.post("/api/enrich")
async def enrich(request: Request, body: FieldsIn):
    """Step 2 of reading a label: grapes, notes, food and drinking window, from Claude's knowledge."""
    _require_stock_role(require_display_or_admin(request))
    t0 = time.time()
    try:
        fields = await ha.enrich_wine(body.model_dump(), OPTS["ai_task_entity"])
    except Exception as e:  # noqa: BLE001
        log.warning("Enrich failed: %s", e)
        raise HTTPException(502, "Claude couldn't add the tasting notes this time.")
    log.info("Details added in %.1f s", time.time() - t0)
    return {"fields": fields}


class ClientLogIn(BaseModel):
    what: str = ""
    lines: list[str] = []


@app.post("/api/client-log")
def client_log(body: ClientLogIn, request: Request):
    """A screen reports what happened (e.g. trying its cameras), so problems on a device can be read here."""
    d = require_display_or_admin(request)
    who = d["name"] if d else "admin"
    for line in body.lines[:40]:
        log.info("[%s] %s: %s", who, body.what[:40], str(line)[:300])
    return {"ok": True}


@app.post("/api/web-images")
async def web_images(request: Request, body: FieldsIn):
    """Up to five pictures to choose from."""
    _require_stock_role(require_display_or_admin(request))
    return await web_pictures(body.model_dump())


@app.post("/api/web-image")
async def web_image(request: Request, body: FieldsIn):
    """Ask Claude (with web search) for a clean bottle shot, then fetch it and check it's really an image."""
    _require_stock_role(require_display_or_admin(request))
    return await web_picture(body.model_dump())


async def _off_name_candidates(producer: str, name: str, limit: int = 3) -> list[tuple[str, str, str]]:
    """Up to `limit` product photos from Open Food Facts for a brand and name."""
    if ha.MOCK:
        return []
    words = [_fold(w) for w in f"{producer} {name}".split() if len(_fold(w)) > 2]
    q = " ".join(dict.fromkeys((producer + " " + name).split())).strip()
    out: list = []
    if not q:
        return out
    try:
        async with httpx.AsyncClient(timeout=12, headers=OFF_UA) as client:
            r = await client.get("https://search.openfoodfacts.org/search", params={
                "q": q, "page_size": 20, "langs": "en", "fields": "code,product_name,brands,unique_scans_n"})
            hits = r.json().get("hits", []) if r.status_code == 200 else []
        hits.sort(key=lambda p: -(p.get("unique_scans_n") or 0))
        codes = [str(p["code"]) for p in hits if p.get("code") and
                 (not words or any(w in _fold(f"{p.get('brands', '')} {p.get('product_name', '')}") for w in words))]
        for code in codes[: limit * 2]:
            url, page = await _off_by_barcode(code)
            if url:
                out.append((url, page, "Open Food Facts"))
            if len(out) >= limit:
                break
    except Exception as e:  # noqa: BLE001
        log.info("Open Food Facts search failed: %s", e)
    return out


async def _commons_candidates(query: str, limit: int = 3) -> list[tuple[str, str, str]]:
    if ha.MOCK or not query.strip():
        return []
    want = {_fold(w) for w in query.split() if len(_fold(w)) > 3}
    out: list = []
    try:
        async with httpx.AsyncClient(timeout=12, headers={"User-Agent": APP_UA}) as client:
            r = await client.get("https://commons.wikimedia.org/w/api.php", params={
                "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
                "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": 15, "prop": "imageinfo",
                "iiprop": "url|mime|size", "iiurlwidth": 1200})
            pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        for p in pages:
            info = (p.get("imageinfo") or [{}])[0]
            if info.get("mime") not in ("image/jpeg", "image/png") or min(info.get("width", 0), info.get("height", 0)) < 300:
                continue
            title = {_fold(w) for w in p.get("title", "").replace("_", " ").replace(".", " ").split()}
            if want and not want & title:
                continue
            out.append((info.get("thumburl") or info.get("url", ""), info.get("descriptionurl", ""), "Wikimedia Commons"))
            if len(out) >= limit:
                break
    except Exception as e:  # noqa: BLE001
        log.info("Wikimedia Commons search failed for %r: %s", query, e)
    return out


async def web_pictures(fields: dict, limit: int = 5) -> dict:
    """Up to `limit` pictures from every source, saved, for the person to choose from.
    The open sources run while Claude searches, so the first options don't wait on it."""
    body = FieldsIn(**{k: str(v or "") for k, v in fields.items() if k in FieldsIn.model_fields})
    what = " ".join(x for x in (body.producer, body.name if body.name != body.producer else "") if x).strip()
    drink = body.category in ("cocktail", "slushy")

    async def claude() -> tuple[list, bool]:
        try:
            found = await ha.find_image(body.model_dump(exclude={"barcode"}), OPTS["ai_task_entity"])
        except Exception as e:  # noqa: BLE001
            log.warning("Image search failed: %s", e)
            return [], False
        if found.get("web_search_used", "").lower().startswith("no"):
            return [], True
        is_url = lambda u: u.startswith(("http://", "https://"))   # noqa: E731
        lines = lambda v: [x.strip(" <>\t") for x in str(v or "").replace(",", "\n").split("\n") if is_url(x.strip(" <>\t"))]  # noqa: E731
        images = lines(found.get("image_url")) + lines(found.get("more_images"))
        pages = lines(found.get("source_page")) + lines(found.get("more_pages"))
        out = [(u, pages[0] if pages else "", "the web") for u in images]
        for p in pages[:4]:
            u = await _page_image(p)
            if u:
                out.append((u, p, "the web"))
        return out, False

    async def opens() -> list:
        out: list = []
        if body.barcode.strip().isdigit():
            u, pg = await _off_by_barcode(body.barcode.strip())
            if u:
                out.append((u, pg, "Open Food Facts"))
        if not drink and (body.producer or body.category not in ("soft", "mixer")):
            out += await _off_name_candidates(body.producer, body.name, 3)
        if body.category in ("cocktail", "slushy", "soft", "mixer"):
            u, pg = await _wikipedia_picture(body.name or body.producer, body.category)
            if u:
                out.append((u, pg, "Wikipedia"))
        q = f"{what} cocktail" if drink else f"{what} bottle"
        out += await _commons_candidates(q, 3)
        return out

    (web, no_web), open_found = await asyncio.gather(claude(), opens())
    # Exact barcode match first, then the web, then the rest of the open sources.
    exact = [c for c in open_found[:1] if body.barcode.strip().isdigit() and c[2] == "Open Food Facts"]
    rest = [c for c in open_found if c not in exact]
    ordered, seen = [], set()
    for c in exact + web + rest:
        if c[0] and c[0] not in seen:
            seen.add(c[0]); ordered.append(c)
    options: list = []
    for i in range(0, len(ordered), 4):            # download a few at a time
        batch = ordered[i:i + 4]
        names = await asyncio.gather(*(_save_picture(u, pg) for u, pg, _ in batch))
        for (u, pg, src), name in zip(batch, names):
            if name and len(options) < limit:
                options.append({"image": name, "source": src, "page": pg or u})
        if len(options) >= limit:
            break
    log.info("Picture options for %s: %d (from %d candidates)", what, len(options), len(ordered))
    if not options:
        if no_web:
            raise HTTPException(501, "Claude in Home Assistant doesn't have web search turned on, and the open "
                                     "picture sources had nothing for this. Upload your own photo.")
        raise HTTPException(404, "No good picture of this turned up online. Try again, or upload your own.")
    return {"options": options}


async def web_picture(fields: dict) -> dict:
    """Find a picture online for these fields (a bottle, a cocktail, a slushy), save it, return its name."""
    body = FieldsIn(**{k: str(v or "") for k, v in fields.items() if k in FieldsIn.model_fields})
    # 1. The barcode on Open Food Facts: an exact match, a clean product photo, and quick.
    if body.barcode.strip().isdigit():
        url, page = await _off_by_barcode(body.barcode.strip())
        if url:
            name = await _save_picture(url, page)
            if name:
                return {"image": name, "source": "Open Food Facts"}
    # 2. Claude searches the web.
    try:
        found = await ha.find_image(body.model_dump(exclude={"barcode"}), OPTS["ai_task_entity"])
    except Exception as e:  # noqa: BLE001
        log.warning("Image search failed: %s", e)
        found = {}
    no_web = found.get("web_search_used", "").lower().startswith("no")
    if no_web:
        log.info("Claude has no web search; trying the open sources only")
        found = {}
    is_url = lambda u: u.startswith(("http://", "https://"))   # noqa: E731
    lines = lambda v: [x.strip(" <>\t") for x in str(v or "").replace(",", "\n").split("\n") if is_url(x.strip(" <>\t"))]  # noqa: E731
    images = lines(found.get("image_url")) + lines(found.get("more_images"))
    pages = lines(found.get("source_page")) + lines(found.get("more_pages"))
    log.info("Picture search for %s: %d image links, %d pages", body.name or body.producer, len(images), len(pages))
    tried: set = set()
    # Direct image links first (with the page they came from as the referrer), then each page's own picture.
    candidates = [(u, pages[0] if pages else "") for u in images]
    for p in pages:
        u = await _page_image(p)
        if u:
            candidates.append((u, p))
    for url, page in candidates:
        if url in tried:
            continue
        tried.add(url)
        name = await _save_picture(url, page)
        if name:
            return {"image": name, "source": page or url}
    # 3. Open Food Facts by name: most bottled and canned drinks are there, and its photos download.
    # (Not for a plain "Water" or "Tonic" with no brand: that would put someone's branded bottle on it.)
    if body.category not in ("cocktail", "slushy") and (body.producer or body.category not in ("soft", "mixer")):
        url, page = await _off_by_name(body.producer, body.name, body.category)
        if url:
            name = await _save_picture(url, page)
            if name:
                return {"image": name, "source": "Open Food Facts"}
    # 4. Wikipedia's photo of the drink: cocktails, slushies, and plain things like water, tonic or cola.
    if body.category in ("cocktail", "slushy", "soft", "mixer"):
        url, page = await _wikipedia_picture(body.name or body.producer, body.category)
        if url:
            name = await _save_picture(url, page)
            if name:
                return {"image": name, "source": page}
    # 5. Wikimedia Commons: a freely licensed photo of anything, e.g. "Water bottle", "Mojito".
    what = " ".join(x for x in (body.producer, body.name if body.name != body.producer else "") if x).strip()
    for q in ([f"{what} cocktail", what] if body.category in ("cocktail", "slushy")
              else [f"{what} bottle", f"{what} can", what] if body.category in ("beer", "cider", "soft", "mixer")
              else [f"{what} bottle", what]):
        url, page = await _commons_picture(q)
        if url:
            name = await _save_picture(url, page)
            if name:
                return {"image": name, "source": page}
    if no_web:
        raise HTTPException(501, "Claude in Home Assistant doesn't have web search turned on, and the open "
                                 "picture sources had nothing for this. Upload your own photo.")
    if candidates:
        raise HTTPException(404, "Claude found pictures, but the websites wouldn't let us download them. "
                                 "Try again for different ones, or upload your own.")
    raise HTTPException(404, "No good picture of this turned up online. Try again, or upload your own.")


# Wikimedia and Open Food Facts refuse requests whose User-Agent doesn't say who's asking and how to reach them.
APP_UA = "StaggerInnCellar/1.0 (+https://github.com/peterjamieson971/villa-fiori-cellar; home bar Home Assistant add-on)"
OFF_UA = {"User-Agent": APP_UA}


def _off_image(p: dict) -> str:
    """The best front picture Open Food Facts has for a product: full size where there is one."""
    u = p.get("image_front_url") or p.get("image_url") or ""
    return u.replace(".400.jpg", ".full.jpg") if u else ""


async def _off_by_barcode(code: str) -> tuple[str, str]:
    if ha.MOCK:
        return "", ""
    try:
        async with httpx.AsyncClient(timeout=10, headers=OFF_UA) as client:
            r = await client.get(f"https://world.openfoodfacts.org/api/v2/product/{code}.json",
                                 params={"fields": "product_name,brands,image_front_url,image_url"})
        j = r.json() if r.status_code == 200 else {}
        if j.get("status") == 1:
            u = _off_image(j.get("product") or {})
            log.info("Open Food Facts barcode %s: %s", code, u or "no picture")
            return u, f"https://world.openfoodfacts.org/product/{code}"
        log.info("Open Food Facts barcode %s: not found", code)
    except Exception as e:  # noqa: BLE001
        log.info("Open Food Facts barcode lookup failed: %s", e)
    return "", ""


async def _off_by_name(producer: str, name: str, category: str) -> tuple[str, str]:
    """Search Open Food Facts by brand and name; take the most-scanned match whose name shares a word."""
    if ha.MOCK:
        return "", ""
    words = [_fold(w) for w in f"{producer} {name}".split() if len(_fold(w)) > 2]
    q = " ".join(dict.fromkeys((producer + " " + name).split())).strip()
    if not q:
        return "", ""
    prods: list = []
    try:
        async with httpx.AsyncClient(timeout=12, headers=OFF_UA) as client:
            r = await client.get("https://search.openfoodfacts.org/search", params={
                "q": q, "page_size": 20, "langs": "en", "fields": "code,product_name,brands,unique_scans_n"})
            if r.status_code == 200:
                prods = r.json().get("hits", [])
            else:
                log.info("Open Food Facts search service: HTTP %s", r.status_code)
            prods.sort(key=lambda p: -(p.get("unique_scans_n") or 0))
            for p in prods:
                title = _fold(f"{p.get('brands', '')} {p.get('product_name', '')}")
                if words and not any(w in title for w in words):
                    continue
                code = str(p.get("code") or "")
                if not code:
                    continue
                url, page = await _off_by_barcode(code)
                if url:
                    log.info("Open Food Facts search %r: %s %s", q, p.get("brands"), p.get("product_name"))
                    return url, page
        log.info("Open Food Facts search %r: nothing with a picture (%d results)", q, len(prods))
    except Exception as e:  # noqa: BLE001
        log.info("Open Food Facts search failed: %s", e)
    return "", ""


async def _commons_picture(query: str) -> tuple[str, str]:
    """A freely licensed photo from Wikimedia Commons, e.g. "water bottle" or "glass of mojito"."""
    if ha.MOCK or not query.strip():
        return "", ""
    want = {_fold(w) for w in query.split() if len(_fold(w)) > 3}
    try:
        async with httpx.AsyncClient(timeout=12, headers={"User-Agent": APP_UA}) as client:
            r = await client.get("https://commons.wikimedia.org/w/api.php", params={
                "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
                "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": 12, "prop": "imageinfo",
                "iiprop": "url|mime|size", "iiurlwidth": 1200})
            pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        for p in pages:
            info = (p.get("imageinfo") or [{}])[0]
            if info.get("mime") not in ("image/jpeg", "image/png") or min(info.get("width", 0), info.get("height", 0)) < 300:
                continue
            title = {_fold(w) for w in p.get("title", "").replace("_", " ").replace(".", " ").split()}
            if want and not want & title:
                continue
            return info.get("thumburl") or info.get("url", ""), info.get("descriptionurl", "")
        log.info("Wikimedia Commons %r: nothing suitable (%d results)", query, len(pages))
    except Exception as e:  # noqa: BLE001
        log.info("Wikimedia Commons search failed for %r: %s", query, e)
    return "", ""


async def _save_picture(url: str, page: str = "") -> str:
    """Download a picture, check it's a real image of a decent size, and save it. Returns its name, or ''."""
    from urllib.parse import urlsplit
    origin = "{0.scheme}://{0.netloc}/".format(urlsplit(page or url))
    headers = {"Accept": "image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8", "Referer": page or origin}
    try:
        host = urlsplit(url).netloc
        ua = {"User-Agent": APP_UA} if host.endswith(("wikimedia.org", "wikipedia.org", "openfoodfacts.org")) else {}
        async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers={**BROWSER_HEADERS, **ua}) as client:
            r = await client.get(url, headers=headers)
            if r.status_code in (401, 403) and page:
                r = await client.get(url, headers={**headers, "Referer": origin})   # some sites only check the site
        ctype = r.headers.get("content-type", "")
        if r.status_code != 200 or not ctype.startswith("image/") or len(r.content) > 12 * 1024 * 1024:
            raise ValueError(f"{r.status_code} {ctype}")
        from PIL import Image
        import io
        with Image.open(io.BytesIO(r.content)) as im:
            im = im.convert("RGB")
            if min(im.size) < 150:
                raise ValueError(f"too small {im.size}")
            im.thumbnail((1200, 1200))
            name = f"{uuid.uuid4().hex}-web.jpg"
            im.save(LABEL_DIR / name, "JPEG", quality=88)
        log.info("Picture saved from %s", url)
        return name
    except Exception as e:  # noqa: BLE001
        log.info("Web image unusable %s: %s", url, e)
        return ""


def _fold(w: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", w.lower()) if c.isalnum())


async def _wikipedia_picture(name: str, kind: str = "cocktail") -> tuple[str, str]:
    """The lead photo of the Wikipedia article for a drink (Daiquiri, Piña colada…). Tries the name as given,
    then without words like Frozen or Slushy."""
    import re
    if ha.MOCK or not name:
        return "", ""
    plain = re.sub(r"\b(frozen|slushy|slushie|slush|house|our|the)\b", " ", name, flags=re.I)
    plain = re.sub(r"\s+", " ", plain).strip()
    tries = [name] + ([plain] if plain and plain.lower() != name.lower() else [])
    drink = kind in ("cocktail", "slushy")
    if not drink:
        tries = [f"Bottled {name}", name]     # "Bottled water" has a photo of bottles; "Water" has a raindrop
    if plain and drink:
        words = plain.split()
        if len(words) > 1:
            tries.append(words[-1])      # "Strawberry Daiquiri" → "Daiquiri"
    try:
        async with httpx.AsyncClient(timeout=10, headers={"User-Agent": APP_UA}) as client:
            for q in tries:
                r = await client.get("https://en.wikipedia.org/w/api.php", params={
                    "action": "query", "format": "json", "generator": "search", "gsrsearch": q + " cocktail OR drink" if drink else q,
                    "gsrlimit": 3, "prop": "pageimages", "piprop": "thumbnail|name", "pithumbsize": 1200})
                pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
                want = {_fold(w) for w in q.split() if len(w) > 3}
                for p in pages:
                    src = (p.get("thumbnail") or {}).get("source", "")
                    if not want & {_fold(w) for w in p["title"].split()}:
                        continue      # "List of IBA official cocktails" is not a picture of this drink
                    if src and ".svg" not in src.lower():
                        return src, "https://en.wikipedia.org/wiki/" + p["title"].replace(" ", "_")
    except Exception as e:  # noqa: BLE001
        log.info("Wikipedia picture lookup failed for %s: %s", name, e)
    return "", ""


@app.post("/api/pictures")
async def picture_upload(request: Request, image: UploadFile = File(...)):
    """Store a photo as an item's picture, without asking Claude to read it."""
    _require_stock_role(require_display_or_admin(request))
    data = await image.read()
    if len(data) > 12 * 1024 * 1024:
        raise HTTPException(413, "Photo too large")
    try:
        from PIL import Image
        import io
        Image.open(io.BytesIO(data)).verify()
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "That isn't a photo")
    name = f"{uuid.uuid4().hex}.jpg"
    LABEL_DIR.mkdir(parents=True, exist_ok=True)
    (LABEL_DIR / name).write_bytes(data)
    return {"image": name}


@app.get("/api/labels/{name}")
def label_image(name: str):
    p = LABEL_DIR / Path(name).name
    if not p.exists():
        raise HTTPException(404, "No such image")
    return FileResponse(p, media_type="image/jpeg")


# --------------------------------------------------------------------------- background

async def _fully_up(d: dict) -> bool:
    """Is this screen's Fully Kiosk still answering Home Assistant (battery reading not unavailable)?"""
    if d["kind"] != "fully" or not d["fully_device"]:
        return False
    try:
        ent = await ha.fully_entity(d["fully_device"], "battery", "sensor")
        st = await ha.state(ent) if ent else None
        return bool(st) and st.get("state") not in ("unavailable", "unknown", None)
    except Exception:  # noqa: BLE001
        return False


async def _offline_watch() -> None:
    """Tell Peter when a screen he asked to hear about (Displays → "Alert me if it goes offline") has been
    gone 10 minutes. Nothing in the first 10 minutes after the add-on starts: every screen looks gone then."""
    alerted: set[int] = set()
    started = time.time()
    while True:
        await asyncio.sleep(60)
        try:
            if time.time() - started < OFFLINE_ALERT_SECONDS + 60:
                continue
            for d in db.rows("SELECT * FROM displays WHERE claimed=1 AND phone=0 AND offline_alert=1"):
                gone = time.time() - (d["last_seen"] or 0)
                if gone > OFFLINE_ALERT_SECONDS and not hub.connected(d["key"]) and await _fully_up(d):
                    # A tablet with its screen off stops checking in, but Fully still answers Home
                    # Assistant: that's asleep, not offline.
                    alerted.discard(d["id"])
                    continue
                if gone > OFFLINE_ALERT_SECONDS and not hub.connected(d["key"]):
                    if d["id"] not in alerted:
                        alerted.add(d["id"])
                        await ha.notify(OPTS["notify_service"],
                                        f"{d['name']} has been offline for {int(gone // 60)} minutes.",
                                        "Screen offline")
                else:
                    alerted.discard(d["id"])
        except Exception as e:  # noqa: BLE001
            log.warning("Offline watch: %s", e)


# --------------------------------------------------------------------------- the bar

from . import bar  # noqa: E402

bar.register(app, require_display_or_admin=require_display_or_admin, require_admin=require_admin,
             require_stock_role=_require_stock_role, effective_role=effective_role, hub=hub, opts=OPTS,
             web_picture=web_picture, web_pictures=web_pictures)
from . import levels  # noqa: E402
levels.register(app, require_display_or_admin=require_display_or_admin, require_stock_role=_require_stock_role)
from . import stockcheck  # noqa: E402
stockcheck.register(app, require_display_or_admin=require_display_or_admin, require_stock_role=_require_stock_role, hub=hub)
phone.register(app, static_dir=STATIC, opts=OPTS, hub=hub)
from . import reports as _reports  # noqa: E402
_reports.register(app, require_display_or_admin=require_display_or_admin, opts=OPTS)
receipts.register(app, require_display_or_admin=require_display_or_admin, require_stock_role=_require_stock_role,
                  label_dir=LABEL_DIR, opts=OPTS, tier_for_price=tier_for_price, tiers=TIERS)
from . import sessions  # noqa: E402
sessions.register(app, require_display_or_admin=require_display_or_admin, effective_role=effective_role, hub=hub)
