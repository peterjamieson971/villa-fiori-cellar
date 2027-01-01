"""Bar sessions, the guest list, and what's open.

A session runs from opening the bar to closing it. Every order and every drink poured on the handheld
in between belongs to it. Closing the bar writes the session's journal (what was drunk, by whom, what
ran out) and a reorder list, keeps it, and sends Peter a short summary.

The guest list joins the phones on the Stagger Inn Wi-Fi that have the Guest Door app open (each has its
own session, and its live connection says it's there right now) with everyone who has had a drink this
session, ordered from the iPad or poured on the handheld.
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Optional

from fastapi import FastAPI, HTTPException, Request

from . import bar, db

log = logging.getLogger("cellar.sessions")

ONLINE_GRACE = 120          # a phone seen in the last 2 minutes still counts as here (iPhones pause in the pocket)
PHONE_RECENT = 12 * 3600    # phones from earlier today still listed, greyed out
OPEN_FLAGS = {              # days open before we suggest checking it
    "sparkling": 2, "white": 4, "rosé": 4, "rose": 4, "red": 4, "sweet": 14, "fortified": 28,
}
MIXER_FLAT_DAYS = 3

_hub = None


def _title(w: dict) -> str:
    n = w.get("name") if w.get("name") and w.get("name") != w.get("producer") else ""
    return " ".join(x for x in (w.get("producer"), n) if x) or "Unnamed"


def current() -> Optional[dict]:
    return db.row("SELECT * FROM bar_sessions WHERE closed_at IS NULL ORDER BY id DESC LIMIT 1")


def current_id() -> Optional[int]:
    s = current()
    return s["id"] if s else None


def on_bar_change(is_open: bool) -> Optional[dict]:
    """Called whenever the bar opens or closes. Returns the closed session's journal on closing."""
    now = time.time()
    s = current()
    if is_open:
        if not s:
            with db.tx() as c:
                c.execute("INSERT INTO bar_sessions(opened_at) VALUES (?)", (now,))
            log.info("Bar session started")
        return None
    if not s:
        return None
    j = journal(s["id"], closing_at=now)
    with db.tx() as c:
        c.execute("UPDATE bar_sessions SET closed_at=?, journal=? WHERE id=?", (now, json.dumps(j), s["id"]))
    t = j["totals"]
    if t["drinks"] and bar._alert_hook:
        buy = j["reorder"]
        msg = (f"Bar closed. {t['drinks']} drink{'s' if t['drinks'] != 1 else ''} for {t['guests']} "
               f"guest{'s' if t['guests'] != 1 else ''} over {_dur(j['session']['minutes'])}.")
        if buy:
            msg += " To buy: " + ", ".join(f"{b['title']}" + (f" × {b['qty']}" if b.get("qty") else "") for b in buy[:6]) \
                   + (f" and {len(buy) - 6} more" if len(buy) > 6 else "") + "."
        bar._alert_hook(msg)
    log.info("Bar session %s closed: %s drinks", s["id"], t["drinks"])
    return j


def _dur(minutes: float) -> str:
    m = int(round(minutes))
    if m < 60:
        return f"{m} min"
    return f"{m // 60} h {m % 60:02d} min" if m % 60 else f"{m // 60} h"


def via_of(o: dict, phone_ids: Optional[set] = None, names: Optional[dict] = None) -> str:
    """Where an order came from: the handheld (poured at the bar), a guest's phone, or a screen by name."""
    if o.get("source") == "bar":
        return "Handheld"
    if not o.get("display_id"):
        return "Kitchen"
    d = db.row("SELECT name, phone FROM displays WHERE id=?", (o["display_id"],))
    if not d:
        return "A screen"
    return "Phone" if d["phone"] else d["name"]


def _serve_label(l: dict) -> str:
    if l["kind"] == "tap":
        return "Glass" if l["serve"] == "glass" else ("Half" if l["serve"] == "half" else "Pint")
    if l["kind"] == "cocktail":
        return "Cocktail"
    s = (l["serve"] or "").split(" · ")
    return s[0].capitalize() if s and s[0] else "Bottle"


