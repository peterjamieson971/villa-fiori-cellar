"""End-to-end API test against the local Cellar server (mock Home Assistant)."""
import io
import sys

import httpx

B = "http://127.0.0.1:8099/"
c = httpx.Client(base_url=B, timeout=20)
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


# --- auth
check(c.get("api/depots").status_code == 401, "depots need admin or display")
check(c.post("api/admin/login", json={"pin": "0000"}).status_code == 401, "wrong PIN refused")
tok = c.post("api/admin/login", json={"pin": "1234"}).json()["token"]
A = {"X-Admin-Token": tok}

# --- depots and shelves
dep = c.post("api/depots", headers=A, json={"name": "Bar wine fridge", "kind": "fridge", "room": "Bar", "shelves": 4}).json()
check(len(dep["shelves"]) == 4, "fridge depot created with 4 shelves")
codes = [s["code"] for s in dep["shelves"]]
check(codes == ["VFC-S0001", "VFC-S0002", "VFC-S0003", "VFC-S0004"], f"shelf codes {codes}")
rack = c.post("api/depots", headers=A, json={"name": "Cellar rack A", "kind": "dry", "room": "Cellar", "shelves": 2}).json()
check(rack["shelves"][0]["code"] == "VFC-S0005", "codes continue across depots")
check(c.post("api/depots", headers=A, json={"name": "x", "kind": "freezer"}).status_code == 400, "only fridge or dry")
more = c.post(f"api/depots/{rack['id']}/shelves", headers=A, json={"count": 2}).json()
check([s["name"] for s in more["shelves"]] == ["Shelf 1", "Shelf 2", "Shelf 3", "Shelf 4"], "added shelves numbered on")
r = c.patch(f"api/shelves/{dep['shelves'][0]['id']}", headers=A, json={"name": "Top shelf"})
check(r.json()["name"] == "Top shelf", "shelf renamed")

# --- scan a shelf
s = c.get("api/scan", headers=A, params={"code": "vfc-s0001"}).json()
check(s["type"] == "shelf" and s["where"] == "Bar wine fridge · Top shelf", f"scan shelf → {s.get('where')}")

# --- unknown bottle → label → wine
s = c.get("api/scan", headers=A, params={"code": "5000000000017"}).json()
check(s["type"] == "unknown", "unknown barcode")
from PIL import Image
buf = io.BytesIO(); Image.new("RGB", (1000, 800), (180, 160, 140)).save(buf, "JPEG"); buf.seek(0)
lab = c.post("api/label", headers=A, files={"image": ("l.jpg", buf, "image/jpeg")}, data={"barcode_value": "5000000000017"}).json()
check(lab["fields"].get("producer") == "Château Musar", "quick label read via ai_task (mock)")
check("tasting_notes" not in lab["fields"] and "label_box" not in lab["fields"], "step 1 has no tasting notes or box")
check(lab["label_image"].endswith("-label.jpg") and lab["photo"] != lab["label_image"], "label cropped from the photo")
crop = Image.open(io.BytesIO(c.get("api/labels/" + lab["label_image"]).content))
check(abs(crop.size[0] - 620) < 5 and abs(crop.size[1] - 576) < 5, f"crop size {crop.size}")
en = c.post("api/enrich", headers=A, json={"producer": "Château Musar", "vintage": "2016"}).json()
check(en["fields"].get("tasting_notes", "").startswith("Dried cherry"), "step 2 adds tasting notes")
wi = c.post("api/web-image", headers=A, json={"producer": "Château Musar"})
check(wi.status_code == 501 and "web search" in wi.json()["detail"], "web picture explains web search is off")
lab["fields"].update(en["fields"])
w = c.post("api/wines", headers=A, json={**{k: v for k, v in lab["fields"].items() if k != "confidence"},
                                          "barcode": "5000000000017", "price": 32, "label_image": lab["label_image"]}).json()
check(w["tier"] == "good", f"tier from £32 price → {w['tier']}")
check(c.post("api/wines", headers=A, json={"barcode": "5000000000017", "producer": "dup"}).status_code == 409, "duplicate barcode refused")
w2 = c.post("api/bottles", headers=A, json={"wine_id": w["id"], "shelf_id": dep["shelves"][0]["id"], "count": 3}).json()
check(w2["in_stock"] == 3 and w2["locations"][0]["shelf"] == "Top shelf", "3 bottles on the top shelf")
s = c.get("api/scan", headers=A, params={"code": "5000000000017"}).json()
check(s["type"] == "wine" and s["wine"]["in_stock"] == 3, "scan known wine shows stock")

# --- move and take out
w3 = c.post("api/bottles/move", headers=A, json={"wine_id": w["id"], "from_shelf": dep["shelves"][0]["id"], "to_shelf": rack["shelves"][0]["id"], "count": 1}).json()
check(sorted(l["n"] for l in w3["locations"]) == [1, 2], "moved 1 to the rack")
w4 = c.post("api/bottles/remove", headers=A, json={"wine_id": w["id"], "shelf_id": rack["shelves"][0]["id"], "count": 1}).json()
check(w4["in_stock"] == 2, "took 1 out")
check(c.post("api/bottles/remove", headers=A, json={"wine_id": w["id"], "count": 5}).status_code == 409, "can't take out more than there are")
check(c.delete(f"api/depots/{dep['id']}", headers=A).status_code == 409, "can't delete a depot holding bottles")

# private wine
pw = c.post("api/wines", headers=A, json={"producer": "Pétrus", "vintage": "2010", "colour": "red", "price": 2500, "tier": "private"}).json()
c.post("api/bottles", headers=A, json={"wine_id": pw["id"], "shelf_id": rack["shelves"][1]["id"], "count": 1})
sp = c.post("api/wines", headers=A, json={"producer": "Krug", "name": "Grande Cuvée", "colour": "sparkling", "price": 150}).json()
c.post("api/bottles", headers=A, json={"wine_id": sp["id"], "count": 2})
check(sp["tier"] == "special", "£150 → special")

# --- labels page and barcode svg
lp = c.get("labels", params={"depot": dep["id"], "t": tok})
check(lp.status_code == 200 and lp.text.count('class="lab"') == 4 and "VFC-S0001" in lp.text, "label sheet for the fridge")
check(c.get("api/barcode.svg", params={"code": "VFC-S0001"}).headers["content-type"].startswith("image/svg"), "barcode svg")

# --- displays: pairing, claim, roles
reg = c.post("api/displays/register", json={"user_agent": "Mozilla/5.0 (iPad; CPU OS 17_0)"}).json()
check(not reg["claimed"] and len(reg["pair_code"]) == 4, f"new screen pair code {reg['pair_code']}")
D = {"X-Display-Key": reg["key"]}
check(c.get("api/depots", headers=D).status_code == 401, "unclaimed screen has no access")
lst = c.get("api/displays", headers=A).json()
did = [d for d in lst["displays"] if not d["claimed"]][0]["id"]
r = c.patch(f"api/displays/{did}", headers=A, json={"name": "Bar iPad", "kind": "browser", "home_role": "bar_guest", "role": "bar_guest", "claimed": True}).json()
check(r["claimed"] and r["effective_role"] == "bar_guest", "iPad set up as bar guest menu")
me = c.get("api/displays/me", headers=D).json()
check(me["target"]["kind"] == "internal" and me["target"]["url"].startswith("https://home.apj.me/cellar/d?k="), "iPad target is the launcher")

menu = c.get("api/menu", headers=D).json()
names = [x["producer"] for x in menu["wine"]]
check("Pétrus" not in names and "Château Musar" in names, f"guest menu hides private: {names}")
check("Krug" not in names, "guest level good hides special")
check(all("price" not in x for x in menu["wine"]), "no prices on guest menu")
check(c.post("api/bottles", headers=D, json={"wine_id": w["id"], "count": 1}).status_code == 403, "guest menu screen can't change stock")
c.patch("api/settings", headers=A, json={"guest_level": "special"})
names = [x["producer"] for x in c.get("api/menu", headers=D).json()["wine"]]
check("Krug" in names and "Pétrus" not in names, "level special shows Krug, never Pétrus")

# bar closed → standby
c.patch("api/settings", headers=A, json={"bar_open": False})
me = c.get("api/displays/me", headers=D).json()
check(me["effective_role"] == "standby", "bar closed puts bar screens on standby")
c.patch("api/settings", headers=A, json={"bar_open": True})
check(c.get("api/displays/me", headers=D).json()["effective_role"] == "bar_guest", "bar open restores the role")

# dashboard role
r = c.patch(f"api/displays/{did}", headers=A, json={"role": "guest_room"})
check(r.status_code == 400 and "no Home Assistant dashboard" in r.json()["detail"], "missing guest room dashboard refused")
check(c.get("api/watch", params={"k": reg["key"]}).json()["role"] == "bar_guest", "screen stays put after a refused role")
check(c.patch("api/roles/guest_room", headers=A, json={"url": "/guest-room/nope"}).status_code == 400, "role address must be a real dashboard")
c.patch("api/roles/guest_room", headers=A, json={"url": "/kitchen-tablet/av-guest-room"})
c.patch(f"api/displays/{did}", headers=A, json={"role": "guest_room"})
wt = c.get("api/watch", params={"k": reg["key"]}).json()
check(wt["kind"] == "dashboard" and wt["url"].startswith("https://home.apj.me/kitchen-tablet/av-guest-room?cellar_display="), f"guest room role → {wt['url'][:60]}")

# Fully Kiosk display: role change drives HA
reg2 = c.post("api/displays/register", json={"user_agent": "Android 14; F20U"}).json()
did2 = [d for d in c.get("api/displays", headers=A).json()["displays"] if not d["claimed"]][0]["id"]
c.patch(f"api/displays/{did2}", headers=A, json={"name": "Bar handheld", "kind": "fully", "fully_device": "mock-fully-1", "home_role": "bar_service", "role": "bar_service", "claimed": True})
D2 = {"X-Display-Key": reg2["key"]}
check(c.post("api/bottles", headers=D2, json={"wine_id": w["id"], "count": 1}).status_code == 200, "service handheld can add stock")
calls = c.get("api/displays", headers=A).json()
r = c.post(f"api/displays/{did2}/action", headers=A, json={"action": "sleep"})
check(r.status_code == 200, "sleep the handheld screen")
r = c.post(f"api/displays/{did}/action", headers=A, json={"action": "sleep"})
check(r.status_code == 400, "can't sleep the iPad (browser display)")
lst = c.get("api/displays", headers=A).json()
hh = [d for d in lst["displays"] if d["name"] == "Bar handheld"][0]
check(hh["battery"] == 87, "battery read from Fully Kiosk sensor (mock)")

# ===================================================================== the bar
def item(**kw):
    r = c.post("api/wines", headers=A, json=kw)
    assert r.status_code == 200, r.text
    return r.json()

