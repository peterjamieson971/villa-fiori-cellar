"""Match text pasted from Tom Gilbey's Wine Club against the wines we own.

Peter copies text from his own member pages or emails and pastes it in. We look for
our bottles in it and the CLASS / PASS / ARSE verdict next to each. Only verdicts
for wines we own are offered back; the rest of the pasted text is not kept.
"""
import re
import unicodedata

VERDICTS = ("CLASS", "PASS", "ARSE")
_VERDICT_RE = re.compile(r"\b(CLASS|PASS|ARSE)\b")
_URL_RE = re.compile(r"https://(?:www\.)?tomgilbey\.com/[^\s\"'<>)\]]+")
_YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")

GENERIC = set("""
wine wines red white rose rosado rosato the and with from for de du des di del della dei la le les el los las
y et e von der das und brut extra dry sec demi sparkling still vintage non nv bottle glass magnum
reserve reserva riserva gran grand cuvee estate selection collection classic special edition series
""".split())


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _tokens(s: str) -> list[str]:
    return [t for t in _plain(s).split() if len(t) >= 3 and not t.isdigit() and t not in GENERIC]


_FILLER = {"the", "and", "with", "from", "for"}


def _name_words(s: str) -> list[str]:
    """Every word of a wine's name, general ones included: "Brut" and "Rich Rosé" must match too."""
    return [t for t in _plain(s).split() if len(t) >= 3 and not t.isdigit() and t not in _FILLER]


def _hits(tokens: list[str], text: str) -> list[str]:
    return [t for t in tokens if re.search(rf"\b{re.escape(t)}\b", text)]


def match(text: str, wines: list[dict]) -> list[dict]:
    """Return one proposed verdict per wine of ours that the pasted text mentions."""
    lines = [l.strip() for l in (text or "").splitlines()]
    lines = [l for l in lines if l]
    if not lines:
        return []
    plain = [_plain(l) for l in lines]
    out = []
    for w in wines:
        prod = list(dict.fromkeys(_tokens(w.get("producer", ""))))
        name = [t for t in dict.fromkeys(_name_words(w.get("name", ""))) if t not in prod]
        allt = prod + name
        if not allt:
            continue
        best = None
        for i in range(len(lines)):
            # The wine's name starts on this line (and may run onto the next one).
            if not (_hits(prod, plain[i]) if prod else _hits(name, plain[i])):
                continue
            here = " ".join(plain[i:i + 2])
            got_p, got_n = _hits(prod, here), _hits(name, here)
            got = len(got_p) + len(got_n)
            need_p = len(prod) if len(prod) <= 2 else round(len(prod) * 0.75)
            need_n = len(name) if len(name) <= 2 else round(len(name) * 0.75)
            if len(got_p) < need_p or len(got_n) < need_n:
                continue
            if len(allt) == 1 and len(allt[0]) < 5:
                continue
            # His entry for it: from this line until the next wine's heading (a line with a year)
            # or the next verdict; failing that, a verdict just above with nothing in between.
            seg, verdict, dist = [], "", 99
            for j in range(i, min(len(lines), i + 6)):
                if j > i + 1 and _YEAR_RE.search(lines[j]) and not _VERDICT_RE.search(lines[j]):
                    break
                seg.append(j)
                m = _VERDICT_RE.search(lines[j])
                if m:
                    verdict, dist = m.group(1), j - i
                    break
            if not verdict and i > 0:
                m = _VERDICT_RE.fullmatch(lines[i - 1].strip(" .:-*"))
                if m:
                    verdict, dist, seg = m.group(1), 1.5, [i - 1] + seg
            if not verdict:
                continue
            url = ""
            for j in seg + ([seg[-1] + 1] if seg[-1] + 1 < len(lines) else []):
                u = _URL_RE.findall(lines[j])
                if u:
                    url = u[0].rstrip(".,;")
                    break
            years = {y for j in range(i, min(len(lines), i + 2)) for y in _YEAR_RE.findall(lines[j])}
            vin = str(w.get("vintage") or "").strip()
            vintage_note = ""
            if vin and years and vin not in years:
                vintage_note = f"His note is for {', '.join(sorted(years))}; ours is {vin}"
            elif not vin and years:
                vintage_note = f"His note is for {', '.join(sorted(years))}; ours has no vintage"
            score = got / len(allt) - dist * 0.01 - (0.2 if vintage_note else 0)
            if not best or score > best["score"]:
                best = {"score": score, "verdict": verdict, "url": url, "vintage_note": vintage_note,
                        "snippet": " ".join(lines[i:i + 2])[:160]}
        if best:
            out.append({"wine_id": w["id"], "producer": w.get("producer", ""), "name": w.get("name", ""),
                        "vintage": w.get("vintage", ""), "current": w.get("tom_verdict", ""),
                        "verdict": best["verdict"], "url": best["url"], "vintage_note": best["vintage_note"],
                        "snippet": best["snippet"], "sure": best["score"] >= 0.99 and not best["vintage_note"]})
    out.sort(key=lambda r: (not r["sure"], r["producer"], r["name"]))
    return out
