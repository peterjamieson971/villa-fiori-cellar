"""Wine types, the pours each one offers, and a tidy list of grapes.

A wine's type decides where it sits on the guest menu, which pours are offered and how long a bottle keeps once
opened. Grapes are matched to one standard spelling so "Sauv Blanc" and "Sauvignon" both become Sauvignon Blanc.
"""
from __future__ import annotations

import json
import re
import unicodedata

# key: (label, menu section, pours [(serve, label, ml)], keeps once open (days))
TYPES: dict[str, dict] = {
    "champagne": {"label": "Champagne", "section": "fizz", "keeps": 2,
                  "pours": [("flute", "A flute (175 ml)", 175)]},
    "sparkling": {"label": "Sparkling", "section": "fizz", "keeps": 2,
                  "pours": [("flute", "A flute (175 ml)", 175)]},
    "white": {"label": "White", "section": "white", "keeps": 4,
              "pours": [("175 ml", "A glass (175 ml)", 175)]},
    "rose": {"label": "Rosé", "section": "rose", "keeps": 4,
             "pours": [("175 ml", "A glass (175 ml)", 175)]},
    "orange": {"label": "Orange", "section": "white", "keeps": 4,
               "pours": [("175 ml", "A glass (175 ml)", 175)]},
    "red": {"label": "Red", "section": "red", "keeps": 4,
            "pours": [("175 ml", "A glass (175 ml)", 175)]},
    "dessert": {"label": "Dessert", "section": "sweet", "keeps": 14,
                "pours": [("75 ml", "A small glass (75 ml)", 75)]},
    "fortified": {"label": "Fortified", "section": "sweet", "keeps": 28,
                  "pours": [("50 ml", "A measure (50 ml)", 50)]},
}
SECTIONS = [("fizz", "Champagne & fizz"), ("white", "White"), ("rose", "Rosé"), ("red", "Red"),
            ("sweet", "Dessert & fortified")]
LEGACY_GLASS_ML = 175


def type_info(key: str) -> dict:
    return TYPES.get(key or "") or {"label": "Wine", "section": "red", "keeps": 4, "pours": TYPES["red"]["pours"]}


def normal_type(v: str) -> str:
    """'Rosé', 'Sparkling wine', 'sweet' and so on to our keys."""
    k = (v or "").strip().lower().replace("é", "e")
    k = {"sweet": "dessert", "fizz": "sparkling", "sparkling wine": "sparkling", "port": "fortified",
         "sherry": "fortified", "rose wine": "rose", "red wine": "red", "white wine": "white"}.get(k, k)
    return k


COLOUR = {"champagne": "sparkling", "sparkling": "sparkling", "white": "white", "rose": "rosé", "orange": "white",
          "red": "red", "dessert": "sweet", "fortified": "fortified"}


def colour_for(wine_type: str) -> str:
    return COLOUR.get(wine_type, "")


def pours_for(wine_type: str) -> list[list]:
    """The pours a guest can pick for this wine, plus the bottle."""
    return [[s, l, ml] for s, l, ml in type_info(wine_type)["pours"]] + [["bottle", "The bottle", None]]


def glass_ml(wine_type: str) -> float:
    """The usual glass for counting what's left: a medium glass of still wine, a flute of fizz, a small dessert pour."""
    pours = type_info(wine_type)["pours"]
    return next((ml for _, _, ml in pours if ml == 175), pours[0][2])


def serve_ml(serve: str, wine_type: str = "") -> float | None:
    """How much a serve takes from the bottle. None means the whole bottle."""
    s = (serve or "").split(" · ")[0].strip().lower()
    if s in ("bottle", "the bottle"):
        return None
    if s == "flute":
        return 175     # we pour generously
    m = re.match(r"(\d+)\s*ml", s)
    if m:
        return float(m.group(1))
    if s in ("glass", "a glass"):
        return LEGACY_GLASS_ML
    return float(type_info(wine_type)["pours"][0][2])


def is_glass(serve: str) -> bool:
    return serve_ml(serve) is not None


def serve_label(serve: str) -> str:
    s = (serve or "").split(" · ")[0].strip()
    return {"flute": "Flute", "glass": "Glass", "bottle": "Bottle"}.get(s.lower(), s)


# --------------------------------------------------------------------------- classification by rule

