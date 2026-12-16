/* Bar service: the order queue with recipe cards, and the Bar screen (tap and cocktails).
   Used on the bar handheld (display mode) and from the admin app (#/orders, #/bar). */
"use strict";
(function () {
  const C = window.Cellar;
  const { h, api, toast } = C;

  const ago = t => {
    const m = Math.round((Date.now() / 1000 - t) / 60);
    return m < 1 ? "just now" : m === 1 ? "1 min ago" : m < 60 ? `${m} min ago` : `${Math.round(m / 60)} h ago`;
  };
  const cap = s => String(s || "").charAt(0).toUpperCase() + String(s || "").slice(1);

  /* ---------------------------------------------------------------- chime */
  let audio = null;
  function chime() {
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      [[880, 0], [1320, 0.16]].forEach(([f, at]) => {
        const o = audio.createOscillator(), g = audio.createGain();
        o.frequency.value = f; o.type = "sine";
        g.gain.setValueAtTime(0.0001, audio.currentTime + at);
        g.gain.exponentialRampToValueAtTime(0.25, audio.currentTime + at + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + at + 0.45);
        o.connect(g).connect(audio.destination); o.start(audio.currentTime + at); o.stop(audio.currentTime + at + 0.5);
      });
    } catch (_) { /* no audio */ }
    if (navigator.vibrate) navigator.vibrate([120, 60, 120]);
  }
  document.addEventListener("pointerdown", () => { try { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); audio.resume(); } catch (_) {} }, { once: true });

  /* ---------------------------------------------------------------- orders */

  let seen = new Set(JSON.parse(sessionStorage.getItem("cellar_seen_orders") || "[]"));
  let openRecipe = new Set();

  async function viewOrders() {
    C.page("Orders");
    const main = document.querySelector("main");
    const list = h("div", { class: "list" }, h("div", { class: "spinner" }));
    main.append(list);
    C.onScan(code => { location.hash = "#/stock"; C.viewStock(); setTimeout(() => C.handleScan(code), 50); });
    await drawOrders(list);
  }

  async function drawOrders(list) {
    let orders;
    try { orders = (await api("api/orders")).orders; } catch (e) { toast(e.message, true); return; }
    const fresh = orders.filter(o => !seen.has(o.id));
    if (fresh.length && seen.size) chime();
    fresh.forEach(o => seen.add(o.id));
    sessionStorage.setItem("cellar_seen_orders", JSON.stringify([...seen].slice(-200)));
    list.innerHTML = "";
    if (!orders.length) {
      list.append(h("div", { class: "card", style: "text-align:center;padding:36px 16px" },
        h("div", { style: "font-size:40px" }, "🍸"), h("div", { class: "big", style: "font-size:20px;font-weight:600;margin-top:8px" }, "No orders"),
        h("div", { class: "muted small" }, "New orders from the bar iPad appear here with a chime.")));
      return;
    }
    orders.forEach(o => list.append(orderCard(o, list)));
  }

  function orderCard(o, list) {
    const statusPill = { new: ["New", "pill red"], making: ["Making", "pill white"], ready: ["Ready", "pill sparkling"] }[o.status] || [o.status, "pill"];
    const lines = o.lines.map(l => {
      const recipe = l.recipe;
      const showing = openRecipe.has(l.id);
      const sv = l.kind === "item" && l.category === "wine" ? cap(l.serve) : l.serve ? cap(l.serve.replace(/ · /g, ", ")) : "";
      return h("div", { class: "stack", style: "padding:10px 0;border-top:1px solid var(--line)" },
        h("div", { class: "row between", style: "flex-wrap:nowrap" },
          h("div", { style: "min-width:0" },
            h("div", { style: "font-weight:700;font-size:18px" + (l.made ? ";text-decoration:line-through;opacity:.5" : "") }, `${l.qty} × ${l.name}`),
            sv ? h("div", { class: "muted small" }, sv) : null,
            l.where ? h("div", { class: "small", style: "color:var(--gold)" }, "📍 " + l.where) : null),
          l.made ? h("span", { class: "pill sparkling" }, "Made ✓")
                 : h("button", { class: "primary small", onclick: async () => {
                     try { await api(`api/orders/${o.id}/lines/${l.id}/made`, { method: "POST" }); drawOrders(list); }
                     catch (e) { toast(e.message, true); } } }, "Made")),
        recipe ? h("button", { class: "small ghost", style: "align-self:flex-start", onclick: () => { showing ? openRecipe.delete(l.id) : openRecipe.add(l.id); drawOrders(list); } },
          showing ? "Hide recipe" : "Show recipe") : null,
        recipe && showing ? recipeCard(recipe, l.qty) : null);
    });
    return h("div", { class: "card" },
      h("div", { class: "row between" },
        h("div", {}, h("div", { style: "font-size:21px;font-weight:700" }, o.guest || "Guest"),
          h("div", { class: "muted small" }, `#${o.id} · ${ago(o.created_at)}`)),
        h("span", { class: statusPill[1] }, statusPill[0])),
      o.note ? h("div", { class: "small", style: "margin-top:6px" }, "Note: " + o.note) : null,
      h("div", { style: "margin-top:8px" }, lines),
      h("div", { class: "row", style: "margin-top:12px;justify-content:flex-end" },
        h("button", { class: "small ghost danger", onclick: async () => {
          if (!(await C.confirmBox(`Cancel ${o.guest || "this"} order?`, "Cancel order"))) return;
          await api(`api/orders/${o.id}/status`, { method: "POST", body: { status: "cancelled" } }); drawOrders(list);
        } }, "Cancel"),
        h("button", { class: o.status === "ready" ? "gold small" : "small", onclick: async () => {
          await api(`api/orders/${o.id}/status`, { method: "POST", body: { status: "done" } }); toast("Order done"); drawOrders(list);
        } }, o.status === "ready" ? "Served ✓" : "Done")));
  }

  function recipeCard(r, qty) {
    const ings = r.ingredients.filter(i => !["water"].includes(String(i.type).toLowerCase()));
    return h("div", { style: "background:var(--panel-2);border:1px solid var(--line);border-radius:12px;padding:12px 14px" },
      h("div", { class: "row between" }, h("b", {}, r.name), h("span", { class: "muted small" }, [r.glass && r.glass + " glass", qty > 1 ? `× ${qty}` : ""].filter(Boolean).join(" · "))),
      h("div", { class: "stack", style: "margin-top:8px" }, ings.map(i => h("div", { class: "row between", style: "flex-wrap:nowrap;align-items:flex-start" },
        h("div", {}, h("div", { style: "font-weight:600" }, cap(i.type)),
          i.bottle ? h("div", { class: "small muted" }, i.bottle + (i.opened ? " (open)" : "")) : null,
          i.where ? h("div", { class: "small", style: "color:var(--gold)" }, "📍 " + i.where) : null),
        h("div", { style: "font-weight:700;white-space:nowrap" }, i.ml ? `${i.ml * qty} ml` : (i.amount || ""))))),
      r.method ? h("div", { style: "margin-top:10px;white-space:pre-line" }, r.method.replace(/\s(\d+)\.\s/g, "\n$1. ")) : null,
      r.garnish ? h("div", { class: "small muted", style: "margin-top:6px" }, "Garnish: " + r.garnish) : null);
  }

  /* ---------------------------------------------------------------- bar screen: tap and cocktails */

  async function viewBar() {
    C.page("Bar");
    const main = document.querySelector("main");
    const [{ taps }, ck, beers] = await Promise.all([
      api("api/taps"), api("api/cocktails"), api("api/wines?category=beer&stock=any").catch(() => ({ wines: [] }))]);
    main.append(...taps.map(t => tapCard(t, beers.wines)), cocktailsCard(ck));
    C.onScan(code => { location.hash = "#/stock"; setTimeout(() => C.handleScan(code), 50); });
  }

  function tapCard(t, beers) {
    const pick = h("select", {}, h("option", { value: "" }, "Nothing on tap"),
      beers.map(b => h("option", { value: b.id, selected: t.item && t.item.id === b.id }, [b.producer, b.name].filter(Boolean).join(" "))));
    const keg = h("select", {}, [[20000, "20 litre keg"], [30000, "30 litre keg"], [50000, "50 litre keg"], [5000, "5 litre mini keg"]]
      .map(([v, l]) => h("option", { value: v, selected: Math.round(t.keg_ml) === v }, l)));
    const pct = t.item ? Math.round(100 * t.left_ml / t.keg_ml) : 0;
    return h("div", { class: "card stack" },
      h("h3", {}, "Draught · " + t.name),
      t.item
        ? h("div", {}, h("div", { style: "font-size:20px;font-weight:700" }, [t.item.producer, t.item.name].filter(Boolean).join(" ")),
            h("div", { class: "muted small" }, `About ${t.left_pints} pints left (${pct}%)`),
            h("div", { style: "height:10px;border-radius:6px;background:#3a302d;margin-top:8px;overflow:hidden" },
              h("div", { style: `height:100%;width:${pct}%;background:${pct < 15 ? "var(--red)" : "var(--gold)"}` })))
        : h("div", { class: "muted" }, "Nothing on tap. Add the beer under Stock first (category Beer), then choose it here."),
      h("div", { class: "grid2" }, h("div", {}, h("label", {}, "On tap"), pick), h("div", {}, h("label", {}, "Keg size"), keg)),
      h("div", { class: "row" },
        h("button", { class: "primary", onclick: async () => {
          try { await api(`api/taps/${t.id}`, { method: "PATCH", body: { item_id: pick.value ? +pick.value : 0, keg_ml: +keg.value, new_keg: true } }); toast("New keg on"); viewBar(); }
          catch (e) { toast(e.message, true); } } }, "New keg on"),
        h("button", { onclick: async () => {
          try { await api(`api/taps/${t.id}`, { method: "PATCH", body: { item_id: pick.value ? +pick.value : 0, keg_ml: +keg.value } }); toast("Saved"); viewBar(); }
          catch (e) { toast(e.message, true); } } }, "Save without resetting")));
  }

  function cocktailsCard(ck) {
    const gen = h("button", { class: "gold", onclick: async () => {
      gen.disabled = true; gen.textContent = "Claude is writing cocktails…";
      try { const r = await api("api/cocktails/generate", { method: "POST", body: { count: 8 } }); toast(r.added ? `${r.added} new cocktails` : "No new cocktails this time"); viewBar(); }
      catch (e) { toast(e.message, true); gen.disabled = false; gen.textContent = "✨ Ask Claude for cocktails"; }
    } }, "✨ Ask Claude for cocktails");
    const list = ck.cocktails.length ? h("div", { class: "list" }, ck.cocktails.map(c => {
      const sw = h("input", { type: "checkbox", checked: c.active });
      sw.addEventListener("change", () => api(`api/cocktails/${c.id}`, { method: "PATCH", body: { active: sw.checked } }).then(() => toast(sw.checked ? "On the menu" : "Off the menu")));
      return h("div", { class: "item" },
        h("div", { class: "grow" },
          h("div", { class: "title" }, c.name, c.special ? h("span", { class: "pill", style: "margin-left:8px" }, "Special") : null),
          h("div", { class: "sub" }, c.available ? c.ingredients.filter(i => i.ml).map(i => i.type).join(", ")
                                                  : "Can't make now: no " + c.missing.join(", "))),
        h("label", { class: "switch", title: "On the menu" }, sw, h("span")),
        h("button", { class: "small danger", onclick: async () => {
          if (!(await C.confirmBox(`Delete ${c.name}?`, "Delete"))) return;
          await api(`api/cocktails/${c.id}`, { method: "DELETE" }); viewBar(); } }, "✕"));
    })) : h("div", { class: "muted" }, "No cocktails yet. Scan in your spirits and mixers, then ask Claude.");
    return h("div", { class: "card stack" },
      h("div", { class: "row between" }, h("h3", { style: "margin:0" }, `Cocktails (${ck.cocktails.length})`), gen),
      h("div", { class: "muted small" }, "Claude only uses what's in stock: " + (ck.types.length ? ck.types.join(", ") : "nothing yet") + "."),
      list);
  }

  C.viewOrders = viewOrders;
  C.viewBar = viewBar;
  C.serviceEvent = function (msg) {
    if (msg.type === "orders" && (document.querySelector("main") || {}).dataset && document.querySelector("main").dataset.view === "Orders") {
      const list = document.querySelector("main .list");
      if (list) drawOrders(list); else viewOrders();
    } else if (msg.type === "orders") {
      // Not on the Orders screen: still chime, and show a nudge.
      api("api/orders").then(r => {
        const fresh = r.orders.filter(o => !seen.has(o.id));
        if (fresh.length) { chime(); fresh.forEach(o => seen.add(o.id)); toast(`New order from ${fresh[0].guest || "a guest"}`); }
      }).catch(() => {});
    }
  };
})();
