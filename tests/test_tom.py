"""Tom Gilbey's list: reading an export, matching it to our wines, uploads and who sees what.
Runs against a fresh local Cellar server (mock Home Assistant). Every wine and rating here is made up."""
import csv
import importlib
import io
import os
import pathlib
import sys

import httpx

B = "http://127.0.0.1:8099/"
c = httpx.Client(base_url=B, timeout=20)
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "villa_fiori_cellar"))
os.environ.setdefault("CELLAR_DATA_DIR", "/tmp/cellar-tom-unit")
t = importlib.import_module("app.tomlist")

STAR = "⭐ CLASS with Bells On"
HEAD = ["Link", "Name", "Field 1", "Field 2", "Field 3", "Field 4", "Field 5", "Field 6", "Field 7", "Image", "Field 8", "Field 9", "Country", "Retailer"]
SLOT = {"CLASS": 2, "ARSE": 3, STAR: 4, "PASS": 5}


def row(n, name, rating, kind, year="NV", region="Somewhere, France", shop="", review="Made up for the tests: fruit, oak and a long finish that goes on and on and on, rather nicely."):
    r = [""] * 14
    r[0], r[1], r[6], r[7], r[8] = f"https://tomgilbey.com/wines/{n}", name, kind, "££", year
    r[9] = "https://cdn.example.com/fr.svg"
    r[10], r[11], r[12], r[13] = region, review if review.endswith("Arse.") else review + f" ({n})", region.split(", ")[-1], shop
    r[SLOT[rating]] = rating
    return r


def book(rows, head=HEAD, bom=True):
    f = io.StringIO(); w = csv.writer(f); w.writerow(head); w.writerows(rows)
    return (b"\xef\xbb\xbf" if bom else b"") + f.getvalue().encode()


LIST = [
    row("a1", "Fernhill Ridge Sauvignon Blanc", "CLASS", "White", "2023", "Marlborough, New Zealand"),
    row("a2", "Fernhill Ridge Pinot Noir", "PASS", "Red", "2022", "Marlborough, New Zealand"),
    row("a3", "Supermarket Finest Marlborough Sauvignon Blanc", "ARSE", "White", "NV", "Marlborough, New Zealand", "Shop A"),
    row("b1", "Castillo Brava Gran Reserva Rioja", STAR, "Red", "2019", "Rioja, Spain"),
    row("b2", "Castillo Brava Reserva Rioja", "CLASS", "Red", "2022", "Rioja, Spain"),
    row("c1", "Maison Lune Rosé Brut", "CLASS", "Sparkling", "NV", "Loire, France"),
    row("c2", "Maison Lune Yellow Label Brut", "PASS", "Sparkling", "NV", "Loire, France"),
    row("d1", "The Copper Kettle", "CLASS", "Red", "", "Swartland, South Africa"),
    row("e1", "Vieux Chemin Rosé Wine", "CLASS", "Rosé", "NV", "Rhône Valley, France"),
    row("e2", "Vieux Chemin Rosé Box", "PASS", "Rosé", "NV", "Rhône Valley, France"),
    row("e3", "Vieux Chemin Red Wine", "ARSE", "Red", "NV", "Rhône Valley, France"),
    row("f1", "Pinot Grigio delle Colline DOC", "PASS", "White", "NV", "Veneto, Italy", "Shop A"),
    row("f2", "Pinot Grigio Delle Colline DOC", "CLASS", "White", "2024", "Veneto, Italy", "Shop B"),
    row("g1", "Domaine Perdrix Ventoux", "CLASS", "Red", "2023", "Rhône Valley, France"),
    row("h1", "Château Exemple 2014", "PASS", "Red", "2015", "Bordeaux, France"),
    row("i1", "Two Vintages Shiraz", "CLASS", "Red", "2021", "Barossa, Australia"),
    row("i2", "Two Vintages Shiraz", "PASS", "Red", "2024", "Barossa, Australia"),
    row("j1", "Zero Hour Fizz", "CLASS", "Booze-Free", "NV", "Mosel, Germany"),
    row("k1", "Grumpy Goat Malbec", "PASS", "Red", "NV", "Mendoza, Argentina", review="Nothing here for me at all, thin and mean and far too expensive for what it is. Life's too short. Arse."),
]

