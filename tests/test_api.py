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
check(abs(crop.size[0] - 660) < 5 and abs(crop.size[1] - 608) < 5, f"crop size {crop.size}")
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
check(me["target"]["kind"] == "internal" and me["target"]["url"].startswith("http://192.168.1.95:8765/d?k="), "iPad target is the launcher")

menu = c.get("api/menu", headers=D).json()
names = [x["producer"] for x in menu["wines"]]
check("Pétrus" not in names and "Château Musar" in names, f"guest menu hides private: {names}")
check("Krug" not in names, "guest level good hides special")
check(all("price" not in x for x in menu["wines"]), "no prices on guest menu")
check(c.post("api/bottles", headers=D, json={"wine_id": w["id"], "count": 1}).status_code == 403, "guest menu screen can't change stock")
c.patch("api/settings", headers=A, json={"guest_level": "special"})
names = [x["producer"] for x in c.get("api/menu", headers=D).json()["wines"]]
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
check(wt["kind"] == "dashboard" and wt["url"].startswith("http://192.168.1.95:8123/kitchen-tablet/av-guest-room?cellar_display="), f"guest room role → {wt['url'][:60]}")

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

print("\n%d failures" % len(fails))
sys.exit(1 if fails else 0)
