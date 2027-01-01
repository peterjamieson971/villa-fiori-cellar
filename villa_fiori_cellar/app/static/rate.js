/* Rate & reorder: what we thought of the wines opened lately, and what to buy next with the shop it came from.
   Made for fingers on the kitchen tablet. Uses the admin page's helpers (h, api, page, toast, dialog). */
(function () {
  const W = window.Cellar = window.Cellar || {};
  const day = t => { const d = new Date(typeof t === "number" ? t * 1000 : t + "T12:00:00"); return isNaN(d) ? "" : d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }); };
  const money = v => v == null ? "" : "£" + Number(v).toFixed(2);
  const fail = e => toast(e.message, true);
  const svg = (d, fill) => `<svg viewBox="0 0 24 24" fill="${fill ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const STAR = '<path d="M12 3.2l2.7 5.6 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1L3.2 9.7l6.1-.9z"/>';
  const BOTTLE = '<path d="M10 2h4v5l1.6 2.6c.3.5.4 1 .4 1.5V20a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2v-8.9c0-.5.1-1 .4-1.5L10 7z"/><path d="M8 13h8M8 18h8"/>';
  const icon = (d, fill) => { const s = h("span", { class: "rr-ic" }); s.innerHTML = svg(d, fill); return s; };
  const thumb = w => w.label_image ? h("img", { class: "rr-img", src: "api/labels/" + w.label_image, alt: "", loading: "lazy" }) : h("span", { class: "rr-img none" }, icon(BOTTLE));
  const save = (id, body) => api("api/rate", { method: "POST", body: Object.assign({ wine_id: id }, body) });

  /* Five stars. Tap the one that's already the rating to clear it. */
  function stars(w, done) {
    const box = h("div", { class: "rr-stars", role: "group", "aria-label": "Our rating" });
    const draw = () => {
      box.innerHTML = "";
      for (let i = 1; i <= 5; i++) {
        const b = h("button", { class: "rr-star" + (i <= (w.stars || 0) ? " on" : ""), "aria-label": i + (i === 1 ? " star" : " stars"), "aria-pressed": String(i === w.stars), onclick: async () => {
          const was = w.stars; w.stars = was === i ? null : i; draw();
          try { await save(w.id, { stars: w.stars || 0 }); if (done) done(); } catch (e) { w.stars = was; draw(); fail(e); }
        } });
        b.innerHTML = svg(STAR, i <= (w.stars || 0));
        box.append(b);
      }
    };
    draw();
    return box;
  }
  /* Buy it again? Yes or no; tap the same answer to take it back. */
  function again(w, done) {
    const box = h("div", { class: "rr-again", role: "group", "aria-label": "Would buy again" });
    const draw = () => {
      box.innerHTML = "";
      box.append(h("small", {}, "Would buy again"), h("div", {}, [[true, "Yes"], [false, "No"]].map(([v, l]) =>
        h("button", { class: (v ? "yes" : "no") + (w.again === v ? " on" : ""), "aria-pressed": String(w.again === v), onclick: async () => {
          const was = w.again; w.again = was === v ? null : v; draw();
          try { await save(w.id, { again: w.again }); if (done) done(); } catch (e) { w.again = was; draw(); fail(e); }
        } }, l))));
    };
    draw();
    return box;
  }
  const open = (id, tab) => { sessionStorage.setItem("rep_back", "#/rate/" + tab); location.hash = "#/wine/" + id; };
  const name = (w, tab, ...sub) => h("div", { class: "rr-name", role: "button", tabindex: "0", onclick: () => open(w.id, tab) }, h("b", {}, w.title), h("small", {}, ...sub));

  function rateTab(data, body, count) {
    const row = w => h("div", { class: "rr-row rate" }, thumb(w),
      name(w, "rate", (w.times > 1 ? `${w.times} opened, latest ` : w.opened ? "Opened " : "Finished ") + day(w.at),
        w.state === "open" ? " · still open" : w.in_stock ? ` · ${w.in_stock} left` : " · none left",
        w.tom_verdict ? [" ", window.tomPill(w.tom_verdict, "Tom: ")] : null), stars(w, count), again(w, count));
    const todo = data.wines.filter(w => !w.stars), done = data.wines.filter(w => w.stars);
    if (!data.wines.length) body.append(h("div", { class: "card rr-none" }, h("b", {}, "Nothing opened lately"), h("span", {}, `Wines opened or finished in the last ${data.days} days show here to be rated.`)));
    if (todo.length) body.append(h("div", { class: "adm-sec" }, "To rate"), h("div", { class: "card rr-list" }, todo.map(row)));
    if (done.length) body.append(h("div", { class: "adm-sec" }, "Rated"), h("div", { class: "card rr-list" }, done.map(row)));
  }

  function shopDialog(i, shops, mark) {
    const own = h("input", { type: "text", placeholder: "Another shop", maxlength: 60, "aria-label": "Another shop" });
    const go = async shop => { d.close(); mark("shop", { wine_id: i.id, shop }); };
    const d = dialog("Where do you buy it?", h("div", { class: "muted small", style: "margin-bottom:12px" }, i.title),
      h("div", { class: "rr-shops" }, shops.map(s => h("button", { class: s === i.shop ? "on" : "", onclick: () => go(s) }, s))),
      h("div", { class: "row", style: "margin-top:14px;flex-wrap:nowrap" }, own, h("button", { class: "primary", style: "white-space:nowrap", onclick: () => own.value.trim() && go(own.value.trim()) }, "Use it")),
      h("div", { class: "row between", style: "margin-top:14px" },
        i.from === "you" ? h("button", { onclick: () => go("") }, "Clear") : h("span"), h("button", { onclick: () => d.close() }, "Cancel")));
  }

  function addDialog(mark) {
    const q = h("input", { type: "search", placeholder: "Search everything you keep", "aria-label": "Search" }), list = h("div", { class: "rr-find" });
    let n = 0;
    const find = async () => {
      const mine = ++n;
      if (q.value.trim().length < 2) { list.innerHTML = ""; return; }
      try {
        const { wines } = await api("api/wines?q=" + encodeURIComponent(q.value.trim()));
        if (mine !== n) return;
        list.innerHTML = "";
        list.append(...(wines.length ? wines.slice(0, 30).map(w => h("button", { class: "item", onclick: () => { d.close(); mark("mark", { wine_id: w.id, state: "add" }); } },
          h("span", { class: "grow" }, wineTitle(w)), h("span", { class: "muted small" }, w.in_stock ? `${w.in_stock} in stock` : "none left"))) : [h("div", { class: "muted", style: "padding:12px" }, "Nothing matches.")]));
      } catch (e) { fail(e); }
    };
    q.addEventListener("input", find);
    const d = dialog("Add to the list", q, list, h("div", { class: "row", style: "justify-content:flex-end;margin-top:14px" }, h("button", { onclick: () => d.close() }, "Cancel")));
    q.focus();
  }

  function buyTab(data, body, redraw) {
    const mark = async (what, b) => { try { redraw(await api("api/buy/" + what, { method: "POST", body: b })); } catch (e) { fail(e); } };
    const from = i => i.bought_on || i.price != null ? [i.bought_on ? "last bought " + day(i.bought_on) : "", money(i.price)].filter(Boolean).join(" · ") : "";
    const row = i => h("div", { class: "rr-row buy" },
      h("button", { class: "rr-tick", "aria-label": `Got ${i.title}`, onclick: () => mark("mark", { wine_id: i.id, state: "got" }) }),
      thumb(i), name(i, "buy", [i.why, from(i), i.hint ? `Tom lists it at ${i.hint}` : ""].filter(Boolean).join(" · "), i.stars ? h("span", { class: "rr-mini" }, ` ${"★".repeat(i.stars)}`) : null),
      h("div", { class: "rr-qty" }, h("button", { "aria-label": "One fewer", disabled: i.qty <= 1, onclick: () => mark("mark", { wine_id: i.id, state: "want", qty: i.qty - 1 }) }, "−"), h("b", {}, i.qty),
        h("button", { "aria-label": "One more", onclick: () => mark("mark", { wine_id: i.id, state: "want", qty: i.qty + 1 }) }, "+")),
      h("button", { class: "rr-shop", onclick: () => shopDialog(i, data.shops, mark) }, i.shop ? "Change shop" : "Set shop"),
      h("button", { class: "rr-off", "aria-label": `Leave ${i.title} off`, title: "Leave it off this time", onclick: () => mark("mark", { wine_id: i.id, state: "off" }) }, "✕"));
    body.append(h("div", { class: "rr-top" }, h("span", {}, data.count ? "Tick things off as you buy them. They leave the list when they go into stock." : "Nothing to buy. Wines you'd buy again come here when they run out, and so does anything below its level."),
      h("button", { class: "primary", onclick: () => addDialog(mark) }, "Add something")));
    data.groups.forEach(g => body.append(h("div", { class: "adm-sec" }, g.shop || "Shop not known yet"), h("div", { class: "card rr-list" }, g.items.map(row))));
    if (data.got.length) body.append(h("div", { class: "adm-sec" }, "Bought, to be put away"), h("div", { class: "card rr-list" }, data.got.map(i => h("div", { class: "rr-row buy got" },
      h("button", { class: "rr-tick on", "aria-label": `Not got ${i.title}`, onclick: () => mark("mark", { wine_id: i.id, state: "" }) }, "✓"), thumb(i), name(i, "buy", [i.shop, `${i.qty} to scan in`].filter(Boolean).join(" · "))))));
    if (data.ask.length) body.append(h("div", { class: "adm-sec" }, "Run out: would you buy it again?"), h("div", { class: "card rr-list" }, data.ask.map(i => h("div", { class: "rr-row ask" }, thumb(i),
      name(i, "buy", [i.at ? "Finished " + day(i.at) : "", i.shop, money(i.price)].filter(Boolean).join(" · "), i.tom_verdict ? [" ", window.tomPill(i.tom_verdict, "Tom: ")] : null),
      again(Object.assign(i, { again: null }), async () => { try { redraw(await api("api/buy")); } catch (e) { fail(e); } })))));
  }

  async function viewRate(tab) {
    tab = tab === "buy" ? "buy" : "rate";
    const [rate, buy] = await Promise.all([api("api/rate"), api("api/buy")]);
    const tabs = h("div", { class: "rr-tabs" }), body = h("div", { class: "rr" });
    const heads = b => {
      tabs.innerHTML = "";
      tabs.append(...[["rate", "Recently opened", rate.wines.filter(w => !w.stars).length], ["buy", "What to buy", b.count]].map(([k, l, n]) =>
        h("a", { class: k === tab ? "on" : "", href: "#/rate/" + k }, l, n ? h("i", {}, n) : null)));
    };
    const draw = b => {
      const at = window.scrollY;
      heads(b); body.innerHTML = "";
      if (tab === "rate") rateTab(rate, body, async () => { try { heads(await api("api/buy")); } catch (_) { /* the counts catch up next time */ } }); else buyTab(b, body, draw);
      window.scrollTo(0, at);
    };
    page("Rate & reorder", tabs, body);
    draw(buy);
    window.scrollTo(0, 0);
  }

  /* On a wine's own page. */
  W.ourCard = w => {
    const o = { id: w.id, title: wineTitle(w), stars: w.our_stars, again: w.our_again };
    return h("div", { class: "card rr-own" }, h("div", {}, h("h3", { style: "margin:0 0 4px" }, "Our rating"), stars(o)), again(o),
      h("button", { onclick: async () => { try { await api("api/buy/mark", { method: "POST", body: { wine_id: w.id, state: "add" } }); toast("On the list of what to buy"); } catch (e) { fail(e); } } }, "Add to what to buy"));
  };
  W.viewRate = viewRate;
})();