# --- reading
got = t.read_export(book(LIST))
by = {e["url"][-2:]: e for e in got["entries"]}
check(len(by) == 19 and not got["duplicates"] and not got["left_out"], "every row read")
check(by["b1"]["rating"] == "CLASS WITH BELLS ON" and by["a3"]["rating"] == "ARSE", "the rating found whichever column it's in, star removed")
check(by["a1"]["kind"] == "white" and by["a1"]["region"] == "Marlborough, New Zealand" and by["a3"]["shop"] == "Shop A" and by["a1"]["country"] == "New Zealand", "type, region, country and shop found")
check("fruit, oak" in by["a1"]["review"], "his review found")
check("f1" in by and "f2" in by, "same name, different link: two wines, both kept")
check(by["h1"]["vintage"] == "2014" and any("2015" in n["why"] for n in got["notes"]), "the year in the name beats the vintage column, and is noted")
check(any("Arse" in n["why"] and n["name"] == "Grumpy Goat Malbec" for n in got["notes"]) and by["k1"]["rating"] == "PASS", "a review that disagrees is noted, the column is used")
order = [13, 11, 1, 8, 6, 2, 3, 4, 5, 7, 9, 0, 12, 10]
mixed = t.read_export(book([[r[i] for i in order] for r in LIST], [f"Column {i}" if HEAD[i].startswith("Field") else HEAD[i] for i in order], bom=False))
check({(e["url"], e["name"], e["rating"], e["vintage"]) for e in mixed["entries"]} == {(e["url"], e["name"], e["rating"], e["vintage"]) for e in got["entries"]}, "columns in another order: same answer")
dup = [LIST[0], [x.replace("https://tomgilbey.com/wines/a1", "http://www.tomgilbey.com/wines/A1/?ref=x") for x in LIST[0]], LIST[1]]
d = t.read_export(book(dup))
check(len(d["entries"]) == 2 and d["duplicates"] == 1 and not d["clashes"], "the same link twice is one wine, however the link is written")
clash = t.read_export(book([LIST[0], row("a1", "Fernhill Ridge Sauvignon Blanc", "PASS", "White", "2023")]))
check(len(clash["clashes"]) == 1 and set(clash["clashes"][0]["ratings"]) == {"CLASS", "PASS"}, "the same link with two ratings is asked about")
bad = LIST[:3] + [[""] + LIST[3][1:], LIST[4][:5] + [""] * 9]
bad[4][4] = ""; bad[4][2] = ""
b = t.read_export(book(bad))
check(len(b["entries"]) == 3 and [x["why"] for x in b["left_out"]] == ["no link", "no rating"], f"rows with no link or rating left out, and said so {b['left_out']}")
for junk, what in ((b"PK\x03\x04zip", "a spreadsheet"), (b"Name,Price\nBread,1.20\nMilk,0.90\n", "some other list"), (b"", "an empty file")):
    try:
        t.read_export(junk); check(False, f"{what} refused")
    except t.HTTPException as e:
        check(e.status_code == 400, f"{what} refused: {e.detail[:60]}")

# --- matching
L = t.prepare(got["entries"])


def m(producer="", name="", vintage="", kind="red", grape="", region="", **kw):
    r = t.match({"producer": producer, "name": name, "vintage": vintage, "wine_type": kind, "main_grape": grape, "region": region, **kw}, L)
    return (r["url"][-2:], "check" if r["why"] else "sure") if r else None