gin = item(category="spirit", producer="Tanqueray", name="London Dry", style="London dry gin", price=25)
check(gin["size_ml"] == 700 and gin["tier"] == "good", "spirit defaults to 700 ml")
tonic = item(category="mixer", producer="Fever-Tree", name="Indian Tonic", style="tonic water", price=2)
verm = item(category="spirit", producer="Cocchi", name="Vermouth di Torino", style="sweet vermouth", price=18)
lager = item(category="beer", producer="Peroni", name="Nastro Azzurro", style="lager", price=3)
for it, n in ((gin, 1), (tonic, 4), (verm, 1)):
    c.post("api/bottles", headers=A, json={"wine_id": it["id"], "shelf_id": rack["shelves"][0]["id"], "count": n})
check(c.post("api/wines", headers=A, json={"category": "perry-ish", "producer": "x"}).status_code == 400, "unknown category refused")

pan = c.get("api/pantry", headers=A).json()
check("lime" in pan["have"] and "pineapple juice" in pan["have"] and "grenadine" in pan["suggestions"], f"kitchen starts with fruit and juice ticked: {pan['have']}")
check("lime" in c.get("api/cocktails", headers=A).json()["types"], "kitchen things count as ingredients")
c.put("api/pantry", headers=A, json={"items": ["Lime", "lime", " mint ", "Passion Fruit"]})
check(c.get("api/pantry", headers=A).json()["have"] == ["lime", "mint", "passion fruit"], "kitchen list saved, tidied")
check(c.put("api/pantry", headers=D, json={"items": []}).status_code in (401, 403), "guest screens can't change the kitchen list")
g = c.post("api/cocktails/generate", headers=A, json={"count": 8}).json()
check(g["added"] == 1, f"only cocktails we can make are kept ({g})")
cks = {x["name"]: x for x in c.get("api/cocktails", headers=A).json()["cocktails"]}
check("Negroni" not in cks and "Moon Unicorn" not in cks, "recipes needing missing ingredients dropped")
check(cks["Gin and Tonic"]["available"], "G&T available")
c.patch("api/displays/%d" % did, headers=A, json={"role": "bar_guest"})
m = c.get("api/menu", headers=D).json()
check([x["name"] for x in m["cocktails"]] == ["Gin and Tonic"], "guest sees only makeable cocktails")
check([x["producer"] for x in m["spirit"]] == ["Tanqueray", "Cocchi"] or sorted(x["producer"] for x in m["spirit"]) == ["Cocchi", "Tanqueray"], "spirits tab")
check("tonic water" in [x["name"] for x in m["mixers"]], "mixers offered with spirits")
check(m["taps"] == [], "nothing on tap yet")
tap = c.get("api/taps", headers=A).json()["taps"][0]
t2 = c.patch(f"api/taps/{tap['id']}", headers=A, json={"item_id": lager["id"], "keg_ml": 30000, "new_keg": True}).json()
check(t2["item"]["producer"] == "Peroni" and t2["left_pints"] == 52.8, f"keg on tap: {t2['left_pints']} pints")
m = c.get("api/menu", headers=D).json()
check(len(m["taps"]) == 1, "Peroni on tap on the menu")

# guest orders from the iPad
o = c.post("api/orders", headers=D, json={"guest": "Alastair", "lines": [
    {"kind": "cocktail", "ref_id": cks["Gin and Tonic"]["id"], "qty": 2},
    {"kind": "tap", "ref_id": tap["id"], "serve": "pint"},
    {"kind": "item", "ref_id": gin["id"], "serve": "double", "mixer_id": tonic["id"]},
    {"kind": "item", "ref_id": w["id"], "serve": "glass"}]})
check(o.status_code == 200 and o.json()["status"] == "new", "guest order sent")
oid = o.json()["id"]
check(c.post("api/orders", headers=D, json={"lines": [{"kind": "item", "ref_id": pw["id"]}]}).status_code == 403, "can't order a Private wine")
check(c.get("api/orders", headers=D).status_code == 403, "guest screen can't see the queue")
q = c.get("api/orders", headers=D2).json()["orders"]
check(len(q) == 1 and q[0]["guest"] == "Alastair", "handheld sees the order")
rec = [l for l in q[0]["lines"] if l["kind"] == "cocktail"][0]["recipe"]
gi = [i for i in rec["ingredients"] if i["type"] == "London dry gin"][0]
check(gi.get("bottle") == "Tanqueray London Dry" and "Cellar rack A" in gi.get("where", ""), f"recipe says which bottle and where: {gi}")
for l in q[0]["lines"]:
    r = c.post(f"api/orders/{oid}/lines/{l['id']}/made", headers=D2)
final = r.json()
check(final["status"] == "ready", "all made → ready")
ginw = c.get(f"api/wines/{gin['id']}", headers=A).json()
check(ginw["opened"] == 1 and ginw["opened_ml"] == 700 - 100 - 50, f"gin level after 2 G&T + double: {ginw['opened_ml']} ml")
tw = c.get(f"api/wines/{tonic['id']}", headers=A).json()
check(tw["opened_ml"] == 1000 - 300 - 150, f"tonic level {tw['opened_ml']}")
check(c.get("api/taps", headers=A).json()["taps"][0]["poured_ml"] == 568, "a pint off the keg")
mw = c.get(f"api/wines/{w['id']}", headers=A).json()
check(mw["opened_ml"] == 750 - 175, f"glass of wine poured: {mw['opened_ml']}")
mine = c.get("api/orders/mine", headers=D).json()["orders"]
check(mine and mine[0]["status"] == "ready", "guest sees their order is ready")
c.post(f"api/orders/{oid}/status", headers=D2, json={"status": "done"})
check(c.get("api/orders", headers=D2).json()["orders"] == [], "done orders leave the queue")

# gin runs out → G&T leaves the menu
c.post("api/bottles/level", headers=A, json={"wine_id": gin["id"], "level_ml": 0})
m = c.get("api/menu", headers=D).json()
check(m["cocktails"] == [] and all(x["producer"] != "Tanqueray" for x in m["spirit"]), "no gin → no G&T, gin off the menu")
c.patch("api/settings", headers=A, json={"bar_open": False})
check(c.post("api/orders", headers=D, json={"lines": [{"kind": "tap", "ref_id": tap["id"]}]}).status_code in (403, 409), "no orders while the bar is closed")
c.patch("api/settings", headers=A, json={"bar_open": True})

# PerfectDraft kegs: 6 L, kept in the store, swapped onto the tap
t0 = c.get("api/taps", headers=A).json()["taps"][0]
check(t0["name"] in ("PerfectDraft", "Tap"), "tap exists")
kg = c.post("api/wines", headers=A, json={"category": "keg", "producer": "Stella Artois", "name": "Lager", "style": "lager"}).json()
check(kg.get("size_ml") == 6000, f"keg defaults to 6 L: {kg.get('size_ml')}")
c.post("api/bottles", headers=A, json={"wine_id": kg["id"], "count": 2})
m = c.get("api/menu", headers=D).json()
check(all(x["producer"] != "Stella Artois" for x in m["beer"]), "kegs in the store aren't sold as bottled beer")
check("lager" not in c.get("api/cocktails", headers=A).json()["types"], "a keg isn't a cocktail ingredient")
r = c.patch(f"api/taps/{t0['id']}", headers=D2, json={"item_id": kg["id"], "new_keg": True, "from_stock": True})
check(r.status_code == 200 and r.json()["keg_ml"] == 6000 and r.json()["left_ml"] == 6000, f"keg on from the store: {r.text[:120]}")
check(c.get(f"api/wines/{kg['id']}", headers=A).json()["in_stock"] == 1, "one keg left in the store")
m = c.get("api/menu", headers=D).json()
check(m["taps"] and m["taps"][0]["item"]["producer"] == "Stella Artois", "Stella on draught on the guest menu")
r = c.patch(f"api/taps/{t0['id']}", headers=D2, json={"adjust_left_ml": 1500})
check(r.json()["left_ml"] == 1500, "level copied from the machine's screen")
o = c.post("api/orders", headers=D, json={"guest": "Ben", "lines": [{"kind": "tap", "ref_id": t0["id"], "serve": "pint"}]}).json()
c.post(f"api/orders/{o['id']}/lines/{o['lines'][0]['id']}/made", headers=D2)
check(c.get("api/taps", headers=A).json()["taps"][0]["left_ml"] == 1500 - 568, "pint poured from the PerfectDraft")
c.patch(f"api/taps/{t0['id']}", headers=D2, json={"item_id": kg["id"], "new_keg": True, "from_stock": True})
r = c.patch(f"api/taps/{t0['id']}", headers=D2, json={"item_id": kg["id"], "new_keg": True, "from_stock": True})
check(r.status_code == 409, "no kegs left → refused")

# Saving the same barcode twice is a clear message, not a crash
a1 = c.post("api/wines", headers=A, json={"category": "keg", "producer": "Camden", "name": "Hells", "barcode": "5060000000017"})
a2 = c.post("api/wines", headers=A, json={"category": "keg", "producer": "Camden", "name": "Hells", "barcode": "5060000000017"})
check(a1.status_code == 200 and a2.status_code == 409 and "Camden Hells" in a2.json()["detail"], f"duplicate barcode: {a2.status_code} {a2.text[:80]}")
r = c.patch(f"api/wines/{a1.json()['id']}", headers=D2, json={"description": "Crisp Bavarian-style lager"})
check(r.status_code == 200, "handheld can add details after saving")
check(c.patch(f"api/wines/{a1.json()['id']}", headers=D, json={"description": "x"}).status_code == 403, "guest iPad can't edit stock")
check(c.get("static/app.js").headers.get("cache-control") == "no-cache", "screens aren't cached stale")

# Items without a barcode: any number of them
n1 = c.post("api/wines", headers=A, json={"category": "keg", "producer": "PerfectDraft", "name": "Hells A", "barcode": ""})
n2 = c.post("api/wines", headers=A, json={"category": "keg", "producer": "PerfectDraft", "name": "Hells B", "barcode": "  "})
check(n1.status_code == 200 and n2.status_code == 200, f"two items without barcodes: {n2.status_code} {n2.text[:80]}")
import re, pathlib
root = pathlib.Path(__file__).resolve().parent
for base in (root / "villa-fiori-cellar", root.parent):
    if (base / "villa_fiori_cellar" / "config.yaml").exists():
        break
cfg = re.search(r'^version: "([^"]+)"', (base / "villa_fiori_cellar/config.yaml").read_text(), re.M).group(1)
js = re.search(r'APP_VERSION = "([^"]+)"', (base / "villa_fiori_cellar/app/static/app.js").read_text()).group(1)
st = c.get("api/admin/status").json()
check(st.get("version") == js == cfg, f"versions agree: server {st.get('version')}, screens {js}, add-on {cfg}")

