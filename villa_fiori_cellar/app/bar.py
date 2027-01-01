"""The bar: guest menu, the draught tap, pouring measures, cocktails and orders.

Registered onto the main app by main.py (bar.register(app, ...)) so it can share
auth helpers and the live-events hub without circular imports.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import db
from . import wine_types as wt, ha
from .tomlist import GUEST_RATINGS

log = logging.getLogger("cellar.bar")

SINGLE_ML = 25
DOUBLE_ML = 50
GLASS_ML = 175        # a standard glass of wine
MIXER_ML = 150        # a splash of mixer with a spirit
PINT_ML = 568
HALF_ML = 284
SLUSHY_GLASS_ML = 260  # Ninja's own serving size
TIERS = ["house", "good", "special", "private"]

GUEST_FIELDS = ["id", "category", "producer", "name", "vintage", "style", "colour", "region", "country",
                "grapes", "abv", "description", "tasting_notes", "food_pairing", "label_image",
                "drink_from", "drink_to", "options", "untracked", "also_mixer",
                "wine_type", "main_grape", "blend", "grape_source", "alcohol_free",
                "profile", "about", "peak_from", "peak_to", "starred"]


# --------------------------------------------------------------------------- stock helpers

PANTRY_SUGGESTIONS = ["lime", "lemon", "orange", "mint", "cream", "egg white", "orange juice", "pineapple juice",
                      "cranberry juice", "apple juice", "tomato juice", "sugar syrup", "grenadine", "angostura bitters",
                      "honey", "coconut cream", "strawberries", "raspberries", "cucumber", "ginger", "espresso",
                      "worcestershire sauce", "tabasco", "milk"]


def pantry() -> list[str]:
    """Kitchen things cocktails can use without counting them (fruit, juice, eggs): ticked on the handheld."""
    try:
        got = json.loads(db.get_setting("pantry", "[]"))
    except Exception:  # noqa: BLE001
        got = []
    return [str(x).strip().lower() for x in got if str(x).strip()]


def in_stock_types() -> set[str]:
    """Ingredient types available right now: styles of items with a full or part bottle in, plus the kitchen."""
    rows = db.rows(
        "SELECT DISTINCT lower(w.style) AS t FROM wines w JOIN bottles b ON b.wine_id=w.id "
        "WHERE w.style != '' AND w.category != 'keg' AND b.status='in' AND (b.level_ml IS NULL OR b.level_ml > 0)")
    return {r["t"] for r in rows} | set(pantry())


def _bottles_for(item_ids: list[int]) -> list[dict]:
    """Bottles to pour from: opened ones first (least left first), then unopened, oldest first."""
    if not item_ids:
        return []
    marks = ",".join("?" * len(item_ids))
    return db.rows(
        f"SELECT b.*, w.size_ml FROM bottles b JOIN wines w ON w.id=b.wine_id "
        f"LEFT JOIN shelves s ON s.id=b.shelf_id LEFT JOIN depots d ON d.id=s.depot_id "
        f"WHERE b.wine_id IN ({marks}) AND b.status='in' "
        f"ORDER BY (b.level_ml IS NULL), b.level_ml, COALESCE(d.serve_first, 0) DESC, b.added_at", tuple(item_ids))


def pour(c, item_ids: list[int], ml: float) -> float:
    """Take ml from these items' bottles, opening new ones as needed. Returns ml actually poured."""
    left = ml
    for b in _bottles_for(item_ids):
        if left <= 0:
            break
        level = b["level_ml"] if b["level_ml"] is not None else float(b["size_ml"] or 700)
        take = min(level, left)
        level -= take
        left -= take
        now = time.time()
        c.execute("UPDATE bottles SET opened_at=COALESCE(opened_at, ?), last_poured_at=? WHERE id=?", (now, now, b["id"]))
        if level <= 1:
            c.execute("UPDATE bottles SET level_ml=0, status='consumed', removed_at=? WHERE id=?", (now, b["id"]))
        else:
            c.execute("UPDATE bottles SET level_ml=? WHERE id=?", (level, b["id"]))
    return ml - left


KEG_LOW_ML = 1200          # about two pints left: time to think about the next keg
_alert_hook = None         # set by register(): sends a message to Peter's phone
_hub_push_all = None       # set by register(): tell every screen something changed


def spare_kegs() -> list[dict]:
    return db.rows("SELECT w.id, w.producer, w.name, COUNT(b.id) AS n FROM wines w JOIN bottles b ON b.wine_id=w.id "
                   "WHERE w.category='keg' AND b.status='in' GROUP BY w.id ORDER BY w.producer, w.name")


