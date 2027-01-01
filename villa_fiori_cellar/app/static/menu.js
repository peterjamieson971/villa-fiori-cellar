/* The Stagger Inn — guest menu, "Hearth glass" design.
   One file serves both the bar iPad (wide: sidebar, menu, order panel) and guests' own phones (a single
   column with a floating order bar). Wine that's already open is shown first, to save opening new bottles. */
"use strict";
(function () {
  const { h, api, toast } = window.Cellar;
  const C = window.Cellar.C;

  const BAR_NAME = "The Stagger Inn";
  const CATS = [["cocktails", "Cocktails"], ["draught", "Draught"], ["slushy", "Slushies"], ["wine", "Wine"], ["beer", "Beer"],
    ["cider", "Cider"], ["spirit", "Spirits"], ["soft", "Soft drinks"]];
  const state = { data: null, cat: null, tom: false, wt: "", q: "", basket: [], note: "", root: null, mine: [], tracking: null };

  /* ---------------------------------------------------------------- small helpers */

  const svg = (inner, vb = "0 0 24 24", sw = 2) =>
    `<svg viewBox="${vb}" fill="none" stroke="currentColor" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;
  const I = {
    x: svg('<path d="M6 6l12 12M18 6L6 18"/>', "0 0 24 24", 2.6),
    back: svg('<path d="M15 5l-7 7 7 7"/>', "0 0 24 24", 2.6),
    search: svg('<circle cx="10.5" cy="10.5" r="6.5"/><path d="M20 20l-4.6-4.6"/>', "0 0 24 24", 2.4),
    receipt: svg('<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>'),
    check: svg('<path d="M5 12l5 5 9-10"/>', "0 0 24 24", 3.2),
    moon: svg('<path d="M20 15.5A8.5 8.5 0 0 1 8.5 4 8.5 8.5 0 1 0 20 15.5z"/>'),
    share: svg('<path d="M12 4v11M7 9l5-5 5 5"/><path d="M5 14v5h14v-5"/>', "0 0 24 24", 2.4),
    plus: svg('<path d="M12 5v14M5 12h14"/>', "0 0 24 24", 2.4),
    phone: svg('<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/>'),
  };
  const GLYPH = {
    wine: '<path d="M22 6h20l-1 14c-1 8-6 12-9 12s-8-4-9-12z"/><path d="M32 32v18M24 54h16"/>',
    draught: '<path d="M18 14h22v34a4 4 0 0 1-4 4H22a4 4 0 0 1-4-4z"/><path d="M40 22h5a5 5 0 0 1 5 5v8a5 5 0 0 1-5 5h-5"/><path d="M18 20h22"/>',
    beer: '<path d="M24 8h12v8l4 8v26a4 4 0 0 1-4 4H24a4 4 0 0 1-4-4V24l4-8z"/><path d="M20 32h20"/>',
    cocktails: '<path d="M14 12h36L32 32z"/><path d="M32 32v18M24 54h16"/>',
    cider: '<path d="M32 18c-9-6-20 0-18 14 2 12 10 22 18 18 8 4 16-6 18-18 2-14-9-20-18-14z"/><path d="M32 18c0-5 2-9 6-11"/>',
    slushy: '<path d="M18 22h28l-4 32H22z"/><path d="M16 22c0-8 7-12 16-12s16 4 16 12"/><path d="M38 10l4-6"/>',
    spirit: '<path d="M18 22h28l-3 30H21z"/><path d="M20 34h24"/>',
    soft: '<rect x="20" y="10" width="24" height="44" rx="6"/><path d="M20 20h24M20 44h24"/>',
  };
  const glyph = (cat, sw = 3) => svg(GLYPH[cat] || GLYPH.wine, "0 0 64 64", sw);
  const TINTS = {
    red: ["#d94a64", "#7d1a33"], white: ["#f7d774", "#c99a2e"], "rosé": ["#f9a8b8", "#c2566e"], rose: ["#f9a8b8", "#c2566e"],
    sparkling: ["#efe3a3", "#b8a45a"], sweet: ["#ffc46b", "#d1802a"], fortified: ["#c0563a", "#6e2416"],
    draught: ["#ffc94a", "#c97a10"], beer: ["#ffc94a", "#c97a10"], spirit: ["#d6a05c", "#7a4a1e"],
    soft: ["#5eead4", "#0f766e"], wine: ["#d94a64", "#7d1a33"], cider: ["#c5e86c", "#4d7c0f"], slushy: ["#f9a8d4", "#2563eb"],
  };
  const COCKTAIL_TINTS = [["#e2562a", "#7a1c0b"], ["#fdba74", "#c2410c"], ["#99f6e4", "#0f766e"], ["#a16207", "#292524"],
    ["#fcd34d", "#92400e"], ["#f59e0b", "#7c2d12"], ["#c4b5fd", "#6d28d9"], ["#f9a8d4", "#9d174d"]];
  function tint(it) {
    if (it.kind === "cocktail") return COCKTAIL_TINTS[(it.id || 0) % COCKTAIL_TINTS.length];
    return TINTS[(it.colour || "").toLowerCase()] || TINTS[it.cat] || TINTS.wine;
  }
  const grad = (it, radial = true) => {
    const [a, b] = tint(it);
    return radial ? `radial-gradient(120% 90% at 30% 20%, ${a}, ${b})` : `linear-gradient(160deg, ${a}, ${b})`;
  };
  const html = (el, s) => { el.innerHTML = s; return el; };
  const cap = s => String(s || "").charAt(0).toUpperCase() + String(s || "").slice(1);
  const words = n => ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"][n] || String(n);
  const drinks = n => `${n} drink${n === 1 ? "" : "s"}`;
  const isNight = () => { const hr = new Date().getHours(); return hr >= 17 || hr < 4; };
  const when = () => (isNight() ? "tonight" : "today");
  function greeting() {
    const hr = new Date().getHours();
    return hr >= 4 && hr < 12 ? "Good morning" : hr >= 12 && hr < 17 ? "Good afternoon" : "Good evening";
  }
  const wide = () => !C.phone && window.matchMedia("(min-width: 900px)").matches;
  const myName = () => (C.phone ? (localStorage.getItem("stagger_name") || "") : "");

  /* ---------------------------------------------------------------- the menu as one list */

  function titleOf(it) {
    if (it.kind === "cocktail") return it.name;
    const n = it.name && it.name !== it.producer ? it.name : "";
    return [it.producer, n].filter(Boolean).join(" ") || "Unnamed";
  }
  function subOf(it) {
    if (it.kind === "cocktail") return it.description || "";
    if (it.kind === "tap" && it.cat === "slushy") return it.description || "Frozen, from the slushy machine";
    if (it.kind === "tap") return it.style || "On the PerfectDraft";
    if (it.cat === "wine") {
      if (it.open) return `Open · about ${words(it.glasses_left)} glass${it.glasses_left === 1 ? "" : "es"} left`;
      return [it.vintage, it.main_grape, it.region || it.style].filter(Boolean).join(" · ");
    }
    const own = optionsOf(it);
    if (own.length) return own.join(" or ").replace(/ or (?=.* or )/g, ", ");
    return [it.style, it.country].filter(Boolean).join(" · ");
  }
  function items() {
    const d = state.data, out = [];
    d.cocktails.forEach(c => out.push(Object.assign({}, c, { kind: "cocktail", cat: "cocktails", ref: c.id })));
    d.taps.forEach(t => out.push(Object.assign({}, t.item, { kind: "tap", cat: t.kind === "slushy" ? "slushy" : "draught", ref: t.id, tap: t })));
    ["wine", "beer", "cider", "spirit", "soft"].forEach(cat => (d[cat] || []).forEach(it => out.push(Object.assign({}, it, { kind: "item", cat, ref: it.id }))));
    out.forEach(it => { it.title = titleOf(it); it.key = it.kind + ":" + it.ref; });
    return out;
  }
  const openWines = () => (state.data.open_wines || []).map(id => state.items.find(i => i.kind === "item" && i.ref === id)).filter(Boolean);
  function matches(it, q) {
    const hay = [it.title, it.style, it.region, it.country, it.grapes, it.main_grape, it.blend, it.type_label, it.description, it.colour,
      it.alcohol_free ? "alcohol-free alcohol free 0.0 non-alcoholic" : "",
      it.tom ? "tom's picks toms picks tom gilbey class" + (it.tom === "bells" ? " with bells on" : "") : "",
      ...(it.ingredients || []).map(i => i.type)].join(" ").toLowerCase();
    return q.split(/\s+/).every(w => hay.includes(w));
  }

  /* ---------------------------------------------------------------- page */

  async function load() {
    state.data = await api("api/menu");
    state.items = items();
  }

  function render() {
    const root = state.root;
    root.innerHTML = "";
    document.querySelectorAll(".sg-dock").forEach(e => e.remove());
    const d = state.data;
    if (!d.bar_open && !state.till) { root.append(closedScreen()); return; }
    if (C.phone && !localStorage.getItem("stagger_name") && !localStorage.getItem("stagger_name_skip")) { root.append(welcome()); return; }

    const cats = CATS.filter(([k]) => state.items.some(i => i.cat === k));
    if (!state.cat || !cats.some(([k]) => k === state.cat)) state.cat = cats.length ? cats[0][0] : null;

    // Tablet mode (the kitchen tablet): the till sits under the tablet's own header, in the house design.
    if (state.till && document.documentElement.classList.contains("tab") && window.Cellar.tabletHeader) root.append(window.Cellar.tabletHeader("Take an order"));
    const bg = h("div", { class: "sg-bg" }, h("img", { src: "static/bar-blur.jpg", alt: "" }));
    const main = h("div", { class: "sg-main" });
    const page = h("div", { class: "sg" + (C.phone ? "" : " sg-wide") }, bg, sideBar(cats), main, orderPanel());
    root.append(page);

    // Header
    const name = myName();
    main.append(state.till
      ? h("div", { class: "sg-head" },
          h("button", { class: "sg-round g-glass till-back", "aria-label": "Back", onclick: () => { state.till = false; location.hash = "#/"; } }, "‹"),
          h("div", { class: "grow" }, h("div", { class: "sg-eyebrow" }, "Ordering for guests · everything, Private included" + (d.bar_open ? "" : " · bar closed")),
            h("h1", { class: "sg-title" }, "Take an order")))
      : h("div", { class: "sg-head" },
      h("div", { class: "grow" }, h("div", { class: "sg-eyebrow" }, greeting() + (name ? ", " + name : "")), h("h1", { class: "sg-title" }, BAR_NAME)),
      C.phone ? null : html(h("button", { class: "sg-round g-glass", "aria-label": "Order from your phone", onclick: phoneSheet }), I.phone),
      mineButton("sg-round g-glass")));

    // Search
    const input = h("input", { type: "search", placeholder: "Search drinks", value: state.q, autocomplete: "off", autocorrect: "off", spellcheck: "false", enterkeyhint: "search" });
    const clr = h("button", { class: "clr", "aria-label": "Clear search", style: state.q ? "" : "display:none" }, "✕");
    const search = h("label", { class: "sg-search g-glass" }, html(h("span", { style: "display:flex;width:18px;height:18px" }), I.search), input, clr);
    let t;
    input.addEventListener("input", () => {
      clr.style.display = input.value ? "" : "none";
      clearTimeout(t); t = setTimeout(() => { state.q = input.value.trim(); drawBody(); }, 140);
    });
    clr.addEventListener("click", e => { e.preventDefault(); input.value = ""; state.q = ""; clr.style.display = "none"; drawBody(); });
    main.append(search);

    const body = h("div", { style: "display:flex;flex-direction:column;gap:18px" });
    main.append(body);
    drawBody();
    renderOrder();

    function drawBody() {
      body.innerHTML = "";
      const q = state.q.toLowerCase();
      if (q) {
        const hits = state.items.filter(i => matches(i, q));
        if (!hits.length) { body.append(h("div", { class: "sg-empty" }, h("b", {}, "Nothing found"), `Nothing on the menu matches “${state.q}”.`)); return; }
        CATS.forEach(([k, l]) => {
          const these = hits.filter(i => i.cat === k);
          if (these.length) body.append(h("h2", { class: "sg-h2" }, l), h("div", { class: "sg-grid" }, these.map(card)));
        });
        return;
      }
      body.append(hero());
      const open = openWines();
      if (open.length) {
        body.append(h("h2", { class: "sg-h2" }, "Off the grape " + when()),
          h("div", { class: "sg-lede" }, "These bottles are already open, so they're poured fresh."),
          h("div", { class: "sg-row" }, open.map(openCard)));
      }
      if (!state.cat) { body.append(h("div", { class: "sg-empty" }, "The menu is being got ready.")); return; }
      const anyAF = state.items.some(i => i.alcohol_free), anyTom = state.items.some(i => i.tom);
      if (!anyTom) state.tom = false;
      body.append(h("div", { class: "sg-chips" },
        anyAF ? h("button", { class: "sg-chip" + (state.af ? " on" : ""), onclick: () => { state.af = !state.af; state.tom = false; drawBody(); } }, "Alcohol-free") : null,
        anyTom ? h("button", { class: "sg-chip" + (state.tom ? " on" : ""), onclick: () => { state.tom = !state.tom; state.af = false; drawBody(); } }, "★ Tom's Picks") : null,
        cats.map(([k, l]) => h("button", { class: "sg-chip" + (state.cat === k && !state.af && !state.tom ? " on" : ""),
        onclick: () => { state.cat = k; state.af = false; state.tom = false; state.wt = ""; drawBody(); } }, l))));
      if (state.af) {
        // Every alcohol-free drink, whatever it is, grouped as on the menu.
        const af = state.items.filter(i => i.alcohol_free);
        body.append(h("h2", { class: "sg-h2" }, "Alcohol-free"));
        CATS.forEach(([k, l]) => {
          const these = af.filter(i => i.cat === k);
          if (these.length) body.append(h("div", { class: "sg-sec" }, l), h("div", { class: "sg-grid" }, these.map(card)));
        });
        document.querySelectorAll(".sg-side .cat").forEach(b => b.classList.toggle("on", b.dataset.cat === "_af"));
        return;
      }
      if (state.tom) {
        // Wines Tom Gilbey rates Class or Class with Bells On. The menu never says what he thinks of the rest.
        body.append(h("h2", { class: "sg-h2" }, "Tom's Picks"), h("div", { class: "sg-lede" }, "Wines we have that Tom Gilbey rates."));
        [["bells", "Class with Bells On"], ["class", "Class"]].forEach(([k, l]) => {
          const his = state.items.filter(i => i.tom === k);
          if (his.length) body.append(h("div", { class: "sg-sec" }, l), h("div", { class: "sg-grid" }, his.map(card)));
        });
        document.querySelectorAll(".sg-side .cat").forEach(b => b.classList.toggle("on", b.dataset.cat === "_tom"));
        const open = document.querySelector(".sg-side .subcats"); if (open) open.classList.remove("show");
        return;
      }
      const label = (CATS.find(([k]) => k === state.cat) || [])[1];
      const these = state.items.filter(i => i.cat === state.cat);
      if (wide()) body.append(h("h2", { class: "sg-h2" }, label));
      if (state.cat === "cocktails" && these.some(i => i.special) && these.some(i => !i.special)) {
        body.append(h("div", { class: "sg-sec" }, "House specials"), h("div", { class: "sg-grid" }, these.filter(i => i.special).map(card)),
          h("div", { class: "sg-sec" }, "Classics"), h("div", { class: "sg-grid" }, these.filter(i => !i.special).map(card)));
      } else if (state.cat === "wine") {
        // A row of the wine types we have: All · Champagne · Sparkling · White · Rosé · Red …
        const types = wineTypes();
        if (state.wt && !types.some(([k]) => k === state.wt)) state.wt = "";
        if (types.length > 1) body.append(h("div", { class: "sg-wt" },
          h("button", { class: "sg-wt-b" + (!state.wt ? " on" : ""), onclick: () => pickWineType("") }, "All wine", h("span", { class: "n" }, these.length)),
          types.map(([k, l, n]) => h("button", { class: "sg-wt-b" + (state.wt === k ? " on" : ""), onclick: () => pickWineType(k) }, l, h("span", { class: "n" }, n)))));
        if (state.wt) {
          body.append(h("div", { class: "sg-grid" }, these.filter(i => i.wine_type === state.wt).map(card)));
        } else {
          // Champagne & fizz, White, Rosé, Red, Dessert & fortified: open bottles first in each.
          (d.wine_sections || [{ key: "", name: "" }]).forEach(sec => {
            const inSec = these.filter(i => !sec.key || (i.section || "red") === sec.key);
            if (inSec.length) body.append(h("div", { class: "sg-sec" }, sec.name), h("div", { class: "sg-grid" }, inSec.map(card)));
          });
        }
      } else {
        body.append(h("div", { class: "sg-grid" }, these.map(card)));
      }
      document.querySelectorAll(".sg-side .cat").forEach(b => b.classList.toggle("on", state.af ? b.dataset.cat === "_af" : b.dataset.cat === state.cat));
      const sub = document.querySelector(".sg-side .subcats");
      if (sub) {
        sub.classList.toggle("show", state.cat === "wine" && !state.af);
        sub.querySelectorAll(".subcat").forEach(b => b.classList.toggle("on", b.dataset.wt === state.wt));
      }
    }
    state.drawBody = drawBody;
  }

  function hero() {
    const tap = state.items.find(i => i.cat === "draught") || state.items.find(i => i.cat === "slushy");
    const box = h("div", { class: "sg-hero" }, h("img", { src: "static/bar.jpg", alt: "The bar at The Stagger Inn" }));
    if (tap) {
      const frozen = tap.cat === "slushy";
      const slushy = !frozen && state.items.find(i => i.cat === "slushy");
      box.append(h("div", { class: "txt" },
        h("div", { class: "grow" }, h("div", { class: "sg-kicker" }, (frozen ? "In the slushy machine " : "On draught ") + when()), h("h2", {}, tap.title),
          h("div", { class: "s" }, frozen ? (tap.description || "Frozen and ready") : (tap.style || tap.description || "Fresh from the PerfectDraft")),
          slushy ? h("button", { class: "s", style: "margin-top:6px;color:#ffd28a;font-weight:600", onclick: () => openItem(slushy) }, "Alternatively, try the " + slushy.title + " ›") : null),
        h("button", { class: "pour", onclick: () => openItem(tap) }, frozen ? "One please" : "Pour me one")));
    } else {
      box.append(h("div", { class: "txt" }, h("div", { class: "grow" }, h("div", { class: "sg-kicker" }, "Welcome"), h("h2", {}, "Pull up a stool"),
        h("div", { class: "s" }, "Have a look and order from here."))));
    }
    return box;
  }

  function specialCard(it) {
    const frozen = it.cat === "slushy";
    return h("button", { class: "sg-open sg-special g-card", onclick: () => openItem(it) },
      html(h("span", { class: "sg-tile big", style: `background:${grad(it)};color:#fff` }), glyph(frozen ? "slushy" : "cocktails", 3)),
      h("div", {}, h("div", { class: "k" + (frozen ? " frozen" : "") }, frozen ? "Frozen · slushy machine" : "House special"),
        h("div", { class: "t" }, it.title)),
      h("div", { class: "l" }, frozen ? (it.description || "Frozen and ready") : (it.description || "")));
  }

  function openCard(it) {
    const kind = { white: "White", red: "Red", "rosé": "Rosé", rose: "Rosé", sparkling: "Fizz" }[(it.colour || "").toLowerCase()] || "Wine";
    return h("button", { class: "sg-open g-card", onclick: () => openItem(it) },
      h("div", { class: "top" }, html(h("span", { class: "sg-tile", style: `background:${grad(it, false)};color:#fff` }), glyph("wine", 3.6)),
        h("span", { class: "sg-live" }, "Open")),
      h("div", {}, h("div", { class: "k" }, kind), h("div", { class: "t" }, it.title)),
      h("div", { class: "l" }, `About ${words(it.glasses_left)} glass${it.glasses_left === 1 ? "" : "es"} left`));
  }

  function picture(it, cls) {
    if (it.label_image) {
      const drink = it.kind === "cocktail" || it.cat === "slushy";   // a photo of the drink fills the card
      return h("div", { class: cls + (drink ? " cover" : " photo") }, h("img", { src: "api/labels/" + it.label_image, alt: "", loading: "lazy" }));
    }
    return html(h("div", { class: cls, style: `background:${grad(it)};color:#fff` }), glyph(it.cat === "draught" ? "draught" : it.cat, 2.6));
  }

  function card(it) {
    const pic = picture(it, "sg-pic");
    const tag = it.alcohol_free ? ["0.0%", true] : it.cat === "slushy" ? ["Frozen", true] : it.kind === "tap" ? ["On draught", true] : it.special ? ["House special"] : it.open ? ["Open", true] : null;
    if (it.tom) pic.append(h("span", { class: "sg-tag tom" + (it.tom === "bells" ? " bells" : "") }, it.tom === "bells" ? "★ Tom: Bells On" : "Tom: Class"));
    if (tag) pic.append(h("span", { class: "sg-tag" + (tag[1] ? " live" : "") }, tag[0]));
    const sub = subOf(it);
    return h("button", { class: "sg-card g-card", onclick: () => openItem(it) }, pic,
      h("div", { class: "b" }, h("div", { class: "t" }, it.title), sub ? h("div", { class: "s" + (it.open ? " open" : "") }, sub) : null));
  }

  /* ---------------------------------------------------------------- iPad: sidebar and order panel */

  // Wine types actually on the menu right now, in the usual order (no Orange tab if there's no orange wine).
  const WT_ORDER = ["champagne", "sparkling", "white", "rose", "orange", "red", "dessert", "fortified"];
  const WT_SHORT = { champagne: "Champagne", sparkling: "Sparkling", white: "White", rose: "Rosé", orange: "Orange", red: "Red", dessert: "Dessert", fortified: "Port & sherry" };
  function wineTypes() {
    const n = {};
    state.items.filter(i => i.cat === "wine" && i.wine_type).forEach(i => { n[i.wine_type] = (n[i.wine_type] || 0) + 1; });
    return WT_ORDER.filter(k => n[k]).map(k => [k, WT_SHORT[k], n[k]]);
  }
  function pickWineType(k) {
    state.cat = "wine"; state.af = false; state.tom = false; state.wt = k; state.q = "";
    const i = document.querySelector(".sg-search input"); if (i) i.value = "";
    state.drawBody();
    const top = document.querySelector(".sg-main, .sg-body"); if (top && top.scrollTo) top.scrollTo({ top: 0, behavior: "smooth" });
  }

  function sideBar(cats) {
    if (C.phone) return null;
    const till = state.till;
    const side = h("nav", { class: "sg-side g-sheet" },
      till ? h("button", { class: "phone g-card till-home", onclick: () => { state.till = false; location.hash = "#/"; } }, "‹  Back to the kitchen app") : null,
      h("div", { class: "eb" }, till ? "Ordering for guests" : greeting()), h("div", { class: "ttl" }, till ? "Take an order" : BAR_NAME),
      till ? h("div", { class: "eb", style: "margin:-4px 0 10px;text-transform:none;letter-spacing:0" }, "Everything, Private included" + (state.data && !state.data.bar_open ? " · bar closed" : "")) : null,
      state.items.some(i => i.alcohol_free) ? h("button", { class: "cat" + (state.af ? " on" : ""), "data-cat": "_af",
        onclick: () => { state.af = true; state.tom = false; state.q = ""; const i = document.querySelector(".sg-search input"); if (i) i.value = ""; state.drawBody(); } }, "Alcohol-free") : null,
      state.items.some(i => i.tom) ? h("button", { class: "cat" + (state.tom ? " on" : ""), "data-cat": "_tom",
        onclick: () => { state.tom = true; state.af = false; state.q = ""; const i = document.querySelector(".sg-search input"); if (i) i.value = ""; state.drawBody(); } }, "★ Tom's Picks") : null,
      cats.map(([k, l]) => [h("button", { class: "cat" + (state.cat === k && !state.af && !state.tom ? " on" : ""), "data-cat": k,
        onclick: () => { state.cat = k; state.af = false; state.tom = false; state.wt = ""; state.q = ""; const i = document.querySelector(".sg-search input"); if (i) i.value = ""; state.drawBody(); } }, l),
        // Wine types sit underneath Wine, and show while Wine is open.
        k === "wine" && wineTypes().length > 1 ? h("div", { class: "subcats" }, wineTypes().map(([t, tl, n]) =>
          h("button", { class: "subcat", "data-wt": t, onclick: () => pickWineType(state.wt === t ? "" : t) }, tl, h("span", { class: "n" }, n)))) : null]),
      h("div", { class: "grow" }),
      till ? null : mineButton("mine g-card", true),
      till ? null : h("button", { class: "phone g-card", onclick: phoneSheet },
        h("img", { src: "api/qr/wifi.svg", alt: "" }),
        h("span", { class: "x" }, h("b", {}, "Order from your phone"), h("br"), "Scan to join the Wi-Fi and open the menu")));
    return side;
  }

  function orderPanel() {
    if (C.phone) return null;
    return h("aside", { class: "sg-panel g-sheet", id: "sg-panel" });
  }

  /* ---------------------------------------------------------------- sheets */

  function sheet(build, opts = {}) {
    document.querySelectorAll(".sg-sheet-bg").forEach(e => e.remove());
    const bg = h("div", { class: "sg-sheet-bg" });
    const sh = h("div", { class: "sg-sheet g-sheet", role: "dialog", "aria-modal": "true" });
    const close = () => { bg.remove(); if (opts.onClose) opts.onClose(); };
    bg.addEventListener("click", e => { if (e.target === bg) close(); });
    sh.append(h("span", { class: "sg-grab" }), html(h("button", { class: "sg-x g-glass", "aria-label": "Close", onclick: close }), I.x));
    build(sh, close);
    bg.append(sh);
    document.body.append(bg);
    return { bg, close };
  }

  const optionsOf = it => String(it.options || "").split(",").map(x => x.trim()).filter(Boolean);
  function serveGroups(it) {
    if (it.cat === "slushy") return [];
    const own = it.kind === "item" ? optionsOf(it) : [];
    if (own.length) return [{ key: "serve", label: own.length > 3 ? "Which one?" : "", list: own.length > 3, opts: own.map(o => [o, o]) }];
    if (it.kind === "tap") return [{ key: "serve", opts: [["pint", "Pint"], ["half", "Half pint"]] }];
    if (it.cat === "wine") return [{ key: "serve", opts: (it.pours && it.pours.length ? it.pours : [["glass", "A glass"], ["bottle", "The bottle"]]).map(p => [p[0], p[1]]) }];
    if (it.cat === "spirit") {
      const how = [["neat", "Neat", ""], ["ice", "Over ice", ""]].concat(state.data.mixers.map(m => ["mixer:" + m.id, "With " + m.name, m.brand]));
      return [{ key: "measure", label: "Measure", opts: [["single", "Single"], ["double", "Double"]] },
              { key: "how", label: "How would you like it?", list: true, opts: how }];
    }
    return [];
  }

  function chooser(g, choices, onChange) {
    const el = h("div", { class: g.list ? "sg-list g-card" : "sg-seg" });
    const draw = () => {
      el.innerHTML = "";
      g.opts.forEach(([v, l, s]) => el.append(g.list
        ? h("button", { class: "sg-li pick" + (choices[g.key] === v ? " on" : ""), onclick: () => { choices[g.key] = v; draw(); onChange && onChange(); } },
            h("span", { class: "grow" }, l, s ? h("div", { class: "sv" }, s) : null), h("span", { class: "tick" }))
        : h("button", { class: choices[g.key] === v ? "on" : "", onclick: () => { choices[g.key] = v; draw(); onChange && onChange(); } }, l)));
    };
    draw();
    return el;
  }

  function openItem(it) {
    sheet((sh, close) => {
      const choices = {};
      const groups = serveGroups(it);
      groups.forEach(g => { choices[g.key] = g.opts[0][0]; });
      let qty = 1;
      const pic = picture(it, "pic");
      if (it.cat === "slushy") pic.append(h("span", { class: "sg-tag live" }, "Frozen"));
      else if (it.kind === "tap") pic.append(h("span", { class: "sg-tag live" }, "On draught"));
      else if (it.special) pic.append(h("span", { class: "sg-tag" }, "House special"));
      const nudge = h("div");
      const drawNudge = () => {
        nudge.innerHTML = "";
        if (it.cat !== "wine") return;
        if (it.open) {
          nudge.append(h("span", { class: "sg-okpill" }, h("span", { class: "sg-live" }, ""),
            `Open now · about ${words(it.glasses_left)} glass${it.glasses_left === 1 ? "" : "es"} left`));
          return;
        }
        const open = openWines();
        if (choices.serve && choices.serve !== "bottle" && open.length) {
          nudge.append(h("div", { class: "sg-nudge g-card" },
            h("div", { class: "h" }, "This one opens a new bottle"),
            h("div", { class: "p" }, "Happy to open it. Or try one that's already open:"),
            h("div", { class: "opts" }, open.slice(0, 4).map(w => h("button", { onclick: () => openItem(w) },
              h("span", { class: "dot", style: `background:${grad(w, false)}` }), w.title)))));
        }
      };
      drawNudge();
      const meta = [];
      const isWine = it.kind === "item" && it.cat === "wine";
      if (it.grapes && !isWine) meta.push(it.grapes);
      if (it.abv) meta.push(it.alcohol_free ? "Alcohol-free · " + it.abv : it.abv);
      else if (it.alcohol_free) meta.push("Alcohol-free");
      if (isWine && !it.window_text && it.ready === false && it.drink_from) meta.push(`Best from ${it.drink_from}`);
      // A wine's card: what it is, how it tastes, what it goes with, where it's from, and whether it's at its best.
      let wineBits = null;
      if (isWine) {
        const grapes = it.blend || it.main_grape || it.grapes || "";
        const kind = [it.type_label, grapes, [it.region, it.country].filter(Boolean).join(", ")].filter(Boolean).join(" · ");
        let prof = null;
        try { prof = it.profile ? JSON.parse(it.profile) : null; } catch (_) { prof = null; }
        const scales = prof ? [["Body", prof.body, "Light", "Full"], ["Sweetness", prof.sweetness, "Dry", "Sweet"], ["Acidity", prof.acidity, "Soft", "Crisp"],
          ["Tannin", prof.tannin, "Silky", "Grippy"], ["Bubbles", prof.bubbles, "Gentle", "Lively"]].filter(x => x[1] > 0) : [];
        wineBits = {
          kind: kind ? h("div", { class: "sg-meta", style: "margin-top:6px" }, kind) : null,
          window: it.window_text ? h("span", { class: "sg-win " + (it.window || "") }, it.window_text) : null,
          acclaim: (it.acclaim || []).length ? h("div", { class: "sg-acc" }, it.acclaim.slice(0, 2).map(a => h("span", {}, String(a).replace(/\s*\(.*?\)\s*/g, " ").trim()))) : null,
          profile: scales.length ? [h("div", { class: "sg-label" }, "How it tastes"), h("div", { class: "sg-prof g-card" }, scales.map(([l, v, lo, hi]) =>
            h("div", { class: "r" }, h("span", { class: "k" }, l), h("span", { class: "lo" }, lo),
              h("span", { class: "dots" }, [1, 2, 3, 4, 5].map(n => h("i", { class: n <= v ? "on" : "" }))), h("span", { class: "hi" }, hi))))] : null,
          about: it.about ? [h("div", { class: "sg-label" }, "About this wine"), h("div", { class: "sg-p", style: "font-size:15px" }, it.about)] : null,
        };
      }
      const qb = h("b", {}, "1");
      const add = h("button", { class: "sg-cta g-amber" }, "Add to order");
      const setQty = n => { qty = Math.max(1, Math.min(12, n)); qb.textContent = qty; add.textContent = qty === 1 ? "Add to order" : `Add ${words(qty)} to order`; };
      add.addEventListener("click", () => { addToBasket(it, choices, qty); close(); });
      const notes = it.kind === "cocktail" ? it.description : (it.tasting_notes || it.description);
      const ings = (it.ingredients || []).filter(i => !["ice", "water"].includes(String(i.type).toLowerCase()));
      sh.append(h("div", { class: "scroll" }, pic,
        h("div", { class: "in" },
          h("div", {}, h("h2", { class: "sg-big" }, it.title + (isWine && it.vintage && !it.title.includes(it.vintage) ? " " + it.vintage : "")),
            isWine ? wineBits.kind : it.kind !== "cocktail" && it.cat !== "slushy" && subOf(it) && !it.open ? h("div", { class: "sg-meta", style: "margin-top:6px" }, subOf(it)) : null),
          isWine && (wineBits.window || wineBits.acclaim) ? h("div", { class: "row", style: "gap:8px;flex-wrap:wrap;display:flex" }, wineBits.window, wineBits.acclaim) : null,
          nudge,
          notes ? h("div", { class: "sg-p" }, notes) : null,
          isWine ? wineBits.profile : null,
          ings.length ? [h("div", { class: "sg-label" }, "What's in it"),
            h("div", { class: "sg-list g-card" }, ings.map(i => h("div", { class: "sg-li" }, h("span", { class: "grow" }, cap(i.type)),
              h("span", { class: "v" }, i.ml ? `${i.ml} ml` : (i.amount || "")))))] : null,
          it.garnish ? h("div", { class: "sg-meta" }, "Garnish: " + it.garnish) : null,
          it.food_pairing ? h("div", { class: "sg-meta" }, "Lovely with " + it.food_pairing.charAt(0).toLowerCase() + it.food_pairing.slice(1)) : null,
          isWine ? wineBits.about : null,
          meta.length ? h("div", { class: "sg-meta" }, meta.join(" · ")) : null,
          groups.map(g => [g.label ? h("div", { class: "sg-label" }, g.label) : null, chooser(g, choices, drawNudge)]))),
        h("div", { class: "sg-foot" },
          h("div", { class: "sg-step g-glass" },
            h("button", { "aria-label": "One fewer", onclick: () => setQty(qty - 1) }, "−"), qb,
            h("button", { "aria-label": "One more", onclick: () => setQty(qty + 1) }, "+")),
          add));
    });
  }

  /* ---------------------------------------------------------------- the order */

  function addToBasket(it, choices, qty) {
    let serve = "", mixer_id = null, sv = "";
    if (it.cat === "slushy") { serve = "glass"; sv = "A glass"; }
    else if (it.kind === "item" && optionsOf(it).length) { serve = choices.serve; sv = choices.serve; }
    else if (it.kind === "tap") { serve = choices.serve; sv = choices.serve === "half" ? "Half pint" : "Pint"; }
    else if (it.cat === "wine") { serve = choices.serve; sv = ((it.pours || []).find(p => p[0] === choices.serve) || [0, choices.serve === "bottle" ? "The bottle" : "A glass"])[1]; }
    else if (it.cat === "spirit") {
      const how = choices.how || "neat";
      serve = choices.measure + (how === "ice" ? " · ice" : how === "neat" ? " · neat" : "");
      if (how.startsWith("mixer:")) { mixer_id = +how.slice(6); const m = state.data.mixers.find(x => x.id === mixer_id); serve += " · with " + (m ? m.name : "mixer"); }
      sv = cap(serve.replace(/ · /g, ", "));
    } else if (it.kind === "cocktail") sv = it.special ? "House special" : "Cocktail";
    const same = state.basket.find(l => l.kind === it.kind && l.ref_id === it.ref && l.serve === serve && l.mixer_id === mixer_id);
    if (same) same.qty = Math.min(12, same.qty + qty);
    else state.basket.push({ kind: it.kind === "cocktail" ? "cocktail" : it.kind, ref_id: it.ref, qty, serve, mixer_id, label: it.title, sv, it });
    renderOrder();
  }
  const count = () => state.basket.reduce((a, l) => a + l.qty, 0);

  function renderOrder() {
    document.querySelectorAll(".sg-dock").forEach(e => e.remove());
    const panel = document.getElementById("sg-panel");
    if (panel && wide()) { drawOrderInto(panel, true); return; }
    if (!state.basket.length) return;
    const n = count();
    document.body.append(h("div", { class: "sg-dock g-glass" },
      h("div", { class: "grow" }, h("div", { class: "t" }, "Your order"), h("div", { class: "s" }, drinks(n))),
      h("button", { class: "go g-amber", onclick: review }, "Review")));
  }

  function lineRow(l, onChange) {
    const tile = l.it && l.it.label_image ? h("span", { class: "sg-tile" }, h("img", { src: "api/labels/" + l.it.label_image, alt: "" }))
      : html(h("span", { class: "sg-tile", style: `background:${l.it ? grad(l.it) : "#7a1c0b"};color:#fff` }), glyph(l.it ? l.it.cat : "wine", 3.4));
    return h("div", { class: "sg-li" }, tile,
      h("div", { class: "grow" }, h("div", { class: "nm" }, l.label), l.sv ? h("div", { class: "sv" }, l.sv) : null),
      h("div", { class: "sg-step sm g-glass" },
        h("button", { "aria-label": "One fewer", onclick: () => { l.qty -= 1; if (l.qty <= 0) state.basket.splice(state.basket.indexOf(l), 1); onChange(); } }, "−"),
        h("b", {}, String(l.qty)),
        h("button", { "aria-label": "One more", onclick: () => { l.qty = Math.min(12, l.qty + 1); onChange(); } }, "+")));
  }

  // The order: the review sheet on a phone, the always-there panel on the iPad.
  function drawOrderInto(box, inPanel, close) {
    box.innerHTML = "";
    const redraw = () => { renderOrder(); if (!inPanel) { if (!state.basket.length) close(); else drawOrderInto(box, false, close); } };
    const recent = JSON.parse(localStorage.getItem("cellar_guest_names") || "[]");
    const phoneName = myName();
    const nameIn = h("input", { placeholder: state.till ? "Who's it for?" : "Your name", value: inPanel ? (box.dataset.name || "") : (phoneName || sessionStorage.getItem("cellar_guest") || ""),
      autocomplete: "off", autocapitalize: "words", enterkeyhint: "done", "aria-label": "Your name" });
    nameIn.addEventListener("input", () => { box.dataset.name = nameIn.value; });
    const noteIn = h("input", { placeholder: "Less ice, no garnish…", value: state.note, "aria-label": "Note for the bar" });
    noteIn.addEventListener("input", () => { state.note = noteIn.value; });
    const n = count();
    const send = h("button", { class: "sg-cta g-amber", style: "flex:none;width:100%", disabled: !n }, n ? `Send ${drinks(n)} to the bar` : (state.till ? "Tap drinks to add them" : "Choose a drink"));
    send.addEventListener("click", async () => {
      const who = nameIn.value.trim();
      if (!who) { nameIn.focus(); toast(state.till ? "Add who it's for" : "Add your name so we know who it's for", true); return; }
      send.disabled = true; send.textContent = "Sending…";
      try {
        const o = await api("api/orders", { method: "POST", body: { guest: who, note: state.note.trim(),
          lines: state.basket.map(({ kind, ref_id, qty, serve, mixer_id }) => ({ kind, ref_id, qty, serve, mixer_id })) } });
        if (C.phone && !phoneName) saveName(who);
        sessionStorage.setItem("cellar_guest", who);
        localStorage.setItem("cellar_guest_names", JSON.stringify([who, ...recent.filter(r => r !== who)].slice(0, 6)));
        state.basket = []; state.note = ""; box.dataset.name = "";
        if (close) close();
        renderOrder();
        if (state.till) { toast(`Sent to the bar for ${who}`); return; }
        await refreshMine();
        track(o.id, o);
      } catch (e) { toast(e.message, true); send.disabled = false; send.textContent = `Send ${drinks(count())} to the bar`; }
    });

    const scroll = h("div", { class: inPanel ? "scroll" : "" });
    if (inPanel) box.append(h("div", { class: "hd" }, "Your order"));
    if (!state.basket.length) {
      scroll.append(h("div", { class: "none" }, "Tap a drink to add it here."));
    } else {
      scroll.append(h("div", { class: "sg-list g-card" }, state.basket.map(l => lineRow(l, redraw)),
        inPanel ? null : h("button", { class: "sg-li sg-link", onclick: close }, html(h("span", { style: "display:flex;width:18px;height:18px" }), I.plus), "Add something else")));
    }
    if (C.phone && phoneName) {
      const row = h("div", { class: "sg-li" }, h("span", { class: "sg-avatar" }, phoneName.charAt(0).toUpperCase()),
        h("div", { class: "grow" }, h("div", { class: "sv", style: "margin:0" }, "Ordering as"), h("div", { class: "nm", style: "font-size:17px" }, phoneName)),
        h("button", { class: "sg-link", onclick: () => { row.replaceWith(h("div", { class: "sg-li" }, nameIn)); nameIn.focus(); } }, "Change"));
      scroll.append(h("div", { class: "sg-list g-card" }, row,
        h("div", { class: "sg-li", style: "flex-direction:column;align-items:stretch;gap:2px" }, h("div", { class: "sv", style: "margin:0" }, "Note for the bar"), noteIn)));
    } else {
      scroll.append(h("label", { class: "sg-field col g-card" }, h("span", { class: "k" }, "Name"), nameIn));
      if (!C.phone && recent.length) scroll.append(h("div", { class: "sg-recent" }, recent.map(r => h("button", { onclick: () => { nameIn.value = r; box.dataset.name = r; } }, r))));
      scroll.append(h("label", { class: "sg-field col g-card" }, h("span", { class: "k" }, "Note for the bar"), noteIn));
    }
    if (!inPanel && !state.till) scroll.append(h("div", { class: "sg-meta", style: "text-align:center;line-height:1.4" }, "We'll bring it over when it's ready.", h("br"), "You can watch it being made here."));
    box.append(scroll, send);
  }

  function review() {
    sheet((sh, close) => {
      const box = h("div", { class: "in top", style: "flex:1;min-height:0;overflow-y:auto" });
      sh.append(h("div", { style: "position:absolute;top:26px;left:0;right:0;text-align:center;font-size:17px;font-weight:600" }, "Your order"), box);
      drawOrderInto(box, false, close);
    });
  }

  /* ---------------------------------------------------------------- tracking */

  // Received → Made → Served. "Made" ticks when the bar has made every drink in the order (a bigger order shows
  // how many are made so far); "Served" ticks when they've been brought over.
  const STEP_TEXT = {
    new: ["Received", "Your order is in. The bar will start on it shortly."],
    making: ["Being made", "Your drinks are being made right now."],
    ready: ["Made", "All made. It's on its way over to you."],
    done: ["Served", "Enjoy! Cheers from The Stagger Inn."],
    cancelled: ["Not this time", "Sorry, the bar couldn't make this one. Have a word at the bar."],
  };
  function steps(o) {
    const status = typeof o === "string" ? o : o.status;
    const at = { new: 1, making: 1, ready: 2, done: 3 }[status] ?? 1;
    const lines = (o && o.lines) || [];
    const made = lines.filter(l => l.made).length;
    const madeLabel = status === "making" && lines.length > 1 ? `Made ${made}/${lines.length}` : "Made";
    const el = h("div", { class: "sg-steps" + (at === 3 ? " ready" : "") });
    ["Received", madeLabel, "Served"].forEach((l, i) => el.append(h("div", { class: "sg-stp" + (i < at ? " done" : i === at ? " on" : "") },
      html(h("span", { class: "c" }), I.check), l)));
    return el;
  }
  function trackCard(o) {
    const [big, p] = STEP_TEXT[o.status] || STEP_TEXT.new;
    return h("div", { class: "sg-track g-sheet" },
      h("div", { class: "sg-label", style: "margin:0" }, o.guest ? `${o.guest}'s order` : "Your order"),
      h("div", { class: "big" }, big), h("div", { class: "p" }, p),
      o.status === "cancelled" ? null : steps(o),
      h("div", { class: "sg-list g-card", style: "margin-top:4px" }, o.lines.map(l => h("div", { class: "sg-li" },
        h("span", { class: "grow" }, `${l.qty} × ${l.name}`), l.serve ? h("span", { class: "v" }, l.kind === "tap" && l.serve === "glass" ? "Frozen" : cap(l.serve.split(" · ")[0])) : null))));
  }
  function track(id, fallback) {
    state.tracking = id;
    sheet((sh, close) => {
      const box = h("div", { class: "in top", id: "sg-track", style: "overflow-y:auto" });
      sh.append(h("div", { style: "position:absolute;top:26px;left:0;right:0;text-align:center;font-size:17px;font-weight:600" }, "Order #" + id), box);
      drawTrack(box, fallback);
      box.append();
      sh.dataset.close = "1";
      state.closeTrack = close;
    }, { onClose: () => { state.tracking = null; } });
  }
  function drawTrack(box, fallback) {
    const o = state.mine.find(x => x.id === state.tracking) || fallback;
    if (!o) return;
    box.innerHTML = "";
    box.append(trackCard(o),
      h("button", { class: "sg-ghost g-glass", onclick: () => state.closeTrack && state.closeTrack() }, "Order something else"));
    const standalone = window.navigator.standalone || window.matchMedia("(display-mode: standalone)").matches;
    if (C.phone && !standalone && /iPhone|iPad/.test(navigator.userAgent)) {
      box.append(h("div", { class: "sg-li g-card", style: "border-radius:22px;padding:14px 16px" },
        html(h("span", { class: "sg-tile", style: "width:44px;height:44px;border-radius:12px;background:var(--amber);color:var(--on-amber)" }), I.share),
        h("div", { class: "grow" }, h("div", { class: "nm" }, "Keep the menu handy"), h("div", { class: "sv" }, "Tap Share, then Add to Home Screen."))));
    }
  }

  let mineBtns = [];
  function mineButton(cls, labelled) {
    const b = h("button", { class: cls, style: "display:none", "aria-label": "Your orders", onclick: showMine });
    b.dataset.labelled = labelled ? "1" : "";
    mineBtns.push(b);
    drawMineButton(b);
    return b;
  }
  function drawMineButton(b) {
    const active = state.mine.filter(o => ["new", "making", "ready"].includes(o.status));
    b.style.display = active.length ? "" : "none";
    const ready = active.filter(o => o.status === "ready").length;
    b.innerHTML = "";
    if (b.dataset.labelled) {
      b.append(h("span", { class: "sg-live", style: ready ? "" : "color:var(--amber)" }, ""), ready ? `${ready} ready` : `${active.length} on the way`);
    } else {
      b.innerHTML = I.receipt;
      b.append(h("span", { class: "n" + (ready ? " ready" : "") }, String(active.length)));
    }
  }
  async function refreshMine() {
    try { state.mine = (await api("api/orders/mine")).orders; } catch (_) { state.mine = []; }
    mineBtns = mineBtns.filter(b => b.isConnected);
    mineBtns.forEach(drawMineButton);
    const tb = document.getElementById("sg-track");
    if (tb && state.tracking) drawTrack(tb);
    const ml = document.getElementById("sg-mine");
    if (ml) drawMineList(ml);
    clearTimeout(state.poll);
    if (state.mine.some(o => ["new", "making", "ready"].includes(o.status))) state.poll = setTimeout(refreshMine, 6000);
  }
  function drawMineList(box) {
    box.innerHTML = "";
    const active = state.mine.filter(o => ["new", "making", "ready"].includes(o.status));
    if (!active.length) { box.append(h("div", { class: "sg-empty" }, "Nothing on its way right now.")); return; }
    active.forEach(o => box.append(trackCard(o)));
  }
  function showMine() {
    const active = state.mine.filter(o => ["new", "making", "ready"].includes(o.status));
    if (active.length === 1) { track(active[0].id); return; }
    sheet(sh => {
      const box = h("div", { class: "in top", id: "sg-mine", style: "overflow-y:auto" });
      sh.append(h("div", { style: "position:absolute;top:26px;left:0;right:0;text-align:center;font-size:17px;font-weight:600" }, "Your orders"), box);
      drawMineList(box);
    });
  }

  /* ---------------------------------------------------------------- welcome, closed, phone QR */

  function saveName(n) {
    localStorage.setItem("stagger_name", n);
    localStorage.removeItem("stagger_name_skip");
    if (C.phone && C.key) api("api/phone/name", { method: "POST", body: { name: n } }).catch(() => {});
  }
  window.Cellar.stagger = { saveName };

  function welcome() {
    const input = h("input", { placeholder: "Your first name", autocomplete: "given-name", autocapitalize: "words", enterkeyhint: "go", maxlength: "30", "aria-label": "Your first name" });
    const go = () => {
      const n = input.value.trim().split(/\s+/)[0] || "";
      if (!n) { input.focus(); return; }
      saveName(cap(n));
      render();
    };
    input.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
    return h("div", { class: "sg" }, h("div", { class: "sg-full" }, h("img", { src: "static/bar.jpg", alt: "The bar at The Stagger Inn" }),
      h("div", { class: "sg-card-float g-sheet" },
        h("div", { class: "sg-eyebrow" }, "Welcome to"),
        h("h1", { class: "sg-big", style: "margin-top:-8px" }, BAR_NAME),
        h("div", { class: "sg-p" }, "What should we call you? It's how the bar knows whose drinks are whose."),
        h("label", { class: "sg-field g-card" }, input),
        h("button", { class: "sg-cta g-amber", onclick: go }, "Continue"),
        h("button", { class: "skip", onclick: () => { localStorage.setItem("stagger_name_skip", "1"); render(); } }, "Skip for now"))));
  }

  function closedScreen() {
    return h("div", { class: "sg" }, h("div", { class: "sg-full dim" }, h("img", { src: "static/bar.jpg", alt: "The bar at The Stagger Inn, lights low" }),
      h("div", { class: "sg-card-float g-sheet" },
        html(h("span", { class: "moon g-glass", style: "display:flex;align-items:center;justify-content:center;color:#ffd28a" }),
          I.moon.replace("<svg ", '<svg width="26" height="26" ')),
        h("div", { class: "sg-eyebrow" }, BAR_NAME),
        h("h1", { class: "sg-big" }, "The bar's closed", h("br"), "for now"),
        h("div", { class: "sg-p" }, "Come back when the lights are on.", h("br"), "The menu opens here as soon as it does."))));
  }

  function phoneSheet() {
    sheet(sh => {
      const ssid = h("div", { class: "n" }, "Stagger Inn"), menuName = h("div", { class: "n" }, "Then order from there");
      sh.append(h("div", { class: "in top" },
        h("h2", { class: "sg-big", style: "text-align:center" }, "Order from your phone"),
        h("div", { class: "sg-p", style: "text-align:center;margin-top:-8px" }, "Point your phone's camera at each code."),
        h("div", { class: "sg-qr" },
          h("div", {}, h("div", { class: "k" }, "1 · Join the Wi-Fi"), h("img", { src: "api/qr/wifi.svg", alt: "Wi-Fi code" }), ssid),
          h("div", {}, h("div", { class: "k" }, "2 · Open the menu"), h("img", { src: "api/qr/menu.svg", alt: "Menu code" }), menuName))));
      api("api/guest-wifi").then(i => { ssid.textContent = i.ssid; if (i.menu_name) menuName.textContent = "or type " + i.menu_name; }).catch(() => {});
    });
  }

  /* ---------------------------------------------------------------- entry points */

  window.Cellar.renderMenu = async function () {
    state.root = document.getElementById("app");
    try { await load(); } catch (e) {
      state.root.innerHTML = "";
      state.root.append(h("div", { class: "sg" }, h("div", { class: "sg-full dim" }, h("img", { src: "static/bar.jpg", alt: "" }),
        h("div", { class: "sg-card-float g-sheet" }, h("div", { class: "sg-eyebrow" }, BAR_NAME), h("h1", { class: "sg-big" }, "Back shortly"),
          h("div", { class: "sg-p" }, "The menu is being refreshed.")))));
      return;
    }
    // Drop basket lines for drinks that have come off the menu.
    state.basket = state.basket.filter(l => state.items.some(i => i.kind === l.kind && i.ref === l.ref_id));
    render();
    refreshMine();
  };
  // The till on the kitchen screen: the guest menu with everything on it, Private included, for orders
  // given out loud. It sends to the bar's queue like any other order.
  window.Cellar.renderTill = async function (rootEl) {
    state.till = true;
    state.root = rootEl;
    try { await load(); } catch (e) { toast(e.message, true); return; }
    state.basket = state.basket.filter(l => state.items.some(i => i.kind === l.kind && i.ref === l.ref_id));
    render();
  };
  window.Cellar.leaveTill = () => { state.till = false; };
  window.Cellar.menuEvent = async function (msg) {
    if (msg.type === "order-status") {
      await refreshMine();
      if (msg.status === "ready") toast("Your drinks are ready");
    }
    if (msg.type === "menu") {
      if (document.querySelector(".sg-sheet-bg")) { try { await load(); } catch (_) { /* keep */ } return; }   // don't yank the page mid-choice
      try { await load(); render(); } catch (_) { /* keep what's shown */ }
    }
  };
  let lastWide = null;
  window.addEventListener("resize", () => {
    if (!state.data || !document.querySelector(".sg")) return;
    const w = wide();
    if (w !== lastWide) { lastWide = w; render(); }
  });
})();
