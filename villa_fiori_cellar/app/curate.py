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
        # Grape spellings: keep every wine on the standard names (the list grows over time).
        for w in db.rows("SELECT id, main_grape, blend FROM wines WHERE main_grape != '' OR blend != ''"):
            mg = wt.canonical_grape(w["main_grape"]) if w["main_grape"] else ""
            bl = ", ".join(wt.split_blend(w["blend"])) if w["blend"] else ""
            if mg != w["main_grape"] or bl != w["blend"]:
                c.execute("UPDATE wines SET main_grape=?, blend=? WHERE id=?", (mg, bl, w["id"]))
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


# =========================================================================== research and the nightly job

import json

LOCKABLE = ["vintage", "wine_type", "main_grape", "blend", "grapes", "drink_from", "drink_to", "peak_from", "peak_to",
            "tasting_notes", "about", "profile", "food_pairing", "description", "abv", "alcohol_free", "region",
            "country", "acclaim"]
WINDOW_FIELDS = ["drink_from", "drink_to", "peak_from", "peak_to"]
_running = {"busy": False}


def locked(w: dict) -> set[str]:
    return {x for x in (w.get("locked") or "").split(",") if x}


def lock_fields(wid: int, fields: list[str]) -> None:
    w = db.row("SELECT locked FROM wines WHERE id=?", (wid,))
    if not w:
        return
    cur = locked(w) | {f for f in fields if f in LOCKABLE}
    with db.tx() as c:
        c.execute("UPDATE wines SET locked=? WHERE id=?", (",".join(sorted(cur)), wid))


def _set(c, wid: int, field: str, old, new, source: str) -> None:
    c.execute(f"UPDATE wines SET {field}=? WHERE id=?", (new, wid))
    c.execute("INSERT INTO wine_changes(wine_id, field, old, new, source, at) VALUES (?,?,?,?,?,?)",
              (wid, field, "" if old is None else str(old), "" if new is None else str(new), source, time.time()))


def _suggest(c, wid: int, field: str, current, proposed, reason: str) -> None:
    if str(current or "").strip().lower() == str(proposed or "").strip().lower():
        return
    ex = db.row("SELECT id FROM wine_suggestions WHERE wine_id=? AND field=? AND status='open'", (wid, field))
    if ex:
        c.execute("UPDATE wine_suggestions SET proposed=?, current=?, reason=?, created_at=? WHERE id=?",
                  (str(proposed), str(current or ""), reason, time.time(), ex["id"]))
    else:
        c.execute("INSERT INTO wine_suggestions(wine_id, field, current, proposed, reason, created_at) VALUES (?,?,?,?,?,?)",
                  (wid, field, str(current or ""), str(proposed), reason, time.time()))


def _year(v) -> str:
    import re
    m = re.search(r"(19|20)\d\d", str(v or ""))
    return m.group(0) if m else ""


def _json_list(v) -> list:
    if isinstance(v, list):
        return v
    txt = str(v or "").strip()
    if not txt:
        return []
    try:
        d = json.loads(txt[txt.index("["): txt.rindex("]") + 1])
        return d if isinstance(d, list) else []
    except Exception:  # noqa: BLE001
        return []