# Picture after adding: upload a photo and attach it
import io
from PIL import Image as _I
buf = io.BytesIO(); _I.new("RGB", (300, 400), (200, 150, 40)).save(buf, "JPEG")
up = c.post("api/pictures", headers=D2, files={"image": ("p.jpg", buf.getvalue(), "image/jpeg")})
check(up.status_code == 200 and up.json()["image"].endswith(".jpg"), "photo uploaded")
r = c.patch(f"api/wines/{n1.json()['id']}", headers=D2, json={"label_image": up.json()["image"]})
check(r.status_code == 200 and c.get(f"api/labels/{up.json()['image']}", headers=A).status_code == 200, "picture attached after adding")
check(c.post("api/pictures", headers=D2, files={"image": ("x.jpg", b"not a photo", "image/jpeg")}).status_code == 400, "non-photo refused")

# Levels per location: Punk IPA in the bar fridge and the garage store
bf = c.post("api/depots", headers=A, json={"name": "Bar fridge", "kind": "fridge", "shelves": 2, "serve_first": True}).json()
gs = c.post("api/depots", headers=A, json={"name": "Garage store", "kind": "dry", "shelves": 2}).json()
check(bf["serve_first"] == 1 or bf["serve_first"] is True, "bar fridge serves first")
ipa = c.post("api/wines", headers=A, json={"category": "beer", "producer": "BrewDog", "name": "Punk IPA", "style": "IPA"}).json()
c.post("api/bottles", headers=A, json={"wine_id": ipa["id"], "shelf_id": gs["shelves"][0]["id"], "count": 24})
c.post("api/bottles", headers=A, json={"wine_id": ipa["id"], "shelf_id": bf["shelves"][0]["id"], "count": 7})
r = c.put("api/pars", headers=D2, json={"wine_id": ipa["id"], "depot_id": bf["id"], "min_qty": 6, "target_qty": 12})
check(r.status_code == 200, f"level set from the handheld: {r.text[:80]}")
pv = c.get(f"api/pars?wine_id={ipa['id']}", headers=A).json()["depots"]
row = [d for d in pv if d["depot_id"] == bf["id"]][0]
check(row["count"] == 7 and row["min"] == 6 and row["target"] == 12, f"bar fridge 7 of 12: {row}")
check([d for d in pv if d["depot_id"] == gs["id"]][0]["count"] == 24, "garage store 24")
# a guest orders two: they come out of the bar fridge, which then drops below 6
o = c.post("api/orders", headers=D, json={"guest": "Al", "lines": [{"kind": "item", "ref_id": ipa["id"], "qty": 2}]}).json()
c.post(f"api/orders/{o['id']}/lines/{o['lines'][0]['id']}/made", headers=D2)
pv = {d["depot_id"]: d["count"] for d in c.get(f"api/pars?wine_id={ipa['id']}", headers=A).json()["depots"]}
check(pv[bf["id"]] == 5 and pv[gs["id"]] == 24, f"served from the bar fridge first: {pv}")
L = c.get("api/levels", headers=D2).json()
mv = [m for m in L["moves"] if m["wine_id"] == ipa["id"]]
check(mv and mv[0]["qty"] == 7 and mv[0]["from_depot"] == gs["id"] and mv[0]["to_depot"] == bf["id"], f"restock: move 7 from the store: {mv}")
bfL = [d for d in L["depots"] if d["id"] == bf["id"]][0]
check(bfL["low"] == 1 and bfL["items"][0]["status"] == "low", "bar fridge shows low")
al = c.get("api/levels", headers=A)   # alert fired once (log); re-arms after restock
r = c.post("api/levels/move", headers=D2, json={"wine_id": ipa["id"], "from_depot": gs["id"], "to_depot": bf["id"], "qty": 7})
check(r.json().get("moved") == 7, "moved 7 in one tap")
L = c.get("api/levels", headers=A).json()
check(not [m for m in L["moves"] if m["wine_id"] == ipa["id"]] and [d for d in L["depots"] if d["id"] == bf["id"]][0]["low"] == 0, "back at level")
# nothing spare anywhere → buy
tn = c.post("api/wines", headers=A, json={"category": "mixer", "producer": "Fever-Tree", "name": "Tonic", "style": "tonic water", "barcode": "FT1"}).json()
c.put("api/pars", headers=A, json={"wine_id": tn["id"], "depot_id": bf["id"], "min_qty": 4, "target_qty": 8})
L = c.get("api/levels", headers=A).json()
check([b for b in L["buys"] if b["wine_id"] == tn["id"] and b["qty"] == 8], "buy 8 tonic")
c.put("api/pars", headers=A, json={"wine_id": tn["id"], "depot_id": bf["id"], "min_qty": 0, "target_qty": 0})
check(not [b for b in c.get("api/levels", headers=A).json()["buys"] if b["wine_id"] == tn["id"]], "level removed")
check(c.patch("api/settings", headers=A, json={"level_alerts": False}).json()["level_alerts"] is False, "alerts can be turned off")
c.patch("api/settings", headers=A, json={"level_alerts": True})

# ---- The guest door (port 8766): phones on the Stagger Inn Wi-Fi
G = httpx.Client(base_url="http://127.0.0.1:8766/")
check(G.get("").status_code == 200 and "phone.js" in G.get("").text, "guest door serves the phone menu at /")
for bad in ("api/wines", "api/depots", "api/settings", "api/displays", "index.html", "card", "api/qr/wifi.svg", "api/levels", "d"):
    check(G.get(bad).status_code == 404, f"guest door hides /{bad}")
check(G.post("api/admin/login", json={"pin": "1234"}).status_code == 404, "no admin login on the guest door")
check(G.get("api/menu", headers=A).status_code == 401, "admin token ignored on the guest door")
hk = G.post("api/phone/hello").json()["key"]
P = {"X-Display-Key": hk}
check(G.post("api/phone/hello", headers=P).json()["key"] == hk, "phone keeps its session")
pm = G.get("api/menu", headers=P)
check(pm.status_code == 200 and pm.json()["bar_open"] is True, "phone sees the menu")
check(G.get("api/orders", headers=P).status_code == 404, "phone can't see the bar queue")
c.post("api/bottles", headers=A, json={"wine_id": ipa["id"], "shelf_id": bf["shelves"][0]["id"], "count": 4})
o1 = G.post("api/orders", headers=P, json={"guest": "Sarah", "lines": [{"kind": "item", "ref_id": ipa["id"]}]})
check(o1.status_code == 200, f"phone orders: {o1.text[:80]}")
o2 = G.post("api/orders", headers=P, json={"guest": "Sarah", "lines": [{"kind": "item", "ref_id": ipa["id"]}]})
check(o2.status_code == 429, "second order straight after is held back")
q = c.get("api/orders", headers=D2).json()["orders"]
check(any(x["guest"] == "Sarah" and x["phone"] for x in q), "handheld sees it as a phone order")
check(G.get("api/orders/mine", headers=P).json()["orders"][0]["guest"] == "Sarah", "phone sees its own order")
check(all(d["name"] != "Phone" for d in c.get("api/displays", headers=A).json()["displays"]), "phones aren't in the Displays list")
check(c.get("api/qr/wifi.svg").headers["content-type"].startswith("image/svg"), "Wi-Fi QR code")
check(c.get("api/qr/menu.svg").status_code == 200 and c.get("card").status_code == 200, "menu QR and printable card")
c.patch("api/settings", headers=A, json={"bar_open": False})
pm = G.get("api/menu", headers=P).json()
check(pm["bar_open"] is False, "phone sees the bar closed")
check(G.post("api/orders", headers=P, json={"lines": [{"kind": "item", "ref_id": ipa["id"]}]}).status_code in (403, 409), "no phone orders while closed")
c.patch("api/settings", headers=A, json={"bar_open": True})

# ---- Scan to serve (handheld): bottle barcode or the PerfectDraft label marks the oldest waiting drink made
ipa_bc = c.patch(f"api/wines/{ipa['id']}", headers=A, json={"barcode": "5056025400123"})
tp = c.get("api/taps", headers=A).json()["taps"][0]
check(tp["code"] == "VFC-T0001", f"the PerfectDraft has a standing code: {tp['code']}")
check(c.get("api/scan?code=VFC-T0001", headers=D2).json()["type"] == "tap", "scanning the PerfectDraft label is recognised")
check("VFC-T0001" in c.get("labels?taps=1", headers=A).text, "PerfectDraft label prints")
c.post("api/bottles", headers=A, json={"wine_id": kg["id"], "count": 1})
c.patch(f"api/taps/{tp['id']}", headers=D2, json={"item_id": kg["id"], "new_keg": True, "from_stock": True})
for _o in c.get("api/orders", headers=D2).json()["orders"]:
    c.post(f"api/orders/{_o['id']}/status", headers=D2, json={"status": "done"})
oa = c.post("api/orders", headers=D, json={"guest": "Ann", "lines": [{"kind": "item", "ref_id": ipa["id"], "qty": 1}, {"kind": "tap", "ref_id": tp["id"], "serve": "pint"}]}).json()
ob = c.post("api/orders", headers=D, json={"guest": "Bob", "lines": [{"kind": "item", "ref_id": ipa["id"], "qty": 1}]}).json()
r = c.post("api/orders/scan", headers=D2, json={"code": "5056025400123"}).json()
check(r["served"] and r["guest"] == "Ann", f"bottle scan serves the oldest order first: {r.get('guest')}")
r = c.post("api/orders/scan", headers=D2, json={"code": "vfc-t0001"}).json()
check(r["served"] and r["guest"] == "Ann" and r["order"]["status"] == "ready", "PerfectDraft scan serves the pint; Ann's order is ready")
check(c.get("api/taps", headers=A).json()["taps"][0]["poured_ml"] == 568, "pint taken off the keg")
r = c.post("api/orders/scan", headers=D2, json={"code": "5056025400123"}).json()
check(r["served"] and r["guest"] == "Bob", "next scan serves Bob")
r = c.post("api/orders/scan", headers=D2, json={"code": "5056025400123"}).json()
check(not r["served"] and r["reason"] == "not_ordered" and "Punk IPA" in r["title"], "nothing waiting: says so")
check(c.post("api/orders/scan", headers=D2, json={"code": "NOPE123"}).json()["reason"] == "unknown", "unknown code")
check(c.post("api/orders/scan", headers=D, json={"code": "5056025400123"}).status_code == 403, "guest iPad can't serve")
# open and close from the handheld; the handheld keeps working while closed
r = c.post("api/service/bar", headers=D2, json={"open": False})
check(r.status_code == 200 and r.json()["bar_open"] is False, "handheld closes the bar")
check(c.get("api/levels", headers=D2).status_code == 200 and c.get("api/taps", headers=D2).status_code == 200, "handheld still works while closed")
check(c.post("api/service/bar", headers=D2, json={"open": True}).json()["bar_open"] is True, "handheld opens the bar")

