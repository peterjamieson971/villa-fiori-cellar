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

  // How much is really left in a bottle that was marked finished: glasses for wine, fractions otherwise.
  function leftChoices(b) {
    const size = b.size_ml;
    if (b.category === "wine") {
      const out = [];
      for (let g = 1; g * 175 < size; g++) out.push([`${g} glass${g === 1 ? "" : "es"}`, g * 175]);
      return out.concat([["Nearly full", Math.round(size * 0.9)]]);
    }
    return [["A splash", Math.round(size * 0.1)], ["A quarter", Math.round(size * 0.25)], ["Half", Math.round(size * 0.5)],
            ["Three quarters", Math.round(size * 0.75)], ["Nearly full", Math.round(size * 0.9)]];
  }

  // Recently finished: bottles marked empty in the last week. If one wasn't, put it back with what's left.
  function finishedCard(F) {
    const ago = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 60 ? `${m} min ago` : m < 2160 ? `${Math.floor(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`; };
    const card = h("div", { class: "card stack" },
      h("div", { class: "row between" }, h("h3", { style: "margin:0" }, "Recently finished"),
        h("span", { class: "muted small" }, "Last 7 days · tap “Not empty” if there's still some left")));
    if (!F.bottles.length) { card.append(h("div", { class: "muted" }, "Nothing finished this week.")); return card; }
    card.append(h("div", { class: "list" }, F.bottles.map(b => h("div", { class: "item" },
      h("div", { class: "grow" }, h("div", { class: "title" }, b.title,
          b.run_out ? h("span", { class: "pill", style: "margin-left:8px;color:var(--red)" }, "Run out") : null),
        h("div", { class: "sub" }, [`Finished ${ago(b.removed_at)}`, b.where, b.run_out ? "none left in stock" : `${b.left_in_stock} more in stock`].filter(Boolean).join(" · "))),
      h("button", { class: "small", onclick: () => {
        const d = C.dialog(`How much is left in the ${b.title}?`,
          h("div", { class: "muted small", style: "margin-bottom:12px" }, "It goes back in stock as an open bottle, and back on the guest menu."),
          h("div", { class: "row", style: "gap:8px" }, leftChoices(b).map(([label, ml]) => h("button", { onclick: async () => {
            try { await api(`api/bottles/${b.bottle_id}/restore`, { method: "POST", body: { level_ml: ml } }); d.close(); toast(`${b.title} is back, with ${label.toLowerCase()} left`); viewLevels(); }
            catch (e) { toast(e.message, true); } } }, label))),
          h("div", { class: "row", style: "justify-content:flex-end;margin-top:16px" }, h("button", { class: "ghost", onclick: () => d.close() }, "Cancel")));
      } }, "Not empty")))));
    return card;
  }

  // Set what's really left in an open bottle (after a big pour, say).
  function adjustBottle(b) {
    const d = C.dialog(`How much is left in the ${b.title}?`,
      h("div", { class: "muted small", style: "margin-bottom:12px" }, `Now: about ${b.left_ml} ml (${b.pct}%).`),
      h("div", { class: "row", style: "gap:8px" }, leftChoices(b).map(([label, ml]) => h("button", { onclick: async () => {
        try { await api(`api/bottles/${b.bottle_id}/level`, { method: "POST", body: { level_ml: ml } }); d.close(); toast(`${b.title}: ${label.toLowerCase()} left`); viewLevels(); }
        catch (e) { toast(e.message, true); } } }, label))),
      h("div", { class: "row", style: "justify-content:flex-end;margin-top:16px" }, h("button", { class: "ghost", onclick: () => d.close() }, "Cancel")));
  }

  // What's open now: the PerfectDraft and slushy machine, then every opened bottle, how long it's been open,
  // when it was last poured, servings left, and anything worth checking.
  function openCard(O) {
    const since = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 60 ? `${m} min` : m < 2160 ? `${Math.floor(m / 60)} h` : `${Math.round(m / 1440)} days`; };
    const bar = (pct, colour) => h("div", { style: "height:8px;border-radius:5px;background:#3a302d;margin-top:6px;overflow:hidden" },
      h("div", { style: `height:100%;width:${pct}%;background:${colour}` }));
    const rows = [];
    O.machines.forEach(m => rows.push(h("div", { class: "item", style: "align-items:flex-start" },
      h("div", { class: "grow" }, h("div", { class: "title" }, m.empty ? `${m.name}: empty` : `${m.name}: ${m.title}`),
        m.empty ? null : [h("div", { class: "sub" }, `${m.servings_left} ${m.servings_left === 1 ? m.serving : m.serving === "glass" ? "glasses" : m.serving + "s"} left · on ${since(m.since)}`),
          bar(m.pct, m.kind === "slushy" ? "#5ac8fa" : "var(--gold)"),
          m.flag ? h("div", { class: "small", style: "color:var(--gold);margin-top:4px" }, "⚠️ " + m.flag) : null]),
      m.empty ? null : h("div", { style: "display:flex;flex-direction:column;align-items:flex-end;gap:8px" }, h("b", {}, m.pct + "%"),
        h("button", { class: "small danger", onclick: async () => {
          const what = m.kind === "slushy" ? `Slushy machine empty? ${m.title} comes off the guest menu.` : `Keg finished? ${m.title} comes off the guest menu until a new keg goes on.`;
          if (!(await C.confirmBox(what, m.kind === "slushy" ? "It's empty" : "Keg finished"))) return;
          try { await api(`api/taps/${m.id}`, { method: "PATCH", body: m.kind === "slushy" ? { empty: true } : { item_id: 0 } }); toast(m.kind === "slushy" ? "Slushy machine empty" : "Keg off"); viewLevels(); }
          catch (e) { toast(e.message, true); } } }, m.kind === "slushy" ? "Empty" : "Finished")))));
    const groups = [["wine", "🍷 Wine"], ["spirit", "🥃 Spirits"], ["mixer", "🧃 Mixers"], ["soft", "🥤 Soft drinks"], ["beer", "🍺 Beer"], ["cider", "🍏 Cider"]];
    groups.forEach(([cat, label]) => {
      const bs = O.bottles.filter(b => b.category === cat);
      if (!bs.length) return;
      rows.push(h("div", { class: "muted small", style: "margin-top:10px;font-weight:700" }, `${label} · ${bs.length} open`));
      bs.forEach(b => rows.push(h("div", { class: "item", style: "align-items:flex-start" },
        h("div", { class: "grow" }, h("div", { class: "title" }, b.title),
          h("div", { class: "sub" }, [b.servings_left != null ? `${b.servings_left} ${b.servings_left === 1 ? b.serving : b.serving === "glass" ? "glasses" : b.serving + "s"} left (${b.left_ml} ml)` : `${b.left_ml} ml left`,
            b.opened_at ? `open ${since(b.opened_at)}` : "opened before tracking began",
            b.last_poured_at ? `last poured ${since(b.last_poured_at)} ago` : "", b.where].filter(Boolean).join(" · ")),
          bar(b.pct, b.pct < 15 ? "var(--red)" : "var(--green)"),
          b.flag ? h("div", { class: "small", style: "color:var(--gold);margin-top:4px" }, "⚠️ " + b.flag) : null),
        h("div", { style: "display:flex;flex-direction:column;align-items:flex-end;gap:8px" }, h("b", {}, b.pct + "%"),
          h("div", { class: "row", style: "gap:6px;flex-wrap:nowrap" },
            h("button", { class: "small", onclick: () => adjustBottle(b) }, "Adjust"),
            h("button", { class: "small danger", onclick: async () => {
              if (!(await C.confirmBox(`Finished the ${b.title}? It comes off stock${b.category === "wine" ? " and off the guest menu" : ""}.`, "Finished"))) return;
              try { await api(`api/bottles/${b.bottle_id}/level`, { method: "POST", body: { level_ml: 0 } }); toast(`${b.title} finished`); viewLevels(); }
              catch (e) { toast(e.message, true); } } }, "Finished"))))));
    });
    return h("div", { class: "card stack" },
      h("div", { class: "row between" }, h("h3", { style: "margin:0" }, "Open now"),
        h("span", { class: "muted small" }, `${O.summary.open} bottle${O.summary.open === 1 ? "" : "s"} open` + (O.summary.flags ? ` · ${O.summary.flags} to check` : ""))),
      O.bottles.length || O.machines.length ? h("div", { class: "list" }, rows) : h("div", { class: "muted" }, "Nothing open."));
  }

  async function viewLevels() {
    C.page("Levels");
    const main = document.querySelector("main");
    main.append(h("div", { class: "spinner" }));
    let L, O, F;
    try { [L, O, F] = await Promise.all([api("api/levels"), api("api/levels/open"), api("api/levels/finished")]); } catch (e) { toast(e.message, true); return; }
    main.querySelectorAll(":scope > :not(.adm-title)").forEach(e => e.remove());
    main.append(openCard(O), finishedCard(F));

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
