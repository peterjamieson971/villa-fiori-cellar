"""Stock levels per location: a minimum and a target for an item in a depot, a restock list, and an alert
when a location drops below its minimum.

A bottle counts towards its depot while it's in stock and not empty. Opened bottles count too: an opened
bottle of tonic in the bar fridge is still tonic in the bar fridge.
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import bar, db

log = logging.getLogger("cellar.levels")


def counts() -> dict[tuple[int, int], int]:
    """(item id, depot id) → bottles there now."""
    rows = db.rows(
        "SELECT b.wine_id, s.depot_id, COUNT(*) AS n FROM bottles b JOIN shelves s ON s.id=b.shelf_id "
        "WHERE b.status='in' AND (b.level_ml IS NULL OR b.level_ml > 0) GROUP BY b.wine_id, s.depot_id")
    return {(r["wine_id"], r["depot_id"]): r["n"] for r in rows}


def _title(w: dict) -> str:
    n = w["name"] if w["name"] and w["name"] != w["producer"] else ""
    return " ".join(x for x in (w["producer"], n) if x) or "Unnamed"


def check() -> None:
    """After any stock change: alert once when a location falls below its minimum; re-arm when it's back."""
    have = counts()
    low = []
    with db.tx() as c:
        for p in db.rows("SELECT p.*, w.producer, w.name, w.category, d.name AS depot FROM pars p "
                         "JOIN wines w ON w.id=p.wine_id JOIN depots d ON d.id=p.depot_id"):
            n = have.get((p["wine_id"], p["depot_id"]), 0)
            if n < p["min_qty"] and not p["alerted"]:
                c.execute("UPDATE pars SET alerted=1 WHERE wine_id=? AND depot_id=?", (p["wine_id"], p["depot_id"]))
                low.append((p, n))
            elif n >= p["min_qty"] and p["alerted"]:
                c.execute("UPDATE pars SET alerted=0 WHERE wine_id=? AND depot_id=?", (p["wine_id"], p["depot_id"]))
    if low and db.get_setting("level_alerts", "1") == "1":
        lines = [f"{p['depot']}: {_title(p)} down to {n} (keep at least {p['min_qty']})" for p, n in low]
        msg = "Running low. " + "; ".join(lines) + "."
        log.info(msg)
        if bar._alert_hook:
            bar._alert_hook(msg)


def overview() -> dict:
    have = counts()
    depots = db.rows("SELECT * FROM depots ORDER BY serve_first DESC, sort, name")
    pars = {(p["wine_id"], p["depot_id"]): p for p in db.rows("SELECT * FROM pars")}
    item_ids = {k[0] for k in have} | {k[0] for k in pars}
    items = {w["id"]: w for w in db.rows(
        f"SELECT id, producer, name, category, style, size_ml FROM wines WHERE id IN ({','.join('?' * len(item_ids)) or 'NULL'})",
        tuple(item_ids))}

    def status(n: int, p: Optional[dict]) -> str:
        if not p:
            return "none"
        if n == 0 and p["min_qty"] > 0:
            return "empty"
        if n < p["min_qty"]:
            return "low"
        return "ok"

    out = []
    for d in depots:
        rows = []
        for wid in sorted(item_ids, key=lambda i: (items[i]["category"], _title(items[i]).lower())):
            n = have.get((wid, d["id"]), 0)
            p = pars.get((wid, d["id"]))
            if not n and not p:
                continue
            w = items[wid]
            rows.append({"wine_id": wid, "title": _title(w), "category": w["category"], "style": w["style"],
                         "count": n, "min": p["min_qty"] if p else None, "target": p["target_qty"] if p else None,
                         "status": status(n, p)})
        out.append({"id": d["id"], "name": d["name"], "kind": d["kind"], "serve_first": bool(d["serve_first"]),
                    "items": rows, "low": sum(1 for r in rows if r["status"] in ("low", "empty"))})

    # Restock: bring each low location back up to its target, from other depots' spare stock first.
    spare = {}
    for (wid, did), n in have.items():
        p = pars.get((wid, did))
        spare[(wid, did)] = max(0, n - (p["min_qty"] if p else 0))
    names = {d["id"]: d["name"] for d in depots}
    moves, buys = [], []
    for (wid, did), p in sorted(pars.items(), key=lambda kv: (names.get(kv[0][1], ""), _title(items[kv[0][0]]))):
        n = have.get((wid, did), 0)
        if n >= p["min_qty"]:
            continue
        need = max(p["target_qty"], p["min_qty"]) - n
        for (w2, d2), s in sorted(spare.items(), key=lambda kv: -kv[1]):
            if w2 != wid or d2 == did or s <= 0 or need <= 0:
                continue
            take = min(s, need)
            spare[(w2, d2)] -= take
            need -= take
            moves.append({"wine_id": wid, "title": _title(items[wid]), "qty": take,
                          "from_depot": d2, "from": names.get(d2, "?"), "to_depot": did, "to": names.get(did, "?")})
        if need > 0:
            buys.append({"wine_id": wid, "title": _title(items[wid]), "qty": need, "for": names.get(did, "?")})
    return {"depots": out, "moves": moves, "buys": buys,
            "alerts": db.get_setting("level_alerts", "1") == "1"}