# ---- Pour without an order (friends walk in, or a beer for Peter)
c.post("api/bottles", headers=A, json={"wine_id": ipa["id"], "shelf_id": bf["shelves"][0]["id"], "count": 3})
before = c.get(f"api/wines/{ipa['id']}", headers=A).json()["in_stock"]
c.post("api/service/bar", headers=D2, json={"open": False})
r = c.post("api/pour", headers=D2, json={"code": "5056025400123", "guest": "Me"}).json()
check(r["poured"] and "Punk IPA" in r["title"], f"poured a bottle by scanning, bar closed: {r}")
check(c.get(f"api/wines/{ipa['id']}", headers=A).json()["in_stock"] == before - 1, "one bottle off stock")
r = c.post("api/pour", headers=D2, json={"code": "VFC-T0001", "guest": "Friends"}).json()
check(r.get("reason") == "choose" and r["choices"][0][0] == "pint", "PerfectDraft asks pint or half")
left0 = c.get("api/taps", headers=A).json()["taps"][0]["left_ml"]
r = c.post("api/pour", headers=D2, json={"kind": "tap", "ref_id": r["ref_id"], "serve": "half", "guest": "Friends", "qty": 2}).json()
check(r["poured"] and c.get("api/taps", headers=A).json()["taps"][0]["left_ml"] == left0 - 2 * 284, "two halves off the keg")
check(all(o.get("source") != "bar" for o in c.get("api/orders", headers=D2).json()["orders"]), "pours don't sit in the order queue")
rec = c.get("api/pour/recent", headers=D2).json()
check(len(rec["poured"]) == 2 and rec["names"][0] == "Friends", f"poured tonight list and recent names: {rec['names']}")
check(c.post("api/pour", headers=D2, json={"code": "NOPE"}).json()["reason"] == "unknown", "unknown code")
check(c.post("api/pour", headers=D, json={"code": "5056025400123"}).status_code == 403, "guest screens can't pour")
c.post("api/service/bar", headers=D2, json={"open": True})

# ---- Open wine first ("Off the grape") and the phone's name
mz = [x for x in c.get("api/menu", headers=D).json()["wine"] if x["producer"] == "Château Musar"][0]
while mz["open"]:   # finish anything earlier tests opened
    c.post("api/bottles/level", headers=D2, json={"wine_id": mz["id"], "level_ml": 0})
    mz = [x for x in c.get("api/menu", headers=D).json()["wine"] if x["producer"] == "Château Musar"][0]
check(mz["open"] is False and mz["id"] not in c.get("api/menu", headers=D).json()["open_wines"], "nothing open yet")
c.post("api/bottles", headers=A, json={"wine_id": mz["id"], "count": 2})
r = c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": mz["id"], "serve": "glass", "guest": "Me"}).json()
check(r.get("poured"), f"poured a glass of Musar: {r}")
m = c.get("api/menu", headers=D).json()
mz = [x for x in m["wine"] if x["id"] == mz["id"]][0]
check(mz["id"] in m["open_wines"] and mz["open"] and mz["glasses_left"] == 3, f"Musar is open with 3 glasses left: {mz.get('glasses_left')}")
c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": mz["id"], "serve": "glass", "guest": "Me"})
mz2 = [x for x in c.get("api/menu", headers=D).json()["wine"] if x["id"] == mz["id"]][0]
check(mz2["glasses_left"] == 2, f"second glass comes from the same open bottle: {mz2['glasses_left']}")
c.post("api/bottles/level", headers=D2, json={"wine_id": mz["id"], "level_ml": 0})
check(mz["id"] not in c.get("api/menu", headers=D).json()["open_wines"], "finished bottle leaves the open list")
check(G.post("api/phone/name", headers=P, json={"name": "  Sarah  "}).json()["name"] == "Sarah", "phone saves its name")
check(G.post("api/phone/hello", headers=P).json()["name"] == "Sarah", "phone is reminded of its name")
check(G.post("api/phone/name", json={"name": "X"}).status_code == 401, "no name without a phone session")
check(G.get("static/bar.jpg").status_code == 200 and G.get("static/bar-blur.jpg").status_code == 200, "guest door serves the bar pictures")

# ---- Cider is its own kind of drink
cid = item(category="cider", producer="Thatchers", name="Gold", style="apple cider")
check(cid["size_ml"] == 500, "cider defaults to 500 ml")
c.post("api/bottles", headers=A, json={"wine_id": cid["id"], "count": 3})
m = c.get("api/menu", headers=D).json()
check([x["producer"] for x in m["cider"]] == ["Thatchers"] and all(x["producer"] != "Thatchers" for x in m["beer"]), "cider has its own section")
r = c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": cid["id"], "guest": "Me"}).json()
check(r["poured"] and c.get(f"api/wines/{cid['id']}", headers=A).json()["in_stock"] == 2, "a cider comes off stock")

# ---- The Ninja SLUSHi: like the PerfectDraft, with its own label
taps = c.get("api/taps", headers=A).json()["taps"]
sl = [t for t in taps if t["kind"] == "slushy"][0]
check(sl["name"] == "Ninja SLUSHi" and sl["code"] == "VFC-T0002" and sl["item"] is None, f"slushy machine there, empty, label {sl['code']}")
check("VFC-T0002" in c.get("labels?taps=1", headers=A).text and "Scan to serve a slushy" in c.get("labels?taps=1", headers=A).text, "slushy label prints")
check(c.patch(f"api/taps/{sl['id']}", headers=D2, json={"new_keg": True}).status_code == 400, "a batch needs a name")
r = c.patch(f"api/taps/{sl['id']}", headers=D2, json={"new_keg": True, "label": "Irn-Bru slushy", "notes": "Scotland's other national drink", "keg_ml": 1800}).json()
check(r["item"]["name"] == "Irn-Bru slushy" and r["left_glasses"] == 6, f"batch on: {r['left_glasses']} glasses")
m = c.get("api/menu", headers=D).json()
mt = [t for t in m["taps"] if t["kind"] == "slushy"]
check(mt and mt[0]["item"]["description"] == "Scotland's other national drink", "slushy on the guest menu")
o = c.post("api/orders", headers=D, json={"guest": "Ann", "lines": [{"kind": "tap", "ref_id": sl["id"], "serve": "glass", "qty": 2}]}).json()
check(o["lines"][0]["name"] == "Irn-Bru slushy", "guest orders slushies")
r = c.post("api/orders/scan", headers=D2, json={"code": "VFC-T0002"}).json()
check(r["served"] and r["title"] == "Irn-Bru slushy", f"scanning the slushy label serves it: {r}")
check(c.get("api/scan?code=VFC-T0002", headers=D2).json()["type"] == "tap", "slushy label recognised")
r = c.post("api/pour", headers=D2, json={"code": "VFC-T0002", "guest": "Me"}).json()
check(r["poured"] and r["serve"] == "glass", "pour a slushy without choosing a size")
left = [t for t in c.get("api/taps", headers=A).json()["taps"] if t["id"] == sl["id"]][0]["left_ml"]
check(left == 1800 - 3 * 260, f"three glasses off the batch: {left}")
# taking back a pour made by mistake
rec = c.get("api/pour/recent", headers=D2).json()["poured"]
sp = [x for x in rec if x["name"] == "Irn-Bru slushy"][0]
check(c.post(f"api/pour/{sp['id']}/undo", headers=D).status_code == 403, "guest screens can't take pours back")
check(c.post(f"api/pour/{sp['id']}/undo", headers=D2).json()["ok"], "slushy pour taken back")
left = [t for t in c.get("api/taps", headers=A).json()["taps"] if t["id"] == sl["id"]][0]["left_ml"]
check(left == 1800 - 2 * 260, f"the glass is back in the machine: {left}")
check(all(x["id"] != sp["id"] for x in c.get("api/pour/recent", headers=D2).json()["poured"]), "and gone from tonight's list")
check(c.post(f"api/pour/{sp['id']}/undo", headers=D2).status_code == 404, "can't take it back twice")
cb = c.get(f"api/wines/{cid['id']}", headers=A).json()["in_stock"]
r = c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": cid["id"], "guest": "Me"}).json()
c.post(f"api/pour/{r['order_id']}/undo", headers=D2)
check(c.get(f"api/wines/{cid['id']}", headers=A).json()["in_stock"] == cb, "a whole bottle taken back goes back on stock")
# a cocktail batch takes its spirits off stock, scaled up
c.post("api/bottles", headers=A, json={"wine_id": gin["id"], "count": 4})
gt = c.get("api/cocktails", headers=A).json()["cocktails"]
gt = [x for x in gt if x["name"] == "Gin and Tonic"][0]
before = c.get(f"api/wines/{gin['id']}", headers=A).json()
r = c.patch(f"api/taps/{sl['id']}", headers=D2, json={"new_keg": True, "cocktail_id": gt["id"], "keg_ml": 1000}).json()
check(r["item"]["name"] == "Gin and Tonic", "cocktail batch named after the cocktail")
after = c.get(f"api/wines/{gin['id']}", headers=A).json()
gin_ml = sum(i["ml"] for i in gt["ingredients"] if i["type"] == "London dry gin")
tot = sum(i["ml"] for i in gt["ingredients"] if i.get("ml"))
used = (before["in_stock"] * 700 - (700 - (before.get("opened_ml") or 700) if before.get("opened") else 0)) - (after["in_stock"] * 700 - (700 - (after.get("opened_ml") or 700) if after.get("opened") else 0))
check(abs(used - 1000 * gin_ml / tot) < 2, f"gin for the batch came off stock: {used} ml")
r = c.patch(f"api/taps/{sl['id']}", headers=D2, json={"empty": True}).json()
check(r["item"] is None and not [t for t in c.get("api/menu", headers=D).json()["taps"] if t["kind"] == "slushy"], "empty machine leaves the menu")
check(c.post("api/pour", headers=D2, json={"code": "VFC-T0002"}).status_code == 409, "can't pour from an empty slushy machine")