_WORDS = {
    "champagne": ["champagne"],
    "sparkling": ["prosecco", "cava", "crémant", "cremant", "sparkling", "spumante", "franciacorta", "sekt", "fizz",
                  "brut", "frizzante", "pet nat", "pét-nat", "lambrusco", "asti", "methode", "méthode", "blanc de blancs",
                  "blanc de noirs", "english sparkling"],
    "fortified": ["port", "porto", "sherry", "fino", "manzanilla", "amontillado", "oloroso", "pedro ximénez", "pedro ximenez",
                  "madeira", "marsala", "tawny", "lbv", "late bottled vintage", "vermouth", "banyuls", "maury"],
    "dessert": ["sauternes", "barsac", "tokaji", "tokay", "late harvest", "vendanges tardives", "icewine", "ice wine",
                "eiswein", "beerenauslese", "trockenbeerenauslese", "passito", "vin santo", "recioto", "muscat de beaumes",
                "dessert", "sweet wine", "noble rot", "botrytis", "moscato"],
    "rose": ["rosé", "rose", "rosado", "rosato", "blush"],
    "orange": ["orange wine", "skin contact", "skin-contact", "amber wine"],
    "white": ["white", "blanc", "bianco", "blanco", "weiss"],
    "red": ["red", "rouge", "rosso", "tinto"],
}


def _norm(s: str) -> str:
    return " " + re.sub(r"[^a-z0-9éèêàâôûçíóáú]+", " ", (s or "").lower()) + " "


def classify(w: dict) -> tuple[str, bool]:
    """Best guess at a wine's type from what we already know. Returns (type, sure)."""
    colour = _norm(w.get("colour", "")).strip()
    text = _norm(" ".join(str(w.get(k) or "") for k in ("style", "name", "producer", "region", "colour", "description")))
    for t in ("champagne", "sparkling", "fortified", "dessert", "orange"):
        if any(f" {x} " in text for x in _WORDS[t]):
            if t == "champagne" and "ratafia" in text:
                continue
            return t, True
    for t in ("rose", "white", "red"):
        if any(f" {x} " in f" {colour} " for x in _WORDS[t]):
            return t, True
    grape = canonical_grape(w.get("main_grape") or (w.get("grapes") or "").split(",")[0])
    if grape and grape in GRAPE_COLOUR:
        return GRAPE_COLOUR[grape], False
    for t in ("rose", "white", "red"):
        if any(f" {x} " in text for x in _WORDS[t]):
            return t, False
    return "", False


def alcohol_free_from_abv(abv) -> bool | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)", str(abv or ""))
    if not m:
        return None
    return float(m.group(1).replace(",", ".")) <= 0.5


# --------------------------------------------------------------------------- grapes