check(m("Fernhill Ridge", "Reserve Bin", "2025", "white", "Sauvignon Blanc", "Marlborough") == ("a1", "check"), "a word of ours he doesn't have: ask")
check(m("Fernhill Ridge", "", "2025", "white", "Sauvignon Blanc", "Marlborough") == ("a1", "sure"), "maker, grape and type agree; a later vintage still counts")
check(m("Other Maker", "Sauvignon Blanc", "2025", "white", "Sauvignon Blanc", "Marlborough") is None, "another maker's wine from the same place: no")
check(m("Fernhill Ridge", "", "2025", "white", "Chardonnay") is None, "same maker, another grape: no")
check(m("Castillo Brava", "Gran Reserva", "2016", region="Rioja") == ("b1", "sure"), "Gran Reserva isn't the Reserva")
check(m("Castillo Brava", "Reserva", "2021", region="Rioja") == ("b2", "sure"), "and the Reserva isn't the Gran Reserva")
check(m("Castillo Brava", "Gran Reserva", "2010", region="Rioja") == ("b1", "check"), "nine years apart: ask")
check(m("Maison Lune", "Brut Rosé", kind="champagne") == ("c1", "sure"), "word order and accents don't matter")
check(m("Maison Lune", "Brut", kind="champagne") == ("c2", "check"), "his has a longer name: ask; and never the rosé")
check(m("Boerenhof", "The Copper Kettle", "2023") == ("d1", "sure"), "he leaves the maker out, but the name is unmistakable")
check(m("Vieux Chemin", kind="rose") == ("e1", "sure") and m("Vieux Chemin", kind="red") == ("e3", "sure"), "rosé and red kept apart, and the box isn't the bottle")
check(m("Domaine Perdrix", "La Colline Cachée", region="Ventoux") == ("g1", "check"), "maker and place only: ask")
check(m("", "Rosé Brut", "2025", "sparkling") is None, "no maker saved: no guess")
check(m("Two Vintages", "Shiraz", "2022", grape="Syrah") == ("i1", "sure") and m("Two Vintages", "Shiraz", "2025", grape="Shiraz") == ("i2", "sure"), "rated twice: the nearer vintage")
check(m("Two Vintages", "", "", grape="Shiraz") == ("i2", "check") or m("Two Vintages", "", "", grape="Shiraz")[1] == "check", "rated twice and no vintage to go by: ask")
check(m("Zero Hour", "Fizz", kind="sparkling") is None and m("Zero Hour", "Fizz", kind="sparkling", alcohol_free=1) == ("j1", "sure"), "alcohol-free only matches alcohol-free")

# --- through the app
tok = c.post("api/admin/login", json={"pin": "1234"}).json()["token"]
A = {"X-Admin-Token": tok}
post = lambda p, b=None, h=A: c.post(p, headers=h, json=b or {})  # noqa: E731


def wine(producer, name, kind, n=1, **kw):
    w = post("api/wines", {"producer": producer, "name": name, "category": "wine", "wine_type": kind, "tier": "house", **kw}).json()
    if n:
        post("api/bottles", {"wine_id": w["id"], "count": n})
    return w["id"]


def upload(data, name="list.csv", h=A):
    return c.post("api/tom/preview", headers=h, files={"file": (name, data, "text/csv")})


def rating(i):
    return c.get(f"api/wines/{i}", headers=A).json()["tom_verdict"]


sb = wine("Fernhill Ridge", "", "white", 3, main_grape="Sauvignon Blanc", region="Marlborough", vintage="2025")
gr = wine("Castillo Brava", "Gran Reserva", "red", 1, region="Rioja", vintage="2010")
rd = wine("Vieux Chemin", "", "red", 2)
gg = wine("Grumpy Goat", "", "red", 1, main_grape="Malbec", region="Mendoza")
ck = wine("Boerenhof", "The Copper Kettle", "red", 0)
no = wine("Nobody Knows", "Mystery Red", "red", 1)
check(c.get("api/tom", headers=A).json()["size"] == 0 and rating(sb) == "", "nothing rated before the first upload")
check(upload(book(LIST), h={}).status_code == 401, "a stranger can't upload")
r = upload(book(LIST)); p = r.json()
check(r.status_code == 200 and p["wines"] == 19 and p["first"] and p["added"] == 19, f"preview reads the file {r.text[:120]}")
check({x["id"] for x in p["ours"]["rated"]} == {sb, rd, gg, ck} and {x["id"] for x in p["ours"]["checks"]} == {gr}, "and says which of ours it rates")
check(rating(sb) == "" and c.get("api/tom", headers=A).json()["size"] == 0, "a preview saves nothing")
q = post("api/tom/save", {"token": p["token"]}).json()
check([w["id"] for w in q["wines"]] == [ck, sb, gg, rd] and q["checks"][0]["id"] == gr, f"saved: best first {[(w['title'], w['tom_verdict']) for w in q['wines']]}")
check(post("api/tom/save", {"token": p["token"]}).status_code == 409, "one save per preview")
w = c.get(f"api/wines/{sb}", headers=A).json()
check(w["tom"]["review"] and w["tom_vintage"] == "2023" and w["tom_url"].endswith("a1"), "the wine's page has his review and the vintage he tasted")
late = wine("Maison Lune", "Brut Rosé", "sparkling", 1)
check(rating(late) == "CLASS", "a wine added later is rated straight away")
c.patch(f"api/wines/{late}", headers=A, json={"producer": "Maison Soleil"})
check(rating(late) == "", "rename it and the rating goes")
c.patch(f"api/wines/{late}", headers=A, json={"producer": "Maison Lune", "tom_verdict": "ARSE"})
check(rating(late) == "CLASS", "and back again; the rating can't be typed over")
ls = c.get("api/wines?q=Castillo", headers=A).json()["wines"][0]
check("tom_verdict" in ls and ls["tom_verdict"] == "", "a wine to check shows no rating until you answer")

