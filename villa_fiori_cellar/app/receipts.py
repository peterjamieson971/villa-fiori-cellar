"""Receipt import: photos of shop receipts set what we paid for each bottle.

Claude reads the photos (one receipt, up to four photos for a long one), lists every line,
works out the price per bottle after any multi-buy discount, and matches each drink to the
stock list. Nothing changes until someone checks the matches and presses Save: then each
matched item's price paid per bottle is updated (logged in the change log, so it can be
undone), its guest level can follow the price if asked, and the receipt is kept so each
item shows where and when it was last bought.
"""
from __future__ import annotations

import base64
import json
import re
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from . import db, ha

SCHEMA = """
CREATE TABLE IF NOT EXISTS receipts (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    retailer  TEXT NOT NULL DEFAULT '',
    bought_on TEXT NOT NULL DEFAULT '',
    total     REAL,
    images    TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS receipt_lines (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id INTEGER NOT NULL REFERENCES receipts(id) ON DELETE CASCADE,
    wine_id    INTEGER REFERENCES wines(id) ON DELETE SET NULL,
    text       TEXT NOT NULL DEFAULT '',
    qty        INTEGER NOT NULL DEFAULT 1,
    unit_price REAL
);
CREATE INDEX IF NOT EXISTS receipt_lines_wine ON receipt_lines(wine_id);
"""

STRUCTURE = {
    "retailer": {"description": "The shop's name as it would be said, e.g. Majestic, Tesco, Waitrose, Costco.", "required": True, "selector": {"text": None}},
    "date": {"description": "The date on the receipt as YYYY-MM-DD. Empty if you can't see one.", "required": True, "selector": {"text": None}},
    "total": {"description": "The receipt's total paid, a plain number like 84.50. Empty if you can't see it.", "required": True, "selector": {"text": None}},
    "lines": {"description": "Every item line on the receipt as a JSON array string (see the instructions for the keys).", "required": True, "selector": {"text": None}},
}


def instructions(wines: list[dict]) -> str:
    ours = [{"id": w["id"], "what": " ".join(x for x in (w.get("producer") or "", w.get("name") or "", w.get("vintage") or "") if x).strip(),
             "kind": w.get("category") or "", "size_ml": w.get("size_ml") or ""} for w in wines]
    return (
        "The photo(s) show ONE shop receipt (a long receipt may be split across several photos, top to bottom; "
        "don't count a line twice where the photos overlap). Read every item line.\n"
        "For each line give an object with these keys:\n"
        "- text: the line as printed\n"
        "- product: what it is, in plain words (expand abbreviations, e.g. 'MRS CAT MALB 75CL' -> 'Catena Malbec 75cl')\n"
        "- qty: how many bottles/cans/items (a whole number; a 6-pack of cans is 6)\n"
        "- unit_price: what ONE bottle/can/item really cost in pounds, after any discount that applies to it "
        "(multi-buy such as 'any 6 save 25%', 'mix 6', a member price, a promotion line under it). A plain number.\n"
        "- line_total: the line's total in pounds before those discounts, a plain number\n"
        "- note: a few words on any discount you applied, else empty\n"
        "- drink: true for wine, beer, cider, spirits, liqueurs, mixers, soft drinks and other drinks; false for "
        "food, bags, deposits, delivery and anything else\n"
        "- wine_id: for a drink, the id of the matching item in OUR STOCK LIST below if you are reasonably sure it "
        "is the same product (producer and name agree; a different vintage of the same wine still counts); else null\n"
        "- match: high, medium or low (how sure the match is), or empty if wine_id is null\n"
        "Also give the retailer, the date and the receipt total.\n"
        "OUR STOCK LIST: " + json.dumps(ours, ensure_ascii=False)
    )


def _num(v) -> Optional[float]:
    try:
        if v in (None, ""):
            return None
        return round(float(str(v).replace("£", "").replace(",", "").strip()), 2)
    except Exception:  # noqa: BLE001
        return None


def _date(v) -> str:
    m = re.search(r"(20\d\d)-(\d\d)-(\d\d)", str(v or ""))
    return m.group(0) if m else ""


