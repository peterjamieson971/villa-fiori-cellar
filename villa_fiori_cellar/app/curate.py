"""Keeping the wine list tidy: wine types, grapes and alcohol-free for what's already in the cellar.

At start-up every wine without a type gets one by rule (instant). Wines the rule isn't sure of, or with no
grape, are then sent to Claude a dozen at a time in the background. Anything Claude isn't sure of stays on the
admin screen's "Needs a look" list (type_checked = 0).
"""
from __future__ import annotations

import asyncio
import logging
import time

from . import db, ha
from . import wine_types as wt

log = logging.getLogger("cellar.curate")
BATCH = 12


def classify_by_rule() -> int:
    """Instant: a type for every wine that has none, and grapes tidied into main grape + blend."""
    n = 0
    with db.tx() as c:
        for w in db.rows("SELECT * FROM wines WHERE category='wine' AND (wine_type='' OR (main_grape='' AND grapes!=''))"):
            sets: dict = {}
            if not w["wine_type"]:
                t, sure = wt.classify(w)
                if t:
                    sets["wine_type"], sets["type_checked"] = t, 1 if sure else 0
            if not w["main_grape"] and w["grapes"]:
                g = wt.split_blend(w["grapes"])
                if g:
                    sets["main_grape"] = g[0]
                    sets["blend"] = ", ".join(g) if len(g) > 1 else ""
                    sets["grape_source"] = w["grape_source"] or "label"
            if sets:
                c.execute(f"UPDATE wines SET {', '.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), w["id"]))
                n += 1
        # Alcohol-free from the ABV, for anything never set.
        for w in db.rows("SELECT id, abv FROM wines WHERE alcohol_free=0 AND abv!=''"):
            if wt.alcohol_free_from_abv(w["abv"]):
                c.execute("UPDATE wines SET alcohol_free=1 WHERE id=?", (w["id"],))
                n += 1
    if n:
        log.info("Tidied %d wines by rule", n)
    return n


def needs_claude() -> list[dict]:
    return db.rows("SELECT id, producer, name, vintage, style, colour, region, country, grapes, abv "
                   "FROM wines WHERE category='wine' AND (type_checked=0 OR wine_type='' OR main_grape='') "
                   "AND grape_source != 'you' AND curated_at IS NULL ORDER BY id")


async def classify_with_claude(entity: str, limit: int = 200) -> dict:
    """Send the wines the rule wasn't sure about to Claude, a batch at a time."""
    todo = needs_claude()[:limit]
    done = unsure = 0
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        try:
            res = await ha.classify_wines([{k: v for k, v in w.items() if v not in ("", None)} for w in batch], entity)
        except Exception as e:  # noqa: BLE001
            log.warning("Wine classification failed: %s", e)
            break
        ids = {w["id"] for w in batch}
        with db.tx() as c:
            c.execute(f"UPDATE wines SET curated_at=? WHERE id IN ({','.join('?' * len(ids))})", (time.time(), *ids))
            for r in res:
                try:
                    wid = int(r["id"])
                except (TypeError, ValueError):
                    continue
                if wid not in ids:
                    continue
                cur = db.row("SELECT * FROM wines WHERE id=?", (wid,))
                sets: dict = {}
                t = wt.normal_type(str(r.get("wine_type", "")))
                sure = str(r.get("sure", "")).lower().startswith("y")
                if t in wt.TYPES and (not cur["type_checked"] or not cur["wine_type"]):
                    sets["wine_type"] = t
                    sets["type_checked"] = 1 if sure else 0
                    if not cur["colour"]:
                        sets["colour"] = wt.colour_for(t)
                    unsure += 0 if sure else 1
                g = wt.split_blend(str(r.get("grapes", "")))
                if g and not cur["main_grape"]:
                    sets["main_grape"] = g[0]
                    sets["blend"] = ", ".join(g) if len(g) > 1 else ""
                    src = str(r.get("grape_source", ""))
                    sets["grape_source"] = src if src in ("label", "region") else "region"
                    if not cur["grapes"]:
                        sets["grapes"] = ", ".join(g)
                if str(r.get("alcohol_free", "")).lower().startswith("y") and not cur["alcohol_free"]:
                    sets["alcohol_free"] = 1
                if sets:
                    sets["updated_at"] = time.time()
                    c.execute(f"UPDATE wines SET {', '.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), wid))
                    done += 1
        await asyncio.sleep(1)
    if todo:
        log.info("Claude classified %d of %d wines (%d it wasn't sure about)", done, len(todo), unsure)
    return {"checked": len(todo), "updated": done, "unsure": unsure}