def _orders_in(sid: int) -> list[dict]:
    return db.rows("SELECT * FROM orders WHERE session_id=? AND status != 'cancelled' ORDER BY created_at", (sid,))


def journal(sid: int, closing_at: Optional[float] = None) -> dict:
    s = db.row("SELECT * FROM bar_sessions WHERE id=?", (sid,))
    if not s:
        raise HTTPException(404, "No such session")
    end = s["closed_at"] or closing_at or time.time()
    orders = _orders_in(sid)
    drinks: dict[tuple, dict] = {}
    guests: dict[str, dict] = {}
    handheld = 0
    for o in orders:
        via = via_of(o)
        who = (o["guest"] or "Guest").strip()
        g = guests.setdefault(who.lower(), {"name": who, "via": [], "drinks": 0, "lines": []})
        if via not in g["via"]:
            g["via"].append(via)
        for l in db.rows("SELECT * FROM order_lines WHERE order_id=? ORDER BY id", (o["id"],)):
            sv = _serve_label(l)
            k = (l["kind"], l["ref_id"], sv)
            d = drinks.setdefault(k, {"name": l["name"], "kind": l["kind"], "ref_id": l["ref_id"], "serve": sv, "qty": 0})
            d["qty"] += l["qty"]
            g["drinks"] += l["qty"]
            g["lines"].append({"name": l["name"], "serve": sv, "qty": l["qty"], "at": o["created_at"], "via": via})
            if via == "Handheld":
                handheld += l["qty"]
    # Bottles finished and opened during the session.
    finished = db.rows(
        "SELECT w.id, w.producer, w.name, w.category, COUNT(*) AS n FROM bottles b JOIN wines w ON w.id=b.wine_id "
        "WHERE b.status='consumed' AND b.check_id IS NULL AND b.removed_at BETWEEN ? AND ? AND w.category != 'keg' GROUP BY w.id ORDER BY n DESC",
        (s["opened_at"], end))
    opened = db.rows(
        "SELECT w.id, w.producer, w.name, w.category, COUNT(*) AS n FROM bottles b JOIN wines w ON w.id=b.wine_id "
        "WHERE b.opened_at BETWEEN ? AND ? GROUP BY w.id ORDER BY n DESC", (s["opened_at"], end))
    j = {
        "session": {"id": sid, "opened_at": s["opened_at"], "closed_at": s["closed_at"] or closing_at,
                    "open": not (s["closed_at"] or closing_at), "minutes": (end - s["opened_at"]) / 60},
        "totals": {"orders": sum(1 for o in orders if o["source"] != "bar"), "drinks": sum(d["qty"] for d in drinks.values()),
                   "guests": len(guests), "handheld": handheld},
        "drinks": sorted(drinks.values(), key=lambda d: (-d["qty"], d["name"])),
        "guests": sorted(guests.values(), key=lambda g: (-g["drinks"], g["name"].lower())),
        "finished": [{"title": _title(w), "category": w["category"], "qty": w["n"]} for w in finished],
        "opened": [{"title": _title(w), "category": w["category"], "qty": w["n"]} for w in opened],
        "reorder": reorder(sid, s["opened_at"], end),
    }
    return j


def kegs_to_buy() -> list[dict]:
    """The keg on draught, when it's low and there's no spare."""
    out = []
    spare = sum(k["n"] for k in bar.spare_kegs())
    for t in db.rows("SELECT * FROM taps WHERE kind='draught'"):
        left = t["keg_ml"] - t["poured_ml"]
        if t["item_id"] and left < 2000 and spare == 0:
            w = db.row("SELECT * FROM wines WHERE id=?", (t["item_id"],)) or {}
            out.append({"tap": t["id"], "wine_id": t["item_id"], "title": f"PerfectDraft keg ({_title(w)})",
                        "why": f"About {left / 1000:.1f} L left and no spare keg"})
    return out


