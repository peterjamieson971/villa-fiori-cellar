"""Reports: one rich list of every wine for the Cellar's Reports page and the kitchen tablet's Wine board."""
from __future__ import annotations

import json
import time
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, ha
from . import wine_types as wt

URGENCY = {"past": 0, "soon": 1, "peak": 2, "ready": 3, "": 4, "young": 5}


def badges(w: dict) -> list[str]:
    try:
        acc = json.loads(w.get("acclaim") or "[]")
    except Exception:  # noqa: BLE001
        acc = []
    out = []
    if w.get("starred"):
        out.append("special")
    if any(a.get("kind") == "score" and (a.get("points") or 0) >= 92 for a in acc):
        out.append("acclaimed")
    if any(a.get("kind") == "award" and any(x in (a.get("text") or "").lower() for x in ("gold", "trophy", "platinum", "best in show")) for a in acc):
        out.append("award")
    if any(a.get("kind") == "producer" and wt.notable(a.get("text", "")) for a in acc):
        out.append("notable")
    return out


def wine_rows(category: str = "wine") -> list[dict]:
    where = "w.category='wine'" if category == "wine" else "1=1"
    rows = db.rows(f"SELECT w.* FROM wines w WHERE {where} AND w.untracked=0")
    stock = {}
    for b in db.rows("SELECT b.wine_id, b.level_ml, b.opened_at, s.name AS shelf, d.name AS depot FROM bottles b "
                     "LEFT JOIN shelves s ON s.id=b.shelf_id LEFT JOIN depots d ON d.id=s.depot_id WHERE b.status='in'"):
        st = stock.setdefault(b["wine_id"], {"n": 0, "open": 0, "where": {}, "opened_at": None})
        st["n"] += 1
        if b["level_ml"] is not None and b["level_ml"] > 0:
            st["open"] += 1
            st["opened_at"] = min(x for x in (st["opened_at"], b["opened_at"]) if x) if b["opened_at"] else st["opened_at"]
        key = f"{b['depot']} · {b['shelf']}" if b["depot"] else "Not on a shelf"
        st["where"][key] = st["where"].get(key, 0) + 1
    out = []
    for w in rows:
        st = stock.get(w["id"], {"n": 0, "open": 0, "where": {}, "opened_at": None})
        status, words = wt.window_status(w) if w["category"] == "wine" else ("", "")
        try:
            acc = json.loads(w["acclaim"] or "[]")
        except Exception:  # noqa: BLE001
            acc = []
        try:
            srcs = json.loads(w["window_sources"] or "[]")
        except Exception:  # noqa: BLE001
            srcs = []
        score = max([a.get("points") or 0 for a in acc if isinstance(a.get("points"), (int, float))] or [0])
        out.append({
            "id": w["id"], "category": w["category"], "producer": w["producer"], "name": w["name"], "vintage": w["vintage"],
            "wine_type": w["wine_type"], "type_label": wt.type_info(w["wine_type"])["label"] if w["wine_type"] else "",
            "main_grape": w["main_grape"], "blend": w["blend"], "region": w["region"], "country": w["country"],
            "abv": w["abv"], "alcohol_free": bool(w["alcohol_free"]), "price": w["price"], "tier": w["tier"],
            "label_image": w["label_image"], "tasting_notes": w["tasting_notes"], "food_pairing": w["food_pairing"],
            "drink_from": w["drink_from"], "drink_to": w["drink_to"], "peak_from": w["peak_from"], "peak_to": w["peak_to"],
            "window": status, "window_text": words, "window_basis": w["window_basis"], "confidence": w["window_confidence"],
            "sources": srcs, "acclaim": [a.get("text") for a in acc], "score": score, "badges": badges(w),
            "in_stock": st["n"], "open": st["open"], "opened_at": st["opened_at"],
            "where": [f"{k} ({v})" if v > 1 else k for k, v in st["where"].items()],
            "value": round((w["price"] or 0) * st["n"], 2), "researched_at": w["researched_at"], "created_at": w["created_at"],
            "needs_look": w["category"] == "wine" and (not w["type_checked"] or not w["wine_type"]
                                                    or (w["researched_at"] and w["window_confidence"] == "low")),
            "urgency": URGENCY.get(status, 4),
        })
    return out