class MoveIn(BaseModel):
    wine_id: int
    from_depot: int
    to_depot: int
    qty: int = Field(ge=1, le=999)


class LevelOneIn(BaseModel):
    level_ml: float = Field(ge=0)


class RestoreIn(BaseModel):
    level_ml: float = Field(gt=0)


def finished(days: int = 7) -> list[dict]:
    """Bottles that came off stock as finished in the last few days (newest first), so a mistake can be put right."""
    import time
    since = time.time() - days * 86400
    rows = db.rows(
        "SELECT b.id AS bottle_id, b.removed_at, b.opened_at, w.id AS wine_id, w.producer, w.name, w.category, w.colour, "
        "w.size_ml, s.name AS shelf, d.name AS depot, "
        "(SELECT COUNT(*) FROM bottles b2 WHERE b2.wine_id=w.id AND b2.status='in' AND (b2.level_ml IS NULL OR b2.level_ml > 0)) AS left_in_stock "
        "FROM bottles b JOIN wines w ON w.id=b.wine_id LEFT JOIN shelves s ON s.id=b.shelf_id LEFT JOIN depots d ON d.id=s.depot_id "
        "WHERE b.status='consumed' AND b.removed_at > ? AND b.level_ml IS NOT NULL AND w.category != 'keg' "
        "ORDER BY b.removed_at DESC LIMIT 60", (since,))
    for r in rows:
        r["title"] = _title(r)
        r["size_ml"] = float(r["size_ml"] or db.DEFAULT_SIZE.get(r["category"], 750))
        r["where"] = f"{r['depot']} · {r['shelf']}" if r["depot"] else ""
        r["run_out"] = r["left_in_stock"] == 0
    return rows


class ParIn(BaseModel):
    wine_id: int
    depot_id: int
    min_qty: int = Field(ge=0, le=999)
    target_qty: int = Field(ge=0, le=999)