def reorder(sid: int, start: float, end: float) -> list[dict]:
    """What to buy: locations below their minimum (from Levels), plus anything drunk tonight that's now
    run out completely (unless we've said we wouldn't buy it again), plus kegs if the PerfectDraft is low with none spare."""
    from . import levels, ratings
    out: dict[int, dict] = {}
    for b in levels.overview()["buys"]:
        e = out.setdefault(b["wine_id"], {"wine_id": b["wine_id"], "title": b["title"], "qty": 0, "why": "Below your level"})
        e["qty"] += b["qty"]
    used = db.rows(
        "SELECT DISTINCT w.id, w.producer, w.name, w.category FROM bottles b JOIN wines w ON w.id=b.wine_id "
        "WHERE b.removed_at BETWEEN ? AND ? AND b.status='consumed' AND b.check_id IS NULL AND w.category NOT IN ('keg')", (start, end))
    never = ratings.wont_buy()
    for w in used:
        if w["id"] in never:
            continue
        left = db.row("SELECT COUNT(*) AS n FROM bottles WHERE wine_id=? AND status='in' AND (level_ml IS NULL OR level_ml > 0)",
                      (w["id"],))["n"]
        if left == 0 and w["id"] not in out:
            out[w["id"]] = {"wine_id": w["id"], "title": _title(w), "qty": None, "why": "Ran out tonight"}
    for k in kegs_to_buy():
        out[-k["tap"]] = {"wine_id": k["wine_id"], "title": k["title"], "qty": 1, "why": k["why"]}
    return list(out.values())


def sessions_list(limit: int = 30) -> list[dict]:
    out = []
    for s in db.rows("SELECT * FROM bar_sessions ORDER BY id DESC LIMIT ?", (limit,)):
        if s["journal"]:
            j = json.loads(s["journal"])
            totals, buys = j["totals"], len(j["reorder"])
        else:
            j = journal(s["id"])
            totals, buys = j["totals"], len(j["reorder"])
        out.append({"id": s["id"], "opened_at": s["opened_at"], "closed_at": s["closed_at"], "totals": totals, "reorder": buys})
    return out


# --------------------------------------------------------------------------- guests

def _device(ua: str) -> str:
    ua = ua or ""
    if "iPhone" in ua:
        return "iPhone"
    if "iPad" in ua:
        return "iPad"
    m = re.search(r"Android [\d.]+; ([^;)]+)", ua)
    if m and m.group(1).strip() not in ("K", "wv"):
        return m.group(1).strip()
    if "Android" in ua:
        return "Android phone"
    if "Macintosh" in ua:
        return "Mac"
    return "Phone"


