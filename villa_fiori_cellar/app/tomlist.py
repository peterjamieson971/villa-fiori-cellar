"""Tom Gilbey's ratings: read an export of his list, clean it, and match it to the wines we keep.

Peter uploads the export (a CSV from his own account) on the Mac. His whole list is kept in our own database, so
a bottle added later is rated without another upload. It stays in the house: guests only ever see Class and Class
with Bells On, and never his reviews.

Two rules matter most. A wine on his list is known by its link, not its name: near-identical names are often
different wines with different ratings. And a rating is only given without asking when the maker, the words that
tell one wine from another, the type and roughly the vintage all agree; anything close is put to Peter as a question.
"""
from __future__ import annotations

import csv
import html
import io
import json
import logging
import re
import time
import unicodedata
import uuid
import zlib
from collections import Counter
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from . import db

log = logging.getLogger("cellar.tom")

RATINGS = ["CLASS WITH BELLS ON", "CLASS", "PASS", "ARSE"]          # best first
GUEST_RATINGS = {"CLASS WITH BELLS ON": "bells", "CLASS": "class"}  # all that guests are ever told
KINDS = {"red": "red", "white": "white", "rose": "rose", "sparkling": "sparkling", "booze-free": "af", "booze free": "af",
         "alcohol-free": "af", "fortified": "fortified", "orange": "orange", "dessert": "dessert", "sweet": "dessert"}
FAR_VINTAGE = 5      # years apart before we ask


# --------------------------------------------------------------------------- reading the file

def _plain(s: Any) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def _cell(s: Any) -> str:
    s = html.unescape(str(s or "")).replace("\u00a0", " ")
    return re.sub(r"\s+", " ", re.sub(r"[\u200b-\u200d\ufeff]", "", s)).strip()


def rating_of(s: Any) -> str:
    """'⭐ CLASS with Bells On' → 'CLASS WITH BELLS ON'; anything that isn't a rating → ''."""
    t = re.sub(r"[^a-z ]+", " ", _plain(s))
    t = re.sub(r"\s+", " ", t).strip().upper()
    return t if t in RATINGS else ""


def _link(s: str) -> str:
    m = re.match(r"https?://(?:www\.)?(tomgilbey\.com/[^\s?#]+)", s.strip(), re.I)
    return "https://" + m.group(1).rstrip("/").lower() if m else ""


_YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")


def _rows(data: bytes) -> tuple[list[str], list[list[str]]]:
    if data[:2] == b"PK" or data[:4] == b"\xd0\xcf\x11\xe0":
        raise HTTPException(400, "That's a spreadsheet. Save it as a CSV file and try again.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")
    first = text.split("\n", 1)[0]
    delim = max(",;\t", key=first.count)
    try:
        rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delim) if any(c.strip() for c in r)]
    except csv.Error:
        raise HTTPException(400, "That file couldn't be read as a list")
    if len(rows) < 2:
        raise HTTPException(400, "There's nothing in that file")
    return [_cell(c) for c in rows[0]], rows[1:]