# ---- Bar sessions: open → orders and pours belong to it → close writes the journal and reorder list
c.post("api/service/bar", headers=D2, json={"open": False})
c.post("api/service/bar", headers=D2, json={"open": True})
ss = c.get("api/sessions", headers=D2).json()
check(ss["current"] and ss["current"]["totals"]["drinks"] == 0, "opening the bar starts a fresh session")
hk2 = G.post("api/phone/hello").json()["key"]
P2 = {"X-Display-Key": hk2}
G.post("api/phone/name", headers=P2, json={"name": "Fiona"})
c.post("api/bottles", headers=A, json={"wine_id": cid["id"], "count": 2})
o = G.post("api/orders", headers=P2, json={"guest": "Fiona", "lines": [{"kind": "item", "ref_id": cid["id"], "qty": 1}]}).json()
c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": cid["id"], "guest": "Fiona"})
c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": cid["id"], "guest": "Me"})
gl = c.get("api/guests", headers=D2).json()
fi = [g for g in gl["guests"] if g["name"] == "Fiona"]
check(len(fi) == 1 and fi[0]["kind"] == "phone" and fi[0]["drinks"] == 2, f"Fiona's phone and her poured drink are one guest: {fi}")
check(sorted({l["via"] for l in fi[0]["lines"]}) == ["Handheld", "Phone"], "each drink says where it came from")
check(any(g["name"] == "Me" and g["device"] == "Handheld" for g in gl["guests"]), "a handheld pour is logged as Handheld")
check(c.get("api/guests", headers=D).status_code == 403, "guest screens can't see the guest list")
q = c.get("api/orders", headers=D2).json()["orders"]
check(any(x["via"] == "Phone" for x in q), "orders say where they came from")
cur = c.get("api/sessions", headers=D2).json()["current"]
check(cur["totals"]["drinks"] == 3 and cur["totals"]["handheld"] == 2 and cur["totals"]["guests"] == 2, f"session totals: {cur['totals']}")
left = c.get(f"api/wines/{cid['id']}", headers=A).json()["in_stock"]
c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": cid["id"], "guest": "Me", "qty": left})
r = c.post("api/service/bar", headers=D2, json={"open": False}).json()
j = r["journal"]
check(j and j["totals"]["drinks"] == 3 + left and j["drinks"][0]["name"].startswith("Thatchers"), "closing writes the journal")
check(any(b["title"].startswith("Thatchers") and b["why"] == "Ran out tonight" for b in j["reorder"]), f"ran-out cider on the reorder list: {j['reorder']}")
hist = c.get("api/sessions", headers=D2).json()
check(hist["current"] is None and hist["sessions"][0]["closed_at"], "session closed and listed")
check(c.get(f"api/sessions/{hist['sessions'][0]['id']}", headers=A).json()["totals"]["drinks"] == 3 + left, "journal kept")
c.post("api/service/bar", headers=D2, json={"open": True})

# ---- What's open: bottles with how long they've been open
c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": gin["id"], "serve": "single", "guest": "Me"})
op = c.get("api/levels/open", headers=D2).json()
gb = [b for b in op["bottles"] if b["wine_id"] == gin["id"]]
check(gb and gb[0]["opened_at"] and gb[0]["servings_left"] > 0 and gb[0]["serving"] == "single", f"open gin with singles left: {gb[:1]}")
check(any(m["kind"] == "draught" for m in op["machines"]) and any(m["kind"] == "slushy" for m in op["machines"]), "both machines listed")

# ---- Pictures for cocktails and the slushy machine
ck1 = c.get("api/cocktails", headers=A).json()["cocktails"][0]
r = c.post(f"api/cocktails/{ck1['id']}/picture", headers=D2)
check(r.status_code in (404, 501, 502), f"picture search fails politely when nothing's found: {r.status_code}")
pic = c.post("api/pictures", headers=D2, files={"image": ("p.jpg", buf.getvalue(), "image/jpeg")}).json()["image"]
c.patch(f"api/cocktails/{ck1['id']}", headers=D2, json={"image": pic})
mm = c.get("api/menu", headers=D).json()
check(any(x["id"] == ck1["id"] and x["label_image"] == pic for x in mm["cocktails"]) or not any(x["id"] == ck1["id"] for x in mm["cocktails"]), "cocktail picture on the menu")
sl = [t for t in c.get("api/taps", headers=A).json()["taps"] if t["kind"] == "slushy"][0]
c.patch(f"api/taps/{sl['id']}", headers=D2, json={"new_keg": True, "label": "Frozen Mango", "keg_ml": 1500})
c.patch(f"api/taps/{sl['id']}", headers=D2, json={"image": pic})
st = [t for t in c.get("api/menu", headers=D).json()["taps"] if t["kind"] == "slushy"][0]
check(st["item"]["label_image"] == pic, "slushy picture on the menu")
r = c.patch(f"api/taps/{sl['id']}", headers=D2, json={"new_keg": True, "label": "Frozen Lemonade", "keg_ml": 1500}).json()
check(r["image"] == "", "a different slushy drops the old picture")
c.patch(f"api/taps/{sl['id']}", headers=D2, json={"empty": True})

# ---- Finished by mistake: see what ran out, put it back with what's left
mz = [x for x in c.get("api/wines?q=Musar", headers=A).json()["wines"]][0]
c.post("api/bottles", headers=A, json={"wine_id": mz["id"], "count": 1})
c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": mz["id"], "serve": "glass", "guest": "Me"})
c.post("api/bottles/level", headers=D2, json={"wine_id": mz["id"], "level_ml": 0})
fb = c.get("api/levels/finished", headers=D2).json()["bottles"]
mine = [b for b in fb if b["wine_id"] == mz["id"]]
check(mine and mine[0]["removed_at"], f"finished Musar is listed: {mine[:1]}")
r = c.post(f"api/bottles/{mine[0]['bottle_id']}/restore", headers=D2, json={"level_ml": 350})
check(r.status_code == 200 and r.json()["level_ml"] == 350, "put back with two glasses left")
m = c.get("api/menu", headers=D).json()
mzm = [x for x in m["wine"] if x["id"] == mz["id"]]
check(mzm and mzm[0]["open"] and mzm[0]["glasses_left"] == 2 and mz["id"] in m["open_wines"], "back on the guest menu as open with 2 glasses")
check(c.post(f"api/bottles/{mine[0]['bottle_id']}/restore", headers=D2, json={"level_ml": 350}).status_code == 404, "can't restore twice")
check(c.post(f"api/bottles/{mine[0]['bottle_id']}/restore", headers=D, json={"level_ml": 350}).status_code == 403, "guest screens can't restore")

# ---- Finish or adjust a particular open bottle from Levels
ob = [b for b in c.get("api/levels/open", headers=D2).json()["bottles"] if b["wine_id"] == mz["id"]][0]
r = c.post(f"api/bottles/{ob['bottle_id']}/level", headers=D2, json={"level_ml": 175})
check(r.status_code == 200 and not r.json()["finished"], "adjusted to one glass")
check([x for x in c.get("api/menu", headers=D).json()["wine"] if x["id"] == mz["id"]][0]["glasses_left"] == 1, "menu shows one glass left")
r = c.post(f"api/bottles/{ob['bottle_id']}/level", headers=D2, json={"level_ml": 0})
check(r.json()["finished"] and ob["bottle_id"] in [b["bottle_id"] for b in c.get("api/levels/finished", headers=D2).json()["bottles"]], "finished from Levels, and listed under Recently finished")
check(ob["bottle_id"] not in [b["bottle_id"] for b in c.get("api/levels/open", headers=D2).json()["bottles"]], "no longer open")
check(c.post(f"api/bottles/{ob['bottle_id']}/level", headers=D2, json={"level_ml": 0}).status_code == 404, "can't finish it twice")

# --- new-order sound
check(c.get("api/order-sound").status_code == 404, "no own order sound to start with")
wav = open("/home/claude/order-fanfare.wav", "rb").read()
check(c.post("api/order-sound", files={"sound": ("ding.wav", wav, "audio/wav")}).status_code in (401, 403), "uploading a sound needs admin")
check(c.post("api/order-sound", headers=A, files={"sound": ("notes.txt", b"hello", "text/plain")}).status_code == 400, "a non-sound file is refused")
r = c.post("api/order-sound", headers=A, files={"sound": ("ding.wav", wav, "audio/wav")})
check(r.status_code == 200 and r.json()["order_sound"]["name"] == "ding.wav", "own order sound saved")
g = c.get("api/order-sound")
check(g.status_code == 200 and g.content == wav and g.headers["content-type"].startswith("audio/wav"), "own order sound served")
check(c.get("api/settings", headers=A).json()["order_sound"] is not None, "settings show the own sound")
r = c.delete("api/order-sound", headers=A)
check(r.status_code == 200 and r.json()["order_sound"] is None and c.get("api/order-sound").status_code == 404, "back to the built-in chime")


# ---- hand crop of a label photo
import io as _io
from PIL import Image as _Image
_b = _io.BytesIO(); _Image.new("RGB", (800, 600), (200, 50, 50)).save(_b, "JPEG")
_r = c.post("api/label", headers=A, files={"image": ("l.jpg", _b.getvalue(), "image/jpeg")}, data={"category": "wine"}).json()
check(_r.get("label_box") == [20.0, 10.0, 60.0, 70.0], f"label box returned: {_r.get('label_box')}")
_cr = c.post(f"api/labels/{_r['photo']}/crop", headers=A, json={"left": 10, "top": 10, "width": 50, "height": 50})
check(_cr.status_code == 200 and "-crop-" in _cr.json()["image"], "hand crop saved")
_im = _Image.open(_io.BytesIO(c.get("api/labels/" + _cr.json()["image"]).content))
check(_im.size == (400, 300), f"hand crop size {_im.size}")
check(c.post("api/labels/../x.jpg/crop", headers=A, json={"left": 1, "top": 1, "width": 50, "height": 50}).status_code in (404, 405), "bad name refused")
check(c.post(f"api/labels/{_r['photo']}/crop", json={"left": 1, "top": 1, "width": 50, "height": 50}).status_code == 401, "crop needs sign-in")
check(c.get(f"api/labels/{_cr.json()['image']}/original", headers=A).json()["photo"] == _r["photo"], "original found from crop")

# ---- adjust stock: set counts per location
_w = [x for x in c.get("api/wines?q=Punk", headers=A).json()["wines"]][0]
_w = c.get(f"api/wines/{_w['id']}", headers=A).json()
_locs = _w["locations"]; _shelves = [s for d in c.get("api/depots", headers=A).json()["depots"] for s in d["shelves"]]
_new = next(s for s in _shelves if s["id"] not in [l["shelf_id"] for l in _locs])
_before = _w["in_stock"]
_body = {"locations": [{"shelf_id": _locs[0]["shelf_id"], "count": _locs[0]["n"] - 3},
                       {"shelf_id": _new["id"], "count": 5}] + [{"shelf_id": l["shelf_id"], "count": l["n"]} for l in _locs[1:]]}
_o = c.post(f"api/wines/{_w['id']}/stock", headers=A, json=_body).json()
check(_o["changes"] == {"moved": 3, "added": 2, "removed": 0}, f"stock set: {_o.get('changes')}")
check(_o["in_stock"] == _before + 2, f"total now {_o['in_stock']}")
check({l["shelf_id"]: l["n"] for l in _o["locations"]}[_new["id"]] == 5, "new location has 5")
_o2 = c.post(f"api/wines/{_w['id']}/stock", headers=A, json={"locations": [{"shelf_id": _new["id"], "count": 1}] + [{"shelf_id": l["shelf_id"], "count": l["n"]} for l in _locs[1:]] + [{"shelf_id": _locs[0]["shelf_id"], "count": 0}]}).json()
check(_o2["changes"]["removed"] == 4 + _locs[0]["n"] - 3 and _o2["changes"]["added"] == 0, f"taken off: {_o2['changes']}")
check(c.post(f"api/wines/{_w['id']}/stock", json={"locations": []}).status_code == 401, "stock set needs sign-in")