def register(app: FastAPI, *, require_display_or_admin, require_stock_role) -> None:

    @app.get("/api/levels")
    def levels(request: Request):
        require_display_or_admin(request)
        return overview()

    @app.get("/api/levels/finished")
    def finished_route(request: Request, days: int = 7):
        require_display_or_admin(request)
        return {"bottles": finished(max(1, min(days, 60)))}

    @app.post("/api/bottles/{bottle_id}/level")
    def bottle_level_one(request: Request, bottle_id: int, body: LevelOneIn):
        """Set what's left in this open bottle; 0 means it's finished (it comes off stock)."""
        import time
        require_stock_role(require_display_or_admin(request))
        b = db.row("SELECT b.*, w.size_ml, w.category FROM bottles b JOIN wines w ON w.id=b.wine_id WHERE b.id=?", (bottle_id,))
        if not b or b["status"] != "in":
            raise HTTPException(404, "That bottle isn't in stock")
        size = float(b["size_ml"] or db.DEFAULT_SIZE.get(b["category"], 750))
        now = time.time()
        with db.tx() as c:
            if body.level_ml <= 1:
                c.execute("UPDATE bottles SET level_ml=0, status='consumed', removed_at=?, opened_at=COALESCE(opened_at, ?) WHERE id=?",
                          (now, now, bottle_id))
            else:
                c.execute("UPDATE bottles SET level_ml=?, opened_at=COALESCE(opened_at, ?) WHERE id=?",
                          (min(body.level_ml, size), now, bottle_id))
        if bar._hub_push_all:
            bar._hub_push_all({"type": "menu"})
        check()
        return {"ok": True, "finished": body.level_ml <= 1}

    @app.post("/api/bottles/{bottle_id}/restore")
    def restore(request: Request, bottle_id: int, body: RestoreIn):
        """Not finished after all: put the bottle back in stock, open, with what's really left in it."""
        import time
        require_stock_role(require_display_or_admin(request))
        b = db.row("SELECT b.*, w.size_ml, w.category FROM bottles b JOIN wines w ON w.id=b.wine_id WHERE b.id=?", (bottle_id,))
        if not b or b["status"] != "consumed":
            raise HTTPException(404, "That bottle isn't marked as finished")
        size = float(b["size_ml"] or db.DEFAULT_SIZE.get(b["category"], 750))
        level = min(body.level_ml, size)
        with db.tx() as c:
            c.execute("UPDATE bottles SET status='in', level_ml=?, removed_at=NULL, opened_at=COALESCE(opened_at, ?) WHERE id=?",
                      (level, time.time(), bottle_id))
        if bar._hub_push_all:
            bar._hub_push_all({"type": "menu"})
        check()
        return {"ok": True, "level_ml": level}

    @app.get("/api/pars")
    def pars_for(request: Request, wine_id: int):
        require_display_or_admin(request)
        have = counts()
        pars = {p["depot_id"]: p for p in db.rows("SELECT * FROM pars WHERE wine_id=?", (wine_id,))}
        return {"depots": [{"depot_id": d["id"], "depot": d["name"], "kind": d["kind"], "serve_first": bool(d["serve_first"]),
                            "count": have.get((wine_id, d["id"]), 0),
                            "min": pars[d["id"]]["min_qty"] if d["id"] in pars else None,
                            "target": pars[d["id"]]["target_qty"] if d["id"] in pars else None}
                           for d in db.rows("SELECT * FROM depots ORDER BY serve_first DESC, sort, name")]}

    @app.post("/api/levels/move")
    def level_move(request: Request, body: MoveIn):
        """Restocking in one tap: move bottles from one depot to another (onto its first shelf).
        Unopened bottles go first; an opened bottle stays where it is."""
        require_stock_role(require_display_or_admin(request))
        to_shelf = db.row("SELECT id FROM shelves WHERE depot_id=? ORDER BY position, id LIMIT 1", (body.to_depot,))
        if not to_shelf:
            raise HTTPException(409, "That depot has no shelves yet")
        ids = [r["id"] for r in db.rows(
            "SELECT b.id FROM bottles b JOIN shelves s ON s.id=b.shelf_id WHERE b.wine_id=? AND s.depot_id=? "
            "AND b.status='in' AND b.level_ml IS NULL ORDER BY b.added_at LIMIT ?",
            (body.wine_id, body.from_depot, body.qty))]
        if not ids:
            raise HTTPException(409, "There are none to move there")
        with db.tx() as c:
            c.executemany("UPDATE bottles SET shelf_id=? WHERE id=?", [(to_shelf["id"], i) for i in ids])
        check()
        return {"moved": len(ids)}

    @app.put("/api/pars")
    def par_set(request: Request, body: ParIn):
        require_stock_role(require_display_or_admin(request))
        if not db.row("SELECT 1 FROM wines WHERE id=?", (body.wine_id,)):
            raise HTTPException(404, "No such item")
        if not db.row("SELECT 1 FROM depots WHERE id=?", (body.depot_id,)):
            raise HTTPException(404, "No such depot")
        target = max(body.target_qty, body.min_qty)
        with db.tx() as c:
            if body.min_qty == 0 and target == 0:
                c.execute("DELETE FROM pars WHERE wine_id=? AND depot_id=?", (body.wine_id, body.depot_id))
            else:
                c.execute("INSERT INTO pars(wine_id, depot_id, min_qty, target_qty, alerted) VALUES (?,?,?,?,0) "
                          "ON CONFLICT(wine_id, depot_id) DO UPDATE SET min_qty=excluded.min_qty, "
                          "target_qty=excluded.target_qty",
                          (body.wine_id, body.depot_id, body.min_qty, target))
        check()
        return {"ok": True, "min": body.min_qty, "target": target}