def read_export(data: bytes) -> dict:
    """Clean an export into one entry per wine. Columns are recognised by what's in them, not their headings
    (the ratings come in four columns called "Field 1" to "Field 4"), so a change of order doesn't matter."""
    head, raw = _rows(data)
    width = max(len(head), max(len(r) for r in raw))
    rows = [[_cell(c) for c in r] + [""] * (width - len(r)) for r in raw]
    head = [h.lower() for h in head] + [""] * (width - len(head))
    col = {i: [r[i] for r in rows if r[i]] for i in range(width)}

    def mostly(i: int, test) -> bool:
        v = col[i]
        return bool(v) and sum(1 for x in v if test(x)) >= 0.9 * len(v)

    links = [i for i in range(width) if mostly(i, _link)]
    rates = [i for i in range(width) if mostly(i, rating_of)]
    used = set(links) | set(rates)
    kind = next((i for i in range(width) if i not in used and mostly(i, lambda x: _plain(x) in KINDS)), None)
    year = next((i for i in range(width) if i not in used and i != kind and mostly(i, lambda x: re.fullmatch(r"(?i)n\.?v\.?|(19|20)\d\d", x))), None)
    price = next((i for i in range(width) if i not in used and mostly(i, lambda x: re.fullmatch(r"[£$€]+", x))), None)
    used |= {i for i in (kind, year, price) if i is not None} | {i for i in range(width) if mostly(i, lambda x: x.startswith("http"))}

    def named(*words) -> Optional[int]:
        return next((i for i in range(width) if i not in used and head[i] in words), None)

    free = [i for i in range(width) if i not in used and col[i]]
    size = {i: sum(map(len, col[i])) / len(col[i]) for i in free}
    review = max((i for i in free if size[i] > 80), key=lambda i: size[i], default=None)
    used.add(review)
    name = named("name", "wine", "title")
    if name is None:      # otherwise: short, and nearly all different
        name = max((i for i in free if i != review and len(col[i]) >= 0.9 * len(rows)), key=lambda i: len(set(col[i])), default=None)
    used.add(name)
    country = named("country")
    used.add(country)
    shop = named("retailer", "shop", "stockist")
    used.add(shop)
    region = named("region") or next((i for i in free if i not in used and mostly(i, lambda x: "," in x or len(x) < 40)), None)
    if not links or not rates or name is None:
        missing = [w for w, ok in (("links to his wines", links), ("ratings", rates), ("names", name is not None)) if not ok]
        raise HTTPException(400, "That doesn't look like Tom's list: no " + " or ".join(missing) + " found in it. Nothing was changed.")

    get = lambda r, i: r[i] if i is not None else ""      # noqa: E731
    out: dict[str, dict] = {}
    dupes, left_out, clashes, notes = 0, [], {}, []
    for n, r in enumerate(rows, start=2):
        url = next((_link(r[i]) for i in links if _link(r[i])), "")
        found = {rating_of(r[i]) for i in rates} - {""}
        nm = re.sub(r"^[\W_]+(?=\w)", "", get(r, name)) if get(r, name)[:1] in "*-•⭐" else get(r, name)
        if not url or not nm or len(found) != 1:
            why = "no link" if not url else "no name" if not nm else "no rating" if not found else "two ratings"
            left_out.append({"row": n, "name": nm or "(no name)", "why": why})
            continue
        y = get(r, year)
        y = y if re.fullmatch(r"(19|20)\d\d", y) else "NV" if y else ""
        in_name = _YEAR.findall(nm)
        if in_name and y not in ("", "NV") and in_name[-1] != y:
            notes.append({"name": nm, "url": url, "why": f"The name says {in_name[-1]}, the vintage column says {y}. Using {in_name[-1]}."})
        e = {"url": url, "name": nm, "rating": found.pop(), "kind": KINDS.get(_plain(get(r, kind)), ""), "price": get(r, price),
             "vintage": in_name[-1] if in_name else y, "region": get(r, region), "country": get(r, country),
             "shop": get(r, shop), "review": get(r, review)}
        old = out.get(url)
        if not old:
            out[url] = e
            continue
        dupes += 1
        if old["rating"] != e["rating"]:
            clashes.setdefault(url, {"url": url, "name": nm, "ratings": [old["rating"]]})
            if e["rating"] not in clashes[url]["ratings"]:
                clashes[url]["ratings"].append(e["rating"])
        # The fuller of the two rows wins, field by field.
        out[url] = {k: (old[k] if k == "rating" else e[k] if len(e[k]) > len(old[k]) else old[k]) for k in old}
    if not out:
        raise HTTPException(400, "None of the rows had a name, a link and a rating. Nothing was changed.")
    for e in out.values():
        says = _review_says(e["review"])
        if says and says != e["rating"] and not (says == "CLASS" and e["rating"].startswith("CLASS")):
            notes.append({"name": e["name"], "url": e["url"],
                          "why": f"Marked {nice(e['rating'])}, but his review ends with {nice(says)}. Using {nice(e['rating'])}."})
    return {"entries": list(out.values()), "rows": len(rows), "duplicates": dupes, "left_out": left_out,
            "clashes": list(clashes.values()), "notes": notes}


