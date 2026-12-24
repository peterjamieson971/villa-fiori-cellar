"""Talking to Home Assistant from inside the add-on.

Inside Home Assistant the Supervisor gives the add-on a token and a proxy at
http://supervisor/core/api, so no user credentials are needed. Outside it
(local testing), set CELLAR_HA_MOCK=1 and calls are logged instead of sent.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx

log = logging.getLogger("cellar.ha")

TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
BASE = os.environ.get("CELLAR_HA_BASE", "http://supervisor/core/api")
MOCK = os.environ.get("CELLAR_HA_MOCK") == "1" or not TOKEN

# Calls made in mock mode, newest last, so tests can check them.
mock_calls: list[dict[str, Any]] = []


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}


async def call_service(domain: str, service: str, data: dict[str, Any],
                       return_response: bool = False, timeout: float = 20) -> Any:
    if MOCK:
        mock_calls.append({"domain": domain, "service": service, "data": data})
        log.info("MOCK service %s.%s %s", domain, service, json.dumps(data))
        if domain == "ai_task":
            task = data.get("task_name", "")
            if task == "Read wine label":
                w = _mock_wine()
                return {"service_response": {"data": {k: w[k] for k in QUICK_STRUCTURE if k in w} | {
                    "label_box": "20, 10, 60, 70", "category": "wine", "style": "Bekaa red", "size_ml": "750"}}}
            if task == "Wine details":
                w = _mock_wine()
                return {"service_response": {"data": {k: w.get(k, "") for k in ENRICH_STRUCTURE} | {"description": "Spiced, savoury and long"}}}
            if task == "Read receipt":
                import json as _json
                ours = _json.loads(data["instructions"].split("OUR STOCK LIST: ", 1)[1])
                wines = [w for w in ours if w["kind"] == "wine"][:2]
                lines = [{"text": (w["what"][:18].upper() + " 75CL"), "product": w["what"], "qty": 2 if i == 0 else 1,
                          "unit_price": 18.99 if i == 0 else 9.5, "line_total": 37.98 if i == 0 else 9.5,
                          "note": "", "drink": True, "wine_id": w["id"], "match": "high"} for i, w in enumerate(wines)]
                lines.append({"text": "SOURDOUGH LOAF", "product": "Sourdough loaf", "qty": 1, "unit_price": 3.2,
                              "line_total": 3.2, "note": "", "drink": False, "wine_id": None, "match": ""})
                return {"service_response": {"data": {"retailer": "Majestic", "date": "2026-12-20", "total": "50.68",
                                                      "lines": _json.dumps(lines)}}}
            if task == "Write cocktails":
                import json as _json
                return {"service_response": {"data": {"recipes": _json.dumps([
                    {"name": "Gin and Tonic", "description": "Crisp and bright", "glass": "Highball",
                     "method": "1. Fill with ice. 2. Add gin. 3. Top with tonic.", "garnish": "Lime wedge",
                     "special": False, "ingredients": [{"type": "London dry gin", "ml": 50}, {"type": "tonic water", "ml": 150}, {"type": "ice", "amount": "a glassful"}]},
                    {"name": "Negroni", "description": "Bitter, sweet, strong", "glass": "Rocks",
                     "method": "1. Stir with ice. 2. Strain over a large cube.", "garnish": "Orange peel",
                     "special": False, "ingredients": [{"type": "London dry gin", "ml": 25}, {"type": "sweet vermouth", "ml": 25}, {"type": "bitter aperitivo", "ml": 25}]},
                    {"name": "Moon Unicorn", "description": "Made up", "glass": "Coupe", "method": "Shake",
                     "garnish": "", "special": True, "ingredients": [{"type": "unicorn tears", "ml": 50}]},
                ])}}}
            if task == "Classify wines":
                import json as _json
                from . import wine_types as _wt
                items = _json.loads(data["instructions"].split("WINES:", 1)[1])
                out = []
                for it in items:
                    t, sure = _wt.classify(it)
                    out.append({"id": it["id"], "wine_type": t or "red", "grapes": it.get("grapes") or "",
                                "grape_source": "label" if it.get("grapes") else "", "alcohol_free": "no",
                                "sure": "yes" if sure else "no"})
                return {"service_response": {"data": {"results": _json.dumps(out)}}}
            if task == "Research wine" and ("Everyday" in data["instructions"] or "Mystery" in data["instructions"]):
                # Nothing published: Claude falls back on its estimate, unsure.
                return {"service_response": {"data": {
                    "drink_from": "2025", "drink_to": "2026", "window_basis": "estimated", "confidence": "low",
                    "sources": "[]", "acclaim": "[]", "wine_type": "", "grapes": "", "abv": "12%",
                    "vintage": "2024" if "Label2024" in data["instructions"] else ""}}}
            if task == "Research wine":
                return {"service_response": {"data": {
                    "drink_from": "2024", "drink_to": "2032", "peak_from": "2026", "peak_to": "2029",
                    "window_basis": "researched", "confidence": "high",
                    "sources": '[{"title": "Producer tech sheet", "url": "https://example.com/tech"}]',
                    "acclaim": '[{"kind": "score", "text": "94 pts Decanter 2025", "points": 94, "source": "Decanter", "url": "https://example.com/d"}]',
                    "wine_type": "", "grapes": "Merlot, Cabernet Sauvignon", "grape_source": "label",
                    "tasting_notes": "Plum and cedar.", "profile": "4,1,3,3,0", "food_pairing": "Lamb",
                    "about": "A family estate.", "abv": "14%"}}}
            if task == "Pair wine":
                import json as _json
                items = _json.loads(data["instructions"].split("WINES:", 1)[1])
                return {"service_response": {"data": {"picks": _json.dumps([{"id": i["id"], "why": "Goes well."} for i in items[:2]])}}}
            if task == "Find wine image":
                return {"service_response": {"data": {"image_url": "", "source_page": "", "web_search_used": "no"}}}
            return {"service_response": {"data": _mock_wine()}}
        return []
    url = f"{BASE}/services/{domain}/{service}"
    if return_response:
        url += "?return_response"
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(url, headers=_headers(), json=data)
        r.raise_for_status()
        return r.json() if r.content else None


async def render_template(template: str) -> str:
    if MOCK:
        return "[]"
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(f"{BASE}/template", headers=_headers(), json={"template": template})
        r.raise_for_status()
        return r.text


async def fully_devices() -> list[dict[str, str]]:
    """Fully Kiosk tablets Home Assistant knows about: device id and name."""
    if MOCK:
        return [{"device_id": "mock-fully-1", "name": "Dullatur's Tab A9+"}]
    tpl = (
        "{% set ns = namespace(out=[]) %}"
        "{% for d in integration_entities('fully_kiosk') | map('device_id') | unique | list %}"
        "{% if d %}{% set ns.out = ns.out + [{'device_id': d, 'name': device_attr(d, 'name_by_user') or device_attr(d, 'name')}] %}{% endif %}"
        "{% endfor %}{{ ns.out | tojson }}"
    )
    try:
        return json.loads(await render_template(tpl))
    except Exception as e:  # noqa: BLE001
        log.warning("Could not list Fully Kiosk devices: %s", e)
        return []


async def fully_entity(device_id: str, suffix: str, domain: str) -> str | None:
    """Find an entity of a Fully Kiosk device, e.g. the screen switch or battery sensor."""
    if MOCK:
        return f"{domain}.mock_{suffix}"
    # The entity id has to END with the suffix: "screen" must not pick switch.x_screensaver, nor "battery"
    # sensor.x_battery_temperature (that sent the order wake-up to the screensaver instead of the screen).
    tpl = (
        "{{ device_entities('%s') | select('match', '%s\\..*_%s$') | first | default('') }}"
        % (device_id, domain, suffix)
    )
    try:
        e = (await render_template(tpl)).strip()
        return e or None
    except Exception:  # noqa: BLE001
        return None


async def state(entity_id: str) -> dict[str, Any] | None:
    if MOCK:
        return {"entity_id": entity_id, "state": "off" if entity_id.endswith("_screen") else "87"}
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{BASE}/states/{entity_id}", headers=_headers())
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()


async def notify(service: str, message: str, title: str = "Cellar") -> None:
    """`service` is a notify service such as notify.mobile_app_my_phone; empty = no alerts."""
    if not service or "." not in service:
        return
    domain, name = service.split(".", 1)
    try:
        await call_service(domain, name, {"title": title, "message": message})
    except Exception as e:  # noqa: BLE001
        log.warning("Notify failed: %s", e)


def _field(desc: str) -> dict:
    # required: Claude's structured output rejects schemas with many optional fields
    # ("Schema is too complex", HA 2026.12). Every field already allows an empty string.
    return {"description": desc, "required": True, "selector": {"text": {}}}


# Step 1: read the photo. Only what's on the label, so it comes back in a few seconds.
QUICK_STRUCTURE = {
    "category": _field("Exactly one of: wine, beer, cider, keg, spirit, mixer, soft. cider is any cider or perry. keg means a 6-litre PerfectDraft draught keg. Liqueurs, vermouths and bitters are "
                       "spirit. Tonic, soda, juices, syrups and cordials are mixer. Soft drinks and water are soft."),
    "producer": _field("Producer, brewery, distillery or brand as printed"),
    "name": _field("Product name or cuvée, without producer or vintage"),
    "vintage": _field("Vintage or age statement as printed (e.g. 2016, NV, 12 year old); empty if none"),
    "style": _field("The style or type, as a short generic name used in recipes and menus: for spirits e.g. "
                    "'London dry gin', 'Islay single malt whisky', 'blanco tequila', 'sweet vermouth', "
                    "'orange liqueur'; for mixers e.g. 'tonic water', 'ginger beer', 'lime juice'; for beer e.g. "
                    "'IPA', 'pilsner', 'stout'; for wine e.g. 'Prosecco', 'Rioja', 'Champagne'"),
    "colour": _field("For wine only, one of: red, white, rosé, sparkling, sweet, fortified; empty otherwise"),
    "wine_type": _field("For wine only, exactly one of: champagne (only genuine Champagne from France), sparkling "
                        "(Prosecco, Cava, Crémant, English sparkling and other fizz), white, rose, orange, red, dessert "
                        "(sweet wines such as Sauternes or Tokaji), fortified (port, sherry, Madeira); empty otherwise"),
    "alcohol_free": _field("yes if the label says alcohol-free, non-alcoholic, de-alcoholised or 0.0%, otherwise no"),
    "country": _field("Country"),
    "region": _field("Region or appellation, if shown"),
    "size_ml": _field("Bottle or can size in millilitres as a whole number, e.g. 750, 700, 330; empty if not shown"),
    "abv": _field("Alcohol by volume as printed, e.g. 13.5%"),
    "confidence": _field("Exactly one word: high, medium or low"),
    "label_box": _field("A tight box around the printed front label only (the paper label, not the glass, neck "
                        "foil, cap, other bottles or background), as four whole numbers 0-100 separated by "
                        "commas: left, top, width, height, as percentages of the photo's width and height. "
                        "Its edges should touch the label's edges."),
}

QUICK_INSTRUCTIONS = (
    "Read the drinks label in the attached photo: wine, beer, a spirit or liqueur, a mixer or a soft drink. "
    "Give what is printed on the label, plus category and style. Use British English. If something isn't on "
    "the label, return an empty string for that field: never write placeholders such as 'unknown' or "
    "'not visible'. Also give label_box: a tight rectangle around just the front label within the photo."
)

# Step 2: fill in the rest from knowledge, text only, while the person carries on.
ENRICH_STRUCTURE = {
    "description": _field("One short line for a bar menu, under 12 words, e.g. 'Crisp, citrusy and dry'"),
    "grapes": _field("Wine only: grape varieties, main grape first, comma separated. If the label names only the "
                     "place (Chablis, Sancerre, Rioja), give the grapes that appellation uses. Empty for other drinks"),
    "grape_source": _field("Wine only: 'label' if the grapes are printed on the label, 'region' if you worked them "
                           "out from the appellation; empty for other drinks"),
    "tasting_notes": _field("Two or three sentences of tasting notes"),
    "profile": _field("Wine only: five whole numbers 0-5, comma separated, for body, sweetness, acidity, tannin and "
                      "bubbles (0 where it doesn't apply, e.g. tannin in a white or bubbles in a still wine); empty otherwise"),
    "about": _field("Wine only: one short paragraph (2-3 sentences) a guest would enjoy about the producer, the place "
                    "and how it's made; empty otherwise"),
    "food_pairing": _field("A short list of food that suits it; empty for mixers"),
    "drink_from": _field("Wine only: year the drinking window opens; empty otherwise"),
    "drink_to": _field("Wine only: year the drinking window closes; empty otherwise"),
}

IMAGE_STRUCTURE = {
    "image_url": _field("A direct link to a clean product photo of this bottle or its front label, ending "
                        "in .jpg, .jpeg, .png or .webp, taken from a web search result. Empty if none found."),
    "source_page": _field("The web page the image was found on"),
    "more_images": _field("Up to four more direct image links from your search results, from other websites, one per "
                          "line. Empty if none."),
    "more_pages": _field("Up to four more web pages that show this, from other websites, one per line. Empty if none."),
    "web_search_used": _field("yes or no"),
}


def _wine_desc(f: dict) -> str:
    bits = [f.get("producer"), f.get("name"), f.get("vintage"), f.get("style"), f.get("region"), f.get("country")]
    return ", ".join(b for b in bits if b)


async def _generate(task: str, entity: str, instructions: str, structure: dict,
                    attachment: str | None = None, timeout: float = 90) -> dict[str, str]:
    data: dict[str, Any] = {"task_name": task, "entity_id": entity,
                            "instructions": instructions, "structure": structure}
    if attachment:
        data["attachments"] = [{"media_content_id": attachment, "media_content_type": "image/jpeg"}]
    resp = await call_service("ai_task", "generate_data", data, return_response=True, timeout=timeout)
    raw = (resp or {}).get("service_response", {}).get("data") or {}
    out = {}
    for k, v in raw.items():
        v = "" if v is None else str(v).strip()
        if k not in ("confidence", "label_box", "web_search_used") and _is_placeholder(v):
            v = ""
        out[k] = v
    if "confidence" in out:
        conf = out["confidence"].lower()
        out["confidence"] = next((w for w in ("high", "medium", "low") if conf.startswith(w)),
                                 "medium" if conf else "")
    return out


KIND_HINTS = {
    "wine": "This is a bottle of wine.",
    "beer": "This is bottled or canned beer. Put the brewery in producer and the beer in name; style is e.g. IPA, lager, stout.",
    "cider": "This is bottled or canned cider or perry. Put the cider maker in producer and the cider in name; style is e.g. apple cider, cloudy cider, fruit cider, perry.",
    "keg": "This is a 6-litre PerfectDraft draught keg. Put the brewery in producer and the beer in name; style is e.g. lager; size_ml is 6000.",
    "spirit": "This is a spirit or liqueur. Put the brand in producer; style must be the ingredient type a bartender would name, e.g. London dry gin, Islay single malt whisky, white rum, sweet vermouth, coffee liqueur; vintage is the age statement if any.",
    "mixer": "This is a mixer, juice or syrup. Style must be the plain ingredient name, e.g. tonic water, soda water, ginger beer, lime juice, sugar syrup.",
    "soft": "This is a soft drink. Style is e.g. lemonade, cola, elderflower pressé.",
}


async def read_label(media_content_id: str, ai_task_entity: str, barcode: str = "", kind: str = "") -> dict[str, str]:
    instructions = QUICK_INSTRUCTIONS + (f" {KIND_HINTS[kind]}" if kind in KIND_HINTS else "") \
        + (f" The barcode is {barcode}." if barcode else "")
    return await _generate("Read wine label", ai_task_entity, instructions, QUICK_STRUCTURE,
                           attachment=media_content_id, timeout=60)


async def enrich_wine(fields: dict, ai_task_entity: str) -> dict[str, str]:
    desc = _wine_desc(fields)
    if not desc:
        return {}
    return await _generate(
        "Wine details", ai_task_entity,
        f"For this drink: {desc}. From your knowledge of it, give a short menu line, tasting notes and food "
        "pairing, and for wine the grapes and drinking window. Use British English. Return an empty "
        "string for anything you can't give with reasonable confidence; no placeholders.",
        ENRICH_STRUCTURE, timeout=60)


IMAGE_KINDS = {
    "wine": ("this wine", "the producer's own site, then a wine merchant"),
    "beer": ("this bottled or canned beer", "the brewery's own site, then a beer shop or supermarket"),
    "cider": ("this bottled or canned cider", "the cider maker's own site, then a UK supermarket"),
    "keg": ("this 6-litre PerfectDraft keg", "perfectdraft.com (search \"PerfectDraft\" plus the beer name), then the brewery's site"),
    "spirit": ("this spirit or liqueur", "the distillery or brand's own site, then a merchant such as Master of Malt or The Whisky Exchange"),
    "mixer": ("this mixer, juice or syrup", "the brand's own site, then a UK supermarket"),
    "soft": ("this soft drink", "the brand's own site, then a UK supermarket"),
    "cocktail": ("this cocktail, made and served in its usual glass, photographed on its own",
                 "cocktail sites such as Difford's Guide, Liquor.com or BBC Good Food"),
    "slushy": ("this frozen slushy drink, served in a glass, photographed on its own",
               "cocktail and recipe sites such as Difford's Guide, BBC Good Food, or Ninja's own SLUSHi recipes"),
}


async def find_image(fields: dict, ai_task_entity: str) -> dict[str, str]:
    desc = _wine_desc(fields)
    if not desc:
        return {}
    what, where = IMAGE_KINDS.get(fields.get("category") or "wine", IMAGE_KINDS["wine"])
    drink = fields.get("category") in ("cocktail", "slushy")
    return await _generate(
        "Find drink image" if drink else "Find wine image", ai_task_entity,
        (f"Use web search to find an appetising, well-lit photo of {what}: {desc}. Look first on {where}. "
         "Prefer one drink, no people, no text over the picture. " if drink else
         f"Use web search to find a clean product photo of {what}: {desc}. Look first on {where}. ") +
        "Give image_url only if it is a direct image link that appeared in your search results; never "
        "construct or guess a URL. Give source_page: the page for this exact thing, which shows its picture. "
        "Some sites block downloads, so also give more_images and more_pages from different websites "
        "(Wikimedia Commons, recipe sites and retailers usually work). Answer web_search_used with yes or no only.",
        IMAGE_STRUCTURE, timeout=90)


CLASSIFY_STRUCTURE = {
    "results": _field(
        "A JSON array, one object per wine given, with: id (copied), wine_type (exactly one of: champagne, "
        "sparkling, white, rose, orange, red, dessert, fortified; champagne only for genuine French Champagne), "
        "grapes (main grape first, comma separated; if only the place is known, the grapes that appellation uses), "
        "grape_source ('label' if the grapes were given, 'region' if worked out from the place, '' if unknown), "
        "alcohol_free ('yes' or 'no'), sure ('yes' if you are confident of the type, 'no' if guessing)."),
}


async def classify_wines(items: list[dict], ai_task_entity: str) -> list[dict]:
    """Wine type, grapes and alcohol-free for a batch of wines already in the cellar."""
    import json as _json
    instructions = ("Classify these wines from a UK home cellar. Use what's given plus your knowledge of the "
                    "producer and wine. British English. Return the results field as a JSON array only. WINES:"
                    + _json.dumps(items, ensure_ascii=False))
    out = await _generate("Classify wines", ai_task_entity, instructions, CLASSIFY_STRUCTURE, timeout=120)
    raw = (out.get("results") or "").strip()
    try:
        data = _json.loads(raw[raw.index("["): raw.rindex("]") + 1])
    except Exception:  # noqa: BLE001
        log.warning("Classification reply wasn't JSON: %s", raw[:300])
        return []
    return [d for d in data if isinstance(d, dict) and d.get("id")]


RESEARCH_STRUCTURE = {
    "drink_from": _field("Year the drinking window opens (4 digits); empty if unknown"),
    "drink_to": _field("Year the drinking window closes (4 digits); empty if unknown"),
    "peak_from": _field("Year the wine starts drinking at its best (4 digits); empty if no source says"),
    "peak_to": _field("Year it stops being at its best (4 digits); empty if no source says"),
    "window_basis": _field("'researched' if the window comes from the producer or critics for this wine and vintage, "
                           "'estimated' if you used a rule for the style because nothing specific was found"),
    "confidence": _field("high (producer and at least one critic agree), medium (one good source) or low"),
    "sources": _field("A JSON array of up to 3 objects {title, url} for the pages actually used; [] if none"),
    "acclaim": _field("A JSON array of critic scores, awards and producer standing for THIS wine (and this vintage "
                      "where it has one), each {kind: 'score' or 'award' or 'producer', text, points, source, url}. "
                      "score: a named critic or publication's score out of 100, text like '94 pts Decanter' (no "
                      "brackets or notes), points the number. award: a medal or trophy at a recognised competition "
                      "(Decanter World Wine Awards, IWSC, IWC, Concours Mondial), text like 'Gold, IWSC 2024'. producer: "
                      "only a formal classification such as 'Grand Cru Classé', 'Premier Cru', 'First Growth', 'Grande "
                      "Marque', 'VDP Grosses Gewächs'; never a description or marketing line. Leave out store or "
                      "community ratings. [] if none"),
    "wine_type": _field("Exactly one of: champagne, sparkling, white, rose, orange, red, dessert, fortified"),
    "grapes": _field("Grape varieties, main grape first, comma separated"),
    "grape_source": _field("'label' if the producer states the grapes, 'region' if worked out from the appellation"),
    "tasting_notes": _field("Two or three sentences of tasting notes, from the producer or critics, in your own words"),
    "profile": _field("Five whole numbers 0-5, comma separated: body, sweetness, acidity, tannin, bubbles (0 where "
                      "it doesn't apply)"),
    "food_pairing": _field("A short list of food that suits it"),
    "about": _field("One short paragraph (2-3 sentences) for guests about the producer, the place and how it's made"),
    "abv": _field("Alcohol by volume, e.g. 13.5%; empty if unknown"),
    "vintage": _field("The vintage year if the label in the photo shows one, or the retailer's page for this exact "
                      "bottle states it (4 digits); empty for non-vintage or unknown"),
    "label_says": _field("If a photo of the bottle was given: one line of what its label actually shows (producer, "
                         "wine name, vintage, region, grapes, ABV, any 'best drunk within' advice); empty otherwise"),
}

RESEARCH_RULES = (
    "If nothing specific to this wine and vintage can be found, use these rules and set window_basis to "
    "'estimated': non-vintage Prosecco, Cava and other everyday fizz: drink within 18 months of today; "
    "non-vintage Champagne: within 3 years; everyday white or rosé: vintage year to vintage + 2; everyday red: "
    "vintage to vintage + 3; better reds, whites and vintage Champagne: from producer or critic guidance only.")


LAST_USAGE: dict = {}


def _small_jpeg(data: bytes, edge: int = 1024) -> bytes:
    """The bottle photo, shrunk so it costs a few hundred tokens rather than thousands."""
    try:
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(data))
        im = im.convert("RGB")
        im.thumbnail((edge, edge))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=82)
        return out.getvalue()
    except Exception:  # noqa: BLE001
        return b""


async def _research_direct(instructions: str, api_key: str, model: str, image: bytes | None = None,
                           max_uses: int = 6) -> tuple[dict, dict]:
    """Claude through the Anthropic API with its web search tool (and the bottle photo, if we have one).
    Returns (fields, usage)."""
    import base64
    keys = "\n".join(f"- {k}: {v['description']}" for k, v in RESEARCH_STRUCTURE.items())
    prompt = (instructions + "\n\nWhen you have finished searching, reply with ONE JSON object only (no other text), "
              "with exactly these keys, all values as strings (sources and acclaim as JSON-array strings):\n" + keys)
    content: list = []
    small = _small_jpeg(image) if image else b""
    if small:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(small).decode()}})
        prompt = ("The photo is our own bottle (or the picture we keep for it). Read its label first: the vintage, "
                  "producer, grapes, region and ABV it shows beat anything a web page says about a different "
                  "vintage or size. A stock picture from a shop may not show the vintage; then don't assume one.\n\n" + prompt)
    content.append({"type": "text", "text": prompt})
    messages: list = [{"role": "user", "content": content}]
    usage = {"input": 0, "output": 0, "searches": 0}
    text = ""
    async with httpx.AsyncClient(timeout=240) as client:
        for _ in range(4):           # a long search can pause; carry on where it stopped
            r = await client.post("https://api.anthropic.com/v1/messages", headers={
                "x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": model, "max_tokens": 4000, "messages": messages,
                      "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": max_uses}]})
            if r.status_code >= 400:
                raise RuntimeError(f"Anthropic API {r.status_code}: {r.text[:300]}")
            d = r.json()
            u = d.get("usage") or {}
            usage["input"] += int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0)
            usage["output"] += int(u.get("output_tokens") or 0)
            usage["searches"] += int((u.get("server_tool_use") or {}).get("web_search_requests") or 0)
            text = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")
            if d.get("stop_reason") == "pause_turn":
                messages = [messages[0], {"role": "assistant", "content": d.get("content", [])}]
                continue
            break
    try:
        obj = json.loads(text[text.index("{"): text.rindex("}") + 1])
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Research reply wasn't JSON: {text[:200]}") from e
    out = {k: (v if isinstance(v, str) else json.dumps(v)) for k, v in obj.items() if v is not None}
    return out, usage


async def research_wine(w: dict, ai_task_entity: str, api_key: str = "", model: str = "",
                        image: bytes | None = None, deep: bool = False) -> dict[str, str]:
    """Search the web for one wine: drinking window, peak, acclaim, notes and the rest, with sources.
    With an Anthropic API key the call goes straight to Claude (and its cost is counted in LAST_USAGE);
    without one, or if that fails, it goes through Home Assistant's AI task."""
    LAST_USAGE.clear()
    desc = _wine_desc(w) or w.get("name", "")
    known = {k: w.get(k) for k in ("wine_type", "grapes", "abv", "drink_from", "drink_to") if w.get(k)}
    instructions = (
        f"Research this wine using web search: {desc}. Known so far: {json.dumps(known, ensure_ascii=False)}. "
        "Look for the producer's own technical sheet first, then critics' reviews and published drinking windows "
        "(for example Decanter, Jancis Robinson, Wine Spectator, James Suckling, Vinous) and competition results "
        "(Decanter World Wine Awards, IWSC, IWC). Use only facts you found or are sure of; leave a field empty "
        "rather than guess. " + RESEARCH_RULES + " British English. Sources and acclaim are JSON arrays only.")
    if deep:
        bc = str(w.get("barcode") or "").strip()
        instructions += (
            " A first search found little for this wine, so dig deeper this time: "
            + (f"search the barcode {bc} on its own and with the shop's name; " if bc else "")
            + "look for the retailer's own product page (Marks & Spencer, Tesco, Sainsbury's, Waitrose, Aldi, Lidl, "
            "Majestic, Laithwaites, The Wine Society), the importer or brand owner, and the producer's site in its own "
            "language. Only set window_basis to 'researched' if one of those pages gives this wine's drinking advice.")
    if api_key and not MOCK:
        try:
            out, usage = await _research_direct(instructions, api_key, model or "claude-sonnet-5-5", image=image,
                                                max_uses=12 if deep else 6)
            LAST_USAGE.update(usage | {"route": "direct"})
            return out
        except Exception as e:  # noqa: BLE001
            log.warning("Direct research failed, using Home Assistant instead: %s", e)
    LAST_USAGE.update({"route": "home_assistant"})
    return await _generate("Research wine", ai_task_entity, instructions, RESEARCH_STRUCTURE, timeout=180)