def drink_now(rows: list[dict], n: int = 12) -> list[dict]:
    """Most urgent first; the special and the acclaimed before the everyday at the same urgency."""
    pool = [r for r in rows if r["in_stock"] > 0 and r["window"] in ("past", "soon", "peak")]
    pool.sort(key=lambda r: (r["urgency"], -len(r["badges"]), -(r["score"] or 0), r["drink_to"] or "9999"))
    return pool[:n]


def tonight(rows: list[dict]) -> list[dict]:
    """Up to three to open next, each with a reason."""
    picks, seen = [], set()
    for r in sorted([r for r in rows if r["open"] > 0], key=lambda r: r["opened_at"] or 0):
        picks.append(r | {"reason": "Already open: finish it first"}); seen.add(r["id"])
    for r in drink_now(rows, 20):
        if r["id"] in seen:
            continue
        reason = {"past": "Past its best: drink it soon or not at all", "soon": "In its last year", "peak": "At its peak now"}[r["window"]]
        if r["badges"]:
            reason += " · " + {"special": "one of yours", "acclaimed": "critically acclaimed", "award": "award winner", "notable": "notable producer"}[r["badges"][0]]
        picks.append(r | {"reason": reason}); seen.add(r["id"])
    return picks[:3]


class ViewsIn(BaseModel):
    views: list[dict] = Field(default_factory=list)


class PairIn(BaseModel):
    dish: str = Field(min_length=2, max_length=200)


PAIR_STRUCTURE = {
    "picks": ha._field("A JSON array of up to 3 objects {id, why}: ids copied from the list given, best first, why = "
                       "one short sentence on why it suits the dish"),
}


def register(app: FastAPI, *, require_display_or_admin, opts: dict) -> None:

    @app.get("/api/reports/wines")
    def report_wines(request: Request, category: str = "wine"):
        require_display_or_admin(request)
        rows = wine_rows(category)
        in_stock = [r for r in rows if r["in_stock"] > 0]
        counts = {k: sum(1 for r in in_stock if r["window"] == k) for k in ("past", "soon", "peak", "ready", "young")}
        counts["unknown"] = sum(1 for r in in_stock if not r["window"])
        counts["open"] = sum(1 for r in in_stock if r["open"])
        counts["needs_look"] = sum(1 for r in rows if r["needs_look"])
        try:
            views = json.loads(db.get_setting("report_views", "[]") or "[]")
        except Exception:  # noqa: BLE001
            views = []
        return {"wines": rows, "drink_now": drink_now(rows), "tonight": tonight(rows), "counts": counts,
                "types": [[k, v["label"]] for k, v in wt.TYPES.items()], "views": views, "year": time.localtime().tm_year}

    @app.put("/api/reports/views")
    def report_views(request: Request, body: ViewsIn):
        require_display_or_admin(request)
        db.set_setting("report_views", json.dumps(body.views[:30]))
        return {"ok": True}

    @app.post("/api/reports/pair")
    async def report_pair(request: Request, body: PairIn):
        """Which of our own wines goes with tonight's dish."""
        require_display_or_admin(request)
        rows = [r for r in wine_rows() if r["in_stock"] > 0]
        if not rows:
            raise HTTPException(400, "No wine in stock")
        brief = [{"id": r["id"], "wine": " ".join(x for x in (r["producer"], r["name"], r["vintage"]) if x),
                  "type": r["type_label"], "grape": r["blend"] or r["main_grape"], "region": r["region"],
                  "notes": (r["tasting_notes"] or "")[:160], "window": r["window"], "open": r["open"] > 0} for r in rows][:120]
        try:
            out = await ha._generate("Pair wine", opts["ai_task_entity"],
                                     f"Dish: {body.dish}. From ONLY these wines in our cellar, pick up to three that suit it "
                                     "best. Prefer bottles already open or in their last year when they suit equally well. "
                                     "British English. Return picks as a JSON array only. WINES:" + json.dumps(brief, ensure_ascii=False),
                                     PAIR_STRUCTURE, timeout=60)
            raw = out.get("picks", "")
            picks = json.loads(raw[raw.index("["): raw.rindex("]") + 1])
        except Exception:  # noqa: BLE001
            raise HTTPException(502, "Claude couldn't suggest a wine just now. Try again.")
        by_id = {r["id"]: r for r in rows}
        res = []
        for p in picks:
            try:
                r = by_id.get(int(p.get("id")))
            except (TypeError, ValueError):
                r = None
            if r:
                res.append(r | {"why": str(p.get("why", ""))})
        return {"picks": res[:3]}