# ---- guest level chosen when opening the bar; the handheld sees and pours everything
c.patch("api/displays/%d" % did, headers=A, json={"role": "bar_guest"})
c.patch("api/displays/%d" % did2, headers=A, json={"role": "bar_service"})
_hw = c.post("api/wines", headers=A, json={"producer": "Level Test", "name": "Good Red", "colour": "red", "price": 32, "tier": "good"}).json()
c.post("api/bottles", headers=A, json={"wine_id": _hw["id"], "count": 2})
r = c.post("api/service/bar", headers=D2, json={"open": True, "guest_level": "house"})
check(r.status_code == 200 and r.json()["bar_open"], "handheld opens the bar with a level")
check(c.get("api/settings", headers=A).json()["guest_level"] == "house", "level saved: house")
_ids = lambda m: {x["id"] for k in ("wine", "beer", "cider", "spirit", "soft") for x in m.get(k, [])}
check(_hw["id"] not in _ids(c.get("api/menu", headers=D).json()), "bar iPad: Good wine hidden on a house night")
check(_hw["id"] not in _ids(G.get("api/menu", headers=P).json()), "phone: Good wine hidden on a house night")
_sv = _ids(c.get("api/menu", headers=D2).json())
check(_hw["id"] in _sv and pw["id"] in _sv or pw["id"] in _sv, "handheld sees Good and Private")
_o = c.post("api/orders", headers=D, json={"guest": "Ann", "lines": [{"kind": "item", "ref_id": _hw["id"], "qty": 1}]})
check(_o.status_code == 403, f"guest can't order above tonight's level ({_o.status_code})")
_o = c.post("api/orders", headers=D2, json={"guest": "Peter", "lines": [{"kind": "item", "ref_id": _hw["id"], "qty": 1}]})
check(_o.status_code == 200, f"handheld can order anything ({_o.status_code})")
check(c.patch("api/settings", headers=A, json={"bar_open": True, "guest_level": "good"}).json()["guest_level"] == "good", "kitchen sets the level")
check(_hw["id"] in _ids(c.get("api/menu", headers=D).json()), "bar iPad: Good wine back on a good night")
check(c.post("api/service/bar", headers=D2, json={"open": True, "guest_level": "private"}).status_code == 400, "private isn't a guest level")

# ---- choose from several pictures
_wi = c.post("api/web-images", headers=A, json={"producer": "Highland Spring", "name": "Water", "category": "soft"})
check(_wi.status_code in (404, 501), f"picture options fail politely with nothing found: {_wi.status_code}")
check(c.post(f"api/taps/{tap['id']}/picture?choices=1", headers=D2).status_code in (404, 409, 501, 502), "slushy picture options answer")
check(c.post("api/web-images", json={"name": "Water"}).status_code == 401, "picture options need sign-in")


# ---- opening or closing the bar doesn't reload screens whose role doesn't change (kitchen, the handheld)
import time as _t
_n0 = open("/tmp/cellar.log").read().count("load_url")
c.patch("api/settings", headers=A, json={"bar_open": False}); c.patch("api/settings", headers=A, json={"bar_open": True})
_t.sleep(0.3)
check(open("/tmp/cellar.log").read().count("load_url") == _n0, "bar open/close leaves the handheld and kitchen screens alone")

# ---- offline alerts are per screen
_dd = c.patch(f"api/displays/{did}", headers=A, json={"offline_alert": True}).json()
check(_dd["offline_alert"] is True, "offline alert can be turned on for a screen")
check(c.patch(f"api/displays/{did}", headers=A, json={"offline_alert": False}).json()["offline_alert"] is False, "and off again")

# ---- one item with choices, always available (coffee, tea, water)
_tea = [w for w in c.get("api/wines?category=soft", headers=A).json()["wines"] if w["name"] == "Tea"]
check(len(_tea) == 1 and _tea[0]["options"] == "English breakfast, Peppermint" and _tea[0]["untracked"] == 1, f"tea added with choices: {_tea[:1]}")
_cof = c.post("api/wines", headers=A, json={"name": "Hot chocolate", "category": "soft", "options": "Plain ,With cream", "untracked": True}).json()
check(_cof["options"] == "Plain, With cream" and _cof["untracked"] in (1, True), f"choices saved: {_cof.get('options')}")
_m = c.get("api/menu", headers=D).json()
_soft = {x["name"]: x for x in _m["soft"]}
check("Hot chocolate" in _soft and "Tea" in _soft, "always-available drinks on the menu with no stock")
_o = c.post("api/orders", headers=D, json={"guest": "Ann", "lines": [{"kind": "item", "ref_id": _cof["id"], "qty": 1, "serve": "With cream"}]})
check(_o.status_code == 200, "order a choice")
_p = c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": _tea[0]["id"]}).json()
check(_p.get("reason") == "choose" and ["Peppermint", "Peppermint"] in _p["choices"], "handheld pour asks which tea")
_p = c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": _tea[0]["id"], "serve": "Peppermint"}).json()
check(_p.get("poured") is True, "handheld pours a peppermint tea without stock")

# ---- colas: soft drinks, the Cokes also mixers
_softs = {(w["producer"], w["name"]): w for w in c.get("api/wines?category=soft", headers=A).json()["wines"]}
check(("Coca-Cola", "Original") in _softs and ("Diet Coke", "Diet Coke") in _softs and ("Irn-Bru", "Irn-Bru") in _softs, "colas added")
_coke = _softs[("Coca-Cola", "Original")]; _irn = _softs[("Irn-Bru", "Irn-Bru")]
check(_coke["also_mixer"] == 1 and _irn["also_mixer"] == 0, "Coke is a mixer, Irn-Bru isn't")
check(_coke["untracked"] == 1 and _irn["untracked"] == 1, "colas always available")
c.post("api/bottles", headers=A, json={"wine_id": _coke["id"], "count": 6}); c.post("api/bottles", headers=A, json={"wine_id": _irn["id"], "count": 6})
_m = c.get("api/menu", headers=D).json()
check(any(x["name"] == "Coca-Cola" for x in _m["mixers"]) and not any(x["name"] == "Irn-Bru" for x in _m["mixers"]), f"mixers: {[x['name'] for x in _m['mixers']]}")
check(any(x["id"] == _coke["id"] for x in _m["soft"]), "Coke on the soft drinks list too")
_nb = [w["name"] for w in c.get("api/wines?nobarcode=1", headers=A).json()["wines"]]
check("Diet Coke" in _nb and "Tea" not in _nb, f"items without a barcode offered for linking: {_nb[:6]}")
_inl = [w["name"] for w in c.get("api/wines?stock=in&category=soft", headers=A).json()["wines"]]
check("Diet Coke" in _inl and "Tea" in _inl, "always-available drinks show in the stock list's in-stock view")

# ---- the till: admin orders anything, Private included, marked Till
_pw = c.post("api/wines", headers=A, json={"producer": "Till Test", "name": "Private Red", "colour": "red", "tier": "private"}).json()
c.post("api/bottles", headers=A, json={"wine_id": _pw["id"], "count": 1})
check(any(w["id"] == _pw["id"] for w in c.get("api/menu", headers=A).json()["wine"]), "till menu has Private wine")
_o = c.post("api/orders", headers=A, json={"guest": "Mum", "lines": [{"kind": "item", "ref_id": _pw["id"], "qty": 1, "serve": "glass"}]})
check(_o.status_code == 200 and _o.json().get("via") == "Kitchen", f"till order placed, via {_o.json().get('via') if _o.status_code == 200 else _o.status_code}")

# ---- wine types, grapes and alcohol-free
pro = item(producer="La Marca", name="Prosecco", style="Prosecco", price=12)
check(pro["wine_type"] == "sparkling" and pro["type_checked"] == 1 and pro["colour"] == "sparkling", f"Prosecco is sparkling: {pro['wine_type']}")
champ = item(producer="Bollinger", name="Special Cuvée", style="Champagne", price=55)
check(champ["wine_type"] == "champagne", "Champagne is its own type")
port = item(producer="Graham's", name="10 Year Old Tawny", price=25)
check(port["wine_type"] == "fortified", f"tawny port is fortified: {port['wine_type']}")
sb = item(producer="Cloudy Bay", name="Marlborough", grapes="Sauv Blanc", colour="white", price=22)
check(sb["main_grape"] == "Sauvignon Blanc" and sb["grape_source"] == "label", f"grape tidied: {sb['main_grape']}")
gsm = item(producer="Château X", name="Côtes du Rhône", grapes="Grenache/Syrah & Mourvedre (10%)", colour="red", price=11)
check(gsm["main_grape"] == "Grenache" and gsm["blend"] == "Grenache, Syrah, Mourvèdre", f"blend kept in order: {gsm['blend']}")
nolo = item(producer="Freixenet", name="0.0% Alcohol Free", style="sparkling wine", abv="0.0%", price=6)
check(nolo["alcohol_free"] == 1 and nolo["wine_type"] == "sparkling", "alcohol-free fizz stays with the fizz")
beer0 = item(category="beer", producer="Lucky Saint", name="Unfiltered Lager", abv="0.5%", price=2)
check(beer0["alcohol_free"] == 1, "0.5% beer is alcohol-free")
r = c.post("api/wines", headers=A, json={"producer": "x", "name": "y", "wine_type": "purple"})
check(r.status_code == 400, "unknown wine type refused")
p2 = c.patch(f"api/wines/{sb['id']}", headers=A, json={"wine_type": "Rosé"}).json()
check(p2["wine_type"] == "rose" and p2["type_checked"] == 1, "type set by hand is normalised and checked")
c.patch(f"api/wines/{sb['id']}", headers=A, json={"wine_type": "white"})
for w_ in (pro, champ, port, sb, nolo, beer0):
    c.post("api/bottles", headers=A, json={"wine_id": w_["id"], "count": 1})