def guests() -> dict:
    """Who's here: phones with the Guest Door app (live or recent), and everyone who's had a drink this session."""
    s = current()
    now = time.time()
    since = s["opened_at"] if s else now - PHONE_RECENT
    orders = _orders_in(s["id"]) if s else []
    by_display: dict[int, list] = {}
    by_name: dict[str, list] = {}
    for o in orders:
        if o["display_id"] and o["source"] != "bar":
            d = db.row("SELECT phone FROM displays WHERE id=?", (o["display_id"],))
            if d and d["phone"]:
                by_display.setdefault(o["display_id"], []).append(o)
                continue
        by_name.setdefault((o["guest"] or "Guest").strip().lower(), []).append(o)

    def lines_of(os: list[dict]) -> list[dict]:
        out = []
        for o in os:
            via = via_of(o)
            for l in db.rows("SELECT * FROM order_lines WHERE order_id=? ORDER BY id", (o["id"],)):
                out.append({"name": l["name"], "serve": _serve_label(l), "qty": l["qty"], "at": o["created_at"],
                            "status": o["status"], "via": via, "order_id": o["id"]})
        return out

    out = []
    phones = db.rows("SELECT * FROM displays WHERE phone=1 AND COALESCE(last_seen, created_at) > ? ORDER BY last_seen DESC",
                     (min(since, now - PHONE_RECENT),))
    for d in phones:
        os = by_display.pop(d["id"], [])
        live = bool(_hub and _hub.connected(d["key"])) or (d["last_seen"] or 0) > now - ONLINE_GRACE
        name = d["name"] if d["name"] and d["name"] != "Phone" else ""
        if not name and os:
            name = os[-1]["guest"]
        ls = lines_of(os)
        out.append({"key": f"phone:{d['id']}", "name": name or "Someone", "named": bool(name), "kind": "phone",
                    "device": _device(d["user_agent"]), "ip": d["ip"] or "", "online": live,
                    "last_seen": d["last_seen"], "since": d["created_at"],
                    "drinks": sum(l["qty"] for l in ls), "waiting": sum(1 for o in os if o["status"] in ("new", "making", "ready")),
                    "lines": ls})
    for key, os in by_name.items():
        ls = lines_of(os)
        vias = sorted({l["via"] for l in ls})
        out.append({"key": "name:" + key, "name": os[-1]["guest"] or "Guest", "named": True, "kind": "bar",
                    "device": " and ".join(vias), "ip": "", "online": None, "last_seen": os[-1]["created_at"],
                    "since": os[0]["created_at"], "drinks": sum(l["qty"] for l in ls),
                    "waiting": sum(1 for o in os if o["status"] in ("new", "making", "ready")), "lines": ls})
    # Merge a phone guest and an at-the-bar guest with the same name (Sarah ordered on her phone and was poured one).
    merged: dict[str, dict] = {}
    for g in out:
        k = g["name"].strip().lower() if g["named"] else g["key"]
        if k in merged:
            m = merged[k]
            m["lines"] = sorted(m["lines"] + g["lines"], key=lambda l: l["at"])
            m["drinks"] += g["drinks"]
            m["waiting"] += g["waiting"]
            if g["kind"] == "phone":
                m.update({kk: g[kk] for kk in ("kind", "device", "ip", "online", "last_seen")})
        else:
            merged[k] = g
    res = sorted(merged.values(), key=lambda g: (not g["online"], -(g["last_seen"] or 0)))
    return {"session": {"open": bool(s), "id": s["id"] if s else None, "opened_at": s["opened_at"] if s else None},
            "guests": res, "online": sum(1 for g in res if g["online"]),
            "drinks": sum(g["drinks"] for g in res)}


# --------------------------------------------------------------------------- what's open

SERVE = {"wine": (bar.GLASS_ML, "glass"), "spirit": (bar.SINGLE_ML, "single"), "mixer": (bar.MIXER_ML, "pour")}