def apply_research(wid: int, r: dict, source: str) -> dict:
    """Fill gaps straight away; anything that would change what's already there becomes a suggestion."""
    w = db.row("SELECT * FROM wines WHERE id=?", (wid,))
    if not w:
        return {"changed": 0, "suggested": 0}
    lk = locked(w)
    changed = suggested = 0
    before = wt.window_status(w)[0]
    with db.tx() as c:
        # The drinking window: researched beats estimated beats the label's guess; yours is never touched.
        basis = (r.get("window_basis") or "").strip().lower()
        new_win = {f: _year(r.get(f)) for f in WINDOW_FIELDS}
        have_new = new_win["drink_from"] or new_win["drink_to"]
        cur_basis = w["window_basis"] or ("label" if (w["drink_from"] or w["drink_to"]) else "")
        rank = {"": 0, "label": 1, "estimated": 2, "style": 2, "researched": 3, "you": 9}
        # The vintage, read off the label in the photo: a non-vintage guess is worse than the real year.
        vin = _year(r.get("vintage"))
        if vin and not w["vintage"] and "vintage" not in lk:
            _set(c, wid, "vintage", w["vintage"], vin, source)
            changed += 1
            w = dict(w) | {"vintage": vin}
        conf = (r.get("confidence") or "").strip().lower()[:10]
        if basis == "estimated" or (have_new and not basis):
            # Nothing specific was found: for an everyday wine, the standard rule for its style is the honest answer.
            rule = wt.rule_window(dict(w) | {"wine_type": wt.normal_type(r.get("wine_type") or "") or w["wine_type"]})
            if rule:
                new_win = {"drink_from": rule[0], "drink_to": rule[1], "peak_from": "", "peak_to": ""}
                have_new, basis, conf = True, "style", "medium"
        if have_new and not (lk & set(WINDOW_FIELDS)) and rank.get(basis, 1) >= rank.get(cur_basis, 0):
            for f in WINDOW_FIELDS:
                if new_win[f] != (w[f] or ""):
                    _set(c, wid, f, w[f], new_win[f], source)
                    changed += 1
            c.execute("UPDATE wines SET window_basis=?, window_confidence=?, window_sources=? WHERE id=?",
                      (basis or "estimated", conf,
                       json.dumps([{"title": str(x.get("title", ""))[:120], "url": str(x.get("url", ""))}
                                   for x in _json_list(r.get("sources")) if isinstance(x, dict) and x.get("url")][:3]), wid))
        # Acclaim: scores, awards, producer standing.
        acc = [a for a in _json_list(r.get("acclaim")) if isinstance(a, dict) and a.get("text")]
        if acc and "acclaim" not in lk:
            new = json.dumps([{"kind": str(a.get("kind", "score")), "text": str(a["text"])[:60],
                               "points": a.get("points") if isinstance(a.get("points"), (int, float)) else None,
                               "source": str(a.get("source", ""))[:60], "url": str(a.get("url", ""))} for a in acc][:6])
            if new != (w["acclaim"] or ""):
                _set(c, wid, "acclaim", w["acclaim"], new, source)
                changed += 1
        # Type and grapes.
        t = wt.normal_type(r.get("wine_type") or "")
        if t in wt.TYPES and "wine_type" not in lk:
            if not w["wine_type"] or not w["type_checked"]:
                if t != w["wine_type"]:
                    _set(c, wid, "wine_type", w["wine_type"], t, source)
                    changed += 1
                c.execute("UPDATE wines SET type_checked=1 WHERE id=?", (wid,))
            elif t != w["wine_type"]:
                _set(c, wid, "wine_type", w["wine_type"], t, source)
                c.execute("UPDATE wines SET colour=? WHERE id=?", (wt.colour_for(t), wid))
                changed += 1
        g = wt.split_blend(r.get("grapes") or "")
        if g and "main_grape" not in lk:
            if not w["main_grape"]:
                _set(c, wid, "main_grape", w["main_grape"], g[0], source)
                if len(g) > 1:
                    _set(c, wid, "blend", w["blend"], ", ".join(g), source)
                src = (r.get("grape_source") or "").strip().lower()
                c.execute("UPDATE wines SET grape_source=? WHERE id=?", (src if src in ("label", "region") else "region", wid))
                if not w["grapes"]:
                    _set(c, wid, "grapes", w["grapes"], ", ".join(g), source)
                changed += 1
            elif g[0] != w["main_grape"]:
                _set(c, wid, "main_grape", w["main_grape"], g[0], source)
                if len(g) > 1 and ", ".join(g) != (w["blend"] or ""):
                    _set(c, wid, "blend", w["blend"], ", ".join(g), source)
                changed += 1
        # Words for the guest card: fill what's empty; never rewrite what's there.
        for f in ("tasting_notes", "food_pairing", "about"):
            v = str(r.get(f) or "").strip()
            if v and not (w[f] or "").strip() and f not in lk:
                _set(c, wid, f, w[f], v, source)
                changed += 1
        prof = wt.parse_profile(r.get("profile"))
        if prof and not w["profile"] and "profile" not in lk:
            _set(c, wid, "profile", w["profile"], prof, source)
            changed += 1
        abv = str(r.get("abv") or "").strip()
        if abv and "abv" not in lk:
            if not w["abv"]:
                _set(c, wid, "abv", w["abv"], abv, source)
                changed += 1
            elif abv.replace(" ", "") != w["abv"].replace(" ", ""):
                _set(c, wid, "abv", w["abv"], abv, source)
                changed += 1
        c.execute("UPDATE wines SET researched_at=?, curated_at=? WHERE id=?", (time.time(), time.time(), wid))
    after = wt.window_status(db.row("SELECT * FROM wines WHERE id=?", (wid,)))[0]
    return {"changed": changed, "suggested": suggested, "status_before": before, "status_after": after}