_W, _R = "white", "red"
GRAPES: list[tuple[str, str, list[str]]] = [
    # (standard name, colour, other spellings)
    ("Albariño", _W, ["albarino", "alvarinho"]), ("Aligoté", _W, ["aligote"]), ("Arneis", _W, []),
    ("Assyrtiko", _W, []), ("Bacchus", _W, []), ("Chardonnay", _W, ["chard"]), ("Chenin Blanc", _W, ["chenin", "steen"]),
    ("Colombard", _W, []), ("Cortese", _W, ["gavi"]), ("Fiano", _W, []), ("Furmint", _W, []),
    ("Garganega", _W, ["soave"]), ("Gewürztraminer", _W, ["gewurztraminer", "gewurz", "traminer"]),
    ("Godello", _W, []), ("Grecanico", _W, []), ("Greco", _W, []), ("Grillo", _W, []),
    ("Grüner Veltliner", _W, ["gruner veltliner", "gruner", "grüner"]), ("Macabeo", _W, ["viura", "macabeu"]),
    ("Marsanne", _W, []), ("Melon de Bourgogne", _W, ["muscadet", "melon"]), ("Moscato", _W, ["muscat", "moscatel", "muskateller", "muscat blanc à petits grains"]),
    ("Palomino", _W, []), ("Parellada", _W, []), ("Pecorino", _W, []), ("Pedro Ximénez", _W, ["pedro ximenez", "px"]),
    ("Petit Manseng", _W, []), ("Picpoul", _W, ["piquepoul", "picpoul de pinet", "piquepoul blanc", "picpoul blanc"]), ("Pinot Blanc", _W, ["pinot bianco", "weissburgunder"]),
    ("Pinot Grigio", _W, ["pinot gris", "grauburgunder"]), ("Riesling", _W, []), ("Roussanne", _W, []),
    ("Sauvignon Blanc", _W, ["sauvignon", "sauv blanc", "sauv", "fumé blanc", "fume blanc"]), ("Sémillon", _W, ["semillon"]),
    ("Silvaner", _W, ["sylvaner"]), ("Torrontés", _W, ["torrontes"]), ("Trebbiano", _W, ["ugni blanc"]),
    ("Verdejo", _W, []), ("Verdicchio", _W, []), ("Vermentino", _W, ["rolle"]), ("Viognier", _W, []),
    ("Xarel·lo", _W, ["xarello", "xarel-lo", "xarel lo"]), ("Glera", _W, ["prosecco grape"]), ("Grenache Blanc", _W, ["garnacha blanca"]), ("Grenache Gris", _W, ["garnacha gris"]), ("Müller-Thurgau", _W, ["muller thurgau", "müller thurgau", "rivaner"]),
    ("Seyval Blanc", _W, ["seyval"]), ("Ortega", _W, []), ("Malvasia", _W, ["malvazia"]), ("Falanghina", _W, []),
    ("Carricante", _W, []), ("Catarratto", _W, []), ("Inzolia", _W, ["ansonica"]), ("Loureiro", _W, []),
    ("Hárslevelű", _W, ["harslevelu"]), ("Rkatsiteli", _W, []), ("Savagnin", _W, []), ("Gros Manseng", _W, []),
    ("Encruzado", _W, []), ("Arinto", _W, []), ("Treixadura", _W, []), ("Hondarrabi Zuri", _W, []),
    ("Aglianico", _R, []), ("Barbera", _R, []), ("Blaufränkisch", _R, ["blaufrankisch", "lemberger", "kékfrankos", "kekfrankos"]),
    ("Bonarda", _R, []), ("Cabernet Franc", _R, ["cab franc", "bouchet"]), ("Cabernet Sauvignon", _R, ["cabernet", "cab sauv", "cab sav", "cab"]),
    ("Carignan", _R, ["cariñena", "carinena", "mazuelo", "carignano", "samsó", "samso", "carignan noir"]), ("Carmenère", _R, ["carmenere"]),
    ("Cinsault", _R, ["cinsaut"]), ("Corvina", _R, []), ("Dolcetto", _R, []), ("Gamay", _R, ["beaujolais"]),
    ("Grenache", _R, ["garnacha", "cannonau", "garnatxa", "garnatxa negra", "garnacha tinta", "grenache noir", "garnacha negra"]), ("Lagrein", _R, []), ("Malbec", _R, ["côt", "cot", "auxerrois"]),
    ("Mencía", _R, ["mencia", "jaen"]), ("Merlot", _R, []), ("Montepulciano", _R, []), ("Mourvèdre", _R, ["mourvedre", "monastrell", "mataro"]),
    ("Nebbiolo", _R, ["spanna", "chiavennasca"]), ("Negroamaro", _R, []), ("Nero d'Avola", _R, ["nero d avola", "calabrese"]),
    ("Petit Verdot", _R, []), ("Petite Sirah", _R, ["durif"]), ("Pinot Meunier", _R, ["meunier"]),
    ("Pinot Noir", _R, ["pinot nero", "spätburgunder", "spatburgunder", "blauburgunder"]), ("Pinotage", _R, []),
    ("Primitivo", _R, ["zinfandel", "zin"]), ("Sangiovese", _R, ["brunello", "prugnolo gentile", "morellino", "sangiovese grosso"]),
    ("Syrah", _R, ["shiraz", "syrah noir"]), ("Tannat", _R, []), ("Tempranillo", _R, ["tinta roriz", "aragonez", "tinto fino", "tinta del país", "cencibel", "ull de llebre"]),
    ("Touriga Nacional", _R, []), ("Touriga Franca", _R, []), ("Tinta Barroca", _R, []), ("Tinto Cão", _R, ["tinto cao"]),
    ("Xinomavro", _R, []), ("Zweigelt", _R, []), ("Nerello Mascalese", _R, []), ("Frappato", _R, []),
    ("Rondinella", _R, []), ("Molinara", _R, []), ("Teroldego", _R, []), ("Sagrantino", _R, []), ("Graciano", _R, []),
    ("Baga", _R, []), ("Castelão", _R, ["castelao", "periquita"]), ("Alicante Bouschet", _R, []), ("Saperavi", _R, []),
    ("Agiorgitiko", _R, []), ("Plavac Mali", _R, []), ("Mavrud", _R, []), ("Païs", _R, ["pais", "mission", "criolla"]),
    ("Bobal", _R, []), ("Prieto Picudo", _R, []), ("Refosco", _R, []), ("Schiava", _R, ["vernatsch", "trollinger"]),
    ("Freisa", _R, []), ("Grignolino", _R, []), ("Ruché", _R, ["ruche"]), ("Rondo", _R, []), ("Regent", _R, []),
    ("Dornfelder", _R, []), ("Saint Laurent", _R, ["st laurent", "sankt laurent"]), ("Mondeuse", _R, []), ("Poulsard", _R, ["ploussard"]),
    ("Trousseau", _R, ["bastardo"]), ("Négrette", _R, ["negrette"]), ("Fer Servadou", _R, ["mansois", "braucol"]),
]
GRAPE_COLOUR = {g: c for g, c, _ in GRAPES}
_ALIASES: dict[str, str] = {}