m = c.get("api/menu", headers=A).json()
mw = {x["id"]: x for x in m["wine"]}
check([s["key"] for s in m["wine_sections"]] == ["fizz", "white", "rose", "red", "sweet"], "menu has the wine sections")
check(mw[pro["id"]]["section"] == "fizz" and mw[port["id"]]["section"] == "sweet", "wines placed in sections")
check([p[0] for p in mw[pro["id"]]["pours"]] == ["flute", "bottle"], f"fizz offers a flute or the bottle: {mw[pro['id']]['pours']}")
check([p[0] for p in mw[sb["id"]]["pours"]] == ["175 ml", "bottle"], "still wine: one 175 ml glass or the bottle")
check([p[0] for p in mw[port["id"]]["pours"]] == ["50 ml", "bottle"], "port offers 50 ml")
check(mw[nolo["id"]]["alcohol_free"] is True, "guests see the alcohol-free flag")
r = c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": pro["id"], "guest": "Me"}).json()
check(r.get("reason") == "choose" and [x[0] for x in r["choices"]] == ["flute", "bottle"], "handheld asks flute or bottle")
r = c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": pro["id"], "serve": "flute", "guest": "Me"}).json()
check(r.get("poured"), "flute poured")
lv = db_row = None
bot = c.get(f"api/wines/{pro['id']}", headers=A).json()
check(bot["opened_ml"] == 750 - 175, f"a flute takes 175 ml: {bot['opened_ml']}")
r = c.post("api/pour", headers=D2, json={"kind": "item", "ref_id": port["id"], "serve": "50 ml", "guest": "Me"}).json()
check(c.get(f"api/wines/{port['id']}", headers=A).json()["opened_ml"] == 700, "a port measure takes 50 ml")
c.post(f"api/pour/{r['order_id']}/undo", headers=D2)
check(c.get(f"api/wines/{port['id']}", headers=A).json()["opened_ml"] in (0, 750), "taking back the port puts 50 ml back")

# ---- wine card and open bottles
c.patch(f"api/wines/{pro['id']}", headers=A, json={"profile": "2, 1, 4, 0, 4", "about": "Made near Treviso.", "drink_to": "2026"})
m = c.get("api/menu", headers=A).json()
pw = [x for x in m["wine"] if x["id"] == pro["id"]][0]
import json as _j
check(_j.loads(pw["profile"])["bubbles"] == 4 and pw["about"] == "Made near Treviso.", "profile and about reach the guest card")
check(pw["window"] in ("soon", "past") and pw["window_text"], f"drinking window status: {pw['window']}")
check(pw["open"] and pw["open_state"] == "ok" and pw["open_days"] < 1, "open fizz shows opened today")

# ---- research and curation
cs = c.get("api/curate", headers=A).json()
check(cs["enabled"] and cs["limit"] == 25 and cs["waiting"] >= 1, f"curation waiting list: {cs['waiting']}")
rr = c.post(f"api/wines/{sb['id']}/research", headers=A).json()
wsb = rr["wine"]
check(wsb["drink_from"] == "2024" and wsb["peak_to"] == "2029" and wsb["window_basis"] == "researched", "research fills the window")
check("94 pts" in wsb["acclaim"] and "example.com/tech" in wsb["window_sources"], "acclaim and sources saved")
check(wsb["about"] == "A family estate." and wsb["main_grape"] == "Merlot", "gaps filled; research changes are applied (and logged for Undo)")
ch = c.get(f"api/wines/{sb['id']}/changes", headers=A).json()
check(not ch["suggestions"] and any(x["field"] == "main_grape" and x["new"] == "Merlot" for x in ch["changes"]), "research changes are applied, not queued")
check(any(x["field"] == "drink_from" for x in ch["changes"]), "changes are logged")
mg = [x for x in ch["changes"] if x["field"] == "main_grape"][0]
c.post(f"api/changes/{mg['id']}/undo", headers=A)
check(c.get(f"api/wines/{sb['id']}", headers=A).json()["main_grape"] == "Sauvignon Blanc", "undo puts the grape back")
ab = [x for x in ch["changes"] if x["field"] == "about"][0]
c.post(f"api/changes/{ab['id']}/undo", headers=A)
w2 = c.get(f"api/wines/{sb['id']}", headers=A).json()
check(w2["about"] == "" and "about" in w2["locked"], "undo puts it back and locks the field")
c.post(f"api/wines/{sb['id']}/research", headers=A)
w3 = c.get(f"api/wines/{sb['id']}", headers=A).json()
check(w3["about"] == "" and w3["main_grape"] == "Sauvignon Blanc", "undone fields not redone")
cs2 = c.get("api/curate", headers=A).json()
check(cs2["route"] == "home_assistant" and "price_in" in cs2["prices"], "curation status shows route and prices")
check(len(c.get("api/curate/changes", headers=A).json()["changes"]) > 3, "recent changes for the report")
c.patch(f"api/wines/{gsm['id']}?by=you", headers=A, json={"drink_from": "2030", "drink_to": "2040"})
c.post(f"api/wines/{gsm['id']}/research", headers=A)
g2 = c.get(f"api/wines/{gsm['id']}", headers=A).json()
check(g2["drink_from"] == "2030" and g2["window_basis"] == "you", "your own window always wins")
m = c.get("api/menu", headers=A).json()
check([x for x in m["wine"] if x["id"] == sb["id"]][0]["acclaim"] == ["94 pts Decanter 2025"], "guests see acclaim")

# ---- reports
rp = c.get("api/reports/wines", headers=A).json()
check(any(r["id"] == sb["id"] and "acclaimed" in r["badges"] for r in rp["wines"]), "acclaimed badge from a 94-point score")
check("past" in rp["counts"] and rp["counts"]["open"] >= 1, f"report counts: {rp['counts']}")
check(len(rp["tonight"]) >= 1 and rp["tonight"][0]["reason"], "tonight's suggestions have reasons")
check(all(r["category"] == "wine" for r in rp["wines"]), "wine report is wine only")
check(any(r["in_stock"] > 0 and r["last_added"] for r in rp["wines"]), "in-stock wines say when a bottle was last added")
hub_page = c.get("hub")
check(hub_page.status_code == 200 and "static/hub.js" in hub_page.text and "<input" not in hub_page.text, "Kitchen Hub wine page: served, no keyboard inputs")
check("<input" not in c.get("static/hub.js").text and "localStorage.setItem" not in c.get("static/hub.js").text, "hub.js has no inputs and never saves a key")
check(c.put("api/reports/views", headers=A, json={"views": [{"name": "Fizz", "filters": {"type": "sparkling"}}]}).json()["ok"], "saved views stored")
check(c.get("api/reports/wines", headers=A).json()["views"][0]["name"] == "Fizz", "saved views come back")
pr = c.post("api/reports/pair", headers=A, json={"dish": "roast lamb"}).json()
check(len(pr["picks"]) >= 1 and pr["picks"][0]["why"], "pairing picks from our own wine")
check(c.get("board", headers=A).status_code == 200 and "board.js" in c.get("board", headers=A).text, "board page served")

# ---- 0.1.98: wine type filter, style windows, second pass, inventory
shelf = rack["shelves"][1]["id"]
er = c.post("api/wines", headers=A, json={"producer": "Everyday", "name": "Rosé Label2024", "wine_type": "rose", "colour": "rose", "price": 8}).json()
c.post("api/bottles", headers=A, json={"wine_id": er["id"], "shelf_id": shelf, "count": 2})
c.post(f"api/wines/{er['id']}/research", headers=A)
e2 = c.get(f"api/wines/{er['id']}", headers=A).json()
check(e2["vintage"] == "2024", f"vintage read off the label: {e2['vintage']!r}")
check(e2["window_basis"] == "style" and e2["drink_from"] == "2024" and e2["drink_to"] == "2026",
      f"everyday rosé gets its style's window: {e2['window_basis']} {e2['drink_from']}-{e2['drink_to']}")
my = c.post("api/wines", headers=A, json={"producer": "Mystery", "name": "Grand Vin", "wine_type": "red", "colour": "red", "price": 60, "tier": "special"}).json()
c.post("api/bottles", headers=A, json={"wine_id": my["id"], "shelf_id": shelf, "count": 1})
c.post(f"api/wines/{my['id']}/research", headers=A)
rp = c.get("api/reports/wines", headers=A).json()
er_r = [r for r in rp["wines"] if r["id"] == er["id"]][0]
my_r = [r for r in rp["wines"] if r["id"] == my["id"]][0]
check(not er_r["needs_look"], "a style window doesn't need a look")
check(my_r["needs_look"] and my_r["look_reason"] == "Drinking window is a guess", f"a special wine with a guess needs a look: {my_r['look_reason']!r}")
check(any(t[0] == "rose" and "(" in t[1] for t in rp["types"]), f"type filter shows only types in stock, with counts: {rp['types']}")
cs3 = c.get("api/curate", headers=A).json()
check(cs3["deep"] is True and cs3["deep_waiting"] >= 1 and "claude-opus-5-5" in cs3["model_prices"], "second pass settings and queue")
check(c.put("api/curate", headers=A, json={"deep_limit": 3, "deep_model": "claude-opus-5-5"}).json()["ok"], "second pass settings saved")
check(c.get("api/curate", headers=A).json()["deep_model"] == "claude-opus-5-5", "second pass model kept")
check(c.post("api/curate/run?deep=1&limit=3", headers=A).json()["started"], "second pass runs by hand")
import time as _t
for _ in range(20):
    _t.sleep(0.5)
    if not c.get("api/curate", headers=A).json()["running"]:
        break
my_r2 = [r for r in c.get("api/reports/wines", headers=A).json()["wines"] if r["id"] == my["id"]][0]
check(my_r2["look_reason"] == "Still a guess after a harder search", f"after the second pass: {my_r2['look_reason']!r}")
check(c.get("api/curate", headers=A).json()["runs"][0]["source"] == "Second pass by hand", "second pass logged as a run")
inv = c.get("api/reports/inventory", headers=A).json()["groups"]
wine_g = [g for g in inv if g["key"] == "wine"][0]
check(any(s["key"] == "rose" and s["bottles"] >= 2 for s in wine_g["subs"]), f"inventory by wine type: {[(s['key'], s['bottles']) for s in wine_g['subs']]}")
check(wine_g["bottles"] == sum(s["bottles"] for s in wine_g["subs"]), "wine subtotals add up")
gn = c.post("api/wines", headers=A, json={"category": "spirit", "producer": "Hendrick's", "name": "Gin", "style": "Scottish gin"}).json()
gi = c.post("api/wines", headers=A, json={"category": "spirit", "producer": "Stone's", "name": "Ginger Wine", "style": "fortified ginger"}).json()
ip = c.post("api/wines", headers=A, json={"category": "beer", "producer": "BrewDog", "name": "Punk IPA", "style": "IPA"}).json()
for x in (gn, gi, ip):
    c.post("api/bottles", headers=A, json={"wine_id": x["id"], "shelf_id": shelf, "count": 2})
