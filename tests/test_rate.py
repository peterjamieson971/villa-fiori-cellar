"""Our own ratings and the buy list. Runs against a fresh local Cellar server (mock Home Assistant)."""
import sys

import httpx

c = httpx.Client(base_url="http://127.0.0.1:8099/", timeout=20)
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


A = {"X-Admin-Token": c.post("api/admin/login", json={"pin": "1234"}).json()["token"]}
post = lambda p, b=None, h=A: c.post(p, headers=h, json=b or {})  # noqa: E731
get = lambda p: c.get(p, headers=A).json()  # noqa: E731


def item(producer, n, category="wine", **kw):
    w = post("api/wines", {"producer": producer, "category": category, "tier": "house", **({"wine_type": "red"} if category == "wine" else {}), **kw}).json()
    if n:
        post("api/bottles", {"wine_id": w["id"], "count": n})
    return w["id"]


add = lambda w, n=1: post("api/bottles", {"wine_id": w, "count": n})  # noqa: E731
drink = lambda w, n=1: post("api/bottles/remove", {"wine_id": w, "count": n})  # noqa: E731
rate = lambda w, **kw: post("api/rate", {"wine_id": w, **kw})  # noqa: E731
opened = lambda: {x["id"]: x for x in get("api/rate")["wines"]}  # noqa: E731


def buy():
    b = get("api/buy")
    return {i["id"]: {**i, "shop": g["shop"]} for g in b["groups"] for i in g["items"]}, {i["id"]: i for i in b["got"]}, {i["id"]: i for i in b["ask"]}


one, two, three, four = item("One", 2), item("Two", 1), item("Three", 1), item("Four", 3)
gin = item("Gin", 1, "spirit", size_ml=700)

# --- recently opened
check(opened() == {}, "nothing opened yet")
check(c.get("api/rate").status_code == 401, "a stranger can't look")
post("api/bottles/level", {"wine_id": one, "level_ml": 400})
drink(two); drink(gin)
post("api/bottles/remove", {"wine_id": three, "count": 1, "status": "removed"})
o = opened()
check(set(o) == {one, two}, f"wines opened or finished; not a correction, not a gin {set(o)}")
check(o[one]["state"] == "open" and o[two]["state"] == "finished" and o[one]["in_stock"] == 2 and o[two]["in_stock"] == 0 and o[one]["opened"], "says which are still open and what's left")
add(two, 2); drink(two)
check(len(get("api/rate")["wines"]) == 2 and opened()[two]["times"] == 2, "the same wine twice is one line")

# --- rating
check(rate(one, stars=4).json()["stars"] == 4 and opened()[one]["stars"] == 4, "four stars")
check(rate(one, again=True).json()["again"] is True and opened()[one]["stars"] == 4, "would buy again, and the stars stay")
check(rate(one, stars=0).json()["stars"] is None and opened()[one]["again"] is True, "stars can be cleared on their own")
check(rate(one, stars=6).status_code == 422 and rate(9999, stars=3).status_code == 404, "one to five, and only our wines")
check(rate(one, again=None).json()["again"] is None, "the answer can be taken back")
rate(one, stars=5)
w = get(f"api/wines/{one}")
check(w["our_stars"] == 5 and w["our_again"] is None, "on the wine's own page")
check([x["our_stars"] for x in get("api/wines?q=One")["wines"]] == [5], "and in searches")
check({x["id"]: x["our_stars"] for x in get("api/reports/wines")["wines"]}[one] == 5, "and in reports")
m = [x for x in get("api/menu")["wine"] if x["id"] == one][0]
check("our_stars" not in m and "our_again" not in m, "not on the guest menu")

# --- what to buy
b, got, ask = buy()
check(b == {}, "nothing to buy yet")
check(three not in ask and one not in ask, "only wines that have run out are asked about")
drink(two)
b, got, ask = buy()
check(set(ask) == {two}, "a wine that's run out: would you buy it again?")
rate(two, again=True)
b, got, ask = buy()
check(set(b) == {two} and not ask and b[two]["shop"] == "" and "none left" in b[two]["why"].lower(), f"yes: on the list, shop not known {b}")
rate(one, again=True)
check(one not in buy()[0], "would buy again, but there's still a sealed one: not yet")
drink(one)      # the open one goes first, leaving the sealed one
check(one not in buy()[0], "still one left")
post("api/bottles/level", {"wine_id": one, "level_ml": 300})
check("open" in buy()[0][one]["why"].lower(), "the last one's open: on the list")
rate(two, again=False)
b, got, ask = buy()
check(two not in b and two not in ask, "no: off the list and not asked again")
rate(two, again=True)