def _key(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


for _g, _c, _alts in GRAPES:
    _ALIASES[_key(_g)] = _g
    for _a in _alts:
        _ALIASES.setdefault(_key(_a), _g)


def canonical_grape(name: str) -> str:
    """The standard spelling of a grape, or the tidied original if it isn't on the list."""
    k = _key(name)
    if not k:
        return ""
    if k in _ALIASES:
        return _ALIASES[k]
    return " ".join(p[:1].upper() + p[1:] for p in (name or "").strip().split())


def split_blend(grapes: str) -> list[str]:
    """'Grenache/Syrah & Mourvèdre (10%)' → ['Grenache', 'Syrah', 'Mourvèdre']."""
    parts = re.split(r"[,/&+;]| and ", re.sub(r"\(.*?\)|\d+\s*%", "", grapes or ""))
    out = []
    for p in parts:
        g = canonical_grape(p)
        if g and g not in out:
            out.append(g)
    return out


def known_grape(name: str) -> bool:
    return _key(name) in _ALIASES


def grape_names() -> list[str]:
    return sorted(GRAPE_COLOUR)


# --------------------------------------------------------------------------- taste profile and drinking window

PROFILE_KEYS = ["body", "sweetness", "acidity", "tannin", "bubbles"]


def parse_profile(v) -> str:
    """'3, 1, 4, 2, 0' or a dict or JSON → JSON with each scale 0-5 (0 = not relevant, e.g. tannin in a white)."""
    import json as _json
    if isinstance(v, dict):
        d = v
    else:
        txt = str(v or "").strip()
        if not txt:
            return ""
        try:
            d = _json.loads(txt)
            if not isinstance(d, dict):
                raise ValueError
        except Exception:  # noqa: BLE001
            nums = re.findall(r"\d+", txt)
            if len(nums) < 3:
                return ""
            d = dict(zip(PROFILE_KEYS, nums))
    out = {}
    for k in PROFILE_KEYS:
        try:
            out[k] = max(0, min(5, int(round(float(d.get(k, 0) or 0)))))
        except (TypeError, ValueError):
            out[k] = 0
    return _json.dumps(out) if any(out.values()) else ""


def _year(v) -> int | None:
    m = re.search(r"(19|20)\d\d", str(v or ""))
    return int(m.group(0)) if m else None


WINDOW_STATUS = {
    "young": "Too young", "ready": "Ready", "peak": "At its peak", "soon": "Drink soon", "past": "Past its best",
}


def window_status(w: dict, year: int | None = None) -> tuple[str, str]:
    """Where today falls in a wine's drinking window: (key, words for people). ('', '') if unknown."""
    import time as _t
    year = year or _t.localtime().tm_year
    f, t = _year(w.get("drink_from")), _year(w.get("drink_to"))
    pf, pt = _year(w.get("peak_from")), _year(w.get("peak_to"))
    if not f and not t:
        return "", ""
    if f and year < f:
        return "young", f"Still young: better from {f}"
    if t and year > t:
        return "past", f"Past its best (window closed {t})"
    if t and year >= t:
        return "soon", f"Drink soon: window closes {t}"
    if pf and pt and pf <= year <= pt:
        return "peak", "At its best now"
    if t and t - year <= 1:
        return "soon", f"Drink soon: window closes {t}"
    return "ready", "Ready to drink" + (f" · at its best {pf}–{pt}" if pf and pt and year < pf else "")


NOTABLE_WORDS = ("grand cru", "premier cru", "1er cru", "classified growth", "cru classé", "cru classe", "first growth",
                 "second growth", "third growth", "grande marque", "grosses gewächs", "grosses gewachs", "vdp", "cru bourgeois exceptionnel",
                 "premier grand cru", "grand cru classé")


def notable(text: str) -> bool:
    """A producer standing worth a badge: a classification, not a marketing line."""
    t = (text or "").lower()
    return any(w in t for w in NOTABLE_WORDS)


# Scores that are not on the usual 100-point critics' scale, or that read like it but are not.
ODD_SCALES = ("luca maroni", "maroni", "piacevolezza", "/99", "gambero", "bicchieri", "stars", "/20", "/5")


def fair_score(a: dict) -> bool:
    """A critic's 100-point score we can show as "pts"."""
    if (a or {}).get("kind") != "score":
        return False
    p = a.get("points")
    if not isinstance(p, (int, float)) or not 80 <= p <= 100:
        return False
    t = ((a.get("text") or "") + " " + (a.get("source") or "")).lower()
    return not any(x in t for x in ODD_SCALES)


def guest_acclaim(acc: list) -> list[str]:
    """Up to two short lines for guests: best fair scores first, then medals."""
    scores = sorted((a for a in acc if fair_score(a)), key=lambda a: -a["points"])
    medals = [a for a in acc if a.get("kind") == "award" and any(x in (a.get("text") or "").lower() for x in ("gold", "trophy", "platinum", "best in show", "silver"))]
    out = []
    for a in scores[:1] + medals[:1] + scores[1:2]:
        t = re.sub(r"\s*\(.*?\)\s*", " ", a.get("text") or "").strip()
        t = re.sub(r"\s*\([^)]*$", "", t).strip()
        if t and t not in out:
            out.append(t)
    return out[:2]


# ---------------------------------------------------------------- rules of thumb for everyday wines
# Nobody publishes a drinking window for a supermarket rosé or a non-vintage Prosecco: the honest answer
# is the style's usual life. Better wines (a strong critic score, a high price, or kept Special/Private)
# are left for research or for you.

def _vintage_year(w: dict) -> int | None:
    m = re.search(r"(19|20)\d\d", str(w.get("vintage") or ""))
    return int(m.group(0)) if m else None


def everyday(w: dict) -> bool:
    try:
        acc = json.loads(w.get("acclaim") or "[]")
    except Exception:  # noqa: BLE001
        acc = []
    if any(fair_score(a) and a["points"] >= 92 for a in acc):
        return False
    if (w.get("tier") or "") in ("special", "private") or w.get("starred"):
        return False
    try:
        if float(w.get("price") or 0) >= 30:
            return False
    except (TypeError, ValueError):
        pass
    return True


AGEING_WORDS = re.compile(r"grand cru|premier cru|1er cru|reserva|riserva|réserve spéciale|spätlese|auslese|grosses gew|"
                          r"meursault|montrachet|corton|vouvray|savennières|hunter valley semillon", re.I)


def rule_window(w: dict) -> tuple[str, str, str] | None:
    """(drink_from, drink_to, words) for an everyday wine, or None if no rule fits.
    Vintage wines count from the vintage; non-vintage ones from when the bottle came in."""
    import time as _t
    t = w.get("wine_type") or ""
    vin = _vintage_year(w)
    if t not in TYPES or t in ("dessert", "fortified") or w.get("starred"):
        return None
    # A non-vintage fizz, white or rosé is made to be drunk young, however well reviewed; anything else must be everyday.
    if not (not vin and t in ("champagne", "sparkling", "white", "rose", "orange")) and not everyday(w):
        return None
    added = _t.localtime(w.get("created_at") or _t.time())
    a_year = added.tm_year
    a18 = _t.localtime((w.get("created_at") or _t.time()) + 548 * 86400).tm_year   # 18 months on
    if t == "sparkling":
        # Vintage fizz (a sparkling Shiraz, a vintage Cava) can age for years: leave it to research.
        return (str(a_year), str(a18), "everyday fizz: within about 18 months") if not vin else None
    if t == "champagne":
        return (str(a_year), str(a_year + 3), "non-vintage Champagne: within about 3 years") if not vin else None
    if t in ("white", "rose", "orange"):
        if vin and AGEING_WORDS.search(" ".join(str(w.get(k) or "") for k in ("name", "producer", "region", "style"))):
            return None    # a Grand Cru Chablis or a Riesling Spätlese can age: leave it to research
        return (str(vin), str(vin + 2), "everyday white or rosé: within 2 years of the vintage") if vin else (str(a_year), str(a18), "within about 18 months")
    if t == "red":
        # A vintage red may be built to age (Gran Reserva, Châteauneuf…): only research or you can say. Non-vintage ones don't keep.
        return None if vin else (str(a_year), str(a_year + 2), "within about 2 years")
    return None


# ---------------------------------------------------------------- what research costs
# US dollars per million tokens (input, output) on the Anthropic API. Searches are $10 per 1,000 on every model.
MODEL_PRICES = {
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-haiku-5-5": (0.1, 0.5),
}