def _review_says(text: str) -> str:
    """A rating standing on its own as the last words of a review ("...Life's too short. Arse.")."""
    m = re.search(r"(?:^|[.!?…]\s*|\n)(?:an? )?(class with bells on|class|pass|arse)[\s.!?\"'”’)]*$", _plain(text))
    return m.group(1).upper() if m else ""


def nice(r: str) -> str:
    return {"CLASS WITH BELLS ON": "Class with Bells On"}.get(r, r.capitalize())


# --------------------------------------------------------------------------- matching

NOISE = set("the and et de du des di del della dei la le les el los las y e da do von fils wine wines vin vino & + doc docg "
            "aoc aop igt dop igp nv bottle".split())
GENERIC = set("""brut extra dry sec demi reserve reserva riserva gran grand cru premier cuvee selection collection classic classico
special edition series organic superior superiore vintage estate single vineyard vineyards old vine vines cremant rose red white sparkling
rouge blanc rosso bianco tinto blanco rosado rosato private bin fine crianza joven selected best finest""".split())
OF_KIND = {"red": {"red", "rouge", "rosso", "tinto"}, "white": {"white", "blanc", "bianco", "blanco"},
           "rose": {"rose", "rosado", "rosato", "pink"}, "sparkling": {"sparkling", "fizz"}, "orange": {"orange"},
           "dessert": {"dessert", "sweet"}, "fortified": {"fortified"}}
PINK = {"rose", "rosado", "rosato", "pink"}
FORMATS = {"box", "can", "cans", "magnum", "pouch", "keg"}
ALSO = {"syrah": "shiraz", "shiraz": "syrah", "grenache": "garnacha", "garnacha": "grenache", "gris": "grigio", "grigio": "gris",
        "italy": "italia", "spain": "espana", "portugal": "portuguese", "chile": "chilean", "argentina": "argentinian",
        "primitivo": "zinfandel", "zinfandel": "primitivo", "mataro": "mourvedre", "monastrell": "mourvedre", "champagne": "champagne"}
GRAPE_WORDS = set("""chardonnay sauvignon merlot malbec shiraz syrah riesling pinot noir grigio gris viognier chenin semillon tempranillo
garnacha grenache cabernet franc carmenere sangiovese nebbiolo barbera primitivo zinfandel gewurztraminer albarino verdejo torrontes
picpoul muscat moscato glera prosecco nero avola montepulciano corvina touriga saperavi marzemino kratosija bacchus godello fiano
falanghina vermentino pinotage mourvedre cinsault gamay gruner veltliner dolcetto aglianico macabeo mencia assyrtiko rondo solaris orion""".split())


def words(s: str) -> set[str]:
    s = _plain(str(s or "").replace("’", "'")).replace("'", "")
    return {t for t in re.sub(r"[^a-z0-9&+]+", " ", s).split() if t not in NOISE and not re.fullmatch(r"(19|20)\d\d", t)}


def _widen(ws: set[str]) -> set[str]:
    return ws | {ALSO[t] for t in ws if t in ALSO}


def _our_kind(w: dict) -> str:
    k = (w.get("wine_type") or "").lower()
    k = k or {"rosé": "rose"}.get((w.get("colour") or "").lower(), (w.get("colour") or "").lower())
    return "sparkling" if k == "champagne" else k


def _entry(e: dict) -> dict:
    h = words(e["name"])
    first = next((t for t in re.sub(r"[^a-z0-9&+]+", " ", _plain(e["name"].replace("’", "'")).replace("'", "")).split() if t not in NOISE), "")
    return {**e, "w": h, "place": _widen(words(e["region"]) | words(e["country"])), "first": first}


def prepare(entries: list[dict]) -> dict:
    """His list, indexed by word, ready for match()."""
    es = [_entry(e) for e in entries]
    idx: dict[str, list[dict]] = {}
    for e in es:
        for t in e["w"]:
            idx.setdefault(t, []).append(e)
    return {"index": idx, "by_url": {e["url"]: e for e in es}}


