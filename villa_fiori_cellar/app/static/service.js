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

  let ordersTab = "queue";
  async function viewOrders() {
    C.page("Orders");
    const main = document.querySelector("main");
    const seg = h("div", { class: "row", style: "gap:8px;margin-bottom:12px" },
      [["queue", "Queue"], ["guests", "Guests"], ["tonight", "Tonight"], ["history", "Past sessions"]].map(([k, l]) =>
        h("button", { class: "small" + (ordersTab === k ? " primary" : ""), onclick: () => { ordersTab = k; viewOrders(); } }, l)));
    main.append(seg);
    C.onScan(code => { location.hash = "#/stock"; C.viewStock(); setTimeout(() => C.handleScan(code), 50); });
    const box = h("div", { class: ordersTab === "queue" ? "list" : "stack" }, h("div", { class: "spinner" }));
    main.append(box);
    if (ordersTab === "guests") return drawGuests(box);
    if (ordersTab === "tonight") return drawTonight(box);
    if (ordersTab === "history") return drawHistory(box);
    await drawOrders(box);
  }

  const clock = t => new Date(t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const sessionName = s => new Date(s.opened_at * 1000).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "short" })
    + `, ${clock(s.opened_at)}` + (s.closed_at ? `–${clock(s.closed_at)}` : " onwards");

  async function drawGuests(box) {
    let G;
    try { G = await api("api/guests"); } catch (e) { toast(e.message, true); return; }
    box.innerHTML = "";
    box.append(h("div", { class: "muted" }, `${G.online} on the Stagger Inn Wi-Fi with the menu open now · ${G.drinks} drinks ${G.session.open ? "this session" : "today"}`));
    if (!G.guests.length) { box.append(h("div", { class: "card muted" }, "No guests yet. They appear when they open the menu on their phone, or have a drink.")); return; }
    G.guests.forEach(g => box.append(h("div", { class: "card stack" },
      h("div", { class: "row between" },
        h("div", {}, h("div", { style: "font-size:20px;font-weight:700" }, (g.kind === "phone" ? "📱 " : "🍺 ") + (g.named ? g.name : "Someone (no name yet)")),
          h("div", { class: "muted small" }, [g.kind === "phone" ? `${g.device} on Stagger Inn` + (g.ip ? ` (${g.ip})` : "") : "At the bar · " + g.device,
            g.since ? "since " + clock(g.since) : "", g.waiting ? `${g.waiting} waiting` : ""].filter(Boolean).join(" · "))),
        h("div", { style: "text-align:right" }, h("div", { style: "font-size:22px;font-weight:700" }, `${g.drinks}`), h("div", { class: "muted small" }, "drinks"),
          g.online === true ? h("span", { class: "pill sparkling" }, "Here now") : g.kind === "phone" ? h("span", { class: "pill" }, "Seen " + ago(g.last_seen)) : null)),
      g.lines.length ? h("div", { class: "list" }, g.lines.slice().reverse().map(l => h("div", { class: "item" },
        h("div", { class: "grow" }, h("div", { class: "title" }, `${l.qty} × ${l.name}`), h("div", { class: "sub" }, `${l.serve} · ${l.via}`)),
        h("span", { class: "muted small" }, clock(l.at))))) : h("div", { class: "muted small" }, "Nothing ordered yet."))));
  }

  function journalCard(j) {
    const t = j.totals;
    return h("div", { class: "stack" },
      h("div", { class: "card" }, h("div", { class: "muted small" }, j.session.open ? `Open since ${clock(j.session.opened_at)}` : sessionName(j.session)),
        h("div", { class: "row", style: "gap:22px;margin-top:8px" }, [["drinks", t.drinks], ["guests", t.guests], ["orders", t.orders], ["poured on the handheld", t.handheld]].map(([l, n]) =>
          h("div", {}, h("div", { style: "font-size:28px;font-weight:700" }, String(n)), h("div", { class: "muted small" }, l))))),
      j.reorder.length ? h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, j.session.open ? "To buy (so far)" : "Reorder list"),
        h("div", { class: "list" }, j.reorder.map(b => h("div", { class: "item" }, h("div", { class: "grow" },
          h("div", { class: "title" }, (b.qty ? b.qty + " × " : "") + b.title), h("div", { class: "sub" }, b.why)))))) : null,
      j.drinks.length ? h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "What was drunk"),
        h("div", { class: "list" }, j.drinks.map(d => h("div", { class: "item" }, h("div", { class: "grow" }, h("div", { class: "title" }, d.name), h("div", { class: "sub" }, d.serve)),
          h("b", {}, String(d.qty)))))) : h("div", { class: "card muted" }, "Nothing poured yet."),
      j.guests.length ? h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Who had what"),
        h("div", { class: "list" }, j.guests.map(g => h("div", { class: "item" }, h("div", { class: "grow" }, h("div", { class: "title" }, g.name),
          h("div", { class: "sub" }, g.lines.map(l => `${l.qty} × ${l.name}`).join(", ") + " · " + g.via.join(", "))), h("b", {}, String(g.drinks)))))) : null,
      j.finished.length || j.opened.length ? h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Bottles"),
        h("div", { class: "list" }, [...j.finished.map(b => [b, "finished"]), ...j.opened.map(b => [b, "opened"])].map(([b, w]) =>
          h("div", { class: "item" }, h("div", { class: "grow" }, h("div", { class: "title" }, b.title), h("div", { class: "sub" }, `${b.qty} ${w}`)))))) : null);
  }

  async function drawTonight(box) {
    let data;
    try { data = await api("api/sessions"); } catch (e) { toast(e.message, true); return; }
    box.innerHTML = "";
    box.append(data.current ? journalCard(data.current)
      : h("div", { class: "card muted" }, "The bar's closed. Opening it starts a new session; closing it saves the journal under Past sessions."));
  }

  async function drawHistory(box) {
    let data;
    try { data = await api("api/sessions"); } catch (e) { toast(e.message, true); return; }
    box.innerHTML = "";
    const past = data.sessions.filter(s => s.closed_at);
    if (!past.length) { box.append(h("div", { class: "card muted" }, "No sessions closed yet.")); return; }
    const detail = h("div");
    box.append(h("div", { class: "list" }, past.map(s => h("button", { class: "item", style: "width:100%;text-align:left", onclick: async () => {
      detail.innerHTML = ""; detail.append(journalCard(await api("api/sessions/" + s.id))); detail.scrollIntoView({ behavior: "smooth" });
    } }, h("div", { class: "grow" }, h("div", { class: "title" }, sessionName(s)),
      h("div", { class: "sub" }, `${s.totals.drinks} drinks · ${s.totals.guests} guests` + (s.reorder ? ` · ${s.reorder} to buy` : ""))), "›"))), detail);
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
        h("div", {}, h("div", { style: "font-size:21px;font-weight:700" }, (o.phone ? "📱 " : "") + (o.guest || "Guest")),
          h("div", { class: "muted small" }, `${o.via ? o.via + " · " : ""}#${o.id} · ${ago(o.created_at)}`)),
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
    const [{ taps }, ck, kegs] = await Promise.all([
      api("api/taps"), api("api/cocktails"), api("api/wines?category=keg&stock=in").catch(() => ({ wines: [] }))]);
    main.append(...taps.map(t => t.kind === "slushy" ? slushyCard(t, ck.cocktails) : tapCard(t, kegs.wines)), cocktailsCard(ck));
    C.onScan(code => { location.hash = "#/stock"; setTimeout(() => C.handleScan(code), 50); });
  }

  function tapCard(t, kegs) {
    const pct = t.item ? Math.round(100 * t.left_ml / t.keg_ml) : 0;
    const litres = (t.left_ml / 1000).toFixed(1);
    const name = it => [it.producer, it.name && it.name !== it.producer ? it.name : ""].filter(Boolean).join(" ");
    const spare = kegs.reduce((a, k) => a + k.in_stock, 0);

    // The PerfectDraft shows litres left on its screen: let staff copy that number across.
    const left = h("input", { type: "number", inputmode: "decimal", step: "0.1", min: "0", max: "6", value: t.item ? litres : "", style: "max-width:110px" });
    const setLeft = h("button", { onclick: async () => {
      const v = parseFloat(left.value);
      if (isNaN(v) || v < 0 || v > 6) { toast("Enter litres between 0 and 6", true); return; }
      try { await api(`api/taps/${t.id}`, { method: "PATCH", body: { adjust_left_ml: Math.round(v * 1000) } }); toast("Level set"); viewBar(); }
      catch (e) { toast(e.message, true); } } }, "Set");

    const store = kegs.length
      ? h("div", { class: "list" }, kegs.map(k => h("div", { class: "item" },
          h("div", { class: "grow" }, h("div", { class: "title" }, name(k)),
            h("div", { class: "sub" }, [k.style, `${k.in_stock} in the store`].filter(Boolean).join(" · "))),
          h("button", { class: "small primary", onclick: async () => {
            const msg = t.item && t.left_ml > 200
              ? `Swap to ${name(k)}? The current keg still has about ${litres} L, and it will be taken off the menu.`
              : `Put ${name(k)} on the PerfectDraft? One keg comes out of the store.`;
            if (!(await C.confirmBox(msg, "Put on tap"))) return;
            try { await api(`api/taps/${t.id}`, { method: "PATCH", body: { item_id: k.id, new_keg: true, from_stock: true } }); toast(`${name(k)} on tap`); viewBar(); }
            catch (e) { toast(e.message, true); } } }, "Put on tap"))))
      : h("div", { class: "muted small" }, "No kegs in the store. Scan a keg in under Stock in & out and choose \u201cPerfectDraft keg\u201d as its type.");

    return h("div", { class: "card stack" },
      h("div", { class: "row between" }, h("h3", { style: "margin:0" }, "PerfectDraft"),
        h("button", { class: "small", onclick: () => C.printLabels("taps=1") }, "🖨️ Print the machine's label")),
      h("div", { class: "muted small" }, `Stick label ${t.code} on the PerfectDraft. Scanning it serves the next draught.`),
      t.item
        ? h("div", {}, h("div", { style: "font-size:20px;font-weight:700" }, name(t.item)),
            h("div", { class: "muted small" }, `${litres} L left · about ${t.left_pints} pints (${pct}%)`),
            h("div", { style: "height:10px;border-radius:6px;background:#3a302d;margin-top:8px;overflow:hidden" },
              h("div", { style: `height:100%;width:${pct}%;background:${pct < 20 ? "var(--red)" : "var(--gold)"}` })))
        : h("div", { class: "muted" }, "Nothing on tap."),
      t.item ? h("div", {}, h("label", {}, "Litres left on the machine's screen"), h("div", { class: "row" }, left, setLeft)) : null,
      h("div", { class: "row between", style: "margin-top:6px" }, h("b", {}, "Keg store"), h("span", { class: "muted small" }, `${spare} spare`)),
      store,
      t.item ? h("button", { class: "small ghost", onclick: async () => {
        if (!(await C.confirmBox("Take the keg off? Draught disappears from the guest menu.", "Take off"))) return;
        await api(`api/taps/${t.id}`, { method: "PATCH", body: { item_id: 0 } }); viewBar(); } }, "Keg finished, take it off") : null);
  }

  // A drink's picture: shown small, with "Find a picture" (Claude searches the web) and "Upload".
  function drinkPicture(image, search, save, after) {
    const box = h("div", { class: "row", style: "gap:10px;align-items:center;flex-wrap:nowrap" });
    const draw = (name, busy) => {
      box.innerHTML = "";
      box.append(name ? h("img", { src: "api/labels/" + name, alt: "", style: "width:64px;height:64px;border-radius:12px;object-fit:cover;flex:none" })
                      : h("div", { style: "width:64px;height:64px;border-radius:12px;background:var(--panel-2);display:flex;align-items:center;justify-content:center;font-size:24px;flex:none" }, "🖼️"));
      const find = h("button", { class: "small", disabled: !!busy, onclick: async () => {
        draw(name, true);
        try {
          const r = await search();
          let pick = r.image;
          if (r.options) { pick = await C.pickPicture(r.options); if (pick) await save(pick); }
          if (pick) { toast("Picture saved"); draw(pick); after && after(); } else draw(name);
        }
        catch (e) { toast(e.message, true); draw(name); }
      } }, busy ? "Searching… (up to a minute)" : name ? "🔎 Find another" : "🔎 Find a picture");
      const file = h("input", { type: "file", accept: "image/*", style: "display:none" });
      file.addEventListener("change", async () => {
        const f = file.files[0]; if (!f) return;
        try {
          const fd = new FormData(); fd.append("image", await C.shrink(f), "photo.jpg");
          const r = await api("api/pictures", { method: "POST", body: fd });
          await save(r.image); toast("Picture saved"); draw(r.image); after && after();
        } catch (e) { toast(e.message, true); }
      });
      box.append(h("div", { class: "row", style: "gap:6px" }, find, h("button", { class: "small ghost", onclick: () => file.click() }, "📷 Upload"), file));
    };
    draw(image);
    return box;
  }

  // The Ninja SLUSHi: what's in it now, a new batch (a cocktail from stock, or anything named), empty.
  function slushyCard(t, cocktails) {
    const pct = t.item ? Math.round(100 * t.left_ml / t.keg_ml) : 0;
    const pick = h("select", {}, h("option", { value: "" }, "Something else (type it below)"),
      cocktails.filter(c => c.available).map(c => h("option", { value: c.id }, c.name)));
    const name = h("input", { placeholder: "e.g. Irn-Bru slushy, Frosé" });
    const notes = h("input", { placeholder: "A line for the guest menu (optional)" });
    const litres = h("input", { type: "number", inputmode: "decimal", step: "0.1", min: "0.3", max: "4.5", value: (t.keg_ml / 1000).toFixed(1), style: "max-width:110px" });
    pick.addEventListener("change", () => { name.disabled = !!pick.value; if (pick.value) name.value = ""; });
    const start = h("button", { class: "primary", onclick: async () => {
      const v = parseFloat(litres.value);
      if (!pick.value && !name.value.trim()) { toast("Pick a cocktail or type a name", true); return; }
      if (isNaN(v) || v < 0.3 || v > 4.5) { toast("Enter litres between 0.3 and 4.5", true); return; }
      try {
        const r = await api(`api/taps/${t.id}`, { method: "PATCH", body: { new_keg: true, cocktail_id: pick.value ? +pick.value : null,
          label: name.value.trim() || null, notes: notes.value.trim(), keg_ml: Math.round(v * 1000) } });
        toast(`${r.item.name} in the slushy machine`); viewBar();
      } catch (e) { toast(e.message, true); } } }, t.item ? "Start a new batch" : "Start the batch");
    return h("div", { class: "card stack" },
      h("div", { class: "row between" }, h("h3", { style: "margin:0" }, t.name),
        h("button", { class: "small", onclick: () => C.printLabels("taps=1") }, "🖨️ Print the machine's label")),
      h("div", { class: "muted small" }, `Stick label ${t.code} on the slushy machine. Scanning it serves the next slushy.`),
      t.item ? drinkPicture(t.image, () => api(`api/taps/${t.id}/picture?choices=1`, { method: "POST" }),
        name => api(`api/taps/${t.id}`, { method: "PATCH", body: { image: name } })) : null,
      t.item && !t.image ? h("div", { class: "muted small" }, "A picture search starts by itself when a batch goes on. Give it a minute.") : null,
      t.item
        ? h("div", {}, h("div", { style: "font-size:20px;font-weight:700" }, t.item.name),
            h("div", { class: "muted small" }, `About ${t.left_glasses} glass${t.left_glasses === 1 ? "" : "es"} left · ${(t.left_ml / 1000).toFixed(1)} L (${pct}%)`),
            h("div", { style: "height:10px;border-radius:6px;background:#3a302d;margin-top:8px;overflow:hidden" },
              h("div", { style: `height:100%;width:${pct}%;background:linear-gradient(90deg,#5ac8fa,#ff9ad5)` })))
        : h("div", { class: "muted" }, "Empty."),
      h("b", { style: "margin-top:6px" }, t.item ? "New batch" : "What's going in?"),
      h("label", {}, "A cocktail from the menu (its spirits come off stock, scaled up to the batch)"), pick,
      h("label", {}, "Or name it"), name,
      h("label", {}, "Menu line"), notes,
      h("label", {}, "Litres in the machine (the Ninja SLUSHi takes up to 1.9)"), h("div", { class: "row" }, litres, start),
      t.item ? h("button", { class: "small ghost", onclick: async () => {
        if (!(await C.confirmBox(`Slushy machine empty? ${t.item.name} comes off the guest menu.`, "It's empty"))) return;
        await api(`api/taps/${t.id}`, { method: "PATCH", body: { empty: true } }); viewBar(); } }, "It's empty, take it off") : null);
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
      return h("div", { class: "item", style: "flex-wrap:wrap" },
        drinkPicture(c.label_image, () => api(`api/cocktails/${c.id}/picture?choices=1`, { method: "POST" }),
          name => api(`api/cocktails/${c.id}`, { method: "PATCH", body: { image: name } })),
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
      const list = ordersTab === "queue" ? document.querySelector("main > .list") : null;
      if (list) drawOrders(list);
      else if (ordersTab === "queue" || ordersTab === "guests" || ordersTab === "tonight") viewOrders();
    } else if (msg.type === "orders") {
      // Not on the Orders screen: still chime, and show a nudge.
      api("api/orders").then(r => {
        const fresh = r.orders.filter(o => !seen.has(o.id));
        if (fresh.length) { chime(); fresh.forEach(o => seen.add(o.id)); toast(`New order from ${fresh[0].guest || "a guest"}`); }
      }).catch(() => {});
    }
  };
})();
