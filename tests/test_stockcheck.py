"""Stock check, end to end, against a fresh local Cellar server (mock Home Assistant)."""
import sys

import httpx

B = "http://127.0.0.1:8099/"
c = httpx.Client(base_url=B, timeout=20)
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


tok = c.post("api/admin/login", json={"pin": "1234"}).json()["token"]
A = {"X-Admin-Token": tok}


def post(path, body=None, ok=True):
    r = c.post(path, headers=A, json=body or {})
    if ok and r.status_code != 200:
        check(False, f"{path} {body} -> {r.status_code} {r.text[:200]}")
        return {}
    return r.json() if ok else r


def get(path):
    return c.get(path, headers=A).json()


def item(producer, barcode=None, **kw):
    return post("api/wines", {"producer": producer, "barcode": barcode, "category": "wine", "tier": "house", **kw})


def add(w, shelf, n=1):
    return post("api/bottles", {"wine_id": w["id"], "shelf_id": shelf, "count": n})


def at(w, shelf):
    """How many of w are on record on a shelf (None: not on any shelf)."""
    x = get(f"api/wines/{w['id']}")
    if shelf is None:
        return x["unplaced"]
    return sum(l["n"] for l in x["locations"] if l["shelf_id"] == shelf)


def total(w):
    return get(f"api/wines/{w['id']}")["in_stock"]


def scan(cid, shelf, code, n=1):
    out = {}
    for _ in range(n):
        out = post(f"api/stockcheck/{cid}/scan", {"shelf_id": shelf, "code": code})
    return out


def line(rv, kind, wine=None):
    return [l for l in rv["lines"] if l["kind"] == kind and (wine is None or l["wine_id"] == wine["id"])]


def answer(cid, key, do, which=None):
    return post(f"api/stockcheck/{cid}/answer", {"key": key, "do": do, "which": which})


def apply(cid, rv):
    return c.post(f"api/stockcheck/{cid}/apply", headers=A, json={"sig": rv["sig"]})


fridge = post("api/depots", {"name": "Wine fridge", "kind": "fridge", "shelves": 3})
garage = post("api/depots", {"name": "Garage", "kind": "dry", "shelves": 2})
F1, F2, F3 = [s["id"] for s in fridge["shelves"]]
G1, G2 = [s["id"] for s in garage["shelves"]]
code = {s["id"]: s["code"] for s in fridge["shelves"] + garage["shelves"]}

red, white, rose, gin = item("Red", "111"), item("White", "222"), item("Rose", "333"), item("Gin", "444", category="spirit", size_ml=700)
tonic = item("Tonic", None, category="mixer")
add(red, F1, 3); add(white, F1, 2); add(rose, F2, 2); add(tonic, F2, 1); add(rose, G1, 4)

# --- nothing open to start with; who may do it
check(get("api/stockcheck")["open"] is None, "no check open to start with")
check(c.post("api/stockcheck/start", json={"shelf_id": F1, "scope": "shelf"}).status_code == 401, "a stranger can't start one")
check(c.post("api/stockcheck/start", headers=A, json={"shelf_id": 9999, "scope": "shelf"}).status_code == 404, "no such shelf")

# --- one shelf, everything there
s = post("api/stockcheck/start", {"shelf_id": F1, "scope": "shelf"})
cid = s["id"]
check(s["current"]["left"] == 5 and s["current"]["want"] == 5, "counts down from what's on record")
r = scan(cid, F1, "111")
check(r["event"] == "ok" and r["state"]["current"]["left"] == 4, "a scan takes one off the countdown")
check(r["state"]["current"]["last"]["wine_id"] == red["id"] and r["state"]["current"]["last"]["got"] == 1, "last scanned shows")
check({x["wine_id"]: x["want"] - x["got"] for x in r["state"]["current"]["remaining"]} == {red["id"]: 2, white["id"]: 2}, "what's left is listed")
scan(cid, F1, "111", 3)
check(get(f"api/stockcheck/{cid}")["current"]["left"] == 2, "a fourth red doesn't eat into the whites")
check(post(f"api/stockcheck/{cid}/undo-scan", {"shelf_id": F1})["current"]["last"]["got"] == 3, "undo last takes one back")
r = post(f"api/stockcheck/{cid}/count", {"shelf_id": F1, "wine_id": white["id"], "n": 2})
check(r["current"]["left"] == 0, "set a quantity after one scan")
check(total(red) == 3, "stock is untouched while counting")
check(get("api/stockcheck")["open"]["id"] == cid, "an open check can be picked up again")
r = scan(cid, F1, code[F1])
check(r["event"] == "done" and r["state"]["shelves"][0]["status"] == "done", "scanning the shelf again finishes it")
rv = get(f"api/stockcheck/{cid}/review")
check(rv["lines"] == [] and rv["need"] == 0, "nothing to settle when it all matches")
res = apply(cid, rv)
check(res.status_code == 200 and res.json()["result"]["counted"] == 5, "a clean check applies")
check(get("api/stockcheck")["open"] is None, "and it's no longer open")
check(get("api/scan?code=" + code[F1])["checked_at"] is not None, "the shelf shows when it was last checked")
check(get("api/scan?code=" + code[F2])["checked_at"] is None, "a shelf never checked says so")