def _judge(w: dict, e: dict) -> Optional[dict]:
    """How well one entry of his fits one wine of ours: sure, check (with the reason), or None."""
    kind, his = _our_kind(w), e["kind"]
    free = bool(w.get("alcohol_free"))
    if (his == "af") != free:
        return None
    if his and his != "af" and kind and his != kind:
        return None
    prod, name, h = words(w.get("producer", "")), words(w.get("name", "")), e["w"]
    ours = _widen(words(" ".join(str(w.get(k) or "") for k in ("main_grape", "blend", "grapes"))))
    place = _widen(words(" ".join(str(w.get(k) or "") for k in ("region", "country"))))
    if "sparkling" in (kind, his) and bool((prod | name) & PINK or (w.get("colour") or "").lower() in ("rose", "rosé")) != bool(h & PINK):
        return None
    brand = bool(prod) and prod <= h
    telling = {t for t in name if t not in GENERIC and t not in ours and t not in place and t not in GRAPE_WORDS}
    if not brand and not (len(telling) >= 2 and telling <= h):
        return None
    same = OF_KIND.get(kind or his, set())
    own = (prod if brand else set()) | name
    lacking = own - h - e["place"] - same                     # words of ours he doesn't have
    spare = h - own - prod - ours - place - same              # words of his we don't have
    if spare & FORMATS or "9%" in e["name"] and "9" not in own:
        return None
    if spare & GRAPE_WORDS and ours:                          # his says another grape
        return None
    if spare and not place:                                   # we never noted a region: his isn't a difference
        spare -= e["place"]
    why = ""
    if lacking and spare:
        return None
    if spare:
        if not brand or e["first"] not in prod or len(spare) > 2:
            return None
        why = f"His is called “{e['name']}”"
    elif lacking:
        if not brand:
            return None
        why = f"His is called just “{e['name']}”"
    elif not prod:
        why = "We have no maker saved for ours"
    elif not (kind or free):
        why = "We have no type saved for ours"
    oy, hy = (_YEAR.search(str(w.get("vintage") or "")), _YEAR.search(e["vintage"] or ""))
    gap = abs(int(oy.group()) - int(hy.group())) if oy and hy else None
    if not why and gap is not None and gap > FAR_VINTAGE:
        why = f"Ours is the {oy.group()}; he rated the {hy.group()}"
    return {"url": e["url"], "rating": e["rating"], "why": why, "rank": (1 if why else 0, len(lacking) + len(spare), 3 if gap is None else gap,
                                                                         -int(hy.group()) if hy else 0)}


def match(w: dict, lst: dict, yes: str = "", no: frozenset = frozenset()) -> Optional[dict]:
    """The one entry of his that goes with this wine: {url, rating, why}. why is empty when there's no doubt."""
    if yes and yes in lst["by_url"]:
        return {"url": yes, "rating": lst["by_url"][yes]["rating"], "why": "", "by": "you"}
    near: dict[str, dict] = {}
    for t in words(w.get("producer", "")) | words(w.get("name", "")):
        for e in lst["index"].get(t, ()):
            near[e["url"]] = e
    fits = sorted((j for j in (_judge(w, e) for u, e in near.items() if u not in no) if j), key=lambda j: j["rank"])
    if not fits:
        return None
    best = fits[0]
    if not best["why"]:
        level = [j for j in fits[1:] if j["rank"][:3] == best["rank"][:3] and j["rating"] != best["rating"]]
        if level:
            best = {**best, "why": "He's rated it twice: " + " and ".join(dict.fromkeys(nice(j["rating"]) for j in [best, *level]))}
    return {"url": best["url"], "rating": best["rating"], "why": best["why"], "by": "list"}


# --------------------------------------------------------------------------- our wines

FIELDS = ("url", "name", "rating", "kind", "price", "vintage", "region", "country", "shop", "review")
_cache: dict[str, Any] = {"stamp": None, "list": None}