def cost_of(usage: dict, model: str = "") -> float:
    """Estimated cost in US dollars: the model's list price, or the rates in Settings for any other model."""
    p_in, p_out = wt.MODEL_PRICES.get(model or RESEARCH_CFG.get("model") or "", (None, None))
    if p_in is None:
        p_in = float(db.get_setting("price_in", "2") or 2)
        p_out = float(db.get_setting("price_out", "10") or 10)
    p_s = float(db.get_setting("price_search", "10") or 10)
    return round(usage.get("input", 0) / 1e6 * p_in + usage.get("output", 0) / 1e6 * p_out + usage.get("searches", 0) / 1000 * p_s, 4)


RESEARCH_CFG = {"api_key": "", "model": "", "label_dir": ""}


def _photo(w: dict) -> bytes | None:
    name = (w.get("label_image") or "").strip()
    if not name or "/" in name or not RESEARCH_CFG.get("label_dir"):
        return None
    from pathlib import Path
    p = Path(RESEARCH_CFG["label_dir"]) / name
    try:
        return p.read_bytes() if p.exists() and p.stat().st_size < 12 * 1024 * 1024 else None
    except OSError:
        return None


def deep_model() -> str:
    return db.get_setting("research_model_deep", "") or RESEARCH_CFG.get("model") or "claude-sonnet-5-5"


async def research_one(wid: int, entity: str, source: str = "Research now", deep: bool = False) -> dict:
    w = db.row("SELECT * FROM wines WHERE id=?", (wid,))
    if not w:
        return {"error": "No such wine"}
    model = deep_model() if deep else RESEARCH_CFG["model"]
    r = await ha.research_wine(w, entity, RESEARCH_CFG["api_key"], model, image=_photo(w), deep=deep)
    out = apply_research(wid, r, source)
    if deep:
        with db.tx() as c:
            c.execute("UPDATE wines SET deep_at=? WHERE id=?", (time.time(), wid))
    out["usage"] = dict(ha.LAST_USAGE)
    out["cost"] = cost_of(ha.LAST_USAGE, model or "claude-sonnet-5-5") if ha.LAST_USAGE.get("route") == "direct" else None
    log.info("Researched %s %s: %d changed, %d suggested", w["producer"], w["name"], out["changed"], out["suggested"])
    return out


def queue(limit: int) -> list[dict]:
    """Which wines tonight, most deserving first: new or edited, then gaps, then shaky research, then the stale."""
    now = time.time()
    rows = db.rows("SELECT w.* FROM wines w WHERE w.category='wine' AND EXISTS "
                   "(SELECT 1 FROM bottles b WHERE b.wine_id=w.id AND b.status='in')")
    scored = []
    for w in rows:
        r_at = w["researched_at"] or 0
        if not r_at or (w["updated_at"] or 0) > r_at + 60:
            p = 0 if not r_at else 1
        elif not (w["drink_from"] or w["drink_to"]) or not w["main_grape"] or not w["tasting_notes"] or not w["about"] or not w["profile"]:
            p = 2 if now - r_at > 7 * 86400 else 9
        elif w["window_confidence"] == "low" or w["window_basis"] == "estimated":
            p = 3 if now - r_at > 30 * 86400 else 9
        elif now - r_at > 365 * 86400:
            p = 4
        else:
            p = 9
        if p < 9:
            scored.append((p, r_at, w))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [w for _, _, w in scored[:limit]]


def unsure(w: dict) -> bool:
    """Researched, but the window is still a guess (not one of the standard style rules)."""
    return bool(w["researched_at"]) and w["window_basis"] != "style" and (
        w["window_basis"] == "estimated" or w["window_confidence"] == "low" or not (w["drink_from"] or w["drink_to"]))


def deep_queue(limit: int) -> list[dict]:
    """Wines for the second, harder pass: unsure ones not tried hard in the last 30 days."""
    rows = db.rows("SELECT w.* FROM wines w WHERE w.category='wine' AND EXISTS "
                   "(SELECT 1 FROM bottles b WHERE b.wine_id=w.id AND b.status='in')")
    cut = time.time() - 30 * 86400
    todo = [w for w in rows if unsure(w) and (w["deep_at"] or 0) < cut and "drink_from" not in locked(w)]
    todo.sort(key=lambda w: w["researched_at"] or 0)
    return todo[:limit]