def _small(data: bytes, edge: int = 1800) -> bytes:
    """Receipts are long and narrow: keep the long side at 1800 px so the print stays readable."""
    try:
        from PIL import Image, ImageOps
        import io
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        im.thumbnail((edge, edge))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=85)
        return out.getvalue()
    except Exception:  # noqa: BLE001
        return data


async def _read_direct(images: list[bytes], text: str, api_key: str, model: str) -> dict:
    keys = "\n".join(f"- {k}: {v['description']}" for k, v in STRUCTURE.items())
    content: list = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                  "data": base64.b64encode(_small(b)).decode()}} for b in images]
    content.append({"type": "text", "text": text + "\n\nReply with ONE JSON object only (no other text) with these keys "
                    "(lines as a real JSON array of the objects described):\n" + keys})
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post("https://api.anthropic.com/v1/messages", headers={
            "x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": model, "max_tokens": 8000, "messages": [{"role": "user", "content": content}]})
    if r.status_code >= 400:
        raise RuntimeError(f"Anthropic API {r.status_code}: {r.text[:300]}")
    reply = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
    try:
        return json.loads(reply[reply.index("{"): reply.rindex("}") + 1])
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Receipt reply wasn't JSON: {reply[:200]}") from e


async def _read_ha(names: list[str], text: str, entity: str) -> dict:
    data = {"task_name": "Read receipt", "entity_id": entity, "instructions": text, "structure": STRUCTURE,
            "attachments": [{"media_content_id": f"media-source://media_source/local/cellar/labels/{n}",
                             "media_content_type": "image/jpeg"} for n in names]}
    resp = await ha.call_service("ai_task", "generate_data", data, return_response=True, timeout=180)
    return (resp or {}).get("service_response", {}).get("data") or {}


def tidy(raw: dict, wines: dict[int, dict], tier_for_price: Callable) -> dict:
    lines = raw.get("lines") or []
    if isinstance(lines, str):
        try:
            lines = json.loads(lines)
        except Exception:  # noqa: BLE001
            lines = []
    out = []
    for ln in lines if isinstance(lines, list) else []:
        if not isinstance(ln, dict):
            continue
        qty = ln.get("qty")
        try:
            qty = max(1, int(float(qty)))
        except Exception:  # noqa: BLE001
            qty = 1
        unit = _num(ln.get("unit_price"))
        total = _num(ln.get("line_total"))
        if unit is None and total is not None:
            unit = round(total / qty, 2)
        wid = ln.get("wine_id")
        try:
            wid = int(wid) if wid not in (None, "", "null") else None
        except Exception:  # noqa: BLE001
            wid = None
        if wid not in wines:
            wid = None
        drink = ln.get("drink")
        drink = drink if isinstance(drink, bool) else str(drink).lower() in ("true", "yes", "1")
        w = wines.get(wid) if wid else None
        out.append({
            "text": str(ln.get("text") or "")[:200], "product": str(ln.get("product") or "")[:200],
            "qty": qty, "unit_price": unit, "line_total": total, "note": str(ln.get("note") or "")[:120],
            "drink": drink or bool(wid), "wine_id": wid,
            "match": (str(ln.get("match") or "").lower() if wid else ""),
            "current_price": w.get("price") if w else None, "tier": w.get("tier") if w else None,
            "suggested_tier": (tier_for_price(unit) if unit is not None else None),
        })
    return {"retailer": str(raw.get("retailer") or "").strip()[:80], "date": _date(raw.get("date")),
            "total": _num(raw.get("total")), "lines": out}


class LineIn(BaseModel):
    text: str = ""
    wine_id: Optional[int] = None
    qty: int = 1
    unit_price: Optional[float] = None
    set_tier: bool = False


class ApplyIn(BaseModel):
    retailer: str = ""
    date: str = ""
    total: Optional[float] = None
    images: list[str] = Field(default_factory=list)
    lines: list[LineIn] = Field(default_factory=list)


def last_bought(wine_id: int) -> Optional[dict]:
    r = db.row("SELECT r.retailer, r.bought_on, r.created_at, l.unit_price, l.qty FROM receipt_lines l "
               "JOIN receipts r ON r.id=l.receipt_id WHERE l.wine_id=? ORDER BY COALESCE(NULLIF(r.bought_on,''), '') DESC, r.created_at DESC LIMIT 1",
               (wine_id,))
    return dict(r) if r else None