def _list() -> dict:
    """His list ready for matching; rebuilt only when it changes."""
    stamp = db.get_setting("tom_stamp", "")
    if _cache["list"] is None or _cache["stamp"] != stamp:
        _cache.update(stamp=stamp, list=prepare(db.rows("SELECT * FROM tom_wines")))
    return _cache["list"]


def _choices() -> tuple[dict[int, str], dict[int, set]]:
    yes, no = {}, {}
    for r in db.rows("SELECT * FROM tom_choices"):
        if r["yes"]:
            yes[r["wine_id"]] = r["url"]
        else:
            no.setdefault(r["wine_id"], set()).add(r["url"])
    return yes, no


def _match_all(lst: dict) -> dict[int, dict]:
    yes, no = _choices()
    out = {}
    for w in db.rows("SELECT * FROM wines WHERE category='wine'"):
        m = match(w, lst, yes.get(w["id"], ""), frozenset(no.get(w["id"], ())))
        if m:
            out[w["id"]] = m
    return out


def refresh() -> None:
    """Match every wine again and put his rating on the ones there's no doubt about."""
    if not db.row("SELECT 1 FROM tom_wines LIMIT 1"):
        return
    got = _match_all(_list())
    with db.tx() as c:
        c.execute("DELETE FROM tom_checks")
        for w in db.rows("SELECT id, tom_verdict, tom_url FROM wines WHERE category='wine'"):
            m = got.get(w["id"])
            if m and m["why"]:
                c.execute("INSERT INTO tom_checks(wine_id, url, why) VALUES (?,?,?)", (w["id"], m["url"], m["why"]))
            want = (m["rating"], m["url"]) if m and not m["why"] else ("", "")
            if (w["tom_verdict"], w["tom_url"]) != want:
                c.execute("UPDATE wines SET tom_verdict=?, tom_url=? WHERE id=?", (*want, w["id"]))


def about(url: str) -> Optional[dict]:
    """What he said about a wine, for our own screens."""
    return db.row("SELECT url, name, rating, vintage, review, shop, region, price, listed FROM tom_wines WHERE url=?", (url,)) if url else None


def _ours() -> dict[int, dict]:
    return {w["id"]: w for w in db.rows(
        "SELECT w.id, w.producer, w.name, w.vintage, w.wine_type, w.colour, w.region, w.label_image, w.tom_verdict, w.tom_url, "
        "(SELECT COUNT(*) FROM bottles b WHERE b.wine_id=w.id AND b.status='in') AS in_stock FROM wines w WHERE w.category='wine'")}


def _title(w: dict) -> str:
    return " ".join(x for x in (w["producer"], w["name"] if w["name"] != w["producer"] else "", w["vintage"]) if x) or "Unnamed"


def _last() -> Optional[dict]:
    u = db.row("SELECT id, at, filename, wines, prev IS NOT NULL AS can_undo FROM tom_uploads ORDER BY id DESC LIMIT 1")
    return dict(u) if u else None


def picks() -> dict:
    """Tom's Picks: our wines on his list, his best first, and the ones to check."""
    ours = _ours()
    his = {r["url"]: r for r in db.rows("SELECT url, name, rating, vintage, listed FROM tom_wines WHERE url IN "
                                        "(SELECT tom_url FROM wines UNION SELECT url FROM tom_checks)")}
    rated = [{**w, "title": _title(w), "tom": his.get(w["tom_url"])} for w in ours.values() if w["tom_verdict"]]
    rated.sort(key=lambda w: (RATINGS.index(w["tom_verdict"]), w["title"].lower()))
    checks = [{**ours[r["wine_id"]], "title": _title(ours[r["wine_id"]]), "why": r["why"], "tom": his.get(r["url"])}
              for r in db.rows("SELECT * FROM tom_checks") if r["wine_id"] in ours and r["url"] in his]
    checks.sort(key=lambda w: (-w["in_stock"], w["title"].lower()))
    return {"wines": rated, "checks": checks, "last": _last(), "size": db.row("SELECT COUNT(*) AS n FROM tom_wines")["n"]}