def undo_wrong_rules() -> int:
    """Put back windows the style rule set on wines it no longer covers (vintage reds, in 0.1.98-0.1.99)."""
    n = 0
    for w in db.rows("SELECT * FROM wines WHERE window_basis='style' AND category='wine'"):
        if wt.rule_window(w):
            continue
        ch = db.rows("SELECT * FROM wine_changes WHERE wine_id=? AND source='Rule for its style' AND undone=0 ORDER BY at", (w["id"],))
        if not ch:
            continue
        first = {}
        for c_ in ch:
            first.setdefault(c_["field"], c_["old"] or "")
        with db.tx() as c:
            for f, old in first.items():
                if f in WINDOW_FIELDS:
                    c.execute(f"UPDATE wines SET {f}=? WHERE id=?", (old, w["id"]))
            c.execute("UPDATE wine_changes SET undone=1 WHERE wine_id=? AND source='Rule for its style'", (w["id"],))
            had = first.get("drink_from", w["drink_from"]) or first.get("drink_to", w["drink_to"])
            c.execute("UPDATE wines SET window_basis=?, window_confidence=? WHERE id=?",
                      ("estimated" if had and w["researched_at"] else "", "low" if had and w["researched_at"] else "", w["id"]))
        n += 1
    if n:
        log.info("Put back the drinking window on %d wines the style rule shouldn't have touched", n)
    return n


def apply_rule_windows() -> int:
    """Everyday wines with no window at all get their style's usual one straight away; research can improve it."""
    n = 0
    undo_wrong_rules()
    # No window at all, or Claude's own estimate (nothing published was found): both become the style's rule.
    rows = db.rows("SELECT w.* FROM wines w WHERE w.category='wine' AND (COALESCE(w.window_basis,'')='estimated' "
                   "OR (COALESCE(w.drink_from,'')='' AND COALESCE(w.drink_to,'')='')) AND EXISTS "
                   "(SELECT 1 FROM bottles b WHERE b.wine_id=w.id AND b.status='in')")
    for w in rows:
        if locked(w) & set(WINDOW_FIELDS):
            continue
        rule = wt.rule_window(w)
        if not rule:
            continue
        with db.tx() as c:
            for f, v in (("drink_from", rule[0]), ("drink_to", rule[1]), ("peak_from", ""), ("peak_to", "")):
                if (w[f] or "") != v:
                    _set(c, w["id"], f, w[f], v, "Rule for its style")
            c.execute("UPDATE wines SET window_basis='style', window_confidence='medium' WHERE id=?", (w["id"],))
        n += 1
    if n:
        log.info("Gave %d everyday wines their style's usual drinking window", n)
    return n


async def deep_only(entity: str, limit: int) -> dict:
    """Just the second, harder pass, from the Run button."""
    return await nightly(entity, "", limit=0, source="Second pass by hand", deep_limit=limit, force_deep=True)