def register(app: FastAPI, *, require_display_or_admin: Callable, require_stock_role: Callable, label_dir: Path,
             opts: dict, tier_for_price: Callable, tiers: list[str]) -> None:
    with db.tx() as c:
        c.executescript(SCHEMA)

    def _wines() -> dict[int, dict]:
        return {w["id"]: w for w in db.rows("SELECT id, producer, name, vintage, category, size_ml, price, tier, starred "
                                            "FROM wines WHERE untracked=0 OR untracked IS NULL")}

    @app.post("/api/receipts/read")
    async def receipt_read(request: Request, images: list[UploadFile] = File(...)):
        """Read one receipt (up to four photos). Changes nothing: the screen shows what it found to check."""
        require_stock_role(require_display_or_admin(request))
        if not images or len(images) > 4:
            raise HTTPException(400, "Send one to four photos of the receipt")
        blobs, names = [], []
        label_dir.mkdir(parents=True, exist_ok=True)
        for f in images:
            b = await f.read()
            if len(b) > 12 * 1024 * 1024:
                raise HTTPException(413, "Photo too large")
            name = f"receipt-{uuid.uuid4().hex}.jpg"
            (label_dir / name).write_bytes(b)
            blobs.append(b)
            names.append(name)
        wines = _wines()
        text = instructions(list(wines.values()))
        try:
            if opts.get("anthropic_api_key") and not ha.MOCK:
                raw = await _read_direct(blobs, text, opts["anthropic_api_key"], opts.get("research_model") or "claude-sonnet-5-5")
            else:
                raw = await _read_ha(names, text, opts["ai_task_entity"])
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"Claude couldn't read the receipt: {e}") from e
        out = tidy(raw, wines, tier_for_price)
        out["images"] = names
        if not out["lines"]:
            out["error"] = "No item lines found. Try a sharper photo, flat and well lit."
        return out

    @app.post("/api/receipts/apply")
    def receipt_apply(request: Request, body: ApplyIn):
        """Save the checked lines: price paid per bottle, the guest level if asked, and the receipt itself."""
        require_stock_role(require_display_or_admin(request))
        from . import curate
        wines = _wines()
        src = "Receipt" + (f": {body.retailer}" if body.retailer else "") + (f", {body.date}" if body.date else "")
        prices = tiers_set = 0
        now = time.time()
        with db.tx() as c:
            cur = c.execute("INSERT INTO receipts(retailer, bought_on, total, images, created_at) VALUES (?,?,?,?,?)",
                            (body.retailer.strip()[:80], _date(body.date), body.total,
                             json.dumps([n for n in body.images if re.fullmatch(r"receipt-[0-9a-f]{32}\.jpg", n)]), now))
            rid = cur.lastrowid
            for ln in body.lines:
                wid = ln.wine_id if ln.wine_id in wines else None
                unit = round(ln.unit_price, 2) if ln.unit_price is not None and ln.unit_price >= 0 else None
                c.execute("INSERT INTO receipt_lines(receipt_id, wine_id, text, qty, unit_price) VALUES (?,?,?,?,?)",
                          (rid, wid, ln.text[:200], max(1, ln.qty), unit))
                if not wid or unit is None:
                    continue
                w = wines[wid]
                if w["price"] is None or abs(float(w["price"]) - unit) >= 0.005:
                    curate._set(c, wid, "price", w["price"], unit, src)
                    prices += 1
                if ln.set_tier and w["tier"] != "private":       # Private is only ever set by hand
                    t = tier_for_price(unit)
                    if t in tiers and t != w["tier"]:
                        curate._set(c, wid, "tier", w["tier"], t, src)
                        tiers_set += 1
        return {"receipt_id": rid, "prices": prices, "tiers": tiers_set}

    @app.get("/api/receipts")
    def receipt_list(request: Request):
        require_display_or_admin(request)
        rows = db.rows("SELECT r.*, (SELECT COUNT(*) FROM receipt_lines l WHERE l.receipt_id=r.id AND l.wine_id IS NOT NULL) AS matched, "
                       "(SELECT COUNT(*) FROM receipt_lines l WHERE l.receipt_id=r.id) AS lines FROM receipts r ORDER BY r.created_at DESC LIMIT 30")
        return {"receipts": [dict(r) for r in rows]}