COCKTAIL_STRUCTURE = {
    "recipes": _field(
        "A JSON array of cocktail recipes. Each recipe is an object with: name, description (one line for a "
        "menu), glass, method (short numbered steps in one string), garnish, special (true for a house special, "
        "false for a classic), and ingredients: an array of objects with type (copied exactly from the list "
        "of ingredient types given) and either ml (a number) or amount (text such as '2 dashes' or '1 wedge')."),
}

ALWAYS_AVAILABLE = ["ice", "water", "sugar", "salt"]


async def write_cocktails(types: list[str], existing: list[str], ai_task_entity: str, count: int = 8) -> list[dict]:
    """Ask Claude for cocktails that use only the ingredient types we have."""
    import json as _json
    have = sorted(set(types))
    instructions = (
        f"Write up to {count} cocktail recipes for a home bar. Use ONLY these ingredient types, spelled exactly "
        f"as given: {', '.join(have + ALWAYS_AVAILABLE)}. Every ingredient's type must be one of them. "
        "Include well-known classics that can be made with them, and two or three house specials of your own. "
        f"Don't repeat these existing cocktails: {', '.join(existing) or 'none'}. Measures in ml, UK style "
        "(25 ml or 50 ml spirit measures). Keep each description to one sentence and the method to two or three "
        "short sentences. British English. Return the recipes field as a JSON array only."
    )
    out = await _generate("Write cocktails", ai_task_entity, instructions, COCKTAIL_STRUCTURE, timeout=120)
    raw = out.get("recipes", "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`").split("\n", 1)[-1]
    try:
        data = _json.loads(raw[raw.index("["): raw.rindex("]") + 1])
    except Exception:  # noqa: BLE001
        log.warning("Cocktail reply wasn't JSON: %s", raw[:300])
        return []
    allowed = {t.lower() for t in have + ALWAYS_AVAILABLE}
    good = []
    for r in data if isinstance(data, list) else []:
        ings = r.get("ingredients") or []
        if not r.get("name") or not ings:
            continue
        if all(str(i.get("type", "")).lower() in allowed for i in ings):
            good.append(r)
        else:
            log.info("Dropped %s: uses something not in stock", r.get("name"))
    return good


_PLACEHOLDERS = ("unknown", "not visible", "not shown", "not stated", "n/a", "none", "unclear",
                 "not specified", "not legible", "cannot", "can't")


def _is_placeholder(v: str) -> bool:
    low = v.lower()
    return any(low.startswith(p) or f"({p}" in low for p in _PLACEHOLDERS)


def _mock_wine() -> dict[str, str]:
    return {
        "producer": "Château Musar", "name": "Château Musar", "vintage": "2016",
        "colour": "red", "country": "Lebanon", "region": "Bekaa Valley",
        "grapes": "Cabernet Sauvignon, Cinsault, Carignan", "abv": "14%",
        "tasting_notes": "Dried cherry, fig and cedar with a savoury, spiced finish.",
        "food_pairing": "Lamb, aubergine, aged cheese", "drink_from": "2024",
        "drink_to": "2040", "confidence": "high",
    }
