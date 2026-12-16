"""Guests ordering from their own phones on the Stagger Inn Wi-Fi.

Each phone gets its own session (a display row marked phone=1, role bar_guest), so "Your orders" and the
Ready tracker work on that phone. The guest door (port 8766) only serves what a guest needs; see GUEST_PATHS.
"""
from __future__ import annotations

import io
import time
from collections import defaultdict, deque

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, Response

from . import db

GUEST_PORT = 8766
PHONE_TTL = 24 * 3600            # phone sessions are forgotten after a day
HELLO_PER_IP_PER_HOUR = 6        # new sessions per phone address
ORDERS_MIN_GAP = 15              # seconds between orders from one phone
ORDERS_PER_HOUR = 12

# What the guest door answers. Anything else is 404 there.
GUEST_EXACT = {
    ("GET", "/"), ("GET", "/favicon.ico"),
    ("GET", "/static/app.js"), ("GET", "/static/menu.js"), ("GET", "/static/menu.css"), ("GET", "/static/style.css"),
    ("GET", "/static/phone.js"), ("GET", "/static/bar.jpg"), ("GET", "/static/bar-blur.jpg"),
    ("POST", "/api/phone/name"),
    ("POST", "/api/phone/hello"), ("GET", "/api/menu"), ("POST", "/api/orders"), ("GET", "/api/orders/mine"),
    ("GET", "/api/displays/me/events"), ("GET", "/api/admin/status"),
}
GUEST_PREFIX = (("GET", "/api/labels/"),)

_hellos: dict[str, deque] = defaultdict(deque)
_orders: dict[int, deque] = defaultdict(deque)


def on_guest_door(scope: dict) -> bool:
    server = scope.get("server") or (None, None)
    return server[1] == GUEST_PORT


def guest_allowed(method: str, path: str) -> bool:
    if (method, path) in GUEST_EXACT:
        return True
    return any(method == m and path.startswith(p) for m, p in GUEST_PREFIX)


def check_order_rate(display: dict) -> None:
    """Called when a phone places an order: stop accidental double sends and floods."""
    if not display or not display.get("phone"):
        return
    q = _orders[display["id"]]
    now = time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if q and now - q[-1] < ORDERS_MIN_GAP:
        raise HTTPException(429, "One moment. Your last order has only just gone to the bar.")
    if len(q) >= ORDERS_PER_HOUR:
        raise HTTPException(429, "That's a lot of orders! Please ask at the bar.")
    q.append(now)


def qr_svg(text: str) -> bytes:
    import segno
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=8, border=2, dark="#1d1d1f", light="#ffffff")
    return buf.getvalue()


def wifi_qr_text(ssid: str, password: str) -> str:
    esc = lambda s: "".join("\\" + ch if ch in '\\;,:"' else ch for ch in s)   # noqa: E731
    return f"WIFI:T:WPA;S:{esc(ssid)};P:{esc(password)};;"


class NameIn(BaseModel):
    name: str = Field(default="", max_length=30)


def register(app: FastAPI, *, static_dir, opts, hub) -> None:

    @app.post("/api/phone/name")
    def set_name(request: Request, body: NameIn):
        """The guest says what to call them; kept against this phone so the bar sees who's who."""
        key = request.headers.get("x-display-key") or ""
        d = db.row("SELECT id FROM displays WHERE key=? AND phone=1", (key,)) if key else None
        if not d:
            raise HTTPException(401, "Open the menu again")
        name = " ".join(body.name.split())[:30]
        with db.tx() as c:
            c.execute("UPDATE displays SET name=? WHERE id=?", (name or "Phone", d["id"]))
        return {"name": name}

    @app.post("/api/phone/hello")
    def hello(request: Request):
        """A phone opens the menu: give it (or remind it of) its own session key."""
        key = request.headers.get("x-display-key") or ""
        if key:
            d = db.row("SELECT * FROM displays WHERE key=? AND phone=1", (key,))
            if d:
                with db.tx() as c:
                    c.execute("UPDATE displays SET last_seen=?, ip=? WHERE id=?",
                              (time.time(), request.client.host if request.client else "", d["id"]))
                return {"key": key, "name": "" if d["name"] == "Phone" else d["name"]}
        ip = request.client.host if request.client else "?"
        q = _hellos[ip]
        now = time.time()
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= HELLO_PER_IP_PER_HOUR:
            raise HTTPException(429, "Too many new sessions from this phone. Please ask at the bar.")
        q.append(now)
        key = db.new_token()
        with db.tx() as c:
            c.execute("DELETE FROM displays WHERE phone=1 AND COALESCE(last_seen, created_at) < ?", (now - PHONE_TTL,))
            c.execute("INSERT INTO displays(key, pair_code, name, kind, role, home_role, claimed, last_seen, user_agent, "
                      "created_at, phone, ip) VALUES (?,?,?,?,?,?,?,?,?,?,1,?)",
                      (key, "", "Phone", "browser", "bar_guest", "bar_guest", 1, now,
                       (request.headers.get("user-agent") or "")[:200], now, ip))
        return {"key": key, "name": ""}

    @app.get("/api/qr/wifi.svg")
    def qr_wifi():
        if not opts.get("guest_wifi_password"):
            raise HTTPException(404, "Set the guest Wi-Fi password in the add-on options")
        return Response(qr_svg(wifi_qr_text(opts["guest_ssid"], opts["guest_wifi_password"])), media_type="image/svg+xml")

    @app.get("/api/qr/menu.svg")
    def qr_menu():
        return Response(qr_svg(opts["guest_menu_url"]), media_type="image/svg+xml")

    @app.get("/api/guest-wifi")
    def guest_wifi_info():
        return {"ssid": opts["guest_ssid"], "has_password": bool(opts.get("guest_wifi_password")),
                "menu_url": opts["guest_menu_url"], "menu_name": opts.get("guest_menu_name", "")}

    @app.get("/card")
    def card():
        return FileResponse(static_dir / "card.html", headers={"Cache-Control": "no-cache"})