# --- where it came from
def receipt(shop, date, lines):
    return post("api/receipts/apply", {"retailer": shop, "date": date, "total": None, "images": [], "lines": lines})


r = receipt("Aldi", "2026-12-23", [{"text": "TWO RED", "qty": 2, "unit_price": 7.99, "wine_id": two}])
check(r.status_code == 200, f"receipt saved {r.text[:120]}")
i = buy()[0][two]
check((i["shop"], i["price"], i["bought_on"], i["from"]) == ("Aldi", 7.99, "2026-12-23", "receipt"), f"shop, price and date from the receipt {i}")
receipt("Tesco", "2026-12-30", [{"text": "TWO RED", "qty": 1, "unit_price": 8.5, "wine_id": two}])
check(buy()[0][two]["shop"] == "Tesco", "the latest receipt wins")
post("api/buy/shop", {"wine_id": one, "shop": "  Majestic "})
i = buy()[0][one]
check(i["shop"] == "Majestic" and i["from"] == "you", "set by hand when there's no receipt")
post("api/buy/shop", {"wine_id": two, "shop": "Costco"})
check(buy()[0][two]["shop"] == "Costco", "yours beats an older receipt")
post("api/buy/shop", {"wine_id": two, "shop": ""})
check(buy()[0][two]["shop"] == "Tesco", "clear it and the receipt's back")
g = get("api/buy")
check([x["shop"] for x in g["groups"]] == ["Majestic", "Tesco"] and {"Aldi", "Majestic", "Tesco"} <= set(g["shops"]), "grouped by shop, and the shops we use are offered")

# --- working through the list
post("api/buy/mark", {"wine_id": two, "state": "got"})
b, got, ask = buy()
check(two not in b and two in got, "ticked: bought, waiting to be put away")
post("api/buy/mark", {"wine_id": two, "state": ""})
check(two in buy()[0], "untick it")
post("api/buy/mark", {"wine_id": two, "state": "got"})
add(two)
b, got, ask = buy()
check(two not in b and two not in got, "put away: gone from the list")
drink(two)
check(two in buy()[0], "and back when it runs out again")
post("api/buy/mark", {"wine_id": two, "state": "off"})
check(two not in buy()[0], "left off this time")
add(two); drink(two)
check(two in buy()[0], "but not for ever")
post("api/buy/mark", {"wine_id": four, "state": "add", "qty": 6})
i = buy()[0][four]
check(i["qty"] == 6 and i["why"] == "Added by you", "anything can be added by hand, with a number")
post("api/buy/mark", {"wine_id": two, "state": "want", "qty": 3})
check(buy()[0][two]["qty"] == 3, "change how many")
check(post("api/buy/mark", {"wine_id": two, "state": "maybe"}).status_code == 400, "only known states")
post("api/buy/mark", {"wine_id": four, "state": "off"})
check(four not in buy()[0], "take it off again")

# --- stock levels feed it too, drinks of every kind
dep = post("api/depots", {"name": "Fridge", "kind": "fridge", "shelves": 1}).json()
tonic = item("Tonic", 0, "mixer")
c.put("api/pars", headers=A, json={"wine_id": tonic, "depot_id": dep["id"], "min_qty": 2, "target_qty": 8})
i = buy()[0][tonic]
check(i["qty"] == 8 and "level" in i["why"].lower(), f"below its level: how many to get back up {i}")

# --- the bar's own reorder list at closing leaves out what you wouldn't buy again
s = get("api/sessions"); sid = max(x["id"] for x in s["sessions"])
last = item("Last", 1); drink(last)
names = lambda: [x["title"] for x in get(f"api/sessions/{sid}")["reorder"]]  # noqa: E731
check("Last" in names(), "ran out tonight")
rate(last, again=False)
check("Last" not in names(), "not if you wouldn't buy it again")

c.delete(f"api/wines/{two}", headers=A)
check(c.get("api/buy", headers=A).status_code == 200 and c.get("api/rate", headers=A).status_code == 200, "deleting a wine leaves no loose ends")
reg = c.post("api/displays/register", json={"user_agent": "x"}).json()
did = [d for d in get("api/displays")["displays"] if not d["claimed"]][0]["id"]
c.patch(f"api/displays/{did}", headers=A, json={"name": "iPad", "kind": "browser", "home_role": "bar_guest", "role": "bar_guest", "claimed": True})
G = {"X-Display-Key": reg["key"]}
check(c.get("api/rate", headers=G).status_code == 403 and c.get("api/buy", headers=G).status_code == 403 and post("api/rate", {"wine_id": one, "stars": 1}, G).status_code == 403, "the guest screen can't see or change any of it")

print(f"\n{len(fails)} failures")
sys.exit(1 if fails else 0)
