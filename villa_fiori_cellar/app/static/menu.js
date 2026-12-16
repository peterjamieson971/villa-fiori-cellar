/* The Stagger Inn — guest menu for the bar iPad: Apple-style large title, search, segmented tabs,
   picture cards, form sheets, a basket and live order status. */
"use strict";
(function () {
  const { h, api, toast } = window.Cellar;

  const BAR_NAME = "The Stagger Inn";
  const TABS = [
    ["cocktails", "Cocktails"], ["wine", "Wine"], ["beer", "Beer"], ["spirit", "Spirits"], ["soft", "Soft Drinks"],
  ];
  const state = { data: null, tab: null, filter: "", q: "", basket: [], root: null };

  /* ---------------------------------------------------------------- pictures */

  const ICONS = {
    wine: '<path d="M22 6h20l-1 14c-1 8-6 12-9 12s-8-4-9-12z"/><path d="M32 32v18M24 54h16"/>',
    beer: '<path d="M18 14h22v34a4 4 0 0 1-4 4H22a4 4 0 0 1-4-4z"/><path d="M40 22h5a5 5 0 0 1 5 5v8a5 5 0 0 1-5 5h-5"/><path d="M18 20h22"/>',
    cocktails: '<path d="M14 12h36L32 32z"/><path d="M32 32v18M24 54h16"/><path d="M42 6l-8 10"/>',
    spirit: '<path d="M18 22h28l-3 30H21z"/><path d="M20 34h24"/><rect x="25" y="38" width="9" height="9" rx="2"/>',
    soft: '<rect x="20" y="10" width="24" height="44" rx="6"/><path d="M20 20h24M20 44h24"/>',
  };
  const TINTS = {
    red: ["#e0475b", "#8e1b35"], white: ["#f7d774", "#d9a23a"], "rosé": ["#ffb0b8", "#ef6f87"],
    sparkling: ["#f3e7a9", "#c9b56a"], sweet: ["#ffc46b", "#e08a2c"], fortified: ["#c0563a", "#6e2416"],
    beer: ["#ffc94a", "#e38b12"], cocktails: ["#c86dd7", "#6a3093"], spirit: ["#d6a05c", "#8a5523"],
    soft: ["#5ee7df", "#21a3c4"], wine: ["#d94a64", "#7d1a33"],
  };
  function placeholder(kind, colour) {
    const [a, b] = TINTS[(colour || "").toLowerCase()] || TINTS[kind] || TINTS.wine;
    const el = h("div", { class: "gm-ph", style: `background: linear-gradient(160deg, ${a}, ${b})` });
    el.innerHTML = `<svg viewBox="0 0 64 64" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">${ICONS[kind] || ICONS.wine}</svg>`;
    return el;
  }
  function picture(it, kind, badges) {
    const pic = h("div", { class: "gm-pic" + (it.label_image ? " contain" : "") },
      it.label_image ? h("img", { src: "api/labels/" + it.label_image, alt: "", loading: "lazy" }) : placeholder(kind, it.colour));
    if (badges && badges.length) pic.append(h("div", { class: "gm-badges" }, badges));
    return pic;
  }
  const badge = (t, live) => h("span", { class: "gm-badge" + (live ? " live" : "") }, t);

  /* ---------------------------------------------------------------- data shaping */

  function title(it) {
    if (it.kind === "cocktail") return it.name;
    const n = it.name && it.name !== it.producer ? it.name : "";
    return [it.producer, n].filter(Boolean).join(" ") || "Unnamed";
  }
  function subtitle(it) {
    if (it.kind === "cocktail") return it.glass ? `Served in a ${it.glass.toLowerCase()} glass` : "";
    const bits = [];
    if (it.vintage) bits.push(it.vintage);
    if (it.style && it.category !== "wine") bits.push(it.style);
    if (it.category === "wine") bits.push(it.region || it.style || "");
    if (it.country && it.category !== "wine") bits.push(it.country);
    return bits.filter(Boolean).join(" · ");
  }

  function allItems() {
    const d = state.data;
    const out = [];
    d.cocktails.forEach(c => out.push(Object.assign({ kind: "cocktail", tab: "cocktails" }, c)));
    d.taps.forEach(t => out.push(Object.assign({ kind: "tap", tab: "beer", tapId: t.id, onTap: true }, t.item)));
    ["wine", "beer", "spirit", "soft"].forEach(cat =>
      d[cat].forEach(it => out.push(Object.assign({ kind: "item", tab: cat }, it))));
    return out;
  }

  function filtersFor(tab, items) {
    const uniq = arr => [...new Set(arr.filter(Boolean))];
    if (tab === "wine") return uniq(items.map(i => i.colour)).map(c => [c, c[0].toUpperCase() + c.slice(1)]);
    if (tab === "beer") return [["tap", "On tap"]].filter(() => items.some(i => i.onTap)).concat(uniq(items.map(i => i.style)).map(s => [s, s]));
    if (tab === "spirit") return uniq(items.map(i => family(i.style))).map(f => [f, f]);
    if (tab === "cocktails") return items.some(i => i.special) ? [["special", "House specials"], ["classic", "Classics"]] : [];
    return [];
  }
  function family(style) {
    const s = (style || "").toLowerCase();
    for (const f of ["gin", "whisky", "whiskey", "rum", "vodka", "tequila", "mezcal", "brandy", "cognac", "vermouth", "liqueur", "amaro", "aperitivo"]) {
      if (s.includes(f)) return f === "whiskey" ? "Whisky" : f[0].toUpperCase() + f.slice(1);
    }
    return style ? "Other" : "";
  }
  function matchesFilter(it) {
    const f = state.filter;
    if (!f) return true;
    if (state.tab === "wine") return (it.colour || "") === f;
    if (state.tab === "beer") return f === "tap" ? it.onTap : it.style === f;
    if (state.tab === "spirit") return family(it.style) === f;
    if (state.tab === "cocktails") return f === "special" ? it.special : !it.special;
    return true;
  }
  function matchesSearch(it, q) {
    const hay = [it.name, it.producer, it.style, it.region, it.country, it.grapes, it.description, it.colour,
      ...(it.ingredients || []).map(i => i.type)].join(" ").toLowerCase();
    return q.split(/\s+/).every(w => hay.includes(w));
  }

  /* ---------------------------------------------------------------- render */

  async function load() {
    state.data = await api("api/menu");
  }

  function render() {
    const root = state.root;
    root.innerHTML = "";
    const d = state.data;
    if (!d.bar_open) {
      root.append(h("div", { class: "gm-closed" }, h("div", { class: "eyebrow" }, BAR_NAME), h("h1", {}, "We're Closed"), h("div", {}, "See you next time.")));
      return;
    }
    const items = allItems();
    const counts = {};
    items.forEach(i => { counts[i.tab] = (counts[i.tab] || 0) + 1; });
    const tabs = TABS.filter(([k]) => counts[k]);
    if (!state.tab || !counts[state.tab]) state.tab = tabs.length ? tabs[0][0] : null;

    const search = h("input", { type: "search", placeholder: "Search", value: state.q, autocomplete: "off", autocorrect: "off", spellcheck: "false" });
    const searchBox = h("div", { class: "gm-search" + (state.q ? " has" : "") }, search,
      h("button", { class: "clr", "aria-label": "Clear", onclick: () => { search.value = ""; state.q = ""; searchBox.classList.remove("has"); renderBody(); } }, "✕"));
    searchBox.insertAdjacentHTML("afterbegin", '<svg class="mag" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M20 20l-4.6-4.6"/></svg>');
    let t;
    search.addEventListener("input", () => {
      searchBox.classList.toggle("has", !!search.value);
      clearTimeout(t); t = setTimeout(() => { state.q = search.value.trim(); renderBody(); }, 150);
    });

    const head = h("div", { class: "gm-head" },
      h("div", { class: "grow" }, h("div", { class: "eyebrow" }, greeting()), h("h1", {}, BAR_NAME)),
      window.Cellar.C.phone ? null : h("button", { class: "gm-mine", onclick: phoneSheet }, "📱 Use Your Phone"),
      mineButton());
    const bar = h("div", { class: "gm-bar" },
      h("div", { class: "gm-mini" }, BAR_NAME),
      searchBox,
      h("div", { class: "gm-seg", id: "gm-tabs" }),
      h("div", { class: "gm-chips", id: "gm-chips" }));
    const wrap = h("div", { class: "gm" }, head, bar, h("div", { id: "gm-body" }));
    root.append(wrap);
    // Frost the bar and show the small title once the large title has scrolled away.
    if (state.io) state.io.disconnect();
    state.io = new IntersectionObserver(([e]) => bar.classList.toggle("stuck", !e.isIntersecting), { threshold: 0 });
    state.io.observe(head);
    renderBody();
    renderBasket();

    function renderBody() {
      const tabsEl = wrap.querySelector("#gm-tabs");
      const chipsEl = wrap.querySelector("#gm-chips");
      const body = wrap.querySelector("#gm-body");
      tabsEl.innerHTML = ""; chipsEl.innerHTML = ""; body.innerHTML = "";
      tabsEl.classList.toggle("hide", !!state.q || tabs.length < 2);
      const q = state.q.toLowerCase();
      if (q) {
        const hits = items.filter(i => matchesSearch(i, q));
        if (!hits.length) { body.append(h("div", { class: "gm-empty" }, h("b", {}, "No Results"), `Nothing matches “${state.q}”.`)); return; }
        TABS.forEach(([k, label]) => {
          const these = hits.filter(i => i.tab === k);
          if (these.length) body.append(h("div", { class: "gm-sec" }, label), h("div", { class: "gm-grid" }, these.map(card)));
        });
        return;
      }
      const thumb = h("div", { class: "thumb" });
      tabsEl.append(thumb);
      tabs.forEach(([k, label]) => tabsEl.append(h("button", { class: state.tab === k ? "on" : "",
        onclick: () => { state.tab = k; state.filter = ""; renderBody(); window.scrollTo({ top: Math.min(window.scrollY, head.offsetHeight), behavior: "smooth" }); } }, label)));
      requestAnimationFrame(() => placeThumb(tabsEl));
      if (!state.tab) { body.append(h("div", { class: "gm-empty" }, "The menu is being prepared.")); return; }
      const inTab = items.filter(i => i.tab === state.tab);
      const fs = filtersFor(state.tab, inTab);
      if (fs.length > 1) {
        chipsEl.append(h("button", { class: "gm-chip" + (!state.filter ? " on" : ""), onclick: () => { state.filter = ""; renderBody(); } }, "All"));
        fs.forEach(([v, l]) => chipsEl.append(h("button", { class: "gm-chip" + (state.filter === v ? " on" : ""),
          onclick: () => { state.filter = v; renderBody(); } }, l)));
      }
      const shown = inTab.filter(matchesFilter);
      if (state.tab === "beer" && !state.filter && shown.some(i => i.onTap)) {
        body.append(h("div", { class: "gm-sec" }, "On tap"), h("div", { class: "gm-grid" }, shown.filter(i => i.onTap).map(card)));
        const bottles = shown.filter(i => !i.onTap);
        if (bottles.length) body.append(h("div", { class: "gm-sec" }, "Bottles"), h("div", { class: "gm-grid" }, bottles.map(card)));
        return;
      }
      if (state.tab === "cocktails" && !state.filter && shown.some(i => i.special) && shown.some(i => !i.special)) {
        body.append(h("div", { class: "gm-sec" }, "House specials"), h("div", { class: "gm-grid" }, shown.filter(i => i.special).map(card)),
          h("div", { class: "gm-sec" }, "Classics"), h("div", { class: "gm-grid" }, shown.filter(i => !i.special).map(card)));
        return;
      }
      body.append(h("div", { class: "gm-sec" }, (tabs.find(([k]) => k === state.tab) || [])[1] || ""), h("div", { class: "gm-grid" }, shown.map(card)));
    }
  }

  function placeThumb(seg) {
    const on = seg.querySelector("button.on"), th = seg.querySelector(".thumb");
    if (!on || !th) return;
    th.style.left = on.offsetLeft + "px"; th.style.width = on.offsetWidth + "px";
  }
  function greeting() {
    const hr = new Date().getHours();
    return hr < 12 ? "Good morning" : hr < 18 ? "Good afternoon" : "Good evening";
  }
  // Segmented control for 2–3 short choices, a checkmark list otherwise.
  function chooser(g, choices) {
    const short = g.opts.length <= 3 && g.opts.every(([, l]) => l.length <= 14);
    const el = h("div", { class: short ? "gm-seg" : "gm-list" });
    const draw = () => {
      el.innerHTML = "";
      if (short) {
        const th = h("div", { class: "thumb" }); el.append(th);
        g.opts.forEach(([v, l]) => el.append(h("button", { class: choices[g.key] === v ? "on" : "", onclick: () => { choices[g.key] = v; draw(); } }, l)));
        requestAnimationFrame(() => placeThumb(el));
      } else {
        g.opts.forEach(([v, l]) => el.append(h("button", { class: "gm-row" + (choices[g.key] === v ? " on" : ""), onclick: () => { choices[g.key] = v; draw(); } },
          h("span", { class: "grow" }, l), h("span", { class: "chk" }, "✓"))));
      }
    };
    draw();
    return el;
  }

  function card(it) {
    const kind = it.kind === "cocktail" ? "cocktails" : it.tab;
    const badges = [];
    if (it.onTap) badges.push(badge("On tap", true));
    if (it.special) badges.push(badge("House special"));
    if (it.kind === "item" && it.category === "wine" && it.ready === false) badges.push(badge(`Best from ${it.drink_from}`));
    const desc = it.description || (it.kind === "cocktail" ? "" : (it.tasting_notes || "").split(". ")[0]);
    return h("button", { class: "gm-card", onclick: () => openItem(it) },
      picture(it, kind, badges),
      h("div", { class: "gm-body" },
        h("div", { class: "gm-title" }, title(it)),
        subtitle(it) ? h("div", { class: "gm-sub" }, subtitle(it)) : null,
        desc ? h("div", { class: "gm-desc" }, desc) : null));
  }

  /* ---------------------------------------------------------------- item sheet */

  function sheet(...kids) {
    const bg = h("div", { class: "gm-sheet-bg", onclick: e => { if (e.target === bg) bg.remove(); } });
    const sh = h("div", { class: "gm-sheet" }, h("button", { class: "gm-close", onclick: () => bg.remove(), "aria-label": "Close" }, "✕"), ...kids);
    bg.append(sh);
    document.body.append(bg);
    return bg;
  }

  function serveOptions(it) {
    if (it.kind === "cocktail") return [];
    if (it.kind === "tap") return [{ key: "serve", label: "Size", opts: [["pint", "Pint"], ["half", "Half Pint"]] }];
    if (it.category === "wine") return [{ key: "serve", label: "Serve", opts: [["glass", "Glass"], ["bottle", "Bottle"]] }];
    if (it.category === "spirit") {
      const how = [["neat", "Neat"], ["ice", "On ice"]].concat(state.data.mixers.map(m => ["mixer:" + m.id, "With " + m.name]));
      return [{ key: "measure", label: "Measure", opts: [["single", "Single"], ["double", "Double"]] },
              { key: "how", label: "How would you like it?", opts: how }];
    }
    return [];
  }

  function openItem(it) {
    const kind = it.kind === "cocktail" ? "cocktails" : it.tab;
    const choices = {};
    const groups = serveOptions(it).map(g => {
      choices[g.key] = g.opts[0][0];
      return [h("div", { class: "label" }, g.label), chooser(g, choices)];
    });
    let qty = 1;
    const qb = h("b", {}, "1");
    const meta = [];
    if (it.grapes) meta.push(it.grapes);
    if (it.abv) meta.push(it.abv);
    if (it.kind === "item" && it.category === "wine" && it.drink_from) meta.push(`Drinking ${it.drink_from}–${it.drink_to || ""}`);
    const bg = sheet(
      picture(it, kind, []),
      h("div", { class: "in" },
        h("h2", {}, title(it)),
        subtitle(it) ? h("div", { class: "sub" }, subtitle(it)) : null,
        it.kind === "cocktail"
          ? [it.description ? h("div", { class: "notes" }, it.description) : null,
             h("div", { class: "label" }, "What's in it"),
             h("div", { class: "gm-list" }, (it.ingredients || []).filter(i => !["ice", "water"].includes(String(i.type).toLowerCase()))
               .map(i => h("div", { class: "gm-row" }, h("span", { class: "grow" }, cap(i.type)), h("span", { class: "val" }, i.ml ? `${i.ml} ml` : (i.amount || ""))))),
             it.garnish ? h("div", { class: "meta" }, "Garnish: " + it.garnish) : null]
          : [it.tasting_notes ? h("div", { class: "notes" }, it.tasting_notes) : (it.description ? h("div", { class: "notes" }, it.description) : null),
             it.food_pairing ? h("div", { class: "meta" }, "With: " + it.food_pairing) : null,
             meta.length ? h("div", { class: "meta" }, meta.join(" · ")) : null],
        groups,
        h("div", { class: "gm-actions" },
          h("div", { class: "gm-qty" },
            h("button", { onclick: () => { qty = Math.max(1, qty - 1); qb.textContent = qty; } }, "−"), qb,
            h("button", { onclick: () => { qty = Math.min(12, qty + 1); qb.textContent = qty; } }, "+")),
          h("button", { class: "gm-add", onclick: () => { addToBasket(it, choices, qty); bg.remove(); } }, "Add to Order"))));
  }
  const cap = s => String(s || "").charAt(0).toUpperCase() + String(s || "").slice(1);

  /* ---------------------------------------------------------------- basket and sending */

  function addToBasket(it, choices, qty) {
    let serve = "", mixer_id = null, sv = "";
    if (it.kind === "tap") { serve = choices.serve; sv = choices.serve === "half" ? "Half" : "Pint"; }
    else if (it.kind === "item" && it.category === "wine") { serve = choices.serve; sv = choices.serve === "glass" ? "Glass" : "Bottle"; }
    else if (it.kind === "item" && it.category === "spirit") {
      const how = choices.how || "neat";
      serve = choices.measure + (how === "ice" ? " · ice" : how === "neat" ? " · neat" : "");
      if (how.startsWith("mixer:")) { mixer_id = +how.slice(6); const m = state.data.mixers.find(x => x.id === mixer_id); serve += " · with " + (m ? m.name : "mixer"); }
      sv = cap(serve.replace(/ · /g, ", "));
    }
    state.basket.push({ kind: it.kind === "cocktail" ? "cocktail" : it.kind, ref_id: it.kind === "tap" ? it.tapId : it.id, qty, serve, mixer_id, label: title(it), sv });
    toast(`Added ${qty > 1 ? qty + " × " : ""}${title(it)}`);
    renderBasket();
  }

  function renderBasket() {
    document.querySelectorAll(".gm-basket").forEach(b => b.remove());
    if (!state.basket.length) return;
    const n = state.basket.reduce((a, l) => a + l.qty, 0);
    document.body.append(h("div", { class: "gm-basket" },
      h("div", { class: "t" }, h("b", {}, "Your Order"), h("span", {}, ` · ${n} drink${n > 1 ? "s" : ""}`)),
      h("button", { onclick: review }, "Review")));
  }

  function review() {
    const recent = JSON.parse(localStorage.getItem("cellar_guest_names") || "[]");
    const name = h("input", { class: "gm-name", placeholder: "Your name", value: sessionStorage.getItem("cellar_guest") || "", autocomplete: "off" });
    const list = h("div", { class: "gm-list" });
    const draw = () => {
      list.innerHTML = "";
      state.basket.forEach((l, i) => list.append(h("div", { class: "gm-row" },
        h("span", { class: "grow" }, `${l.qty} × ${l.label}`, l.sv ? h("span", { class: "sv" }, l.sv) : null),
        h("button", { class: "rm", onclick: () => { state.basket.splice(i, 1); renderBasket(); if (!state.basket.length) bg.remove(); else draw(); } }, "Remove"))));
    };
    draw();
    const send = h("button", { class: "gm-add", onclick: async () => {
      const who = name.value.trim();
      if (!who) { name.focus(); toast("Add your name so we know who it's for", true); return; }
      send.disabled = true; send.textContent = "Sending…";
      try {
        const o = await api("api/orders", { method: "POST", body: { guest: who, lines: state.basket.map(({ kind, ref_id, qty, serve, mixer_id }) => ({ kind, ref_id, qty, serve, mixer_id })) } });
        sessionStorage.setItem("cellar_guest", who);
        localStorage.setItem("cellar_guest_names", JSON.stringify([who, ...recent.filter(r => r !== who)].slice(0, 8)));
        state.basket = []; renderBasket(); bg.remove();
        sent(o);
        refreshMine();
      } catch (e) { toast(e.message, true); send.disabled = false; send.textContent = "Send to Bar"; }
    } }, "Send to Bar");
    const bg = sheet(h("div", { class: "in" },
      h("h2", {}, "Your Order"), h("div", { class: "label" }, "Drinks"), list,
      h("div", { class: "label" }, "Name"), name,
      recent.length ? h("div", { class: "gm-recent" }, recent.map(r => h("button", { class: "gm-chip", onclick: () => { name.value = r; } }, r))) : null,
      h("div", { class: "gm-actions" }, send)));
  }

  /* ---------------------------------------------------------------- order from your own phone */

  function phoneSheet() {
    sheet(h("div", { class: "in", style: "text-align:center" },
      h("h2", {}, "Order From Your Phone"),
      h("div", { class: "sub" }, "Scan with your phone's camera."),
      h("div", { style: "display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-top:22px" },
        h("div", {}, h("div", { class: "label", style: "margin:0 0 8px" }, "1 · Join the Wi-Fi"),
          h("img", { src: "api/qr/wifi.svg", style: "width:100%;max-width:230px;border-radius:14px;background:#fff" }),
          h("div", { class: "sub", id: "gm-ssid" }, "Stagger Inn")),
        h("div", {}, h("div", { class: "label", style: "margin:0 0 8px" }, "2 · Open the menu"),
          h("img", { src: "api/qr/menu.svg", style: "width:100%;max-width:230px;border-radius:14px;background:#fff" }),
          h("div", { class: "sub", id: "gm-menu-name" }, "Then order as here"))),
      h("div", { class: "gm-actions" }, h("button", { class: "gm-add", onclick: e => e.target.closest(".gm-sheet-bg").remove() }, "Done"))));
    api("api/guest-wifi").then(i => {
      const s = document.getElementById("gm-ssid"), m = document.getElementById("gm-menu-name");
      if (s) s.textContent = i.ssid;
      if (m && i.menu_name) m.textContent = "or type " + i.menu_name;
    }).catch(() => {});
  }

  /* ---------------------------------------------------------------- order status */

  const STEPS = [["new", "Received"], ["making", "Being made"], ["ready", "Ready"]];
  function steps(status) {
    const at = STEPS.findIndex(([s]) => s === status);
    return h("div", { class: "gm-steps" }, STEPS.map(([s, l], i) =>
      h("div", { class: "gm-step" + (i === at ? " on" : i < at ? " done" : "") + (s === "ready" ? " ready" : "") },
        h("div", { class: "c" }, i <= at ? "✓" : ""), l)));
  }
  function sent(o) {
    const bg = sheet(h("div", { class: "in gm-hero", style: "padding-bottom:10px" },
      h("div", { class: "tick" }, "✓"),
      h("h2", {}, `Thanks, ${o.guest}`),
      h("div", { class: "sub" }, "Your order is with the bar. We'll let you know when it's ready."),
      h("div", { id: "gm-sent-steps" }, steps(o.status)),
      h("div", { class: "gm-actions" }, h("button", { class: "gm-add", onclick: () => bg.remove() }, "Done"))));
    bg.dataset.order = o.id;
  }

  let mineBtn = null;
  function mineButton() {
    mineBtn = h("button", { class: "gm-mine", style: "display:none", onclick: showMine });
    refreshMine();
    return mineBtn;
  }
  async function refreshMine() {
    if (!mineBtn) return;
    let mine = [];
    try { mine = (await api("api/orders/mine")).orders.filter(o => ["new", "making", "ready"].includes(o.status)); } catch (_) { /* admin preview */ }
    mineBtn.style.display = mine.length ? "" : "none";
    mineBtn.innerHTML = "";
    const ready = mine.filter(o => o.status === "ready").length;
    mineBtn.append(h("span", { class: "dot" + (ready ? " ready" : "") }), ready ? `${ready} Ready` : `${mine.length} On the Way`);
    state.mine = mine;
    document.querySelectorAll("#gm-sent-steps").forEach(el => {
      const id = +el.closest(".gm-sheet-bg").dataset.order;
      const o = mine.find(x => x.id === id);
      if (o) { el.innerHTML = ""; el.append(steps(o.status)); }
    });
    const list = document.getElementById("gm-mine-list");
    if (list) drawMine(list);
    // Backup for live updates: while something is on its way, check every few seconds.
    clearTimeout(state.poll);
    if (mine.some(o => o.status !== "ready")) state.poll = setTimeout(refreshMine, 6000);
  }
  function drawMine(list) {
    list.innerHTML = "";
    if (!(state.mine || []).length) { list.append(h("div", { class: "sub", style: "margin-top:12px" }, "Nothing on its way.")); return; }
    state.mine.forEach(o => list.append(h("div", { class: "gm-order" },
      h("div", { class: "nm" }, o.guest), h("div", { class: "sub" }, o.lines.map(l => `${l.qty} × ${l.name}`).join(", ")),
      steps(o.status))));
  }
  function showMine() {
    const list = h("div", { id: "gm-mine-list" });
    drawMine(list);
    sheet(h("div", { class: "in" }, h("h2", {}, "Your Orders"), list));
  }

  /* ---------------------------------------------------------------- entry points */

  window.Cellar.renderMenu = async function () {
    state.root = document.getElementById("app");
    try { await load(); } catch (e) {
      state.root.innerHTML = "";
      state.root.append(h("div", { class: "gm-closed" }, h("div", { class: "eyebrow" }, BAR_NAME), h("h1", {}, "Back Shortly"), h("div", {}, "The menu is being refreshed.")));
      return;
    }
    render();
  };
  window.Cellar.menuEvent = async function (msg) {
    if (msg.type === "order-status") { refreshMine(); if (msg.status === "ready") toast("Your drinks are ready"); }
    if (msg.type === "menu") {
      if (document.querySelector(".gm-sheet-bg")) return;   // don't yank the page while someone is choosing
      try { await load(); render(); } catch (_) { /* keep what's shown */ }
    }
  };
})();