def open_now() -> dict:
    now = time.time()
    rows = db.rows(
        "SELECT b.id, b.level_ml, b.opened_at, b.last_poured_at, b.added_at, w.id AS wine_id, w.producer, w.name, "
        "w.category, w.colour, w.style, w.size_ml, w.wine_type, s.name AS shelf, d.name AS depot FROM bottles b "
        "JOIN wines w ON w.id=b.wine_id LEFT JOIN shelves s ON s.id=b.shelf_id LEFT JOIN depots d ON d.id=s.depot_id "
        "WHERE b.status='in' AND b.level_ml IS NOT NULL AND b.level_ml > 0 ORDER BY w.category, b.opened_at")
    bottles = []
    for r in rows:
        size = float(r["size_ml"] or db.DEFAULT_SIZE.get(r["category"], 750))
        left = float(r["level_ml"])
        unit, word = SERVE.get(r["category"], (0, ""))
        if r["category"] == "wine" and r["wine_type"]:
            from . import wine_types as wt
            unit = wt.glass_ml(r["wine_type"])
            word = "flute" if r["wine_type"] in ("champagne", "sparkling") else "glass"
        days = (now - r["opened_at"]) / 86400 if r["opened_at"] else None
        flag = ""
        if days is not None:
            if r["category"] == "wine":
                from . import wine_types as wt
                fizzy = r["wine_type"] in ("champagne", "sparkling") or (r["colour"] or "").lower() == "sparkling"
                lim = wt.TYPES[r["wine_type"]]["keeps"] if r["wine_type"] in wt.TYPES else OPEN_FLAGS.get((r["colour"] or "").lower(), 4)
                if days >= lim:
                    flag = "Probably lost its fizz" if fizzy else "Open a while: taste before pouring"
                elif days >= lim - 1:
                    flag = "Last good day: pour it first" if fizzy else "Drink it up: last good day"
            elif r["category"] == "mixer" and days >= MIXER_FLAT_DAYS and "water" in (r["style"] or "").lower() + (r["name"] or "").lower():
                flag = "Might be flat"
        if left / size < 0.15 and not flag:
            flag = "Nearly empty"
        bottles.append({"bottle_id": r["id"], "wine_id": r["wine_id"], "title": _title(r), "category": r["category"],
                        "colour": r["colour"], "style": r["style"], "size_ml": size, "left_ml": round(left),
                        "pct": max(0, min(100, round(100 * left / size))), "opened_at": r["opened_at"],
                        "last_poured_at": r["last_poured_at"], "days_open": round(days, 1) if days is not None else None,
                        "servings_left": int(left // unit) if unit else None, "serving": word,
                        "where": f"{r['depot']} · {r['shelf']}" if r["depot"] else "", "flag": flag})
    machines = []
    for t in db.rows("SELECT * FROM taps ORDER BY id"):
        o = bar.tap_out(t)
        if not o["item"]:
            machines.append({"id": t["id"], "name": t["name"], "kind": o["kind"], "title": "", "empty": True})
            continue
        days = (now - t["changed_at"]) / 86400 if t["changed_at"] else None
        flag = ""
        if o["kind"] == "draught" and days is not None and days > 28:
            flag = "Keg on over 4 weeks: PerfectDraft says drink within 30 days"
        if o["kind"] == "slushy" and days is not None and days > 2:
            flag = "Batch is a few days old"
        machines.append({"id": t["id"], "name": t["name"], "kind": o["kind"], "title": tap_title_safe(t), "empty": False,
                         "left_ml": o["left_ml"], "size_ml": t["keg_ml"], "pct": max(0, min(100, round(100 * o["left_ml"] / t["keg_ml"]))),
                         "since": t["changed_at"], "days_on": round(days, 1) if days is not None else None,
                         "servings_left": o["left_glasses"] if o["kind"] == "slushy" else int(o["left_ml"] // bar.PINT_ML),
                         "serving": "glass" if o["kind"] == "slushy" else "pint", "flag": flag})
    return {"bottles": bottles, "machines": machines,
            "summary": {"open": len(bottles), "flags": sum(1 for b in bottles if b["flag"]) + sum(1 for m in machines if m.get("flag")),
                        "wine": sum(1 for b in bottles if b["category"] == "wine"),
                        "spirit": sum(1 for b in bottles if b["category"] == "spirit"),
                        "mixer": sum(1 for b in bottles if b["category"] == "mixer")}}


def tap_title_safe(t: dict) -> str:
    try:
        return bar.tap_title(t)
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- routes

def register(app: FastAPI, *, require_display_or_admin, effective_role, hub) -> None:
    global _hub
    _hub = hub

    def staff(request: Request) -> None:
        d = require_display_or_admin(request)
        if d is not None and effective_role(d) != "bar_service":
            raise HTTPException(403, "Only the bar's own screens see this")

    @app.get("/api/guests")
    def guests_route(request: Request):
        staff(request)
        return guests()

    @app.get("/api/sessions")
    def sessions_route(request: Request):
        staff(request)
        s = current()
        return {"current": journal(s["id"]) if s else None, "sessions": sessions_list()}

    @app.get("/api/sessions/{sid}")
    def session_route(request: Request, sid: int):
        staff(request)
        s = db.row("SELECT * FROM bar_sessions WHERE id=?", (sid,))
        if not s:
            raise HTTPException(404, "No such session")
        return json.loads(s["journal"]) if s["journal"] else journal(sid)

    @app.get("/api/levels/open")
    def open_route(request: Request):
        require_display_or_admin(request)
        return open_now()