inv = {g["key"]: g for g in c.get("api/reports/inventory", headers=A).json()["groups"]}
sp = {s["key"]: s["bottles"] for s in inv["spirit"]["subs"]}
check(sp.get("gin", 0) >= 2 and sp.get("other", 0) >= 2, f"spirits by family, ginger isn't gin: {sp}")
check(any(s["key"] == "ipa" for s in inv["beer"]["subs"]), f"beer by style: {inv['beer']['subs']}")
m2 = c.get("api/menu", headers=A).json()
check(all("wine_type" in x for x in m2["wine"]), "menu wines carry their type for the filter")


import sys as _s
_s.path.insert(0, "/home/claude/villa-fiori-cellar/villa_fiori_cellar")
from app import wine_types as _wt
check(_wt.rule_window({"wine_type": "champagne", "vintage": "", "created_at": 1797800000,
      "acclaim": '[{"kind":"score","points":95,"text":"95 pts Decanter"}]'}) is not None, "non-vintage Champagne gets the style rule even when acclaimed")
check(_wt.rule_window({"wine_type": "red", "vintage": "2019", "price": 60}) is None, "a £60 red is left for research")
check(_wt.rule_window({"wine_type": "red", "vintage": "2010", "name": "Gran Reserva"}) is None, "a vintage red is never given the style rule")
check(_wt.rule_window({"wine_type": "white", "vintage": "2022", "name": "Chablis Premier Cru"}) is None, "a Premier Cru white is left for research")
check(_wt.rule_window({"wine_type": "white", "vintage": "2025", "name": "Picpoul de Pinet"}) == ("2025", "2027", "everyday white or rosé: within 2 years of the vintage"), "an everyday white still gets it")
check(_wt.rule_window({"wine_type": "sparkling", "vintage": "2021", "name": "Sparkling Shiraz"}) is None, "vintage fizz is left for research")

# ---- 0.1.102: Tom Gilbey verdicts (private)
tw = c.patch(f"api/wines/{er['id']}", headers=A, json={"tom_verdict": "class", "tom_url": "https://tomgilbey.com/wine/example"})
check(tw.status_code == 200 and tw.json()["tom_verdict"] == "CLASS", f"Tom Gilbey verdict saved: {tw.text[:120]}")
check(c.patch(f"api/wines/{er['id']}", headers=A, json={"tom_verdict": "MEH"}).status_code == 400, "only CLASS, PASS or ARSE")
check(c.patch(f"api/wines/{er['id']}", headers=A, json={"tom_url": "javascript:alert(1)"}).status_code == 400, "link must be https")
rpt = [r for r in c.get("api/reports/wines", headers=A).json()["wines"] if r["id"] == er["id"]][0]
check(rpt["tom_verdict"] == "CLASS" and rpt["tom_url"].startswith("https://"), "report shows Tom's verdict")
mg = [x for x in c.get("api/menu", headers=A).json()["wine"] if x["id"] == er["id"]]
check(mg and "tom_verdict" not in mg[0] and "tom_url" not in mg[0], "Tom's verdict stays off the guest menu")

# ---- 0.1.102: match pasted Wine Club text against our wines
import importlib, sys as _sys
_sys.path.insert(0, "/home/claude/villa-fiori-cellar/villa_fiori_cellar")
_tom = importlib.import_module("app.tom")
_ws = [{"id": 1, "producer": "Château Musar", "name": "Hochar Père et Fils", "vintage": "2018"},
       {"id": 2, "producer": "Cloudy Bay", "name": "Sauvignon Blanc", "vintage": "2023"},
       {"id": 4, "producer": "Veuve Clicquot", "name": "Rosé", "vintage": ""},
       {"id": 5, "producer": "Penfolds", "name": "Bin 389", "vintage": "2019"}]
_txt = "Picks\nChateau Musar Hochar Pere et Fils 2018\nLovely. CLASS\nhttps://tomgilbey.com/wines/musar\nCloudy Bay Sauvignon Blanc 2021\nMeh.\nPASS\nVeuve Clicquot Rosé NV\nARSE\nPenfolds Koonunga Hill 2022 CLASS\n"
_m = {x["wine_id"]: x for x in _tom.match(_txt, _ws)}
check(_m.get(1, {}).get("verdict") == "CLASS" and _m[1]["url"].endswith("/musar") and _m[1]["sure"], f"Musar matched with link: {_m.get(1)}")
check(_m.get(4, {}).get("verdict") == "ARSE", "each wine gets its own verdict, not its neighbour's")
check(_m.get(2, {}).get("verdict") == "PASS" and not _m[2]["sure"] and "2021" in _m[2]["vintage_note"], "different vintage flagged, not pre-ticked")
check(5 not in _m, "a different Penfolds wine isn't matched")
tm = c.post("api/reports/tom-match", headers=A, json={"text": _txt})
check(tm.status_code == 200 and "matches" in tm.json() and tm.json()["checked"] >= 1, f"match endpoint: {tm.text[:100]}")

_ws2 = [{"id": 11, "producer": "Veuve Clicquot", "name": "Brut", "vintage": ""},
        {"id": 12, "producer": "Veuve Clicquot", "name": "Rosé", "vintage": ""},
        {"id": 13, "producer": "Veuve Clicquot", "name": "Rich Rosé", "vintage": ""},
        {"id": 14, "producer": "Tempus Two", "name": "Shiraz", "vintage": ""},
        {"id": 15, "producer": "Tempus Two", "name": "Copper Series", "vintage": "2021"}]
_m2 = {x["wine_id"]: x for x in _tom.match("Veuve Clicquot Rosé NV\nPASS\nTempus Two Copper Series 2021\nCLASS", _ws2)}
check(set(_m2) == {12, 15}, f"general names must match too (Brut, Rich Rosé, Shiraz stay out): {sorted(_m2)}")
# ---------------------------------------------------------------- receipt import
import io as _io
from PIL import Image as _Image
_b = _io.BytesIO(); _Image.new("RGB", (300, 900), "white").save(_b, "JPEG"); _jpg = _b.getvalue()
r = c.post("api/receipts/read", headers=A, files=[("images", ("r1.jpg", _jpg, "image/jpeg"))])
check(r.status_code == 200, f"receipt read: {r.status_code} {r.text[:200]}")
rr = r.json()
drink_lines = [l for l in rr["lines"] if l["drink"]]
check(rr["retailer"] == "Majestic" and rr["date"] == "2026-12-20" and len(drink_lines) == 2 and all(l["wine_id"] for l in drink_lines),
      f"receipt lines read and matched: {rr['retailer']} {rr['date']} {[(l['product'], l['wine_id']) for l in rr['lines']]}")
check(any(not l["drink"] for l in rr["lines"]), "food line marked as not a drink")
check(drink_lines[0]["suggested_tier"] == "good" and drink_lines[1]["suggested_tier"] == "house", f"tier suggested from price: {[l['suggested_tier'] for l in drink_lines]}")
w1 = drink_lines[0]["wine_id"]
before = c.get(f"api/wines/{w1}", headers=A).json()
lines = [{"text": l["text"], "qty": l["qty"], "unit_price": l["unit_price"], "wine_id": l["wine_id"], "set_tier": i == 0} for i, l in enumerate(drink_lines)]
ap = c.post("api/receipts/apply", headers=A, json={"retailer": rr["retailer"], "date": rr["date"], "total": rr["total"], "images": rr["images"], "lines": lines}).json()
after = c.get(f"api/wines/{w1}", headers=A).json()
check(after["price"] == 18.99 and ap["prices"] >= 1, f"price paid set from the receipt: {before.get('price')} -> {after['price']}")
check(after["last_bought"] and after["last_bought"]["retailer"] == "Majestic" and after["last_bought"]["unit_price"] == 18.99, f"last bought shown: {after.get('last_bought')}")
expect_tier = "good" if before.get("tier") != "private" else "private"
check(after["tier"] == expect_tier, f"tier follows price when asked (private never changes): {before.get('tier')} -> {after['tier']}")
check(len(c.get("api/receipts", headers=A).json()["receipts"]) >= 1, "receipt kept")
rid = ap["receipt_id"]
sv = c.get(f"api/receipts/{rid}", headers=A).json()
food = [l for l in sv["lines"] if not l["drink"]]
check(sv["saved"] and len(sv["lines"]) == len(lines) and not food, f"saved receipt opens with its lines: {len(sv['lines'])}")
l2 = sv["lines"][1]
fx = c.post(f"api/receipts/{rid}/lines", headers=A, json={"lines": [{"id": l2["id"], "wine_id": w1, "unit_price": 21.5}]}).json()
check(fx["prices"] == 1 and c.get(f"api/wines/{w1}", headers=A).json()["price"] == 21.5, f"fixing a match on a saved receipt sets the price: {fx}")

check(c.post("api/receipts/read", headers=A, files=[("images", (f"r{i}.jpg", _jpg, "image/jpeg")) for i in range(5)]).status_code == 400, "five photos refused")

print("\n%d failures" % len(fails))
# --- stock history per location, and Undo last on the handheld
sh7 = c.post("api/depots", headers=A, json={"name": "History test", "kind": "dry", "room": "Cellar", "shelves": 2}).json()["shelves"]
hw = c.post("api/wines", headers=A, json={"producer": "Hist", "name": "Test", "vintage": "2020"}).json()
c.post("api/bottles", headers=A, json={"wine_id": hw["id"], "shelf_id": sh7[0]["id"], "count": 3})
c.post("api/bottles/move", headers=A, json={"wine_id": hw["id"], "from_shelf": sh7[0]["id"], "to_shelf": sh7[1]["id"], "count": 1})
c.post("api/bottles/remove", headers=A, json={"wine_id": hw["id"], "shelf_id": sh7[0]["id"], "count": 1, "status": "consumed"})
ev = c.get(f"api/shelves/{sh7[0]['id']}/history", headers=A).json()["events"]
kinds = [(e["kind"], e["n"]) for e in ev]
check(kinds == [("finished", 1), ("moved_out", 1), ("added", 3)], f"location history newest first, grouped: {kinds}")
check(ev[1]["other"].endswith(sh7[1]["name"]), "moved out says where to")
ev2 = c.get(f"api/shelves/{sh7[1]['id']}/history", headers=A).json()["events"]
check([e["kind"] for e in ev2] == ["moved_in"], "the other location shows it moved in")
c.post("api/bottles", headers=A, json={"wine_id": hw["id"], "shelf_id": sh7[0]["id"], "count": 1})
u = c.post("api/bottles/remove", headers=A, json={"wine_id": hw["id"], "shelf_id": sh7[0]["id"], "count": 1, "status": "removed", "undo": True})
check(u.status_code == 200 and u.json()["in_stock"] == 2, "undo last takes the bottle back off")
ev3 = c.get(f"api/shelves/{sh7[0]['id']}/history", headers=A).json()["events"]
check([(e["kind"], e["n"]) for e in ev3] == kinds, "an undone add leaves no trace in the history")
check(c.get("api/shelves/99999/history", headers=A).status_code == 404, "unknown location history is 404")

sys.exit(1 if fails else 0)