# --------------------------------------------------------------------------- uploads

_waiting: dict[str, dict] = {}     # the file being looked at, until it's saved (or half an hour passes)


def preview(data: bytes, filename: str) -> dict:
    got = read_export(data)
    new = {e["url"]: e for e in got["entries"]}
    old = {r["url"]: r for r in db.rows("SELECT * FROM tom_wines")}
    was_listed = sum(1 for r in old.values() if r["listed"])
    changed = [{"name": e["name"], "url": u, "from": old[u]["rating"], "to": e["rating"]}
               for u, e in new.items() if u in old and old[u]["rating"] != e["rating"]]
    gone = [r for u, r in old.items() if u not in new and r["listed"]]
    merged = [new.get(u) or r for u, r in old.items()] + [e for u, e in new.items() if u not in old]
    ours, res = _ours(), _match_all(prepare(merged))
    rated, checks, moves = [], [], []
    for i, w in ours.items():
        m = res.get(i)
        now = m["rating"] if m and not m["why"] else ""
        if now:
            rated.append({"id": i, "title": _title(w), "rating": now, "in_stock": w["in_stock"]})
        elif m:
            checks.append({"id": i, "title": _title(w), "rating": m["rating"], "why": m["why"], "in_stock": w["in_stock"]})
        if (w["tom_verdict"] or "") != now:
            moves.append({"id": i, "title": _title(w), "from": w["tom_verdict"] or "", "to": now, "in_stock": w["in_stock"]})
    rated.sort(key=lambda x: (RATINGS.index(x["rating"]), x["title"].lower()))
    t = time.time()
    for k in [k for k, v in _waiting.items() if t - v["at"] > 1800]:
        _waiting.pop(k)
    token = uuid.uuid4().hex
    _waiting[token] = {"at": t, "entries": new, "filename": filename, "clashes": {c["url"] for c in got["clashes"]}}
    short = bool(was_listed) and len(new) < 0.7 * was_listed
    return {"token": token, "filename": filename, "rows": got["rows"], "wines": len(new), "duplicates": got["duplicates"],
            "left_out": got["left_out"][:50], "left_out_n": len(got["left_out"]), "clashes": got["clashes"], "notes": got["notes"],
            "ratings": dict(Counter(e["rating"] for e in new.values())), "first": not old,
            "added": sum(1 for u in new if u not in old), "changed": changed, "gone": len(gone),
            "short": short, "was": was_listed, "ours": {"rated": rated, "checks": checks, "changes": moves}}


def save(token: str, chosen: dict[str, str]) -> None:
    w = _waiting.get(token)
    if not w:
        raise HTTPException(409, "That file isn't waiting any more. Choose it again.")
    for u in w["clashes"]:
        if chosen.get(u) not in RATINGS:
            raise HTTPException(409, "Choose the right rating for the wines that have two")
    t = time.time()
    with db.tx() as c:
        prev = zlib.compress(json.dumps(db.rows("SELECT * FROM tom_wines")).encode())
        c.execute("UPDATE tom_uploads SET prev=NULL")      # one step back is enough
        c.execute("INSERT INTO tom_uploads(at, filename, wines, prev) VALUES (?,?,?,?)", (t, w["filename"][:120], len(w["entries"]), prev))
        c.execute("UPDATE tom_wines SET listed=0")
        for u, e in w["entries"].items():
            e = {**e, "rating": chosen[u]} if u in w["clashes"] else e
            c.execute(f"INSERT INTO tom_wines({', '.join(FIELDS)}, listed, added_at, updated_at) VALUES ({', '.join('?' * len(FIELDS))},1,?,?) "
                      f"ON CONFLICT(url) DO UPDATE SET {', '.join(f'{k}=excluded.{k}' for k in FIELDS[1:])}, listed=1, updated_at=excluded.updated_at",
                      (*(e[k] for k in FIELDS), t, t))
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('tom_stamp', ?)", (uuid.uuid4().hex,))
    _waiting.pop(token, None)
    refresh()
    log.info("Tom's list saved: %d wines from %s", len(w["entries"]), w["filename"])


