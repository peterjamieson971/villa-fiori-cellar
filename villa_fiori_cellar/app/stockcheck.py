"""Stock check: count a shelf, or a whole depot shelf by shelf, then true the records up to what was found.

Counting only writes down what was scanned (stock_check_scans). Nothing happens to stock until Apply, which
makes every change in one transaction and keeps what it needs to undo them all.

A barcode says what something is, not which bottle it is, so a check compares numbers: how many of each item
were counted on a shelf against how many are on record there. An extra on one shelf and a shortage on another
are the same bottle in the wrong place, so those become a move. Every missing bottle is asked about on its own.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, levels

log = logging.getLogger("cellar.stockcheck")


def _title(w: dict) -> str:
    n = w["name"] if w["name"] and w["name"] != w["producer"] else ""
    return " ".join(x for x in (w["producer"], n) if x) or "Unnamed"


def _shelf(shelf_id: Optional[int]) -> Optional[dict]:
    s = db.row("SELECT s.id, s.name, s.code, s.depot_id, d.name AS depot, d.kind FROM shelves s "
               "JOIN depots d ON d.id=s.depot_id WHERE s.id=?", (shelf_id,))
    if s:
        s["where"] = f"{s['depot']} · {s['name']}"
    return s


def _on_record(shelf_id: int) -> dict[int, int]:
    return {r["wine_id"]: r["n"] for r in db.rows(
        "SELECT b.wine_id, COUNT(*) AS n FROM bottles b JOIN wines w ON w.id=b.wine_id "
        "WHERE b.shelf_id=? AND b.status='in' AND w.untracked=0 GROUP BY b.wine_id", (shelf_id,))}


def last_checked(shelf_id: int) -> Optional[float]:
    return db.row("SELECT MAX(c.finished_at) AS t FROM stock_checks c JOIN stock_check_shelves s ON s.check_id=c.id "
                  "WHERE c.status='applied' AND s.status='done' AND s.shelf_id=?", (shelf_id,))["t"]


def _check(cid: int, status: Optional[str] = "open") -> dict:
    ck = db.row("SELECT * FROM stock_checks WHERE id=?", (cid,))
    if not ck:
        raise HTTPException(404, "That stock check isn't there any more")
    if status and ck["status"] != status:
        raise HTTPException(409, "That stock check is already finished")
    return ck


def _identify(c, cid: int) -> None:
    """Barcodes nobody knew when they were scanned, and which have been added since, become counts."""
    for r in db.rows("SELECT DISTINCT x.code, w.id AS wine_id, w.untracked FROM stock_check_scans x "
                     "JOIN wines w ON w.barcode=x.code WHERE x.check_id=? AND x.wine_id IS NULL", (cid,)):
        if r["untracked"]:
            c.execute("DELETE FROM stock_check_scans WHERE check_id=? AND wine_id IS NULL AND code=?", (cid, r["code"]))
        else:
            c.execute("UPDATE stock_check_scans SET wine_id=? WHERE check_id=? AND wine_id IS NULL AND code=?",
                      (r["wine_id"], cid, r["code"]))


def _counts(cid: int, shelf_id: int) -> dict[int, int]:
    return {r["wine_id"]: r["n"] for r in db.rows(
        "SELECT x.wine_id, SUM(x.n) AS n FROM stock_check_scans x JOIN wines w ON w.id=x.wine_id "
        "WHERE x.check_id=? AND x.shelf_id=? GROUP BY x.wine_id HAVING SUM(x.n) > 0", (cid, shelf_id))}


def _unknown(cid: int, shelf_id: int) -> list[dict]:
    return db.rows("SELECT code, SUM(n) AS n FROM stock_check_scans WHERE check_id=? AND shelf_id=? AND wine_id IS NULL "
                   "GROUP BY code HAVING SUM(n) > 0 ORDER BY MIN(id)", (cid, shelf_id))


def _wines(ids) -> dict[int, dict]:
    ids = list(ids)
    if not ids:
        return {}
    return {w["id"]: {"wine_id": w["id"], "title": _title(w), "vintage": w["vintage"] or "", "category": w["category"],
                      "barcode": bool(w["barcode"])}
            for w in db.rows(f"SELECT id, producer, name, vintage, category, barcode FROM wines "
                             f"WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))}


def _snap(row: dict) -> dict[int, int]:
    return {int(k): v for k, v in json.loads(row["snapshot"] or "{}").items()}


def _shelf_state(ck: dict, row: dict) -> dict:
    """One shelf being counted: what should be there, what's been found, what's left."""
    want, got, unknown = _snap(row), _counts(ck["id"], row["shelf_id"]), _unknown(ck["id"], row["shelf_id"])
    names = _wines(set(want) | set(got))
    items = [{**names[i], "want": want.get(i, 0), "got": got.get(i, 0)} for i in names]
    items.sort(key=lambda x: x["title"].lower())
    last = db.row("SELECT wine_id, code FROM stock_check_scans WHERE check_id=? AND shelf_id=? ORDER BY id DESC LIMIT 1",
                  (ck["id"], row["shelf_id"]))
    lw = None
    if last and last["wine_id"]:
        lw = next((x for x in items if x["wine_id"] == last["wine_id"]), None)
    elif last:
        lw = {"wine_id": None, "code": last["code"], "title": "Barcode " + last["code"], "vintage": "", "want": 0,
              "got": next((u["n"] for u in unknown if u["code"] == last["code"]), 0)}
    sh = _shelf(row["shelf_id"])
    return {**{k: sh[k] for k in ("id", "name", "where", "kind")},
            "want": sum(x["want"] for x in items), "found": sum(min(x["want"], x["got"]) for x in items),
            "left": sum(max(0, x["want"] - x["got"]) for x in items),
            "scanned": sum(got.values()) + sum(u["n"] for u in unknown),
            "remaining": [x for x in items if x["got"] < x["want"]],
            "counted": [x for x in items if x["got"] > 0], "unknown": unknown, "last": lw}


def state(cid: int) -> dict:
    ck = _check(cid, None)
    rows = {r["shelf_id"]: r for r in db.rows("SELECT * FROM stock_check_shelves WHERE check_id=?", (cid,))}
    if ck["scope"] == "depot" and ck["status"] == "open":
        ids = [r["id"] for r in db.rows("SELECT id FROM shelves WHERE depot_id=? ORDER BY position, id", (ck["depot_id"],))]
    else:
        ids = [r["id"] for r in db.rows("SELECT s.id FROM shelves s JOIN stock_check_shelves x ON x.shelf_id=s.id "
                                        "WHERE x.check_id=? ORDER BY s.position, s.id", (cid,))]
    shelves, current = [], None
    for sid in ids:
        sh, r = _shelf(sid), rows.get(sid)
        o = {"id": sid, "name": sh["name"], "where": sh["where"], "status": r["status"] if r else "todo",
             "want": sum(_on_record(sid).values()), "short": 0, "extra": 0, "checked_at": last_checked(sid)}
        if r and ck["status"] == "open":
            st = _shelf_state(ck, r)
            o.update(want=st["want"], scanned=st["scanned"], short=st["left"], extra=st["scanned"] - st["found"])
            if r["status"] == "counting":
                current = st
        shelves.append(o)
    dep = db.row("SELECT id, name FROM depots WHERE id=?", (ck["depot_id"],)) or {"id": None, "name": "A depot since deleted"}
    return {"id": cid, "scope": ck["scope"], "status": ck["status"], "depot": dep, "started_at": ck["started_at"],
            "finished_at": ck["finished_at"], "shelves": shelves, "current": current,
            "done": sum(1 for s in shelves if s["status"] == "done"),
            "where": dep["name"] if ck["scope"] == "depot" or not shelves else shelves[0]["where"],
            "result": json.loads(ck["result"]) if ck["result"] else None}


# --------------------------------------------------------------------------- what doesn't match

def review(cid: int) -> dict:
    """Every difference on the shelves that have been finished, each with its answer so far.

    kinds: changed (stock moved under the count: count that item again), new (a barcode we don't know),
    missing (one line per bottle), move (wrong shelf in this check), elsewhere (on record on a shelf not in this
    check), unplaced (in stock but on no shelf), extra (not on record anywhere)."""
    ck = _check(cid)
    answers = json.loads(ck["answers"] or "{}")
    done = db.rows("SELECT x.* FROM stock_check_shelves x JOIN shelves s ON s.id=x.shelf_id "
                   "WHERE x.check_id=? AND x.status='done' ORDER BY s.position, s.id", (cid,))
    sh = {r["shelf_id"]: _shelf(r["shelf_id"]) for r in done}
    brief = lambda sid: {"id": sid, "name": sh[sid]["name"], "where": sh[sid]["where"]}  # noqa: E731
    lines: list[dict] = []
    extras: dict[int, dict[int, int]] = {}
    shorts: dict[int, dict[int, int]] = {}
    seen: set[int] = set()

    def put(kind: str, key: str, wine: Optional[int], options: list, default: Optional[str], **kw) -> None:
        a = answers.get(key) or {}
        allowed = [o["do"] for o in options]
        do = a.get("do") if a.get("do") in allowed else default
        ln = {"kind": kind, "key": key, "wine_id": wine, "n": 1, "options": options, "do": do, "need": do is None, **kw}
        if kw.get("which_options"):
            ln["which"] = a.get("which") if a.get("which") in kw["which_options"] else kw["which_options"][0]
        lines.append(ln)

    for r in done:
        sid = r["shelf_id"]
        got, snap, now = _counts(cid, sid), _snap(r), _on_record(sid)
        seen |= set(got) | set(now) | set(snap)
        for w in sorted(set(got) | set(now) | set(snap)):
            if snap.get(w, 0) != now.get(w, 0):
                lines.append({"kind": "changed", "key": f"changed:{sid}:{w}", "wine_id": w, "n": 1, "options": [], "do": None,
                              "need": True, "shelf": brief(sid), "was": snap.get(w, 0), "now": now.get(w, 0),
                              "counted": got.get(w, 0)})
                continue
            d = got.get(w, 0) - now.get(w, 0)
            if d > 0:
                extras.setdefault(w, {})[sid] = d
            elif d < 0:
                shorts.setdefault(w, {})[sid] = -d
        for u in _unknown(cid, sid):
            put("new", f"new:{sid}:{u['code']}", None, [{"do": "ignore", "label": "Ignore it"}], None,
                n=u["n"], code=u["code"], shelf=brief(sid))

    ignore, more = {"do": "ignore", "label": "Leave the records alone"}, {"do": "add", "label": "It's an additional bottle"}
    for w, ex in extras.items():
        sho = shorts.get(w, {})
        loose = db.row("SELECT COUNT(*) AS n FROM bottles WHERE wine_id=? AND status='in' AND shelf_id IS NULL", (w,))["n"]
        marks = ",".join("?" * len(sh))
        other = db.rows(f"SELECT b.shelf_id AS id, s.name, d.name AS depot, COUNT(*) AS n FROM bottles b JOIN shelves s ON s.id=b.shelf_id "
                        f"JOIN depots d ON d.id=s.depot_id WHERE b.wine_id=? AND b.status='in' AND b.shelf_id NOT IN ({marks}) "
                        f"GROUP BY b.shelf_id ORDER BY d.name, s.position", (w, *sh))
        for o in other:
            o["where"] = f"{o['depot']} · {o['name']}"
        pool = sum(o["n"] for o in other)
        for sid, n in ex.items():
            for frm in list(sho):
                m = min(n, sho[frm])
                if m:
                    put("move", f"move:{w}:{frm}:{sid}", w, [{"do": "move", "label": ("Move it to " if m == 1 else "Move them to ") + sh[sid]["name"]}, ignore], "move",
                        n=m, **{"from": brief(frm)}, to=brief(sid), shelf=brief(sid))
                    sho[frm] -= m
                    n -= m
            m = min(n, loose)
            if m:
                put("unplaced", f"unplaced:{w}:{sid}", w, [{"do": "place", "label": "Put it on " + sh[sid]["name"]}, more, ignore], "place",
                    n=m, shelf=brief(sid))
                loose -= m
                n -= m
            m = min(n, pool)
            froms = [{"do": f"from:{o['id']}", "label": "Moved from " + o["where"]} for o in other]
            if m and len(other) == 1:
                put("elsewhere", f"elsewhere:{w}:{sid}", w, [*froms, more, ignore], froms[0]["do"], n=m,
                    shelf=brief(sid), others=other)
            elif m:
                for i in range(m):
                    put("elsewhere", f"elsewhere:{w}:{sid}:{i}", w, [*froms, more, ignore], None,
                        shelf=brief(sid), others=other, i=i + 1, of=m)
            pool -= m
            n -= m
            if n:
                put("extra", f"extra:{w}:{sid}", w, [{"do": "add", "label": "Add it to stock"}, ignore], "add", n=n, shelf=brief(sid))
    for w, sho in shorts.items():
        for sid, n in sho.items():
            if not n:
                continue
            o = db.row("SELECT SUM(level_ml IS NOT NULL) AS opened, SUM(level_ml IS NULL) AS sealed FROM bottles "
                       "WHERE wine_id=? AND shelf_id=? AND status='in'", (w, sid))
            for i in range(n):
                put("missing", f"missing:{w}:{sid}:{i}", w,
                    [{"do": "drunk", "label": "Drunk"}, {"do": "correction", "label": "Correction"}, {"do": "keep", "label": "Leave it"}],
                    None, shelf=brief(sid), i=i + 1, of=n,
                    which_options=["open", "sealed"] if o["opened"] and o["sealed"] else None)

    names = _wines({ln["wine_id"] for ln in lines if ln["wine_id"]})
    for ln in lines:
        w = names.get(ln["wine_id"]) or {"title": "Barcode " + str(ln.get("code", "")), "vintage": "", "category": "wine"}
        ln.update(title=w["title"], vintage=w["vintage"], category=w["category"])
    order = ["changed", "missing", "new", "elsewhere", "move", "unplaced", "extra"]
    lines.sort(key=lambda ln: (not ln["need"] and ln["kind"] != "missing", order.index(ln["kind"]), ln["title"].lower(), ln["key"]))
    counted = {r["shelf_id"]: _counts(cid, r["shelf_id"]) for r in done}
    sig = hashlib.sha1(json.dumps([sorted((ln["key"], ln["n"], ln["do"], ln.get("which")) for ln in lines),
                                   sorted((s, sorted(x.items())) for s, x in counted.items())], default=str).encode()).hexdigest()[:16]
    still = ("ignore", "keep", None)
    return {"id": cid, "lines": lines, "need": sum(1 for ln in lines if ln["need"]),
            "changes": sum(ln["n"] for ln in lines if ln["do"] not in still),
            "counted": sum(sum(x.values()) for x in counted.values()), "shelves": [brief(s) for s in sh], "sig": sig}


# --------------------------------------------------------------------------- making it so

def apply_check(cid: int, sig: str) -> None:
    with db.tx() as c:
        ck = _check(cid)
        _identify(c, cid)
        rv = review(cid)
        if not rv["shelves"]:
            raise HTTPException(409, "Finish counting a shelf first")
        if rv["sig"] != sig:
            raise HTTPException(409, "Something changed since you opened this. Look through it again.")
        if rv["need"]:
            raise HTTPException(409, f"{rv['need']} still to answer")
        t = time.time()
        mark = db.row("SELECT COALESCE(MAX(id), 0) AS m FROM stock_log")["m"]
        undo: list[dict] = []
        res = {k: 0 for k in ("moved", "placed", "added", "drunk", "corrected", "left")}
        notes: list[dict] = []

        def take(wine: int, shelf: Optional[int], n: int, opened: bool) -> list[int]:
            """n bottles of this item from a place: the open one first, or the newest sealed first."""
            cond, args = ("shelf_id IS NULL", ()) if shelf is None else ("shelf_id=?", (shelf,))
            first = "(level_ml IS NULL)" if opened else "(level_ml IS NOT NULL)"
            ids = [r["id"] for r in db.rows(f"SELECT id FROM bottles WHERE wine_id=? AND status='in' AND {cond} "
                                            f"ORDER BY {first}, added_at DESC, id DESC LIMIT ?", (wine, *args, n))]
            if len(ids) < n:
                raise HTTPException(409, "Not that many there to move. Choose another place.")
            return ids

        def shift(wine: int, frm: Optional[int], to: int, n: int) -> None:
            for i in take(wine, frm, n, False):
                c.execute("UPDATE bottles SET shelf_id=? WHERE id=?", (to, i))
                undo.append({"id": i, "op": "move", "from": frm, "to": to})

        # What's gone comes off first, so "the open one" is still where it was; then moves; then additions.
        rank = {"missing": 0, "move": 1, "unplaced": 1, "elsewhere": 1, "extra": 2}
        for ln in sorted((x for x in rv["lines"] if x["kind"] in rank), key=lambda x: rank[x["kind"]]):
            do, w, n, to = ln["do"], ln["wine_id"], ln["n"], ln["shelf"]["id"]
            if do in ("ignore", "keep"):
                res["left"] += n
                text = "Left on record" if do == "keep" else "Left as it was"
            elif do in ("drunk", "correction"):
                status = "consumed" if do == "drunk" else "removed"
                for i in take(w, to, n, ln.get("which") != "sealed"):
                    c.execute("UPDATE bottles SET status=?, removed_at=?, check_id=? WHERE id=?", (status, t, cid, i))
                    undo.append({"id": i, "op": "out", "status": status})
                res["drunk" if do == "drunk" else "corrected"] += n
                text = "Drunk" if do == "drunk" else "Taken off"
            elif do == "add":
                for _ in range(n):
                    i = c.execute("INSERT INTO bottles(wine_id, shelf_id, status, added_at) VALUES (?,?,?,?)", (w, to, "in", t)).lastrowid
                    undo.append({"id": i, "op": "add", "to": to})
                res["added"] += n
                text = "Added"
            elif do == "place":
                shift(w, None, to, n)
                res["placed"] += n
                text = "Given a shelf"
            else:
                frm = ln["from"]["id"] if do == "move" else int(do.split(":")[1])
                shift(w, frm, to, n)
                res["moved"] += n
                text = "Moved from " + (ln["from"]["where"] if do == "move" else _shelf(frm)["where"])
            notes.append({"text": text, "n": n, "title": ln["title"], "vintage": ln["vintage"], "where": ln["shelf"]["where"]})
        res.update(counted=rv["counted"], shelves=[s["where"] for s in rv["shelves"]], lines=notes)
        c.execute("UPDATE stock_log SET check_id=? WHERE id>?", (cid, mark))
        c.execute("DELETE FROM stock_check_shelves WHERE check_id=? AND status!='done'", (cid,))
        c.execute("UPDATE stock_checks SET status='applied', finished_at=?, result=?, undo=? WHERE id=?",
                  (t, json.dumps(res), json.dumps(undo), cid))
    log.info("Stock check %s applied: %s", cid, {k: v for k, v in res.items() if k not in ("lines", "shelves")})


def undo_check(cid: int) -> None:
    with db.tx() as c:
        ck = _check(cid, None)
        if ck["status"] != "applied":
            raise HTTPException(409, "There's nothing to undo")
        steps = json.loads(ck["undo"] or "[]")
        moved_on = 0
        for s in steps:
            b = db.row("SELECT * FROM bottles WHERE id=?", (s["id"],))
            if s["op"] == "out":
                fine = b and b["status"] == s["status"] and b["check_id"] == cid
            else:
                fine = b and b["status"] == "in" and b["shelf_id"] == s["to"]
                if fine and s["op"] == "add":
                    fine = b["level_ml"] is None and b["opened_at"] is None
            if fine and s.get("from") and not _shelf(s["from"]):
                fine = False
            moved_on += 0 if fine else 1
        if moved_on:
            raise HTTPException(409, f"{moved_on} of these bottles {'has' if moved_on == 1 else 'have'} changed since, "
                                     "so it can't be undone. Put them right with Move or Count.")
        mark = db.row("SELECT COALESCE(MAX(id), 0) AS m FROM stock_log")["m"]
        for s in steps:
            if s["op"] == "add":
                c.execute("DELETE FROM bottles WHERE id=?", (s["id"],))
            elif s["op"] == "move":
                c.execute("UPDATE bottles SET shelf_id=? WHERE id=?", (s["from"], s["id"]))
            else:
                c.execute("UPDATE bottles SET status='in', removed_at=NULL WHERE id=?", (s["id"],))
        c.execute("DELETE FROM stock_log WHERE check_id=? OR id>?", (cid, mark))
        c.execute("UPDATE stock_checks SET status='undone' WHERE id=?", (cid,))
    log.info("Stock check %s undone", cid)


# --------------------------------------------------------------------------- the API

class StartIn(BaseModel):
    shelf_id: int
    scope: str = "shelf"


class ShelfIn(BaseModel):
    shelf_id: int
    empty: bool = False      # Done: yes, there really is nothing on it


class ScanIn(BaseModel):
    shelf_id: Optional[int] = None
    code: str = ""
    wine_id: Optional[int] = None


class CountIn(BaseModel):
    shelf_id: int
    wine_id: int
    n: int = Field(ge=0, le=500)


class AnswerIn(BaseModel):
    key: str
    do: str
    which: Optional[str] = None


class ApplyIn(BaseModel):
    sig: str


def register(app: FastAPI, *, require_display_or_admin, require_stock_role, hub) -> None:

    def may(request: Request) -> None:
        require_stock_role(require_display_or_admin(request))

    def begin_shelf(c, cid: int, sid: int) -> None:
        """Start (or start again) counting a shelf: note what's on record there now and forget any earlier count."""
        c.execute("DELETE FROM stock_check_scans WHERE check_id=? AND shelf_id=?", (cid, sid))
        c.execute("INSERT OR REPLACE INTO stock_check_shelves(check_id, shelf_id, status, snapshot, started_at) VALUES (?,?,?,?,?)",
                  (cid, sid, "counting", json.dumps(_on_record(sid)), time.time()))

    def counting(cid: int, sid: Optional[int]) -> dict:
        r = db.row("SELECT * FROM stock_check_shelves WHERE check_id=? AND shelf_id=?", (cid, sid))
        if not r or r["status"] != "counting":
            raise HTTPException(409, "That shelf isn't being counted")
        return r

    def is_empty(cid: int, r: dict) -> bool:
        return bool(_snap(r)) and not _counts(cid, r["shelf_id"]) and not _unknown(cid, r["shelf_id"])

    def finish(c, cid: int, sid: int) -> None:
        c.execute("UPDATE stock_check_shelves SET status='done', done_at=? WHERE check_id=? AND shelf_id=?", (time.time(), cid, sid))

    @app.get("/api/stockcheck")
    def checks(request: Request):
        """The check in progress, if there is one, and the last few finished ones."""
        require_display_or_admin(request)
        o = db.row("SELECT id FROM stock_checks WHERE status='open' ORDER BY id DESC LIMIT 1")
        recent = db.rows("SELECT id FROM stock_checks WHERE status IN ('applied', 'undone') ORDER BY finished_at DESC LIMIT 20")
        return {"open": state(o["id"]) if o else None, "recent": [
            {k: s[k] for k in ("id", "scope", "status", "where", "finished_at", "result")} for s in (state(r["id"]) for r in recent)]}

    @app.get("/api/stockcheck/{cid}")
    def one(request: Request, cid: int):
        require_display_or_admin(request)
        with db.tx() as c:
            _identify(c, cid)
        return state(cid)

    @app.post("/api/stockcheck/start")
    def start(request: Request, body: StartIn):
        may(request)
        sh = _shelf(body.shelf_id)
        if not sh:
            raise HTTPException(404, "No such shelf")
        if body.scope not in ("shelf", "depot"):
            raise HTTPException(400, "Check a shelf or a depot")
        with db.tx() as c:
            if db.row("SELECT 1 FROM stock_checks WHERE status='open'"):
                raise HTTPException(409, "There's a stock check already open. Finish it or drop it first.")
            cid = c.execute("INSERT INTO stock_checks(scope, depot_id, started_at) VALUES (?,?,?)",
                            (body.scope, sh["depot_id"], time.time())).lastrowid
            begin_shelf(c, cid, sh["id"])
        log.info("Stock check %s started: %s %s", cid, body.scope, sh["where"])
        return state(cid)

    @app.post("/api/stockcheck/{cid}/shelf")
    def open_shelf(request: Request, cid: int, body: ShelfIn):
        """Count this shelf next. One already counted starts afresh."""
        may(request)
        with db.tx() as c:
            ck, sh = _check(cid), _shelf(body.shelf_id)
            known = db.row("SELECT 1 FROM stock_check_shelves WHERE check_id=? AND shelf_id=?", (cid, body.shelf_id))
            if not sh or sh["depot_id"] != ck["depot_id"] or (ck["scope"] == "shelf" and not known):
                raise HTTPException(409, "That shelf isn't part of this check")
            if db.row("SELECT 1 FROM stock_check_shelves WHERE check_id=? AND status='counting' AND shelf_id!=?", (cid, sh["id"])):
                raise HTTPException(409, "Finish the shelf you're on first")
            begin_shelf(c, cid, sh["id"])
        return state(cid)

    @app.post("/api/stockcheck/{cid}/scan")
    def scan(request: Request, cid: int, body: ScanIn):
        """One scan. event: ok, extra, unknown, untracked | done, empty (this shelf's own label) | other, again,
        outside (another shelf's label) | tap."""
        may(request)
        with db.tx() as c:
            ck, code = _check(cid), body.code.strip()
            if code and not body.wine_id:
                s = db.row("SELECT id FROM shelves WHERE code=?", (code.upper(),))
                if s:
                    sh = _shelf(s["id"])
                    r = db.row("SELECT * FROM stock_check_shelves WHERE check_id=? AND shelf_id=?", (cid, sh["id"]))
                    if sh["id"] == body.shelf_id and r and r["status"] == "counting":
                        ev = "empty" if is_empty(cid, r) else "done"
                        if ev == "done":
                            finish(c, cid, sh["id"])
                    elif sh["depot_id"] != ck["depot_id"] or (ck["scope"] == "shelf" and not r):
                        ev = "outside"
                    else:
                        ev = "again" if r and r["status"] == "done" else "other"
                    return {"event": ev, "shelf": sh, "state": state(cid)}
                tap = db.row("SELECT name FROM taps WHERE code=?", (code.upper(),))
                if tap:
                    return {"event": "tap", "title": tap["name"], "state": state(cid)}
            r = counting(cid, body.shelf_id)
            w = db.row("SELECT * FROM wines WHERE id=?", (body.wine_id,)) if body.wine_id else db.row("SELECT * FROM wines WHERE barcode=?", (code,))
            if not w and (body.wine_id or not code):
                raise HTTPException(404, "No such item")
            if w and w["untracked"]:
                return {"event": "untracked", "title": _title(w), "state": state(cid)}
            c.execute("INSERT INTO stock_check_scans(check_id, shelf_id, wine_id, code, n, ts) VALUES (?,?,?,?,1,?)",
                      (cid, body.shelf_id, w["id"] if w else None, code, time.time()))
            if not w:
                return {"event": "unknown", "code": code, "state": state(cid)}
            got = _counts(cid, body.shelf_id).get(w["id"], 0)
            return {"event": "ok" if got <= _snap(r).get(w["id"], 0) else "extra", "title": _title(w), "state": state(cid)}

    @app.post("/api/stockcheck/{cid}/count")
    def count(request: Request, cid: int, body: CountIn):
        """Set how many of one item are on the shelf being counted."""
        may(request)
        with db.tx() as c:
            _check(cid)
            counting(cid, body.shelf_id)
            if not db.row("SELECT 1 FROM wines WHERE id=? AND untracked=0", (body.wine_id,)):
                raise HTTPException(404, "No such item")
            diff = body.n - _counts(cid, body.shelf_id).get(body.wine_id, 0)
            if diff:
                c.execute("INSERT INTO stock_check_scans(check_id, shelf_id, wine_id, code, n, ts) VALUES (?,?,?,'',?,?)",
                          (cid, body.shelf_id, body.wine_id, diff, time.time()))
        return state(cid)

    @app.post("/api/stockcheck/{cid}/undo-scan")
    def undo_scan(request: Request, cid: int, body: ShelfIn):
        may(request)
        with db.tx() as c:
            _check(cid)
            counting(cid, body.shelf_id)
            c.execute("DELETE FROM stock_check_scans WHERE id=(SELECT MAX(id) FROM stock_check_scans WHERE check_id=? AND shelf_id=?)",
                      (cid, body.shelf_id))
        return state(cid)

    @app.post("/api/stockcheck/{cid}/done")
    def done(request: Request, cid: int, body: ShelfIn):
        may(request)
        with db.tx() as c:
            _check(cid)
            if is_empty(cid, counting(cid, body.shelf_id)) and not body.empty:
                raise HTTPException(409, "Nothing scanned here. Is the shelf really empty?")
            finish(c, cid, body.shelf_id)
        return state(cid)

    def look(cid: int) -> dict:
        with db.tx() as c:
            _identify(c, cid)
            return review(cid)

    @app.get("/api/stockcheck/{cid}/review")
    def review_route(request: Request, cid: int):
        may(request)
        return look(cid)

    @app.post("/api/stockcheck/{cid}/answer")
    def answer(request: Request, cid: int, body: AnswerIn):
        may(request)
        with db.tx() as c:
            ck = _check(cid)
            ln = next((x for x in review(cid)["lines"] if x["key"] == body.key), None)
            if not ln:
                raise HTTPException(409, "That one's already settled. Look through it again.")
            if body.do not in [o["do"] for o in ln["options"]]:
                raise HTTPException(400, "That isn't one of the answers")
            a = json.loads(ck["answers"] or "{}")
            a[body.key] = {"do": body.do, "which": body.which}
            c.execute("UPDATE stock_checks SET answers=? WHERE id=?", (json.dumps(a), cid))
        return look(cid)

    @app.post("/api/stockcheck/{cid}/recount")
    def recount(request: Request, cid: int, body: CountIn):
        """Stock of this item changed after its shelf was counted: take the new number against what's on record now."""
        may(request)
        with db.tx() as c:
            _check(cid)
            r = db.row("SELECT * FROM stock_check_shelves WHERE check_id=? AND shelf_id=? AND status='done'", (cid, body.shelf_id))
            if not r:
                raise HTTPException(409, "That shelf hasn't been counted")
            snap, now = _snap(r), _on_record(body.shelf_id)
            snap[body.wine_id] = now.get(body.wine_id, 0)
            diff = body.n - _counts(cid, body.shelf_id).get(body.wine_id, 0)
            if diff:
                c.execute("INSERT INTO stock_check_scans(check_id, shelf_id, wine_id, code, n, ts) VALUES (?,?,?,'',?,?)",
                          (cid, body.shelf_id, body.wine_id, diff, time.time()))
            c.execute("UPDATE stock_check_shelves SET snapshot=? WHERE check_id=? AND shelf_id=?",
                      (json.dumps(snap), cid, body.shelf_id))
        return look(cid)

    @app.post("/api/stockcheck/{cid}/apply")
    def apply_route(request: Request, cid: int, body: ApplyIn):
        may(request)
        apply_check(cid, body.sig)
        hub.push_all({"type": "menu"})
        levels.check()
        return state(cid)

    @app.post("/api/stockcheck/{cid}/undo")
    def undo_route(request: Request, cid: int):
        may(request)
        undo_check(cid)
        hub.push_all({"type": "menu"})
        levels.check()
        return state(cid)

    @app.post("/api/stockcheck/{cid}/discard")
    def discard(request: Request, cid: int):
        """Drop a check without changing anything."""
        may(request)
        with db.tx() as c:
            _check(cid)
            c.execute("DELETE FROM stock_check_scans WHERE check_id=?", (cid,))
            c.execute("UPDATE stock_checks SET status='discarded', finished_at=? WHERE id=?", (time.time(), cid))
        return state(cid)