# --- a depot: wrong place, missing, extra, new, no barcode, not on a shelf
loose = item("Loose", "555"); add(loose, None, 1)
extra = item("Extra", "666")
s = post("api/stockcheck/start", {"shelf_id": F1, "scope": "depot"}); cid = s["id"]
check([x["status"] for x in s["shelves"]] == ["counting", "todo", "todo"], "a depot check lists its shelves")
check(c.post("api/stockcheck/start", headers=A, json={"shelf_id": G1, "scope": "shelf"}).status_code == 409, "one check at a time")
scan(cid, F1, "111", 1); scan(cid, F1, "222", 2)                       # two reds short
r = scan(cid, F1, "333")
check(r["event"] == "extra", "a bottle that isn't expected is flagged")
scan(cid, F1, "555"); scan(cid, F1, "666")
r = scan(cid, F1, "999888")
check(r["event"] == "unknown" and r["state"]["current"]["unknown"][0]["code"] == "999888", "an unknown barcode is kept for the review")
r = scan(cid, F1, code[F2])
check(r["event"] == "other" and r["shelf"]["id"] == F2, "another shelf in the depot asks first")
r = scan(cid, F1, code[G1])
check(r["event"] == "outside", "a shelf in another depot is refused")
post(f"api/stockcheck/{cid}/done", {"shelf_id": F1})
s = post(f"api/stockcheck/{cid}/shelf", {"shelf_id": F2})
check(s["current"]["id"] == F2 and s["current"]["left"] == 3, "on to the next shelf")
scan(cid, F2, "333")
r = post(f"api/stockcheck/{cid}/scan", {"shelf_id": F2, "wine_id": tonic["id"]})
check(r["state"]["current"]["left"] == 1, "an item with no barcode is counted by tapping it")
post(f"api/stockcheck/{cid}/done", {"shelf_id": F2})
post(f"api/stockcheck/{cid}/shelf", {"shelf_id": F3})
r = c.post(f"api/stockcheck/{cid}/done", headers=A, json={"shelf_id": F3})
check(r.status_code == 200, "a shelf that should be empty and is, just finishes")

