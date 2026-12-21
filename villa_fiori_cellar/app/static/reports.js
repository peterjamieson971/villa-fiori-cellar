/* The Cellar's Reports: every wine with search and filters, what to drink now, what the overnight research did,
   stock by type, and anything that needs a look. Uses the admin page's helpers (h, api, page, toast). */
(function () {
  const W = window.Cellar = window.Cellar || {};
  const WIN = { past: ["Past its best", "#ff453a"], soon: ["Drink soon", "#ff9f0a"], peak: ["At its peak", "#1f9d55"],
    ready: ["Ready", "#30d158"], young: ["Too young", "#0a84ff"], "": ["No window yet", "#636366"] };
  const BADGE = { special: ["Special", "#bf5af2"], acclaimed: ["Critically acclaimed", "#ffd60a"], award: ["Award winner", "#ff9f0a"], notable: ["Notable producer", "#64d2ff"] };
  const pill = (t, c) => h("span", { class: "pill", style: `background:${c}2e;color:${c};font-weight:600` }, t);
  const title = r => [r.producer, r.name && r.name !== r.producer ? r.name : "", r.vintage].filter(Boolean).join(" ");
  const money = v => v == null ? "" : "£" + Number(v).toFixed(v % 1 ? 2 : 0);
  const usd = v => v == null ? "—" : "$" + Number(v).toFixed(Number(v) < 1 ? 3 : 2);
  const when = t => t ? new Date(t * 1000).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";

  // A small bar showing the window, with today's position marked.
  function windowBar(r, year) {
    const yr = v => { const m = String(v || "").match(/(19|20)\d\d/); return m ? +m[0] : null; };
    const f = yr(r.drink_from), t = yr(r.drink_to);
    if (!f || !t || t <= f) return h("span", { class: "muted small" }, r.window_text || "");
    const lo = Math.min(f, year) - 1, hi = Math.max(t, year) + 1, span = hi - lo, pc = y => ((y - lo) / span) * 100;
    const pf = yr(r.peak_from), pt = yr(r.peak_to);
    const bar = h("div", { class: "rep-wbar", title: `${f}–${t}${pf && pt ? `, peak ${pf}–${pt}` : ""}` },
      h("i", { class: "win", style: `left:${pc(f)}%;width:${pc(t) - pc(f)}%` }),
      pf && pt ? h("i", { class: "peak", style: `left:${pc(pf)}%;width:${Math.max(2, pc(pt) - pc(pf))}%` }) : null,
      h("i", { class: "now", style: `left:${pc(year)}%` }));
    return h("div", { class: "rep-wcell" }, bar, h("span", { class: "muted small" }, `${f}–${t}`));
  }

  function row(r, year) {
    const [wt, wc] = WIN[r.window] || WIN[""];
    return h("a", { class: "rep-row", href: "#/wine/" + r.id },
      r.label_image ? h("img", { src: "api/labels/" + r.label_image, alt: "" }) : h("span", { class: "rep-noimg" }, "🍷"),
      h("div", { class: "grow", style: "min-width:0" },
        h("div", { class: "rep-t" }, title(r) || "Unnamed"),
        h("div", { class: "rep-chips" }, r.type_label ? h("span", { class: "chip" }, r.type_label) : null,
          r.main_grape ? h("span", { class: "chip" }, r.blend || r.main_grape) : null,
          r.region || r.country ? h("span", { class: "muted small" }, [r.region, r.country].filter(Boolean).join(", ")) : null,
          r.alcohol_free ? pill("0.0%", "#64d2ff") : null, r.badges.map(b => pill(...BADGE[b])),
          r.score ? h("span", { class: "muted small" }, `${r.score} pts`) : null)),
      h("div", { class: "rep-w" }, pill(wt, wc), windowBar(r, year)),
      h("div", { class: "rep-s" }, h("b", {}, r.in_stock), h("span", { class: "muted small" }, r.open ? `${r.open} open` : r.in_stock === 1 ? "bottle" : "bottles"),
        r.where.length ? h("span", { class: "muted small rep-where" }, r.where.join(", ")) : null));
  }

  // ---------------------------------------------------------------- filters
  const BLANK = { q: "", type: "", grape: "", country: "", window: "", badge: "", af: "", stock: "in", from: "", to: "", price: "", open: "", conf: "", sort: "urgency" };
  function applyFilters(rows, f) {
    const q = (f.q || "").toLowerCase().split(/\s+/).filter(Boolean);
    const yr = v => { const m = String(v || "").match(/(19|20)\d\d/); return m ? +m[0] : null; };
    let out = rows.filter(r => {
      if (f.stock === "in" && !r.in_stock) return false;
      if (f.type && r.wine_type !== f.type) return false;
      if (f.grape && !(r.blend || r.main_grape || "").toLowerCase().includes(f.grape.toLowerCase())) return false;
      if (f.country && r.country !== f.country) return false;
      if (f.window && r.window !== f.window) return false;
      if (f.badge && !r.badges.includes(f.badge)) return false;
      if (f.af === "yes" && !r.alcohol_free) return false;
      if (f.open === "open" && !r.open) return false;
      if (f.open === "closed" && r.open) return false;
      if (f.conf === "low" && !(r.confidence === "low" || r.window_basis === "estimated" || !r.window)) return false;
      if (f.from && (yr(r.vintage) || 0) < +f.from) return false;
      if (f.to && (yr(r.vintage) || 9999) > +f.to) return false;
      if (f.price === "u15" && !(r.price != null && r.price < 15)) return false;
      if (f.price === "15to40" && !(r.price != null && r.price >= 15 && r.price <= 40)) return false;
      if (f.price === "o40" && !(r.price != null && r.price > 40)) return false;
      if (q.length) {
        const hay = [title(r), r.type_label, r.main_grape, r.blend, r.region, r.country, r.tasting_notes, r.food_pairing, r.acclaim.join(" "), r.where.join(" ")].join(" ").toLowerCase();
        if (!q.every(w => hay.includes(w))) return false;
      }
      return true;
    });
    const by = {
      urgency: (a, b) => a.urgency - b.urgency || b.badges.length - a.badges.length || (a.drink_to || "9999").localeCompare(b.drink_to || "9999"),
      vintage: (a, b) => String(b.vintage).localeCompare(String(a.vintage)),
      score: (a, b) => (b.score || 0) - (a.score || 0),
      price: (a, b) => (b.price || 0) - (a.price || 0),
      added: (a, b) => (b.created_at || 0) - (a.created_at || 0),
      name: (a, b) => title(a).localeCompare(title(b)),
    }[f.sort] || (() => 0);
    return out.sort(by);
  }

  function csv(rows) {
    const cols = [["Producer", "producer"], ["Wine", "name"], ["Vintage", "vintage"], ["Type", "type_label"], ["Main grape", "main_grape"], ["Blend", "blend"],
      ["Region", "region"], ["Country", "country"], ["ABV", "abv"], ["Alcohol-free", r => r.alcohol_free ? "Yes" : ""], ["Drink from", "drink_from"], ["Drink until", "drink_to"],
      ["Peak from", "peak_from"], ["Peak until", "peak_to"], ["Status", r => (WIN[r.window] || WIN[""])[0]], ["Basis", "window_basis"], ["Confidence", "confidence"],
      ["Acclaim", r => r.acclaim.join("; ")], ["Badges", r => r.badges.map(b => BADGE[b][0]).join("; ")], ["In stock", "in_stock"], ["Open", "open"],
      ["Where", r => r.where.join("; ")], ["Price", "price"], ["Value", "value"]];
    const esc = v => { const s = v == null ? "" : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    const lines = [cols.map(c => c[0]).join(",")].concat(rows.map(r => cols.map(([, k]) => esc(typeof k === "function" ? k(r) : r[k])).join(",")));
    const a = h("a", { href: URL.createObjectURL(new Blob(["\ufeff" + lines.join("\n")], { type: "text/csv" })), download: `cellar-wines-${new Date().toISOString().slice(0, 10)}.csv` });
    document.body.append(a); a.click(); a.remove();
  }

  // ---------------------------------------------------------------- tabs
  async function viewReports(tab) {
    tab = tab || "wines";
    sessionStorage.setItem("rep_back", "#/reports/" + tab);
    const data = await api("api/reports/wines");
    const tabs = [["wines", "All wines"], ["drink", `Drink now (${data.counts.past + data.counts.soon})`], ["overnight", "Overnight research"],
      ["stock", "Stock"], ["look", `Needs a look (${data.counts.needs_look})`]];
    const bar = h("div", { class: "rep-tabs" }, tabs.map(([k, l]) => h("a", { class: "chip" + (k === tab ? " on" : ""), href: "#/reports/" + k }, l)));
    const body = h("div", { class: "stack" });
    page("Reports", counters(data), bar, body);
    if (tab === "wines") winesTab(body, data);
    else if (tab === "drink") drinkTab(body, data);
    else if (tab === "overnight") await overnightTab(body);
    else if (tab === "stock") await stockTab(body, data);
    else if (tab === "look") lookTab(body, data);
  }

  function counters(d) {
    const c = d.counts;
    const box = (n, l, col, hash) => h("a", { class: "rep-count", href: hash, style: `--c:${col}` }, h("b", {}, n), h("span", {}, l));
    return h("div", { class: "rep-counts" }, box(c.past, "Past best", "#ff453a", "#/reports/drink"), box(c.soon, "Drink soon", "#ff9f0a", "#/reports/drink"),
      box(c.peak, "At peak", "#1f9d55", "#/reports/drink"), box(c.ready, "Ready", "#30d158", "#/reports/wines"), box(c.young, "Too young", "#0a84ff", "#/reports/wines"),
      box(c.open, "Open bottles", "#bf5af2", "#/levels"));
  }

  function winesTab(body, data) {
    const f = Object.assign({}, BLANK, JSON.parse(sessionStorage.getItem("rep_filters") || "{}"));
    const countries = [...new Set(data.wines.map(r => r.country).filter(Boolean))].sort();
    const grapes = [...new Set(data.wines.flatMap(r => (r.blend || r.main_grape || "").split(", ")).filter(Boolean))].sort();
    const sel = (k, opts, label) => { const s = h("select", { title: label }, opts.map(([v, l]) => h("option", { value: v, selected: f[k] === v }, l)));
      s.addEventListener("change", () => { f[k] = s.value; draw(); }); return s; };
    const num = (k, ph) => { const i = h("input", { value: f[k], placeholder: ph, inputmode: "numeric", style: "width:80px" });
      i.addEventListener("input", () => { f[k] = i.value.trim(); draw(); }); return i; };
    const search = h("input", { value: f.q, placeholder: "Search producer, grape, region, notes, shelf…", class: "rep-search" });
    search.addEventListener("input", () => { f.q = search.value; clearTimeout(search.t); search.t = setTimeout(draw, 120); });
    const views = data.views || [];
    const viewSel = h("select", {}, h("option", { value: "" }, views.length ? "Saved views…" : "No saved views yet"), views.map((v, i) => h("option", { value: i }, v.name)));
    viewSel.addEventListener("change", () => {
      if (viewSel.value === "") return;
      sessionStorage.setItem("rep_filters", JSON.stringify(Object.assign({}, BLANK, views[+viewSel.value].filters)));
      viewReports("wines");
    });
    const save = h("button", { class: "small", onclick: async () => {
      const name = prompt("Name this view (e.g. Fizz for Christmas)"); if (!name) return;
      views.push({ name, filters: Object.assign({}, f) }); await api("api/reports/views", { method: "PUT", body: { views } }); toast("View saved"); viewReports("wines");
    } }, "Save view");
    const list = h("div", { class: "rep-list" });
    const count = h("span", { class: "muted small" });
    const filters = h("div", { class: "card rep-filters" },
      h("div", { class: "row", style: "gap:8px;flex-wrap:wrap" }, search, viewSel, save,
        h("button", { class: "small ghost", onclick: () => { Object.assign(f, BLANK); sessionStorage.removeItem("rep_filters"); viewReports("wines"); } }, "Clear"),
        h("button", { class: "small", onclick: () => csv(applyFilters(data.wines, f)) }, "Download spreadsheet")),
      h("div", { class: "row", style: "gap:8px;flex-wrap:wrap;margin-top:10px" },
        sel("type", [["", "Any type"], ...data.types]), sel("grape", [["", "Any grape"], ...grapes.map(g => [g, g])]),
        sel("country", [["", "Any country"], ...countries.map(c => [c, c])]),
        sel("window", [["", "Any window"], ["past", "Past its best"], ["soon", "Drink soon"], ["peak", "At its peak"], ["ready", "Ready"], ["young", "Too young"]]),
        sel("badge", [["", "Any mark"], ["special", "Special"], ["acclaimed", "Critically acclaimed"], ["award", "Award winner"], ["notable", "Notable producer"]]),
        sel("af", [["", "With or without alcohol"], ["yes", "Alcohol-free only"]]),
        sel("open", [["", "Open or not"], ["open", "Open bottles"], ["closed", "Unopened"]]),
        sel("price", [["", "Any price"], ["u15", "Under £15"], ["15to40", "£15–£40"], ["o40", "Over £40"]]),
        sel("conf", [["", "Any research"], ["low", "Estimated or unsure"]]),
        sel("stock", [["in", "In stock"], ["all", "Including drunk"]]),
        h("span", { class: "muted small" }, "Vintage"), num("from", "from"), num("to", "to"),
        sel("sort", [["urgency", "Sort: drink first"], ["vintage", "Sort: vintage"], ["score", "Sort: score"], ["price", "Sort: price"], ["added", "Sort: newest"], ["name", "Sort: name"]]),
        count));
    body.append(filters, list);
    function draw() {
      sessionStorage.setItem("rep_filters", JSON.stringify(f));
      const rows = applyFilters(data.wines, f);
      count.textContent = `${rows.length} wine${rows.length === 1 ? "" : "s"} · ${rows.reduce((a, r) => a + r.in_stock, 0)} bottles · ${money(rows.reduce((a, r) => a + (r.value || 0), 0))}`;
      list.innerHTML = "";
      if (!rows.length) { list.append(h("div", { class: "card muted" }, "Nothing matches those filters.")); return; }
      rows.slice(0, 400).forEach(r => list.append(row(r, data.year)));
    }
    draw();
  }

  function drinkTab(body, data) {
    body.append(h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Open next"),
      data.tonight.length ? data.tonight.map(r => h("div", { class: "row between" }, h("a", { href: "#/wine/" + r.id }, title(r)), h("span", { class: "muted small" }, r.reason)))
        : h("div", { class: "muted" }, "Nothing urgent: everything is in its window.")));
    const groups = [["past", "Past its best"], ["soon", "In its last year"], ["peak", "At its peak"]];
    groups.forEach(([k, l]) => {
      const rows = data.drink_now.filter(r => r.window === k).concat(data.wines.filter(r => r.in_stock && r.window === k && !data.drink_now.some(d => d.id === r.id)));
      if (rows.length) body.append(h("h3", { class: "rep-h" }, `${l} (${rows.length})`), h("div", { class: "rep-list" }, rows.map(r => row(r, data.year))));
    });
  }

  async function overnightTab(body) {
    const [st, ch] = await Promise.all([api("api/curate"), api("api/curate/changes?days=14")]);
    const last = st.last;
    const runN = h("input", { value: "5", inputmode: "numeric", style: "width:70px" });
    const runBtn = h("button", { class: "primary", onclick: async () => {
      runBtn.disabled = true;
      try { const r = await api("api/curate/run?limit=" + (parseInt(runN.value, 10) || 5), { method: "POST" });
        toast(r.started ? "Started: refresh in a minute or two to see what it did" : "Already running"); }
      catch (e) { toast(e.message, true); } runBtn.disabled = false;
    } }, "Run now");
    const limit = h("input", { value: st.limit, inputmode: "numeric", style: "width:70px" });
    const hour = h("input", { value: st.hour, inputmode: "numeric", style: "width:60px" });
    const on = h("input", { type: "checkbox", checked: st.enabled });
    const pIn = h("input", { value: st.prices.price_in, style: "width:70px" }), pOut = h("input", { value: st.prices.price_out, style: "width:70px" }), pS = h("input", { value: st.prices.price_search, style: "width:70px" });
    const saveSet = h("button", { class: "small", onclick: async () => {
      await api("api/curate", { method: "PUT", body: { enabled: on.checked, limit: parseInt(limit.value, 10) || 25, hour: parseInt(hour.value, 10) || 2,
        price_in: parseFloat(pIn.value) || 0, price_out: parseFloat(pOut.value) || 0, price_search: parseFloat(pS.value) || 0 } });
      toast("Saved");
    } }, "Save");
    const runs = st.runs || [];
    const month = runs.filter(r => r.at > Date.now() / 1000 - 30 * 86400);
    body.append(
      h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Morning summary"),
        last ? h("div", {}, `${last.source || "Nightly research"} · ${when(last.at)}: ${last.checked} wines checked, ${last.updated} updated`
          + (last.errors ? `, ${last.errors} failed` : "") + (last.soon && last.soon.length ? `. Now drink soon: ${last.soon.join(", ")}` : "")
          + (last.past && last.past.length ? `. Now past their best: ${last.past.join(", ")}` : "") + ".")
          : h("div", { class: "muted" }, "The research hasn't run yet. It runs nightly, or press Run now."),
        h("div", { class: "muted small" }, `${st.waiting} wines waiting for research. ` + (st.route === "direct"
          ? `Researching straight through the Anthropic API (${st.model}), so costs are counted.`
          : "Researching through Home Assistant: add an Anthropic API key in the add-on's Configuration to see costs.")),
        st.running ? h("div", { class: "pill" }, "Running now…") : null),
      h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Run it and set it"),
        h("div", { class: "row", style: "gap:10px;flex-wrap:wrap;align-items:center" }, h("span", {}, "Research the next"), runN, h("span", {}, "wines"), runBtn),
        h("div", { class: "row", style: "gap:10px;flex-wrap:wrap;align-items:center" },
          h("label", { class: "row", style: "gap:6px;align-items:center" }, on, "Run every night"), h("span", {}, "at"), hour, h("span", {}, ":00, up to"), limit, h("span", {}, "wines")),
        h("div", { class: "row", style: "gap:10px;flex-wrap:wrap;align-items:center" }, h("span", { class: "muted small" }, "Cost rates ($): per million tokens in"), pIn,
          h("span", { class: "muted small" }, "out"), pOut, h("span", { class: "muted small" }, "per 1,000 searches"), pS, saveSet)),
      h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Runs and costs"),
        runs.length ? [h("div", { class: "muted small" }, `Last 30 days: ${month.reduce((a, r) => a + r.checked, 0)} wines, estimated ${usd(month.reduce((a, r) => a + (r.cost || 0), 0))}`),
          h("table", { class: "rep-table" }, h("tr", {}, ["When", "Run", "Wines", "Updated", "Searches", "Tokens", "Est. cost"].map(t => h("th", {}, t))),
            runs.slice(0, 20).map(r => h("tr", {}, h("td", {}, when(r.at)), h("td", {}, r.source || ""), h("td", {}, r.checked), h("td", {}, r.updated),
              h("td", {}, r.usage ? r.usage.searches : ""), h("td", {}, r.usage ? Math.round((r.usage.input + r.usage.output) / 1000) + "k" : ""),
              h("td", {}, r.route === "direct" ? usd(r.cost) : "via HA")))) ] : h("div", { class: "muted" }, "No runs yet.")),
      h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, `What it changed (last 14 days: ${ch.changes.length})`),
        ch.changes.length ? h("table", { class: "rep-table" }, h("tr", {}, ["When", "Wine", "What", "From", "To", ""].map(t => h("th", {}, t))),
          ch.changes.slice(0, 200).map(c => h("tr", { style: c.undone ? "opacity:.5" : "" }, h("td", {}, when(c.at)),
            h("td", {}, h("a", { href: "#/wine/" + c.wine_id }, [c.producer, c.name, c.vintage].filter(Boolean).join(" "))),
            h("td", {}, c.field.replace(/_/g, " ")), h("td", { class: "muted small" }, String(c.old || "—").slice(0, 40)), h("td", { class: "small" }, String(c.new || "—").slice(0, 60)),
            h("td", {}, c.undone ? "undone" : h("button", { class: "small ghost", onclick: async () => { await api(`api/changes/${c.id}/undo`, { method: "POST" }); toast("Undone, and left alone from now on"); viewReports("overnight"); } }, "Undo")))))
          : h("div", { class: "muted" }, "Nothing changed yet.")));
  }

  async function stockTab(body, data) {
    const inS = data.wines.filter(r => r.in_stock);
    const group = (key, label) => {
      const m = {};
      inS.forEach(r => { const k = (typeof key === "function" ? key(r) : r[key]) || "Not set"; (m[k] = m[k] || { wines: 0, bottles: 0, value: 0 }); m[k].wines++; m[k].bottles += r.in_stock; m[k].value += r.value || 0; });
      return h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, label),
        h("table", { class: "rep-table" }, h("tr", {}, ["", "Wines", "Bottles", "Value"].map(t => h("th", {}, t))),
          Object.entries(m).sort((a, b) => b[1].bottles - a[1].bottles).map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", {}, v.wines), h("td", {}, v.bottles), h("td", {}, money(v.value))))));
    };
    body.append(h("div", { class: "rep-grid" }, group("type_label", "By type"), group(r => r.blend ? r.blend.split(", ")[0] : r.main_grape, "By main grape"),
      group("country", "By country"), group(r => r.where.length ? r.where[0].split(" · ")[0] : "Not on a shelf", "By depot"),
      group(r => r.alcohol_free ? "Alcohol-free" : "With alcohol", "Alcohol-free")));
    try {
      const op = await api("api/levels/open");
      body.append(h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Open bottles"),
        (op.bottles || []).length ? h("table", { class: "rep-table" }, h("tr", {}, ["Bottle", "Open for", "Left", "Note"].map(t => h("th", {}, t))),
          op.bottles.map(b => h("tr", {}, h("td", {}, b.title), h("td", {}, b.days_open != null ? `${Math.round(b.days_open)} days` : ""), h("td", {}, `${b.pct}%`),
            h("td", { style: b.flag ? "color:#ff9f0a" : "" }, b.flag || "")))) : h("div", { class: "muted" }, "Nothing open.")));
    } catch (_) { /* levels not available here */ }
    const since = Date.now() / 1000 - 7 * 86400;
    const added = data.wines.filter(r => r.created_at > since).sort((a, b) => b.created_at - a.created_at);
    if (added.length) body.append(h("h3", { class: "rep-h" }, `Added in the last week (${added.length})`), h("div", { class: "rep-list" }, added.map(r => row(r, data.year))));
  }

  function lookTab(body, data) {
    const rows = data.wines.filter(r => r.needs_look);
    body.append(h("div", { class: "muted" }, "Wines whose type Claude wasn't sure of, or whose drinking window is a low-confidence guess. Open one to check it; saving it marks it as yours."));
    body.append(rows.length ? h("div", { class: "rep-list" }, rows.map(r => row(r, data.year))) : h("div", { class: "card muted" }, "Nothing needs a look."));
  }

  W.viewReports = viewReports;
})();
