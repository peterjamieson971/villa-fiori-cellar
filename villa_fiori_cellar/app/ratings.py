"""What we thought of a wine, and what to buy next.

Each wine has our own rating out of five and a "would buy again" answer. The buy list is worked out, not typed:
what we'd buy again and have run out of, what's below its level, a PerfectDraft keg when one's needed, and anything
added by hand, grouped by the shop it came from. The shop is the one on the latest receipt, or one set by hand;
failing both, the shop Tom Gilbey names is offered as a hint.

A tick ("got it") or a cross ("leave it off") lasts until a bottle of it next goes into stock.
"""
from __future__ import annotations

import time
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, levels, receipts, sessions

RECENT_DAYS = 60
SHOPS = ["Aldi", "Asda", "Co-op", "Costco", "Lidl", "Majestic", "Morrisons", "M&S", "Sainsbury's", "Tesco", "Waitrose"]
_ITEM = ("w.id, w.producer, w.name, w.vintage, w.category, w.wine_type, w.colour, w.region, w.label_image, w.price, w.tom_verdict, w.tom_url, "
         "o.stars, o.again, o.shop AS own_shop, o.shop_at, "
         "(SELECT COUNT(*) FROM bottles b WHERE b.wine_id=w.id AND b.status='in') AS in_stock, "
         "(SELECT COUNT(*) FROM bottles b WHERE b.wine_id=w.id AND b.status='in' AND b.level_ml IS NULL) AS sealed")


def _title(w: dict) -> str:
    return " ".join(x for x in (w["producer"], w["name"] if w["name"] != w["producer"] else "", w["vintage"]) if x) or "Unnamed"


def _yes(v) -> Optional[bool]:
    return None if v is None else bool(v)


def opinion(wine_id: int) -> dict:
    o = db.row("SELECT stars, again FROM opinions WHERE wine_id=?", (wine_id,)) or {"stars": None, "again": None}
    return {"our_stars": o["stars"], "our_again": _yes(o["again"])}


def wont_buy() -> set[int]:
    return {r["wine_id"] for r in db.rows("SELECT wine_id FROM opinions WHERE again=0")}


def recently_opened(days: int = RECENT_DAYS) -> list[dict]:
    """Wines opened or finished lately, newest first, one line each. Plenty are only ever marked finished, so a
    bottle with no opening time counts from when it was finished. Corrections don't count."""
    since = time.time() - days * 86400
    seen: dict[int, dict] = {}
    for b in db.rows("SELECT b.wine_id, b.status, b.opened_at, b.removed_at, COALESCE(b.opened_at, b.removed_at) AS at FROM bottles b "
                     "JOIN wines w ON w.id=b.wine_id WHERE w.category='wine' AND COALESCE(b.opened_at, b.removed_at) > ? "
                     "AND (b.status='consumed' OR (b.status='in' AND b.opened_at IS NOT NULL AND b.level_ml IS NOT NULL)) ORDER BY at DESC", (since,)):
        s = seen.setdefault(b["wine_id"], {"at": b["at"], "state": "finished", "times": 0, "opened": b["opened_at"] is not None})
        s["times"] += 1
        if b["status"] == "in":
            s["state"] = "open"
    if not seen:
        return []
    rows = {w["id"]: w for w in db.rows(f"SELECT {_ITEM} FROM wines w LEFT JOIN opinions o ON o.wine_id=w.id "
                                        f"WHERE w.id IN ({','.join('?' * len(seen))})", tuple(seen))}
    return [{"id": i, "title": _title(rows[i]), "again": _yes(rows[i]["again"]), **s,
             **{k: rows[i][k] for k in ("producer", "name", "vintage", "category", "wine_type", "colour", "region", "label_image", "tom_verdict", "stars", "in_stock")}}
            for i, s in seen.items() if i in rows]


def _source(w: dict) -> dict:
    """Where it came from: the latest receipt, or the shop we set if that's newer; else Tom's shop, as a hint."""
    r = receipts.last_bought(w["id"])
    out = {"shop": "", "from": "", "price": (r and r["unit_price"]) or w["price"], "bought_on": r["bought_on"] if r else "", "hint": ""}
    if r and r["retailer"]:
        out.update({"shop": r["retailer"], "from": "receipt"})
    if w["own_shop"] and (not out["shop"] or (w["shop_at"] or 0) > r["created_at"]):
        out.update({"shop": w["own_shop"], "from": "you"})
    if not out["shop"] and w["tom_url"]:
        t = db.row("SELECT shop FROM tom_wines WHERE url=?", (w["tom_url"],))
        out["hint"] = t["shop"] if t and t["shop"] != "Specialist" else ""
    return out


def _marks() -> list[dict]:
    """The ticks, crosses and hand-added items still standing: a bottle going into stock since ends them."""
    return db.rows("SELECT * FROM buy_marks m WHERE NOT EXISTS (SELECT 1 FROM bottles b WHERE b.wine_id=m.wine_id AND b.added_at > m.at)")