rv = get(f"api/stockcheck/{cid}/review")
mv = line(rv, "move", rose)
check(len(mv) == 1 and mv[0]["from"]["id"] == F2 and mv[0]["to"]["id"] == F1 and mv[0]["do"] == "move", "extra here and short there becomes a move")
ms = line(rv, "missing", red)
check(len(ms) == 2 and all(l["do"] is None for l in ms), "each missing bottle is asked about, with no answer filled in")
check(len(line(rv, "unplaced", loose)) == 1, "a bottle in stock without a shelf is given this one")
check(line(rv, "extra", extra)[0]["do"] == "add", "a bottle not on record anywhere is added")
new = line(rv, "new")
check(len(new) == 1 and new[0]["code"] == "999888" and new[0]["do"] is None, "the unknown barcode waits for an answer")
check(rv["need"] == 3, f"three things to answer: {rv['need']}")
check(apply(cid, rv).status_code == 409, "can't apply until they're answered")
fresh = item("Newcomer", "999888")
rv = get(f"api/stockcheck/{cid}/review")
check(not line(rv, "new") and line(rv, "extra", fresh), "once it's identified it counts as an extra bottle")
check(c.post(f"api/stockcheck/{cid}/answer", headers=A, json={"key": ms[0]["key"], "do": "sell"}).status_code == 400, "only real answers are taken")
answer(cid, ms[0]["key"], "drunk")
rv = answer(cid, ms[1]["key"], "correction")
check(rv["need"] == 0, "all answered")
old = rv
rv = answer(cid, ms[1]["key"], "keep")
check(apply(cid, old).status_code == 409, "apply only takes the review you're looking at")
rv = answer(cid, ms[1]["key"], "correction")
before = {w["producer"]: total(w) for w in (red, white, rose, loose, extra, fresh)}
res = apply(cid, rv)
check(res.status_code == 200, f"applied {res.text[:200]}")
R = res.json()["result"]
check((R["moved"], R["added"], R["drunk"], R["corrected"], R["placed"]) == (1, 2, 1, 1, 1), f"result adds up: {R}")
check(at(red, F1) == 1 and at(rose, F1) == 1 and at(rose, F2) == 1 and at(rose, G1) == 4, "the shelves match the count")
check(at(loose, F1) == 1 and at(loose, None) == 0 and total(loose) == 1, "the loose bottle was placed, not added again")
check(at(extra, F1) == 1 and at(fresh, F1) == 1, "the extras were added")
h = get(f"api/shelves/{F1}/history")["events"]
check(h and all(e["check"] for e in h[:5]), "shelf history says it came from a stock check")
sid = max(x["id"] for x in get("api/sessions")["sessions"])
drunk = lambda: {f["title"]: f["qty"] for f in get(f"api/sessions/{sid}")["finished"]}  # noqa: E731
check("Red" not in drunk(), "drunk, date unknown: not in tonight's journal")
post("api/bottles/remove", {"wine_id": white["id"], "shelf_id": F1, "count": 1})
check(drunk().get("White") == 1, "a bottle taken out the usual way still is")
add(white, F1, 1)

# --- undo the lot
r = c.post(f"api/stockcheck/{cid}/undo", headers=A)
check(r.status_code == 200 and r.json()["status"] == "undone", f"undone {r.text[:160]}")
check({w["producer"]: total(w) for w in (red, white, rose, loose, extra, fresh)} == before, "stock is back as it was")
check(at(rose, F2) == 2 and at(rose, F1) == 0 and at(loose, None) == 1, "and so are the places")
check(not [e for e in get(f"api/shelves/{F1}/history")["events"] if e["check"]], "an undone check leaves nothing in the history")
check(c.post(f"api/stockcheck/{cid}/undo", headers=A).status_code == 409, "only once")

# --- one shelf: an extra that's on record elsewhere, one place or several
s = post("api/stockcheck/start", {"shelf_id": F3, "scope": "shelf"}); cid = s["id"]
scan(cid, F3, "222"); scan(cid, F3, "333")
post(f"api/stockcheck/{cid}/done", {"shelf_id": F3})
rv = get(f"api/stockcheck/{cid}/review")
w1 = line(rv, "elsewhere", white)[0]
check(w1["do"] == f"from:{F1}" and not w1["need"], "one other place: moved from there")
r1 = line(rv, "elsewhere", rose)[0]
check(r1["do"] is None and {o["do"] for o in r1["options"]} >= {f"from:{F2}", f"from:{G1}", "add", "ignore"}, "several places: you pick")
rv = answer(cid, r1["key"], f"from:{G1}")
check(apply(cid, rv).status_code == 200 and at(rose, G1) == 3 and at(rose, F3) == 1 and at(white, F1) == 1, "moved from the places chosen")
post(f"api/stockcheck/{cid}/undo")

# --- open and sealed
add(gin, G2, 2)
post("api/bottles/level", {"wine_id": gin["id"], "level_ml": 300})
s = post("api/stockcheck/start", {"shelf_id": G2, "scope": "shelf"}); cid = s["id"]
scan(cid, G2, "444")
post(f"api/stockcheck/{cid}/done", {"shelf_id": G2})
rv = get(f"api/stockcheck/{cid}/review")
g = line(rv, "missing", gin)[0]
check(g["which"] == "open" and g["which_options"] == ["open", "sealed"], "asks whether it was the open one")
rv = answer(cid, g["key"], "drunk", "sealed")
check(apply(cid, rv).status_code == 200 and get(f"api/wines/{gin['id']}")["opened"] == 1, "the sealed one went; the open one stays")
post(f"api/stockcheck/{cid}/undo")
s = post("api/stockcheck/start", {"shelf_id": G2, "scope": "shelf"}); cid = s["id"]
scan(cid, G2, "444"); post(f"api/stockcheck/{cid}/done", {"shelf_id": G2})
rv = answer(cid, line(get(f"api/stockcheck/{cid}/review"), "missing", gin)[0]["key"], "correction")
apply(cid, rv)
check(get(f"api/wines/{gin['id']}")["opened"] == 0 and total(gin) == 1, "otherwise the open one goes")
add(gin, G2, 1)