# answers
url = q["checks"][0]["tom"]["url"]
q = post("api/tom/answer", {"wine_id": gr, "url": url, "yes": True}).json()
check(rating(gr) == "CLASS WITH BELLS ON" and not q["checks"], "yes: rated")
post("api/tom/answer", {"wine_id": rd, "url": "https://tomgilbey.com/wines/e3", "yes": False})
check(rating(rd) == "", "wrong wine: the rating goes and stays gone")
post("api/tom/answer", {"wine_id": no, "url": "https://tomgilbey.com/wines/d1", "yes": True})
check(rating(no) == "CLASS", "matched by hand")
check([x["url"][-2:] for x in c.get("api/tom/search?q=fernhill pinot", headers=A).json()["wines"]] == ["a2"], "his list can be searched")

# who sees what
menu = {w["id"]: w for w in c.get("api/menu", headers=A).json()["wine"]}
check(menu[sb]["tom"] == "class" and menu[gr]["tom"] == "bells", "guests see Class and Class with Bells On")
check(menu[gg]["tom"] == "" and not any(k in menu[gg] for k in ("tom_verdict", "tom_url")), "a Pass or an Arse isn't sent to the guest menu at all")
check("review" not in str(menu) and "fruit, oak" not in str(menu), "nor are his reviews")
rep = {w["id"]: w for w in c.get("api/reports/wines", headers=A).json()["wines"]}
check(rep[gg]["tom_verdict"] == "PASS", "wine reports show them all")

# the next upload
new = [r for r in LIST if r[0][-2:] not in ("g1", "k1")]
new[0] = row("a1", "Fernhill Ridge Sauvignon Blanc", "PASS", "White", "2024", "Marlborough, New Zealand")
new += [new[3], row("z1", "Brand New Merlot", "CLASS", "Red")]
p = upload(book(new)).json()
check((p["added"], p["duplicates"], p["gone"], len(p["changed"])) == (1, 1, 2, 1), f"what's new, repeated, missing and changed {p['added'], p['duplicates'], p['gone'], p['changed']}")
check([(x["id"], x["from"], x["to"]) for x in p["ours"]["changes"]] == [(sb, "CLASS", "PASS")], "and what that does to ours")
post("api/tom/save", {"token": p["token"]})
check(rating(sb) == "PASS" and rating(gr) == "CLASS WITH BELLS ON" and rating(rd) == "", "ratings move, our answers stay")
g = c.get(f"api/wines/{gg}", headers=A).json()
check(g["tom_verdict"] == "PASS" and g["tom"]["listed"] == 0, "missing from the new file: rating kept, marked not in the latest list")
p = upload(book(LIST[:5])).json()
check(p["short"] and p["was"] == 18, "a much shorter file is flagged")
p = upload(book(new + [row("a2", "Fernhill Ridge Pinot Noir", "ARSE", "Red", "2022")])).json()
check(len(p["clashes"]) == 1 and post("api/tom/save", {"token": p["token"]}).status_code == 409, "two ratings for one wine: won't save until you choose")
check(post("api/tom/save", {"token": p["token"], "ratings": {"https://tomgilbey.com/wines/a2": "ARSE"}}).status_code == 200, "saves once chosen")
check(c.get("api/tom/search?q=fernhill pinot", headers=A).json()["wines"][0]["rating"] == "ARSE", "with the rating you chose")
check(post("api/tom/undo").status_code == 200 and c.get("api/tom/search?q=fernhill pinot", headers=A).json()["wines"][0]["rating"] == "PASS", "undo goes back to the list before")
check(post("api/tom/undo").status_code == 409, "one step back only")
check(upload(b"Name,Price\nBread,1.20\n").status_code == 400 and rating(gr) == "CLASS WITH BELLS ON", "the wrong file changes nothing")
post("api/tom/forget", {"wine_id": rd})
check(rating(rd) == "ARSE", "forget what you said and the list decides again")
c.delete(f"api/wines/{gr}", headers=A)
check(c.get("api/tom", headers=A).status_code == 200, "deleting a wine leaves no loose ends")

print(f"\n{len(fails)} failures")
sys.exit(1 if fails else 0)
