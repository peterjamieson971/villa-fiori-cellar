/* Stock levels per location: what's where, what's low, and the restock list. */
"use strict";
(function () {
  const C = window.Cellar;
  const { h, api, toast } = C;
  const ICON = { wine: "🍷", beer: "🍺", cider: "🍏", keg: "🛢️", spirit: "🥃", mixer: "🧃", soft: "🥤" };

  function parDialog(row, depot, done) {
    const min = C.stepper(row.min ?? 0, 0, 999), target = C.stepper(row.target ?? 0, 0, 999);
    const d = C.dialog(`${row.title}`,
      h("div", { class: "muted small", style: "margin-bottom:10px" }, `${depot}: ${row.count} there now`),
      h("label", {}, "Top up when it drops below"), min,
      h("label", { style: "margin-top:10px" }, "Fill back up to"), target,
      h("div", { class: "muted small", style: "margin-top:8px" }, "Set both to 0 to stop tracking it here."),
      h("div", { class: "row", style: "justify-content:flex-end;margin-top:14px" },
        h("button", { onclick: () => d.close() }, "Cancel"),
        h("button", { class: "primary", onclick: async () => {
          try {
            await api("api/pars", { method: "PUT", body: { wine_id: row.wine_id, depot_id: row.depot_id, min_qty: min.value(), target_qty: target.value() } });
            d.close(); toast("Level saved"); done();
          } catch (e) { toast(e.message, true); }
        } }, "Save")));
  }

  async function viewLevels() {
    C.page("Levels");
    const main = document.querySelector("main");
    main.append(h("div", { class: "spinner" }));
    let L;
    try { L = await api("api/levels"); } catch (e) { toast(e.message, true); return; }
    main.innerHTML = "";

    // Restock list
    if (L.moves.length || L.buys.length) {
      main.append(h("div", { class: "card stack" },
        h("h3", { style: "margin:0" }, "Restock"),
        L.moves.map(m => h("div", { class: "item" },
          h("div", { class: "grow" }, h("div", { class: "title" }, `Move ${m.qty} × ${m.title}`),
            h("div", { class: "sub" }, `${m.from} → ${m.to}`)),
          h("button", { class: "small primary", onclick: async () => {
            try { const r = await api("api/levels/move", { method: "POST", body: { wine_id: m.wine_id, from_depot: m.from_depot, to_depot: m.to_depot, qty: m.qty } });
              toast(`Moved ${r.moved} to ${m.to}`); viewLevels(); }
            catch (e) { toast(e.message, true); } } }, "Moved ✓"))),
        L.buys.map(b => h("div", { class: "item" },
          h("div", { class: "grow" }, h("div", { class: "title" }, `Buy ${b.qty} × ${b.title}`),
            h("div", { class: "sub" }, `For ${b.for}. None spare anywhere else.`)),
          h("span", { class: "pill red" }, "Buy")))));
    } else if (L.depots.some(d => d.items.some(i => i.min != null))) {
      main.append(h("div", { class: "card", style: "text-align:center" }, "✓ Everything is at its level."));
    }

    if (!L.depots.length) { main.append(h("div", { class: "muted" }, "No depots yet. Add them under Depots & shelves.")); return; }
    L.depots.forEach(d => {
      const rows = d.items.map(r => Object.assign(r, { depot_id: d.id }));
      const card = h("div", { class: "card stack" },
        h("div", { class: "row between" },
          h("h3", { style: "margin:0" }, d.name, d.serve_first ? h("span", { class: "pill", style: "margin-left:8px" }, "Serves the bar") : null),
          d.low ? h("span", { class: "pill red" }, `${d.low} low`) : null),
        rows.length ? h("div", { class: "list" }, rows.map(r => {
          const pct = r.target ? Math.min(100, Math.round(100 * r.count / r.target)) : null;
          const colour = r.status === "empty" || r.status === "low" ? "var(--red)" : "var(--gold)";
          return h("button", { class: "item", style: "width:100%;text-align:left", onclick: () => parDialog(r, d.name, viewLevels) },
            h("span", { style: "font-size:22px" }, ICON[r.category] || "•"),
            h("div", { class: "grow" },
              h("div", { class: "title" }, r.title),
              r.min != null
                ? h("div", {}, h("div", { class: "sub" }, `${r.count} of ${r.target} · top up below ${r.min}`),
                    h("div", { style: "height:6px;border-radius:4px;background:#3a302d;margin-top:5px;overflow:hidden" },
                      h("div", { style: `height:100%;width:${pct}%;background:${colour}` })))
                : h("div", { class: "sub" }, "No level set. Tap to set one.")),
            h("span", { class: "count", style: r.status === "low" || r.status === "empty" ? "color:var(--red)" : "" }, r.count));
        })) : h("div", { class: "muted small" }, "Nothing here yet."));
      main.append(card);
    });

    const st = await api("api/settings").catch(() => null);
    if (st && C.mode === "admin") {
      const sw = h("input", { type: "checkbox", checked: st.level_alerts });
      sw.addEventListener("change", () => api("api/settings", { method: "PATCH", body: { level_alerts: sw.checked } }).then(() => toast(sw.checked ? "Alerts on" : "Alerts off")));
      main.append(h("label", { class: "row", style: "margin-top:6px;color:var(--text)" }, h("span", { class: "switch" }, sw, h("span")),
        "Send a phone alert when something drops below its level"));
    }
    C.onScan(code => { location.hash = "#/stock"; setTimeout(() => C.handleScan(code), 50); });
  }

  // On an item's page: how many in each depot, and its levels there.
  async function locationsCard(w) {
    const card = h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "By location"), h("div", { class: "spinner" }));
    api("api/pars?wine_id=" + w.id).then(({ depots }) => {
      card.lastChild.remove();
      if (!depots.length) { card.append(h("div", { class: "muted small" }, "No depots yet.")); return; }
      card.append(h("div", { class: "list" }, depots.map(d => {
        const r = { wine_id: w.id, depot_id: d.depot_id, title: C.wineTitle(w), count: d.count, min: d.min, target: d.target };
        const low = d.min != null && d.count < d.min;
        return h("button", { class: "item", style: "width:100%;text-align:left", onclick: () => parDialog(r, d.depot, () => C.route()) },
          h("span", { class: "pill " + d.kind }, d.kind === "fridge" ? "Fridge" : "Dry"),
          h("div", { class: "grow" }, h("div", { class: "title" }, d.depot),
            h("div", { class: "sub" }, d.min != null ? `Keep ${d.min}–${d.target}` : "No level set")),
          h("span", { class: "count", style: low ? "color:var(--red)" : "" }, d.count));
      })));
    }).catch(e => { card.lastChild.remove(); card.append(h("div", { class: "muted small" }, e.message)); });
    return card;
  }

  C.viewLevels = viewLevels;
  C.locationsCard = locationsCard;
})();