# --- stock changing while you count
s = post("api/stockcheck/start", {"shelf_id": G1, "scope": "shelf"}); cid = s["id"]
scan(cid, G1, "333", 4)
post(f"api/stockcheck/{cid}/done", {"shelf_id": G1})
rv0 = get(f"api/stockcheck/{cid}/review")
post("api/bottles/remove", {"wine_id": rose["id"], "shelf_id": G1, "count": 1})
check(apply(cid, rv0).status_code == 409, "won't apply a count that's gone stale")
rv = get(f"api/stockcheck/{cid}/review")
ch = line(rv, "changed", rose)
check(len(ch) == 1 and ch[0]["need"] and ch[0]["counted"] == 4, "asks for a recount of what changed")
rv = post(f"api/stockcheck/{cid}/recount", {"shelf_id": G1, "wine_id": rose["id"], "n": 3})
check(rv["lines"] == [] and apply(cid, rv).status_code == 200, "recounted, and it matches")

# --- empty shelves, untracked drinks, kegs of scans after Done
s = post("api/stockcheck/start", {"shelf_id": G1, "scope": "shelf"}); cid = s["id"]
r = c.post(f"api/stockcheck/{cid}/done", headers=A, json={"shelf_id": G1})
check(r.status_code == 409, "nothing scanned on a shelf with stock: asks if it's really empty")
check(scan(cid, G1, code[G1])["event"] == "empty", "the same by scanning the shelf again")
water = item("Water", "777", category="soft", untracked=True)
r = scan(cid, G1, "777")
check(r["event"] == "untracked" and r["state"]["current"]["scanned"] == 0, "always-available drinks aren't counted")
post(f"api/stockcheck/{cid}/done", {"shelf_id": G1, "empty": True})
rv = get(f"api/stockcheck/{cid}/review")
check(len(line(rv, "missing", rose)) == 3, "an empty shelf: all three are missing")
check(c.post(f"api/stockcheck/{cid}/scan", headers=A, json={"shelf_id": G1, "code": "333"}).status_code == 409, "a finished shelf takes no more scans")
s = post(f"api/stockcheck/{cid}/shelf", {"shelf_id": G1})
check(s["current"]["scanned"] == 0 and s["current"]["left"] == 3, "opening it again starts its count afresh")

# --- leave it, drop it
check(post(f"api/stockcheck/{cid}/discard")["status"] == "discarded" and get("api/stockcheck")["open"] is None, "a check can be dropped")
check(total(rose) == 5, "and nothing changed")
recent = get("api/stockcheck")["recent"]
check(recent and recent[0]["status"] in ("applied", "undone") and all(x["status"] != "discarded" for x in recent), "past checks are listed")

# --- undo refuses once the bottles have moved on
s = post("api/stockcheck/start", {"shelf_id": F3, "scope": "shelf"}); cid = s["id"]
scan(cid, F3, "222"); post(f"api/stockcheck/{cid}/done", {"shelf_id": F3})
apply(cid, get(f"api/stockcheck/{cid}/review"))
post("api/bottles/move", {"wine_id": white["id"], "from_shelf": F3, "to_shelf": G2, "count": 1})
r = c.post(f"api/stockcheck/{cid}/undo", headers=A)
check(r.status_code == 409 and at(white, G2) == 1, "can't undo over a later change")

# --- a handheld in another role can look, not change
reg = c.post("api/displays/register", json={"user_agent": "x"}).json()
did = [d for d in get("api/displays")["displays"] if not d["claimed"]][0]["id"]
c.patch(f"api/displays/{did}", headers=A, json={"name": "K", "kind": "browser", "home_role": "kitchen", "role": "kitchen", "claimed": True})
K = {"X-Display-Key": reg["key"]}
check(c.post("api/stockcheck/start", headers=K, json={"shelf_id": F1, "scope": "shelf"}).status_code == 403, "only the bar service role can check stock")

# --- a check cut short by a restart is still there (run again with --after-restart)
s = post("api/stockcheck/start", {"shelf_id": F1, "scope": "depot"})
scan(s["id"], F1, "111", 2)

print(f"\n{len(fails)} failures")
sys.exit(1 if fails else 0)