def buy_list() -> dict:
    rows = {w["id"]: w for w in db.rows(f"SELECT {_ITEM} FROM wines w LEFT JOIN opinions o ON o.wine_id=w.id WHERE w.untracked=0")}
    marks = {m["wine_id"]: m for m in _marks()}
    want: dict[int, dict] = {}
    for b in levels.overview()["buys"]:
        e = want.setdefault(b["wine_id"], {"qty": 0, "why": "Below its level"})
        e["qty"] += b["qty"]
    for k in sessions.kegs_to_buy():
        want.setdefault(k["wine_id"], {"qty": 1, "why": k["why"]})
    for i, w in rows.items():
        if w["again"] == 1 and w["sealed"] == 0 and w["category"] != "keg":
            want.setdefault(i, {"qty": 1, "why": "Would buy again · " + ("the last one's open" if w["in_stock"] else "none left")})
    for i, m in marks.items():
        if m["by_hand"] and i in rows:
            want.setdefault(i, {"qty": 1, "why": "Added by you"})
    groups: dict[str, list] = {}
    got = []
    for i, e in want.items():
        w, m = rows.get(i), marks.get(i)
        if not w or (m and m["state"] == "off"):
            continue
        it = {"id": i, "title": _title(w), "category": w["category"], "label_image": w["label_image"], "colour": w["colour"], "stars": w["stars"],
              "again": _yes(w["again"]), "tom_verdict": w["tom_verdict"], "in_stock": w["in_stock"], "why": e["why"], "qty": (m and m["qty"]) or e["qty"], **_source(w)}
        if m and m["state"] == "got":
            got.append(it)
        else:
            groups.setdefault(it["shop"], []).append(it)
    for g in groups.values():
        g.sort(key=lambda x: x["title"].lower())
    # Run out, and we've not said whether we'd have it again.
    drunk = {r["wine_id"]: r["at"] for r in db.rows("SELECT wine_id, MAX(removed_at) AS at FROM bottles WHERE status='consumed' GROUP BY wine_id")}
    ask = [{"id": i, "title": _title(w), "category": w["category"], "label_image": w["label_image"], "colour": w["colour"], "stars": w["stars"],
            "tom_verdict": w["tom_verdict"], "at": drunk[i], **_source(w)}
           for i, w in rows.items() if w["category"] == "wine" and w["in_stock"] == 0 and w["again"] is None and i in drunk and i not in want]
    ask.sort(key=lambda x: -(x["at"] or 0))
    known = {r["s"] for r in db.rows("SELECT retailer AS s FROM receipts UNION SELECT shop FROM opinions") if r["s"]}
    return {"groups": [{"shop": s, "items": groups[s]} for s in sorted(groups, key=lambda s: (s == "", s.lower()))], "got": got, "ask": ask,
            "count": sum(len(g) for g in groups.values()), "shops": sorted(known | set(SHOPS), key=str.lower)}


class RateIn(BaseModel):
    wine_id: int
    stars: Optional[int] = Field(default=None, ge=0, le=5)     # 0 clears them
    again: Optional[bool] = None


class ShopIn(BaseModel):
    wine_id: int
    shop: str = Field(default="", max_length=60)


class MarkIn(BaseModel):
    wine_id: int
    state: str = ""          # got, off, add, want (only the number changes), or "" to undo got or off
    qty: Optional[int] = Field(default=None, ge=1, le=99)


def register(app: FastAPI, *, require_display_or_admin, require_stock_role) -> None:

    def may(request: Request) -> None:
        require_stock_role(require_display_or_admin(request))

    def known(wine_id: int) -> None:
        if not db.row("SELECT 1 FROM wines WHERE id=?", (wine_id,)):
            raise HTTPException(404, "No such wine")

    @app.get("/api/rate")
    def rate_list(request: Request):
        may(request)
        return {"wines": recently_opened(), "days": RECENT_DAYS}

    @app.post("/api/rate")
    def rate(request: Request, body: RateIn):
        """Set the stars, the buy-again answer, or both: only what's sent changes."""
        may(request)
        known(body.wine_id)
        with db.tx() as c:
            c.execute("INSERT OR IGNORE INTO opinions(wine_id) VALUES (?)", (body.wine_id,))
            if "stars" in body.model_fields_set:
                c.execute("UPDATE opinions SET stars=?, at=? WHERE wine_id=?", (body.stars or None, time.time(), body.wine_id))
            if "again" in body.model_fields_set:
                c.execute("UPDATE opinions SET again=?, at=? WHERE wine_id=?", (None if body.again is None else int(body.again), time.time(), body.wine_id))
        o = opinion(body.wine_id)
        return {"stars": o["our_stars"], "again": o["our_again"]}

    @app.get("/api/buy")
    def buy(request: Request):
        may(request)
        return buy_list()

    @app.post("/api/buy/shop")
    def buy_shop(request: Request, body: ShopIn):
        may(request)
        known(body.wine_id)
        with db.tx() as c:
            c.execute("INSERT OR IGNORE INTO opinions(wine_id) VALUES (?)", (body.wine_id,))
            c.execute("UPDATE opinions SET shop=?, shop_at=? WHERE wine_id=?", (" ".join(body.shop.split()), time.time(), body.wine_id))
        return buy_list()

    @app.post("/api/buy/mark")
    def buy_mark(request: Request, body: MarkIn):
        may(request)
        known(body.wine_id)
        if body.state not in ("got", "off", "add", "want", ""):
            raise HTTPException(400, "Mark it got, off, add or want")
        with db.tx() as c:
            old = next((m for m in _marks() if m["wine_id"] == body.wine_id), {"state": "", "by_hand": 0, "qty": None})
            state = {"add": "", "want": old["state"]}.get(body.state, body.state)
            by_hand = 1 if body.state == "add" else 0 if body.state == "off" else old["by_hand"]
            qty = None if body.state == "off" else body.qty or old["qty"]
            c.execute("INSERT OR REPLACE INTO buy_marks(wine_id, state, by_hand, qty, at) VALUES (?,?,?,?,?)",
                      (body.wine_id, state, by_hand, qty, time.time()))
        return buy_list()