async def nightly(entity: str, notify_service: str = "", limit: int | None = None, source: str = "Nightly research",
                  deep_limit: int | None = None, force_deep: bool = False) -> dict:
    if _running["busy"]:
        return {"busy": True}
    _running["busy"] = True
    started = time.time()
    summary = {"at": started, "checked": 0, "updated": 0, "suggested": 0, "errors": 0, "soon": [], "past": [],
               "source": source, "usage": {"input": 0, "output": 0, "searches": 0}, "cost": 0.0, "route": "", "wines": []}
    try:
        classify_by_rule()
        todo = queue(limit if limit is not None else int(db.get_setting("curate_limit", "25") or 25))
        for w in todo:
            try:
                r = await research_one(w["id"], entity, source)
            except Exception as e:  # noqa: BLE001
                log.warning("Research failed for %s: %s", w["name"], e)
                summary["errors"] += 1
                if summary["errors"] >= 3 and summary["checked"] == 0:
                    break          # Claude isn't answering tonight; try again tomorrow
                continue
            summary["checked"] += 1
            summary["updated"] += 1 if r.get("changed") else 0
            for k in ("input", "output", "searches"):
                summary["usage"][k] += (r.get("usage") or {}).get(k, 0)
            summary["cost"] = round(summary["cost"] + (r.get("cost") or 0), 4)
            summary["route"] = (r.get("usage") or {}).get("route", summary["route"])
            summary["suggested"] += r.get("suggested", 0)
            name = " ".join(x for x in (w["producer"], w["name"], w["vintage"]) if x)
            summary["wines"].append({"id": w["id"], "name": name, "changed": r.get("changed", 0), "status": r.get("status_after", "")})
            if r.get("status_after") in ("soon", "past") and r.get("status_before") != r.get("status_after"):
                summary["soon" if r["status_after"] == "soon" else "past"].append(name)
            await asyncio.sleep(2)
        # The second pass: wines it's still unsure of get a harder search (more searches, maybe a stronger model).
        summary["deep"] = 0
        if (force_deep or db.get_setting("curate_deep", "1") == "1") and summary["errors"] < 3:
            n_deep = deep_limit if deep_limit is not None else int(db.get_setting("curate_deep_limit", "5") or 5)
            for w in deep_queue(n_deep):
                try:
                    r = await research_one(w["id"], entity, source if force_deep else source + " · second pass", deep=True)
                except Exception as e:  # noqa: BLE001
                    log.warning("Second pass failed for %s: %s", w["name"], e)
                    summary["errors"] += 1
                    continue
                summary["deep"] += 1
                summary["checked"] += 1
                summary["updated"] += 1 if r.get("changed") else 0
                for k in ("input", "output", "searches"):
                    summary["usage"][k] += (r.get("usage") or {}).get(k, 0)
                summary["cost"] = round(summary["cost"] + (r.get("cost") or 0), 4)
                summary["route"] = (r.get("usage") or {}).get("route", summary["route"])
                name = " ".join(x for x in (w["producer"], w["name"], w["vintage"]) if x)
                summary["wines"].append({"id": w["id"], "name": name, "changed": r.get("changed", 0),
                                         "status": r.get("status_after", ""), "deep": True})
                await asyncio.sleep(2)
        apply_rule_windows()
    finally:
        _running["busy"] = False
    summary["took_s"] = round(time.time() - started)
    summary["left"] = len(queue(1000))
    db.set_setting("curate_last", json.dumps(summary))
    try:
        runs = json.loads(db.get_setting("curate_runs", "[]") or "[]")
    except Exception:  # noqa: BLE001
        runs = []
    runs = ([{k: summary.get(k) for k in ("at", "source", "checked", "updated", "errors", "cost", "usage", "route", "took_s", "deep")}] + runs)[:60]
    db.set_setting("curate_runs", json.dumps(runs))
    log.info("Curation: %d checked, %d updated, %d suggestions, %d errors in %ds",
             summary["checked"], summary["updated"], summary["suggested"], summary["errors"], summary["took_s"])
    if notify_service and db.get_setting("curate_notify", "0") == "1" and summary["checked"]:
        msg = f"{summary['updated']} wines updated"
        if summary["soon"]:
            msg += f", {len(summary['soon'])} now drink soon"
        if summary["suggested"]:
            msg += f", {summary['suggested']} to look at"
        try:
            await ha.notify(notify_service, msg + ".", "Cellar overnight")
        except Exception:  # noqa: BLE001
            pass
    from . import tomlist
    tomlist.refresh()          # a region or grape filled in overnight can settle a match
    return summary


async def scheduler(entity: str, notify_service: str) -> None:
    """Runs the job once a night at the set hour."""
    while True:
        try:
            lt = time.localtime()
            if (db.get_setting("curate_enabled", "1") == "1" and lt.tm_hour == int(db.get_setting("curate_hour", "2") or 2)
                    and db.get_setting("curate_ran_on", "") != time.strftime("%Y-%m-%d", lt)):
                db.set_setting("curate_ran_on", time.strftime("%Y-%m-%d", lt))
                await nightly(entity, notify_service)
        except Exception as e:  # noqa: BLE001
            log.warning("Nightly curation failed: %s", e)
        await asyncio.sleep(60)


def undo_change(cid: int) -> dict:
    ch = db.row("SELECT * FROM wine_changes WHERE id=?", (cid,))
    if not ch or ch["undone"]:
        return {"ok": False}
    with db.tx() as c:
        c.execute(f"UPDATE wines SET {ch['field']}=? WHERE id=?", (ch["old"], ch["wine_id"]))
        c.execute("UPDATE wine_changes SET undone=1 WHERE id=?", (cid,))
    lock_fields(ch["wine_id"], [ch["field"]])      # you said no: the job leaves it alone from now on
    return {"ok": True}


def answer_suggestion(sid: int, accept: bool) -> dict:
    s = db.row("SELECT * FROM wine_suggestions WHERE id=? AND status='open'", (sid,))
    if not s:
        return {"ok": False}
    with db.tx() as c:
        if accept:
            c.execute(f"UPDATE wines SET {s['field']}=?, updated_at=? WHERE id=?", (s["proposed"], time.time(), s["wine_id"]))
            if s["field"] == "wine_type":
                c.execute("UPDATE wines SET type_checked=1, colour=? WHERE id=?", (wt.colour_for(s["proposed"]), s["wine_id"]))
            c.execute("INSERT INTO wine_changes(wine_id, field, old, new, source, at) VALUES (?,?,?,?,?,?)",
                      (s["wine_id"], s["field"], s["current"], s["proposed"], "Suggestion you accepted", time.time()))
        c.execute("UPDATE wine_suggestions SET status=? WHERE id=?", ("accepted" if accept else "rejected", sid))
    lock_fields(s["wine_id"], [s["field"]])
    return {"ok": True}