def keg_alert(t: dict, left_ml: float) -> None:
    if t.get("kind") == "slushy":
        glasses = int(left_ml // SLUSHY_GLASS_ML)
        msg = f"The slushy machine ({tap_title(t)}) is nearly empty: about {glasses} glass{'es' if glasses != 1 else ''} left."
        log.info("Slushy low: %s", msg)
        if _alert_hook:
            _alert_hook(msg)
        return
    item = db.row("SELECT producer, name FROM wines WHERE id=?", (t["item_id"],)) if t["item_id"] else None
    beer = " ".join(x for x in ((item or {}).get("producer"), (item or {}).get("name")) if x) or "The keg"
    spares = spare_kegs()
    n = sum(s["n"] for s in spares)
    tail = (f"{n} spare keg{'s' if n != 1 else ''} in the store." if n else "There are no spare kegs in the store.")
    msg = f"{beer} on the PerfectDraft has about {left_ml / 1000:.1f} L left. {tail}"
    log.info("Keg low: %s", msg)
    if _alert_hook:
        _alert_hook(msg)


def _title_of(w: dict) -> str:
    return " ".join(x for x in (w["producer"], w["name"] if w["name"] != w["producer"] else "") if x) or "That"


def take_bottle(c, item_id: int) -> bool:
    """Hand over a whole bottle: an unopened one if there is one."""
    b = db.row("SELECT b.id FROM bottles b LEFT JOIN shelves s ON s.id=b.shelf_id LEFT JOIN depots d ON d.id=s.depot_id "
               "WHERE b.wine_id=? AND b.status='in' "
               "ORDER BY (b.level_ml IS NOT NULL), COALESCE(d.serve_first, 0) DESC, b.added_at LIMIT 1", (item_id,))
    if not b:
        return False
    c.execute("UPDATE bottles SET status='consumed', removed_at=? WHERE id=?", (time.time(), b["id"]))
    return True


def items_of_type(t: str) -> list[int]:
    return [r["id"] for r in db.rows("SELECT id FROM wines WHERE lower(style)=?", (t.lower(),))]


def cocktail_out(ck: dict, types: set[str], with_where: bool = False) -> dict:
    ings = json.loads(ck["ingredients"] or "[]")
    missing = [i["type"] for i in ings
               if str(i.get("type", "")).lower() not in types and str(i.get("type", "")).lower() not in ha.ALWAYS_AVAILABLE]
    out = {k: ck[k] for k in ("id", "name", "description", "glass", "method", "garnish")}
    out["label_image"] = ck.get("image") or ""
    out["special"] = bool(ck["special"])
    out["active"] = bool(ck["active"])
    out["ingredients"] = ings
    out["available"] = not missing
    out["missing"] = missing
    if with_where:
        for i in ings:
            t = str(i.get("type", "")).lower()
            if t in ha.ALWAYS_AVAILABLE:
                continue
            ids = items_of_type(t)
            b = _bottles_for(ids)[:1]
            if b:
                w = db.row("SELECT w.producer, w.name, s.name AS shelf, d.name AS depot FROM wines w "
                           "LEFT JOIN bottles bb ON bb.id=? LEFT JOIN shelves s ON s.id=bb.shelf_id "
                           "LEFT JOIN depots d ON d.id=s.depot_id WHERE w.id=?", (b[0]["id"], b[0]["wine_id"]))
                i["bottle"] = " ".join(x for x in (w["producer"], w["name"] if w["name"] != w["producer"] else "") if x)
                i["where"] = f"{w['depot']} · {w['shelf']}" if w["depot"] else "Not on a shelf"
                i["opened"] = b[0]["level_ml"] is not None
    return out


def tap_title(t: dict) -> str:
    """What's in the machine: the keg's beer, or the slushy's name (its own, or the cocktail's)."""
    if t.get("kind") == "slushy":
        if t.get("label"):
            return t["label"]
        ck = db.row("SELECT name FROM cocktails WHERE id=?", (t["cocktail_id"],)) if t.get("cocktail_id") else None
        return ck["name"] if ck else ""
    w = db.row("SELECT producer, name FROM wines WHERE id=?", (t["item_id"],)) if t.get("item_id") else None
    return " ".join(x for x in (w["producer"], w["name"] if w["name"] != w["producer"] else "") if x) if w else ""


def tap_out(t: dict) -> dict:
    left = max(0.0, t["keg_ml"] - t["poured_ml"])
    kind = t.get("kind") or "draught"
    out = {"id": t["id"], "name": t["name"], "kind": kind, "code": t["code"], "keg_ml": t["keg_ml"],
           "poured_ml": round(t["poured_ml"]), "left_ml": round(left), "left_pints": round(left / PINT_ML, 1),
           "left_glasses": int(left // SLUSHY_GLASS_ML), "changed_at": t["changed_at"], "item": None}
    if kind == "slushy":
        name = tap_title(t)
        ck = db.row("SELECT * FROM cocktails WHERE id=?", (t["cocktail_id"],)) if t.get("cocktail_id") else None
        out["label"], out["notes"], out["cocktail_id"] = t.get("label") or "", t.get("notes") or "", t.get("cocktail_id")
        out["image"] = t.get("image") or (ck.get("image") if ck else "") or ""
        if name:
            out["item"] = {**{k: "" for k in GUEST_FIELDS}, "id": None, "category": "slushy", "name": name,
                           "label_image": out["image"],
                           "style": "Frozen", "description": t.get("notes") or (ck["description"] if ck else ""),
                           "ingredients": json.loads(ck["ingredients"] or "[]") if ck else []}
        return out
    item = db.row("SELECT * FROM wines WHERE id=?", (t["item_id"],)) if t["item_id"] else None
    out["item"] = {k: item[k] for k in GUEST_FIELDS} if item else None
    return out


# --------------------------------------------------------------------------- request bodies

class TapIn(BaseModel):
    item_id: Optional[int] = None
    keg_ml: Optional[float] = Field(default=None, ge=1000, le=100000)
    new_keg: bool = False         # also: a new slushy batch
    from_stock: bool = False      # with new_keg: take one keg of item_id out of the store
    label: Optional[str] = Field(default=None, max_length=60)     # slushy: what's in it
    notes: Optional[str] = Field(default=None, max_length=200)
    cocktail_id: Optional[int] = None                            # slushy: made from this recipe (its spirits come off stock)
    empty: bool = False                                          # slushy: finished, nothing in it
    image: Optional[str] = None                                  # slushy: an uploaded picture, or "" to remove
    name: Optional[str] = None
    adjust_left_ml: Optional[float] = None


class LevelIn(BaseModel):
    wine_id: int
    level_ml: float = Field(ge=0)


class PantryIn(BaseModel):
    items: list[str] = Field(default_factory=list)


class GenIn(BaseModel):
    count: int = Field(default=8, ge=1, le=12)


class CocktailPatch(BaseModel):
    active: Optional[bool] = None
    name: Optional[str] = None
    description: Optional[str] = None
    image: Optional[str] = None      # a picture already uploaded (POST /api/pictures), or "" to remove it


class LineIn(BaseModel):
    kind: str
    ref_id: int
    qty: int = Field(default=1, ge=1, le=12)
    serve: str = ""
    mixer_id: Optional[int] = None


class OrderIn(BaseModel):
    guest: str = Field(default="", max_length=40)
    note: str = Field(default="", max_length=200)
    lines: list[LineIn]


class StatusIn(BaseModel):
    status: str


class ScanIn(BaseModel):
    code: str = Field(min_length=1, max_length=80)


class OpenIn(BaseModel):
    open: bool
    guest_level: Optional[str] = None   # what guests can order tonight: house, good or special


class PourIn(BaseModel):
    """A drink poured at the bar without an order: scanned (code) or picked (kind + ref_id)."""
    code: str = ""
    kind: str = ""
    ref_id: Optional[int] = None
    serve: str = ""
    mixer_id: Optional[int] = None
    qty: int = Field(default=1, ge=1, le=24)
    guest: str = Field(default="", max_length=40)


# --------------------------------------------------------------------------- routes

def register(app: FastAPI, *, require_display_or_admin, require_admin, require_stock_role,
             effective_role, hub, opts, web_picture=None, web_pictures=None) -> None:
    import asyncio
    global _alert_hook
    loop_box: dict = {}

    @app.on_event("startup")
    async def _grab_loop() -> None:
        loop_box["loop"] = asyncio.get_running_loop()

    def _hook(msg: str) -> None:
        svc = opts.get("notify_service")
        loop = loop_box.get("loop")
        if svc and loop:
            asyncio.run_coroutine_threadsafe(ha.notify(svc, msg, "The Stagger Inn"), loop)
    _alert_hook = _hook
    global _hub_push_all
    _hub_push_all = hub.push_all

    # ----------------------------------------------------------------- pictures for cocktails and slushies
    searching: set = set()

    async def _picture_for(kind: str, ref: int) -> Optional[str]:
        """Search online for a picture of a cocktail or what's in the slushy machine, and keep it."""
        if not web_picture or (kind, ref) in searching:
            return None
        searching.add((kind, ref))
        try:
            if kind == "cocktail":
                ck = db.row("SELECT * FROM cocktails WHERE id=?", (ref,))
                if not ck:
                    return None
                fields = {"name": ck["name"], "style": ck["glass"] and f"served in a {ck['glass']} glass", "category": "cocktail"}
            else:
                t = db.row("SELECT * FROM taps WHERE id=?", (ref,))
                if not t or not tap_title(t):
                    return None
                fields = {"name": tap_title(t), "style": "frozen slushy", "category": "slushy"}
            got = await web_picture(fields)
            name = got["image"]
            with db.tx() as c:
                if kind == "cocktail":
                    c.execute("UPDATE cocktails SET image=? WHERE id=?", (name, ref))
                else:
                    c.execute("UPDATE taps SET image=? WHERE id=?", (name, ref))
            log.info("Found a picture for %s %s", kind, ref)
            hub.push_all({"type": "menu"})
            return name
        except HTTPException as e:
            log.info("No picture for %s %s: %s", kind, ref, e.detail)
            raise
        finally:
            searching.discard((kind, ref))

    def picture_later(kind: str, ref: int) -> None:
        """Start a picture search in the background (from any thread); errors are only logged."""
        loop = loop_box.get("loop")
        if not loop or not web_picture:
            return

        async def run():
            try:
                await _picture_for(kind, ref)
            except Exception:  # noqa: BLE001
                pass
        asyncio.run_coroutine_threadsafe(run(), loop)

    def _picture_fields(kind: str, ref: int) -> dict:
        if kind == "cocktail":
            ck = db.row("SELECT * FROM cocktails WHERE id=?", (ref,))
            return {"name": ck["name"], "style": ck["glass"] and f"served in a {ck['glass']} glass", "category": "cocktail"}
        t = db.row("SELECT * FROM taps WHERE id=?", (ref,))
        return {"name": tap_title(t), "style": "frozen slushy", "category": "slushy"}

    @app.post("/api/cocktails/{cid}/picture")
    async def cocktail_picture(request: Request, cid: int, choices: int = 0):
        require_stock_role(require_display_or_admin(request))
        if not db.row("SELECT 1 FROM cocktails WHERE id=?", (cid,)):
            raise HTTPException(404, "No such cocktail")
        if choices and web_pictures:
            return await web_pictures(_picture_fields("cocktail", cid))
        return {"image": await _picture_for("cocktail", cid)}

    @app.post("/api/taps/{tap_id}/picture")
    async def tap_picture(request: Request, tap_id: int, choices: int = 0):
        require_stock_role(require_display_or_admin(request))
        t = db.row("SELECT * FROM taps WHERE id=?", (tap_id,))
        if not t or t["kind"] != "slushy":
            raise HTTPException(404, "Pictures are for the slushy machine")
        if not tap_title(t):
            raise HTTPException(409, "The slushy machine is empty")
        if choices and web_pictures:
            return await web_pictures(_picture_fields("tap", tap_id))
        return {"image": await _picture_for("tap", tap_id)}

    def is_guest_or_service(d: Optional[dict]) -> None:
        if d is None:
            return
        if effective_role(d) not in ("bar_guest", "bar_service"):
            raise HTTPException(403, "This screen isn't a bar screen right now")

    def push_service(event: dict) -> None:
        for d in db.rows("SELECT * FROM displays WHERE claimed=1"):
            if effective_role(d) == "bar_service":
                hub.push(d["key"], event)

    # ----------------------------------------------------------------- menu

    def allowed_tiers(d: Optional[dict]) -> list[str]:
        """Guests (phones, the guest door, the bar iPad) see up to tonight's level; the handheld and the
        kitchen screen see everything, Private included, so they can pour anything."""
        if d is None or (not d.get("phone") and effective_role(d) == "bar_service"):
            return list(TIERS)
        level = db.get_setting("guest_level", "good")
        return TIERS[: TIERS.index(level) + 1] if level in ("house", "good", "special") else ["house"]

    @app.get("/api/menu")
    def menu(request: Request):
        d = require_display_or_admin(request)
        if d and d.get("phone") and db.get_setting("bar_open", "1") != "1":
            return {"bar_open": False, "cocktails": [], "wine": [], "beer": [], "cider": [], "spirit": [], "soft": [], "taps": [], "mixers": [],
                    "open_wines": []}
        is_guest_or_service(d)
        allowed = allowed_tiers(d)
        year = time.localtime().tm_year
        marks = ",".join("?" * len(allowed))
        rows = db.rows(
            f"SELECT w.*, (SELECT COUNT(*) FROM bottles b WHERE b.wine_id=w.id AND b.status='in' "
            f"AND (b.level_ml IS NULL OR b.level_ml > 0)) AS n FROM wines w "
            f"WHERE w.tier IN ({marks}) ORDER BY w.producer, w.name", tuple(allowed))
        groups: dict[str, list] = {"wine": [], "beer": [], "cider": [], "spirit": [], "soft": []}
        mixers = []
        for w in rows:
            if w["n"] <= 0 and not w["untracked"]:
                continue
            item = {k: w[k] for k in GUEST_FIELDS}
            item["alcohol_free"] = bool(w["alcohol_free"])
            if w["category"] == "wine":
                ti = wt.type_info(w["wine_type"])
                item["section"], item["type_label"] = ti["section"], ti["label"]
                item["wine_type"] = w["wine_type"] or ""
                item["pours"] = wt.pours_for(w["wine_type"])
                item["window"], item["window_text"] = wt.window_status(w)
                item["tom"] = GUEST_RATINGS.get(w["tom_verdict"], "")     # only his best two: nobody's offered an Arse
                try:
                    item["acclaim"] = wt.guest_acclaim(json.loads(w["acclaim"] or "[]"))
                except Exception:  # noqa: BLE001
                    item["acclaim"] = []
                try:
                    item["ready"] = int(w["drink_from"] or 0) <= year <= int(w["drink_to"] or 9999)
                except ValueError:
                    item["ready"] = None
            if w["category"] == "mixer":
                mixers.append({"id": w["id"], "name": w["style"] or w["name"], "brand": w["producer"]})
            elif w["category"] in groups:
                groups[w["category"]].append(item)
                if w["category"] == "soft" and w["also_mixer"] and (w["n"] > 0 or w["untracked"]):
                    # A cola is a soft drink on its own and a mixer with a spirit: "With Coca-Cola".
                    mixers.append({"id": w["id"], "name": w["producer"] or w["name"], "brand": ""})
        # Wine already open: guests are nudged towards these so fewer bottles get opened.
        open_rows = db.rows(
            "SELECT b.wine_id, SUM(b.level_ml) AS ml, MIN(b.opened_at) AS since FROM bottles b JOIN wines w ON w.id=b.wine_id "
            "WHERE w.category='wine' AND b.status='in' AND b.level_ml > 0 GROUP BY b.wine_id")
        opened = {r["wine_id"]: r["ml"] for r in open_rows}
        since = {r["wine_id"]: r["since"] for r in open_rows}
        open_wines = []
        for it in groups["wine"]:
            ml = opened.get(it["id"]) or 0
            glasses = int(ml // wt.glass_ml(it.get("wine_type") or ""))
            it["open"] = glasses > 0
            it["glasses_left"] = glasses
            if glasses > 0 and since.get(it["id"]):
                days = (time.time() - since[it["id"]]) / 86400
                keeps = wt.type_info(it.get("wine_type") or "")["keeps"]
                it["open_days"] = round(days, 1)
                it["open_state"] = "past" if days >= keeps else "last" if days >= keeps - 1 else "ok"
            if glasses > 0:
                open_wines.append(it["id"])
        rank = {k: n for n, (k, _) in enumerate(wt.SECTIONS)}
        by_id = {it["id"]: it for it in groups["wine"]}
        open_wines.sort(key=lambda i: (rank.get(by_id[i].get("section"), 9), by_id[i].get("producer") or ""))
        groups["wine"].sort(key=lambda it: (rank.get(it.get("section"), 9), not it.get("open"), it.get("producer") or ""))
        types = in_stock_types()
        cocktails = [cocktail_out(c, types) for c in db.rows("SELECT * FROM cocktails WHERE active=1 ORDER BY special DESC, name")]
        taps = [tap_out(t) for t in db.rows("SELECT * FROM taps ORDER BY id")]
        taps = [t for t in taps if t["item"] and t["left_ml"] > 0]
        return {"bar_open": db.get_setting("bar_open", "1") == "1",
                "cocktails": [c for c in cocktails if c["available"]],
                "wine": groups["wine"], "beer": groups["beer"], "cider": groups["cider"], "spirit": groups["spirit"],
                "soft": groups["soft"], "taps": taps, "mixers": mixers, "open_wines": open_wines,
                "glass_ml": GLASS_ML, "wine_sections": [{"key": k, "name": n} for k, n in wt.SECTIONS]}

    # ----------------------------------------------------------------- tap


    @app.get("/api/taps")
    def taps(request: Request):
        require_display_or_admin(request)
        return {"taps": [tap_out(t) for t in db.rows("SELECT * FROM taps ORDER BY id")]}

    @app.patch("/api/taps/{tap_id}")
    def tap_patch(request: Request, tap_id: int, body: TapIn):
        require_stock_role(require_display_or_admin(request))
        t = db.row("SELECT * FROM taps WHERE id=?", (tap_id,))
        if not t:
            raise HTTPException(404, "No such tap")
        if t["kind"] == "slushy":
            return _slushy_patch(t, body)
        with db.tx() as c:
            if body.item_id is not None:
                if body.item_id and not db.row("SELECT 1 FROM wines WHERE id=?", (body.item_id,)):
                    raise HTTPException(404, "No such drink")
                c.execute("UPDATE taps SET item_id=? WHERE id=?", (body.item_id or None, tap_id))
            if body.keg_ml is not None:
                c.execute("UPDATE taps SET keg_ml=? WHERE id=?", (body.keg_ml, tap_id))
            if body.new_keg:
                if body.from_stock:
                    item = body.item_id or t["item_id"]
                    if not item or not take_bottle(c, item):
                        raise HTTPException(409, "There are no kegs of that in the store")
                    c.execute("UPDATE taps SET keg_ml=? WHERE id=?", (db.KEG_ML, tap_id))
                c.execute("UPDATE taps SET poured_ml=0, changed_at=? WHERE id=?", (time.time(), tap_id))
            if body.adjust_left_ml is not None:
                keg = body.keg_ml or t["keg_ml"]
                c.execute("UPDATE taps SET poured_ml=? WHERE id=?", (max(0, keg - body.adjust_left_ml), tap_id))
            if body.name:
                c.execute("UPDATE taps SET name=? WHERE id=?", (body.name.strip(), tap_id))
        hub.push_all({"type": "menu"})
        return tap_out(db.row("SELECT * FROM taps WHERE id=?", (tap_id,)))

    def _slushy_patch(t: dict, body: TapIn):
        """The slushy machine: a new batch (a cocktail from the menu, or anything you name), litres left, or empty."""
        tap_id = t["id"]
        with db.tx() as c:
            if body.empty:
                c.execute("UPDATE taps SET label='', notes='', cocktail_id=NULL, poured_ml=keg_ml, changed_at=? WHERE id=?",
                          (time.time(), tap_id))
            if body.new_keg:
                label = (body.label or "").strip()
                ck = db.row("SELECT * FROM cocktails WHERE id=?", (body.cocktail_id,)) if body.cocktail_id else None
                if body.cocktail_id and not ck:
                    raise HTTPException(404, "No such cocktail")
                if not label and not ck:
                    raise HTTPException(400, "Say what's in the slushy machine")
                batch = body.keg_ml or t["keg_ml"] or db.SLUSHY_ML
                same = (label or (ck["name"] if ck else "")).lower() == (tap_title(t) or "").lower()
                c.execute("UPDATE taps SET label=?, notes=?, cocktail_id=?, keg_ml=?, poured_ml=0, changed_at=?, image=? WHERE id=?",
                          (label if not ck or label != ck["name"] else "", (body.notes or "").strip(), ck["id"] if ck else None,
                           batch, time.time(), t["image"] if same else "", tap_id))
                if ck:   # scale the recipe up to the batch and take its spirits and mixers off stock
                    ings = [i for i in json.loads(ck["ingredients"] or "[]") if i.get("ml")]
                    total = sum(float(i["ml"]) for i in ings) or 1
                    for i in ings:
                        typ = str(i.get("type", "")).lower()
                        if typ not in ha.ALWAYS_AVAILABLE:
                            pour(c, items_of_type(typ), float(i["ml"]) * batch / total)
            elif body.keg_ml is not None:
                c.execute("UPDATE taps SET keg_ml=? WHERE id=?", (body.keg_ml, tap_id))
            if body.adjust_left_ml is not None:
                keg = body.keg_ml or t["keg_ml"]
                c.execute("UPDATE taps SET poured_ml=? WHERE id=?", (max(0, keg - body.adjust_left_ml), tap_id))
            if body.image is not None:
                c.execute("UPDATE taps SET image=? WHERE id=?", (body.image, tap_id))
        hub.push_all({"type": "menu"})
        if body.new_keg and body.image is None:
            now = db.row("SELECT * FROM taps WHERE id=?", (tap_id,))
            ck = db.row("SELECT image FROM cocktails WHERE id=?", (now["cocktail_id"],)) if now["cocktail_id"] else None
            if not now["image"] and not (ck and ck["image"]):
                picture_later("tap", tap_id)
        if body.new_keg:
            from . import levels
            levels.check()
        return tap_out(db.row("SELECT * FROM taps WHERE id=?", (tap_id,)))

    # ----------------------------------------------------------------- spirit levels


    @app.post("/api/bottles/level")
    def bottle_level(request: Request, body: LevelIn):
        """Correct the level of the opened bottle by eye (opens one if none is open)."""
        require_stock_role(require_display_or_admin(request))
        b = db.row("SELECT * FROM bottles WHERE wine_id=? AND status='in' ORDER BY (level_ml IS NULL), added_at LIMIT 1",
                   (body.wine_id,))
        if not b:
            raise HTTPException(404, "None of these in stock")
        with db.tx() as c:
            if body.level_ml <= 1:
                c.execute("UPDATE bottles SET level_ml=0, status='consumed', removed_at=? WHERE id=?",
                          (time.time(), b["id"]))
            else:
                c.execute("UPDATE bottles SET level_ml=?, opened_at=COALESCE(opened_at, ?) WHERE id=?",
                          (body.level_ml, time.time(), b["id"]))
        hub.push_all({"type": "menu"})
        from . import levels
        levels.check()
        return {"ok": True}

    # ----------------------------------------------------------------- cocktails

    @app.get("/api/cocktails")
    def cocktails(request: Request):
        require_stock_role(require_display_or_admin(request))
        types = in_stock_types()
        return {"cocktails": [cocktail_out(c, types) for c in db.rows("SELECT * FROM cocktails ORDER BY special DESC, name")],
                "types": sorted(types)}


    @app.get("/api/pantry")
    def pantry_get(request: Request):
        require_stock_role(require_display_or_admin(request))
        have = pantry()
        return {"have": have, "suggestions": PANTRY_SUGGESTIONS + [x for x in have if x not in PANTRY_SUGGESTIONS]}

    @app.put("/api/pantry")
    def pantry_put(request: Request, body: PantryIn):
        require_stock_role(require_display_or_admin(request))
        items = []
        for x in body.items:
            x = str(x).strip().lower()[:40]
            if x and x not in items:
                items.append(x)
        db.set_setting("pantry", json.dumps(items[:60]))
        hub.push_all({"type": "menu"})     # cocktails that need these may be makeable now
        return {"have": items}

    @app.post("/api/cocktails/generate")
    async def cocktails_generate(request: Request, body: GenIn):
        require_stock_role(require_display_or_admin(request))
        types = sorted(in_stock_types())
        spirits = db.rows("SELECT DISTINCT w.style FROM wines w JOIN bottles b ON b.wine_id=w.id "
                          "WHERE w.category IN ('spirit','wine') AND w.style!='' AND b.status='in'")
        if not spirits:
            raise HTTPException(400, "Add some spirits (with their style) first; Claude builds cocktails from them.")
        existing = [r["name"] for r in db.rows("SELECT name FROM cocktails")]
        t0 = time.time()
        # A few at a time: asking for eight in one go ran Claude past its reply length and nothing came back.
        recipes, failed = [], None
        want = max(1, body.count)
        while len(recipes) < want:
            try:
                got = await ha.write_cocktails(types, existing + [r["name"] for r in recipes], opts["ai_task_entity"],
                                               min(3, want - len(recipes)))
            except Exception as e:  # noqa: BLE001
                log.warning("Cocktail writing failed: %s", e)
                failed = e
                break
            seen = {e.lower() for e in existing} | {r["name"].strip().lower() for r in recipes}
            new = [r for r in got if r["name"].strip().lower() not in seen]
            if not new:
                break       # nothing new came back: that's all Claude can make from what's in stock
            recipes += new
        if not recipes and failed is not None:
            raise HTTPException(502, "Claude couldn't write cocktails this time. Try again.")
        added = []
        with db.tx() as c:
            for r in recipes:
                if r["name"].strip().lower() in {e.lower() for e in existing}:
                    continue
                cur = c.execute(
                    "INSERT INTO cocktails(name, description, glass, method, garnish, ingredients, special, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (r["name"].strip(), str(r.get("description", "")), str(r.get("glass", "")),
                     str(r.get("method", "")), str(r.get("garnish", "")),
                     json.dumps(r["ingredients"], ensure_ascii=False), 1 if r.get("special") else 0, time.time()))
                added.append(cur.lastrowid)
        log.info("Claude wrote %d cocktails in %.1f s", len(added), time.time() - t0)
        hub.push_all({"type": "menu"})

        async def pictures():   # one at a time, in the background
            for cid in added:
                try:
                    await _picture_for("cocktail", cid)
                except Exception:  # noqa: BLE001
                    pass
        asyncio.create_task(pictures())
        return {"added": len(added)}


    @app.patch("/api/cocktails/{cid}")
    def cocktail_patch(request: Request, cid: int, body: CocktailPatch):
        require_stock_role(require_display_or_admin(request))
        with db.tx() as c:
            if body.active is not None:
                c.execute("UPDATE cocktails SET active=? WHERE id=?", (1 if body.active else 0, cid))
            if body.name:
                c.execute("UPDATE cocktails SET name=? WHERE id=?", (body.name.strip(), cid))
            if body.description is not None:
                c.execute("UPDATE cocktails SET description=? WHERE id=?", (body.description, cid))
            if body.image is not None:
                c.execute("UPDATE cocktails SET image=? WHERE id=?", (body.image, cid))
        hub.push_all({"type": "menu"})
        return {"ok": True}

    @app.delete("/api/cocktails/{cid}")
    def cocktail_delete(request: Request, cid: int):
        require_stock_role(require_display_or_admin(request))
        with db.tx() as c:
            c.execute("DELETE FROM cocktails WHERE id=?", (cid,))
        hub.push_all({"type": "menu"})
        return {"ok": True}

    # ----------------------------------------------------------------- orders



    def _line_name(l: LineIn, allowed: Optional[list[str]] = None) -> str:
        if l.kind == "cocktail":
            ck = db.row("SELECT name, active FROM cocktails WHERE id=?", (l.ref_id,))
            if not ck or not ck["active"]:
                raise HTTPException(409, "That cocktail isn't on the menu any more")
            return ck["name"]
        if l.kind == "tap":
            t = db.row("SELECT * FROM taps WHERE id=?", (l.ref_id,))
            name = tap_title(t) if t else ""
            if not name or t["keg_ml"] - t["poured_ml"] <= 0:
                raise HTTPException(409, "The slushy machine is empty" if t and t["kind"] == "slushy" else "Nothing on tap at the moment")
            return name
        w = db.row("SELECT * FROM wines WHERE id=?", (l.ref_id,))
        if not w:
            raise HTTPException(404, "No such drink")
        if w["tier"] not in (allowed or TIERS[:3]):
            raise HTTPException(403, "That isn't on tonight's menu")
        return " ".join(x for x in (w["producer"], w["name"] if w["name"] != w["producer"] else "", w["vintage"]) if x)

    def order_out(o: dict, detail: bool = False) -> dict:
        lines = db.rows("SELECT * FROM order_lines WHERE order_id=? ORDER BY id", (o["id"],))
        types = in_stock_types() if detail else set()
        out_lines = []
        for l in lines:
            item = dict(l)
            if l["mixer_id"]:
                m = db.row("SELECT category, producer, style, name FROM wines WHERE id=?", (l["mixer_id"],))
                item["mixer"] = ((m["producer"] or m["name"]) if m["category"] == "soft" else (m["style"] or m["name"])) if m else ""
            if detail and l["kind"] == "cocktail":
                ck = db.row("SELECT * FROM cocktails WHERE id=?", (l["ref_id"],))
                if ck:
                    item["recipe"] = cocktail_out(ck, types, with_where=True)
            if detail and l["kind"] == "item":
                w = db.row("SELECT w.category, w.label_image FROM wines w WHERE w.id=?", (l["ref_id"],))
                loc = db.row("SELECT s.name AS shelf, d.name AS depot FROM bottles b JOIN shelves s ON s.id=b.shelf_id "
                             "JOIN depots d ON d.id=s.depot_id WHERE b.wine_id=? AND b.status='in' "
                             "ORDER BY (b.level_ml IS NULL), b.added_at LIMIT 1", (l["ref_id"],))
                item["category"] = w["category"] if w else ""
                item["where"] = f"{loc['depot']} · {loc['shelf']}" if loc else ""
            out_lines.append(item)
        src = db.row("SELECT phone FROM displays WHERE id=?", (o["display_id"],)) if o.get("display_id") else None
        from . import sessions
        return {**o, "lines": out_lines, "phone": bool(src and src["phone"]), "via": sessions.via_of(o)}

    wake_ents: dict = {}

    async def _wake_service_screens() -> None:
        """A new order turns the handheld's screen back on (Fully, through Home Assistant): a sleeping screen
        shows nothing. On the handheld "screen on" alone does nothing once the power button has turned the
        screen off; bringing Fully to the front wakes it, and "screen on" keeps it on. Both are sent at once,
        with the entity names remembered, so the screen comes on close to the chime."""
        woke = False
        for d in db.rows("SELECT * FROM displays WHERE claimed=1 AND phone=0"):
            if effective_role(d) != "bar_service" or d["kind"] != "fully" or not d["fully_device"]:
                continue
            t0 = time.time()
            try:
                dev = d["fully_device"]
                if dev not in wake_ents or not wake_ents[dev][0]:
                    wake_ents[dev] = (await ha.fully_entity(dev, "screen", "switch"),
                                      await ha.fully_entity(dev, "bring_to_foreground", "button"))
                screen, front = wake_ents[dev]
                if not screen:
                    continue

                async def on_after(delay: float) -> None:
                    await asyncio.sleep(delay)
                    await ha.call_service("switch", "turn_on", {"entity_id": screen})
                jobs = [on_after(0.25)]
                if front:
                    jobs.append(ha.call_service("button", "press", {"entity_id": front}))
                await asyncio.gather(*jobs)
                woke = True
                log.info("Woke %s for a new order in %.1f s", d.get("name"), time.time() - t0)
            except Exception as e:  # noqa: BLE001
                wake_ents.pop(d["fully_device"], None)
                log.info("Couldn't wake %s for a new order: %s", d.get("name"), e)
        if woke:
            await asyncio.sleep(1.0)            # the page needs a moment to come back to life
            push_service({"type": "orders"})

    def _push_order(o_id: int, new: bool = False) -> None:
        o = db.row("SELECT * FROM orders WHERE id=?", (o_id,))
        if not o:
            return
        push_service({"type": "orders"})
        loop = loop_box.get("loop")
        if new and loop:
            asyncio.run_coroutine_threadsafe(_wake_service_screens(), loop)
        if o["display_id"]:
            d = db.row("SELECT key FROM displays WHERE id=?", (o["display_id"],))
            if d:
                hub.push(d["key"], {"type": "order-status", "id": o_id, "status": o["status"]})

    @app.post("/api/orders")
    def order_create(request: Request, body: OrderIn):
        d = require_display_or_admin(request)
        is_guest_or_service(d)
        if db.get_setting("bar_open", "1") != "1" and d is not None:     # the kitchen till takes orders anyway
            raise HTTPException(409, "The bar is closed")
        if not body.lines:
            raise HTTPException(400, "Nothing in the order")
        from . import phone
        phone.check_order_rate(d)
        allowed = allowed_tiers(d)
        named = [(l, _line_name(l, allowed)) for l in body.lines]
        t = time.time()
        with db.tx() as c:
            from . import sessions
            cur = c.execute("INSERT INTO orders(guest, note, status, display_id, created_at, updated_at, session_id) "
                            "VALUES (?,?,?,?,?,?,?)",
                            (body.guest.strip(), body.note.strip(), "new", d["id"] if d else None, t, t, sessions.current_id()))
            oid = cur.lastrowid
            for l, name in named:
                c.execute("INSERT INTO order_lines(order_id, kind, ref_id, name, serve, mixer_id, qty) "
                          "VALUES (?,?,?,?,?,?,?)", (oid, l.kind, l.ref_id, name, l.serve, l.mixer_id, l.qty))
        _push_order(oid, new=True)
        return order_out(db.row("SELECT * FROM orders WHERE id=?", (oid,)))

    @app.get("/api/orders")
    def orders_list(request: Request, scope: str = "open"):
        d = require_display_or_admin(request)
        if d is not None and effective_role(d) != "bar_service":
            raise HTTPException(403, "Only the bar service screen sees the order queue")
        if scope == "open":
            rows = db.rows("SELECT * FROM orders WHERE status IN ('new','making','ready') ORDER BY created_at")
        else:
            rows = db.rows("SELECT * FROM orders ORDER BY created_at DESC LIMIT 50")
        return {"orders": [order_out(o, detail=True) for o in rows]}

    @app.get("/api/orders/mine")
    def orders_mine(request: Request):
        d = require_display_or_admin(request)
        if d is None:
            return {"orders": []}
        rows = db.rows("SELECT * FROM orders WHERE display_id=? AND created_at > ? ORDER BY created_at DESC",
                       (d["id"], time.time() - 6 * 3600))
        return {"orders": [order_out(o) for o in rows]}

    def _deduct(c, l: dict) -> None:
        qty = l["qty"] or 1
        if l["kind"] == "cocktail":
            ck = db.row("SELECT ingredients FROM cocktails WHERE id=?", (l["ref_id"],))
            for i in json.loads(ck["ingredients"]) if ck else []:
                ml = i.get("ml")
                t = str(i.get("type", "")).lower()
                if ml and t not in ha.ALWAYS_AVAILABLE:
                    pour(c, items_of_type(t), float(ml) * qty)
            return
        if l["kind"] == "tap":
            t = db.row("SELECT * FROM taps WHERE id=?", (l["ref_id"],))
            slushy = bool(t and t["kind"] == "slushy")
            ml = (SLUSHY_GLASS_ML if slushy else HALF_ML if l["serve"] == "half" else PINT_ML) * qty
            c.execute("UPDATE taps SET poured_ml = MIN(keg_ml, poured_ml + ?) WHERE id=?", (ml, l["ref_id"]))
            if t:
                before = t["keg_ml"] - t["poured_ml"]
                after = before - ml
                low = 2 * SLUSHY_GLASS_ML if slushy else KEG_LOW_ML
                if before >= low > after:
                    keg_alert(t, max(0, after))
            return
        w = db.row("SELECT category, untracked, wine_type FROM wines WHERE id=?", (l["ref_id"],))
        if w and w["untracked"]:
            return          # coffee, tea, water: always available, nothing to count
        cat = w["category"] if w else ""
        if cat == "wine" and wt.is_glass(l["serve"]):
            pour(c, [l["ref_id"]], wt.serve_ml(l["serve"], w["wine_type"]) * qty)
        elif cat == "spirit":
            pour(c, [l["ref_id"]], (DOUBLE_ML if "double" in l["serve"] else SINGLE_ML) * qty)
            if l["mixer_id"] and not (db.row("SELECT untracked FROM wines WHERE id=?", (l["mixer_id"],)) or {}).get("untracked"):
                pour(c, [l["mixer_id"]], MIXER_ML * qty)
        else:
            for _ in range(qty):
                take_bottle(c, l["ref_id"])


    def make_line(oid: int, l: dict) -> dict:
        """Mark one drink made: take it off stock, move the order on, tell the guest's screen."""
        lid = l["id"]
        with db.tx() as c:
            _deduct(c, l)
            c.execute("UPDATE order_lines SET made=1 WHERE id=?", (lid,))
            left = c.execute("SELECT COUNT(*) FROM order_lines WHERE order_id=? AND made=0", (oid,)).fetchone()[0]
            c.execute("UPDATE orders SET status=?, updated_at=? WHERE id=?",
                      ("ready" if left == 0 else "making", time.time(), oid))
        hub.push_all({"type": "menu"})
        _push_order(oid)
        from . import levels
        levels.check()
        return order_out(db.row("SELECT * FROM orders WHERE id=?", (oid,)), detail=True)

    def require_service(request: Request):
        d = require_display_or_admin(request)
        if d is not None and effective_role(d) != "bar_service":
            raise HTTPException(403, "Only the bar service screen makes drinks")
        return d

    @app.post("/api/orders/{oid}/lines/{lid}/made")
    def line_made(request: Request, oid: int, lid: int):
        require_service(request)
        l = db.row("SELECT * FROM order_lines WHERE id=? AND order_id=?", (lid, oid))
        if not l:
            raise HTTPException(404, "No such drink in this order")
        if l["made"]:
            return order_out(db.row("SELECT * FROM orders WHERE id=?", (oid,)), detail=True)
        return make_line(oid, l)

    @app.post("/api/orders/scan")
    def order_scan(request: Request, body: ScanIn):
        """Serve by scanning: a bottle's barcode or the PerfectDraft's label marks the oldest waiting drink
        of that kind as made. Nothing waiting for it: say so, and say what it was."""
        require_service(request)
        code = body.code.strip()
        tap = db.row("SELECT * FROM taps WHERE code=?", (code.upper(),))
        item = None if tap else db.row("SELECT * FROM wines WHERE barcode=?", (code,))
        if not tap and not item:
            shelf = db.row("SELECT 1 FROM shelves WHERE code=?", (code.upper(),))
            return {"served": False, "reason": "shelf" if shelf else "unknown", "code": code}
        kind, ref = ("tap", tap["id"]) if tap else ("item", item["id"])
        l = db.row("SELECT l.* FROM order_lines l JOIN orders o ON o.id=l.order_id "
                   "WHERE o.status IN ('new','making') AND l.made=0 AND l.kind=? AND l.ref_id=? "
                   "ORDER BY o.created_at, l.id LIMIT 1", (kind, ref))
        title = (tap_title(tap) if tap else " ".join(x for x in (item["producer"], item["name"]) if x)) or "That"
        if not l:
            return {"served": False, "reason": "not_ordered", "kind": kind, "title": title,
                    "item_id": item["id"] if item else None, "tap_id": tap["id"] if tap else None}
        o = make_line(l["order_id"], l)
        return {"served": True, "title": title, "guest": o["guest"] or "Guest", "serve": l["serve"], "qty": l["qty"],
                "order": o}

    @app.post("/api/pour")
    def pour_now(request: Request, body: PourIn):
        """Friends walk in, or Peter grabs a beer: take it straight off stock and log it, no order needed.
        Works with the bar closed. Answers what it needs if the serve isn't given (glass or bottle, etc.)."""
        d = require_service(request)
        kind, ref = body.kind, body.ref_id
        if body.code:
            code = body.code.strip()
            tap = db.row("SELECT * FROM taps WHERE code=?", (code.upper(),))
            item = None if tap else db.row("SELECT * FROM wines WHERE barcode=?", (code,))
            if not tap and not item:
                shelf = db.row("SELECT 1 FROM shelves WHERE code=?", (code.upper(),))
                return {"poured": False, "reason": "shelf" if shelf else "unknown", "code": code}
            kind, ref = ("tap", tap["id"]) if tap else ("item", item["id"])
        if kind not in ("item", "tap", "cocktail") or not ref:
            raise HTTPException(400, "Scan something or pick a drink")
        # Work out the name, and whether we must ask how it's served.
        if kind == "tap":
            t = db.row("SELECT * FROM taps WHERE id=?", (ref,))
            name = tap_title(t) if t else ""
            if not name or t["keg_ml"] - t["poured_ml"] <= 0:
                raise HTTPException(409, "The slushy machine is empty" if t and t["kind"] == "slushy"
                                    else "Nothing on the PerfectDraft at the moment")
            if t["kind"] == "slushy":
                choices = []
                body.serve = body.serve or "glass"
            else:
                choices = [["pint", "Pint"], ["half", "Half"]]
        elif kind == "cocktail":
            ck = db.row("SELECT name FROM cocktails WHERE id=?", (ref,))
            if not ck:
                raise HTTPException(404, "No such cocktail")
            name, choices = ck["name"], []
        else:
            w = db.row("SELECT * FROM wines WHERE id=?", (ref,))
            if not w:
                raise HTTPException(404, "No such drink")
            if w["category"] == "keg":
                raise HTTPException(409, "That's a keg. Put it on the PerfectDraft, then scan the machine's label")
            if not w["untracked"] and not db.row("SELECT 1 FROM bottles WHERE wine_id=? AND status='in' AND (level_ml IS NULL OR level_ml > 0)", (ref,)):
                return {"poured": False, "reason": "none_left", "title": _title_of(w)}
            name = " ".join(x for x in (w["producer"], w["name"] if w["name"] != w["producer"] else "", w["vintage"]) if x)
            opts = [o.strip() for o in (w["options"] or "").split(",") if o.strip()]
            choices = [[o, o] for o in opts] or (
                [[p[0], p[1]] for p in wt.pours_for(w["wine_type"])] if w["category"] == "wine" else
                {"spirit": [["single", "Single"], ["double", "Double"]]}.get(w["category"], []))
        if kind == "item" and w["category"] == "wine" and body.serve.split(" · ")[0].lower() == "glass":
            # An older screen asking for "a glass": the medium glass, or this wine's usual pour (a flute of fizz).
            keys = [c[0] for c in choices]
            body.serve = "175 ml" if "175 ml" in keys else keys[0]
        if choices and body.serve.split(" · ")[0] not in [c[0] for c in choices]:
            return {"poured": False, "reason": "choose", "kind": kind, "ref_id": ref, "title": name, "choices": choices}
        t0 = time.time()
        with db.tx() as c:
            from . import sessions
            cur = c.execute("INSERT INTO orders(guest, note, status, display_id, created_at, updated_at, source, session_id) "
                            "VALUES (?,?,?,?,?,?,?,?)", (body.guest.strip() or "Bar", "", "making", d["id"] if d else None, t0, t0, "bar",
                                                         sessions.current_id()))
            oid = cur.lastrowid
            lid = c.execute("INSERT INTO order_lines(order_id, kind, ref_id, name, serve, mixer_id, qty) VALUES (?,?,?,?,?,?,?)",
                            (oid, kind, ref, name, body.serve, body.mixer_id, body.qty)).lastrowid
        make_line(oid, db.row("SELECT * FROM order_lines WHERE id=?", (lid,)))
        with db.tx() as c:
            c.execute("UPDATE orders SET status='done', updated_at=? WHERE id=?", (time.time(), oid))
        push_service({"type": "orders"})
        return {"poured": True, "title": name, "serve": body.serve, "qty": body.qty, "guest": body.guest.strip() or "Bar", "order_id": oid}

    def _unpour(c, item_ids: list[int], ml: float) -> None:
        """Put ml back into the bottle these items were last poured from (reopening it if that emptied it)."""
        if not item_ids or ml <= 0:
            return
        marks = ",".join("?" * len(item_ids))
        b = db.row(f"SELECT b.*, w.size_ml FROM bottles b JOIN wines w ON w.id=b.wine_id WHERE b.wine_id IN ({marks}) "
                   f"AND b.last_poured_at IS NOT NULL AND b.check_id IS NULL AND (b.status='in' OR b.removed_at > ?) "
                   f"ORDER BY b.last_poured_at DESC LIMIT 1", (*item_ids, time.time() - 16 * 3600))
        if not b:
            return
        size = float(b["size_ml"] or 700)
        level = min(size, (b["level_ml"] or 0) + ml)
        c.execute("UPDATE bottles SET level_ml=?, status='in', removed_at=NULL WHERE id=?",
                  (None if level >= size - 1 and not b["opened_at"] else level, b["id"]))

    @app.post("/api/pour/{oid}/undo")
    def pour_undo(request: Request, oid: int):
        """Take back a drink poured on the handheld by mistake: put it back on stock and forget it was poured."""
        require_service(request)
        o = db.row("SELECT * FROM orders WHERE id=? AND source='bar'", (oid,))
        if not o:
            raise HTTPException(404, "That pour isn't there any more")
        if o["created_at"] < time.time() - 16 * 3600:
            raise HTTPException(409, "Only tonight's pours can be taken back")
        lines = db.rows("SELECT * FROM order_lines WHERE order_id=?", (oid,))
        with db.tx() as c:
            for l in lines:
                if not l["made"]:
                    continue
                qty = l["qty"] or 1
                if l["kind"] == "tap":
                    t = db.row("SELECT * FROM taps WHERE id=?", (l["ref_id"],))
                    if t:
                        ml = (SLUSHY_GLASS_ML if t["kind"] == "slushy" else HALF_ML if l["serve"] == "half" else PINT_ML) * qty
                        c.execute("UPDATE taps SET poured_ml = MAX(0, poured_ml - ?) WHERE id=?", (ml, t["id"]))
                elif l["kind"] == "cocktail":
                    ck = db.row("SELECT ingredients FROM cocktails WHERE id=?", (l["ref_id"],))
                    for i in json.loads(ck["ingredients"]) if ck else []:
                        t = str(i.get("type", "")).lower()
                        if i.get("ml") and t not in ha.ALWAYS_AVAILABLE:
                            _unpour(c, items_of_type(t), float(i["ml"]) * qty)
                else:
                    w = db.row("SELECT category, untracked, wine_type FROM wines WHERE id=?", (l["ref_id"],))
                    if not w or w["untracked"]:
                        pass
                    elif w["category"] == "wine" and wt.is_glass(l["serve"]):
                        _unpour(c, [l["ref_id"]], wt.serve_ml(l["serve"], w["wine_type"]) * qty)
                    elif w["category"] == "spirit":
                        _unpour(c, [l["ref_id"]], (DOUBLE_ML if "double" in (l["serve"] or "") else SINGLE_ML) * qty)
                        if l["mixer_id"]:
                            _unpour(c, [l["mixer_id"]], MIXER_ML * qty)
                    else:
                        for b in db.rows("SELECT id FROM bottles WHERE wine_id=? AND status='consumed' AND check_id IS NULL AND removed_at > ? "
                                         "ORDER BY removed_at DESC LIMIT ?", (l["ref_id"], o["created_at"] - 5, qty)):
                            c.execute("UPDATE bottles SET status='in', removed_at=NULL WHERE id=?", (b["id"],))
            c.execute("DELETE FROM order_lines WHERE order_id=?", (oid,))
            c.execute("DELETE FROM orders WHERE id=?", (oid,))
        log.info("Pour %s (%s for %s) taken back", oid, ", ".join(l["name"] for l in lines), o["guest"])
        hub.push_all({"type": "menu"})
        push_service({"type": "orders"})
        return {"ok": True}

    @app.get("/api/pour/recent")
    def pour_recent(request: Request):
        require_service(request)
        rows = db.rows("SELECT o.id, o.guest, o.created_at, l.name, l.serve, l.qty, l.kind FROM orders o "
                       "JOIN order_lines l ON l.order_id=o.id WHERE o.source='bar' AND o.created_at > ? "
                       "ORDER BY o.created_at DESC LIMIT 40", (time.time() - 16 * 3600,))
        names = [r["guest"] for r in db.rows("SELECT guest, MAX(created_at) AS t FROM orders WHERE source='bar' "
                                             "GROUP BY guest ORDER BY t DESC LIMIT 6")]
        return {"poured": rows, "names": names}

    @app.post("/api/service/bar")
    async def service_bar(request: Request, body: OpenIn):
        """Open or close the bar from the handheld (the admin's Settings does the same)."""
        require_service(request)
        from . import main as m
        journal = None
        if body.guest_level is not None:
            if body.guest_level not in ("house", "good", "special"):
                raise HTTPException(400, "Guest level must be house, good or special")
            db.set_setting("guest_level", body.guest_level)
            hub.push_all({"type": "menu"})
        if body.open != m.bar_open():
            db.set_setting("bar_open", "1" if body.open else "0")
            from . import sessions
            journal = sessions.on_bar_change(body.open)
            await m.apply_all(bar_change=True)
            await m.guest_wifi_follow_bar()
        return {"bar_open": m.bar_open(), "journal": journal}

    @app.post("/api/orders/{oid}/status")
    def order_status(request: Request, oid: int, body: StatusIn):
        d = require_display_or_admin(request)
        if d is not None and effective_role(d) != "bar_service":
            raise HTTPException(403, "Only the bar service screen updates orders")
        if body.status not in ("making", "ready", "done", "cancelled"):
            raise HTTPException(400, "Unknown status")
        with db.tx() as c:
            c.execute("UPDATE orders SET status=?, updated_at=? WHERE id=?", (body.status, time.time(), oid))
        _push_order(oid)
        return {"ok": True}