def undo() -> None:
    u = db.row("SELECT * FROM tom_uploads ORDER BY id DESC LIMIT 1")
    if not u or not u["prev"]:
        raise HTTPException(409, "There's nothing to undo")
    rows = json.loads(zlib.decompress(u["prev"]).decode())
    with db.tx() as c:
        c.execute("DELETE FROM tom_wines")
        for r in rows:
            c.execute(f"INSERT INTO tom_wines({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))
        c.execute("DELETE FROM tom_uploads WHERE id=?", (u["id"],))
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('tom_stamp', ?)", (uuid.uuid4().hex,))
        if not rows:       # back to no list at all
            c.execute("UPDATE wines SET tom_verdict='', tom_url='' WHERE category='wine'")
            c.execute("DELETE FROM tom_checks")
    refresh()
    log.info("Tom's list: last upload undone")


class SaveIn(BaseModel):
    token: str
    ratings: dict[str, str] = Field(default_factory=dict)


class AnswerIn(BaseModel):
    wine_id: int
    url: str
    yes: bool


class WineIn(BaseModel):
    wine_id: int


def register(app: FastAPI, *, require_display_or_admin, require_stock_role, require_admin, hub) -> None:

    def may(request: Request) -> None:
        require_stock_role(require_display_or_admin(request))

    @app.get("/api/tom")
    def tom(request: Request):
        may(request)
        refresh()
        return picks()

    @app.post("/api/tom/preview")
    async def tom_preview(request: Request, file: UploadFile = File(...)):
        """Read and clean an export, and say what saving it would change. Nothing is saved."""
        require_admin(request)
        data = await file.read()
        if len(data) > 20 * 1024 * 1024:
            raise HTTPException(413, "That file is too big to be his list")
        return preview(data, file.filename or "list.csv")

    @app.post("/api/tom/save")
    def tom_save(request: Request, body: SaveIn):
        require_admin(request)
        save(body.token, body.ratings)
        hub.push_all({"type": "menu"})
        return picks()

    @app.post("/api/tom/undo")
    def tom_undo(request: Request):
        require_admin(request)
        undo()
        hub.push_all({"type": "menu"})
        return picks()

    @app.post("/api/tom/answer")
    def tom_answer(request: Request, body: AnswerIn):
        """Yes, that's the same wine; or no, it isn't. Remembered for every later upload."""
        may(request)
        if not db.row("SELECT 1 FROM wines WHERE id=?", (body.wine_id,)) or not db.row("SELECT 1 FROM tom_wines WHERE url=?", (body.url,)):
            raise HTTPException(404, "No such wine")
        with db.tx() as c:
            if body.yes:
                c.execute("DELETE FROM tom_choices WHERE wine_id=? AND yes=1", (body.wine_id,))
            c.execute("INSERT OR REPLACE INTO tom_choices(wine_id, url, yes, at) VALUES (?,?,?,?)", (body.wine_id, body.url, int(body.yes), time.time()))
        refresh()
        hub.push_all({"type": "menu"})
        return picks()

    @app.post("/api/tom/forget")
    def tom_forget(request: Request, body: WineIn):
        """Drop what we said about this wine and let the list decide again."""
        may(request)
        with db.tx() as c:
            c.execute("DELETE FROM tom_choices WHERE wine_id=?", (body.wine_id,))
        refresh()
        hub.push_all({"type": "menu"})
        return picks()

    @app.get("/api/tom/search")
    def tom_search(request: Request, q: str = ""):
        """Find a wine on his list by name, to match it by hand."""
        may(request)
        ws = _plain(q).split()
        if not ws:
            return {"wines": []}
        hits = [e for e in _list()["by_url"].values() if all(x in _plain(f"{e['name']} {e['vintage']} {e['region']} {e['shop']}") for x in ws)]
        hits.sort(key=lambda e: (len(e["name"]), e["name"]))
        return {"wines": [{k: e[k] for k in ("url", "name", "rating", "vintage", "kind", "region", "country", "shop")} for e in hits[:40]]}
