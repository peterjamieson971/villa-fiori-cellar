/* The Cellar's Reports: every wine with search and filters, what to drink now, what the overnight research did,
   stock by type, and anything that needs a look. Uses the admin page's helpers (h, api, page, toast). */
(function () {
  const W = window.Cellar = window.Cellar || {};
  const WIN = { past: ["Past its best", "#ff453a"], soon: ["Drink soon", "#ff9f0a"], peak: ["At its peak", "#1f9d55"],
    ready: ["Ready", "#30d158"], young: ["Too young", "#0a84ff"], "": ["No window yet", "#636366"] };
  const TOM = { CLASS: "#30d158", PASS: "#ff9f0a", ARSE: "#ff453a" };
  const BADGE = { special: ["Special", "#bf5af2"], acclaimed: ["Critically acclaimed", "#ffd60a"], award: ["Award winner", "#ff9f0a"], notable: ["Notable producer", "#64d2ff"] };
  const pill = (t, c) => h("span", { class: "pill", style: `background:${c}2e;color:${c};font-weight:600` }, t);
  const title = r => [r.producer, r.name && r.name !== r.producer ? r.name : "", r.vintage].filter(Boolean).join(" ");
  const money = v => v == null ? "" : "£" + Number(v).toFixed(v % 1 ? 2 : 0);
  const usd = v => v == null ? "—" : "$" + Number(v).toFixed(Number(v) < 1 ? 3 : 2);
  const when = t => t ? new Date(t * 1000).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";

  // A small bar showing the window, with today's position marked.
  const yr = v => { const m = String(v || "").match(/(19|20)\d\d/); return m ? +m[0] : null; };
  function windowBar(r, year) {
    const f = yr(r.drink_from), t = yr(r.drink_to);
    if (!f && t) return h("div", { class: "rep-wcell" }, h("div", { class: "rep-wbar empty" }), h("span", { class: "rep-yrs" }, `to ${t}`));
    if (!f || !t || t < f) return h("div", { class: "rep-wcell" }, h("div", { class: "rep-wbar empty" }), h("span", { class: "rep-yrs" }, "—"));
    const lo = Math.min(f, year) - 1, hi = Math.max(t, year) + 1, span = hi - lo, pc = y => ((y - lo) / span) * 100;
    const pf = yr(r.peak_from), pt = yr(r.peak_to);
    const bar = h("div", { class: "rep-wbar", title: `Drink ${f}–${t}${pf && pt ? `, at its best ${pf}–${pt}` : ""}` },
      h("i", { class: "win", style: `left:${pc(f)}%;width:${Math.max(2, pc(t + 1) - pc(f))}%` }),
      pf && pt ? h("i", { class: "peak", style: `left:${pc(pf)}%;width:${Math.max(2, pc(pt + 1) - pc(pf))}%` }) : null,
      h("i", { class: "now", style: `left:${pc(year + 0.5)}%` }));
    return h("div", { class: "rep-wcell" }, bar, h("span", { class: "rep-yrs" }, f === t ? `${f}` : `${f}–${String(t).slice(2)}`));
  }
  const cleanAcc = t => String(t || "").replace(/\s*\(.*?\)\s*/g, " ").trim();

  function row(r, year) {
    const [wt, wc] = WIN[r.window] || WIN[""];
    const badges = r.badges.slice(0, 2).map(b => pill(...BADGE[b]));
    if (r.badges.length > 2) badges.push(h("span", { class: "muted small" }, `+${r.badges.length - 2}`));
    return h("a", { class: "rep-row", href: "#/wine/" + r.id },
      r.label_image ? h("img", { src: "api/labels/" + r.label_image, alt: "" }) : h("span", { class: "rep-noimg" }, "🍷"),
      h("div", { class: "rep-main" },
        h("div", { class: "rep-t" }, title(r) || "Unnamed", r.score ? h("span", { class: "rep-score" }, `${r.score}`) : null),
        h("div", { class: "rep-sub" }, [r.type_label, r.blend || r.main_grape, [r.region, r.country].filter(Boolean).join(", ")].filter(Boolean).join(" · ")),
        r.alcohol_free || badges.length || r.tom_verdict ? h("div", { class: "rep-chips" }, r.alcohol_free ? pill("0.0%", "#64d2ff") : null, badges,
          r.tom_verdict ? pill("Tom: " + r.tom_verdict, TOM[r.tom_verdict]) : null) : null),
      h("div", { class: "rep-w" }, h("span", { class: "rep-wpill", style: `--c:${wc}` }, wt), windowBar(r, year)),
      h("div", { class: "rep-s" }, h("div", {}, h("b", {}, r.in_stock), h("span", { class: "muted small" }, r.open ? ` · ${r.open} open` : r.in_stock === 1 ? " bottle" : " bottles")),
        r.where.length ? h("span", { class: "rep-where", title: r.where.join("\n") }, r.where[0].replace(/ · /, " › ") + (r.where.length > 1 ? ` +${r.where.length - 1}` : "")) : null));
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
      if (f.badge === "tom") { if (r.tom_verdict !== "CLASS") return false; }
      else if (f.badge === "tom_any") { if (!r.tom_verdict) return false; }
      else if (f.badge && !r.badges.includes(f.badge)) return false;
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
      ["Acclaim", r => r.acclaim.join("; ")], ["Badges", r => r.badges.map(b => BADGE[b][0]).join("; ")], ["Tom Gilbey", "tom_verdict"], ["In stock", "in_stock"], ["Open", "open"],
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
    const tabs = [["wines", "All wines"], ["inventory", "Inventory"], ["drink", `Drink now (${data.counts.past + data.counts.soon})`], ["overnight", "Overnight research"],
      ["stock", "Stock"], ["look", `Needs a look (${data.counts.needs_look})`]];
    const bar = h("div", { class: "rep-tabs" }, tabs.map(([k, l]) => h("a", { class: "chip" + (k === tab ? " on" : ""), href: "#/reports/" + k }, l)));
    const body = h("div", { class: "stack" });
    page("Reports", counters(data), bar, body);
    if (tab === "wines") winesTab(body, data);
    else if (tab === "drink") drinkTab(body, data);
    else if (tab === "overnight") await overnightTab(body);
    else if (tab === "stock") await stockTab(body, data);
    else if (tab === "look") lookTab(body, data);
    else if (tab === "inventory") await inventoryTab(body);
  }

  function counters(d) {
    const c = d.counts;
    const box = (n, l, col, hash) => h("a", { class: "rep-count", href: hash, style: `--c:${col}` }, h("b", {}, n), h("span", {}, l));
    return h("div", { class: "rep-counts" }, box(c.past, "Past best", "#ff453a", "#/reports/drink"), box(c.soon, "Drink soon", "#ff9f0a", "#/reports/drink"),
      box(c.peak, "At peak", "#1f9d55", "#/reports/drink"), box(c.ready, "Ready", "#30d158", "#/reports/wines"), box(c.young, "Too young", "#0a84ff", "#/reports/wines"),
      box(c.open, "Open bottles", "#bf5af2", "#/levels"));
  }

  // Paste text from Tom Gilbey's Wine Club; we find our bottles in it and offer his verdicts to tick.
  function tomPanel(anchor) {
    document.querySelector(".rep-tom")?.remove();
    const ta = h("textarea", { rows: 6, placeholder: "Copy a page of his Wine Club (or one of his emails) and paste it here" });
    const out = h("div", { class: "rep-tom-out" });
    const panel = h("div", { class: "card stack rep-tom" },
      h("div", { class: "row", style: "justify-content:space-between;align-items:center" },
        h("b", {}, "Match Tom Gilbey's list"), h("button", { class: "small ghost", onclick: () => panel.remove() }, "Close")),
      h("div", { class: "muted small" }, "We look for bottles we have in stock and the CLASS, PASS or ARSE next to each. Only his verdict and link are saved, on our bottles; the rest of what you paste isn't kept, and none of it shows on the guest menu."),
      ta, h("div", {}, h("button", { onclick: run }, "Find our bottles")), out);
    anchor.after(panel); ta.focus();
    async function run() {
      out.innerHTML = "";
      if (!ta.value.trim()) return;
      const r = await api("api/reports/tom-match", { method: "POST", body: { text: ta.value } });
      if (!r.matches.length) { out.append(h("div", { class: "muted" }, `None of our ${r.checked} wines in stock turned up in that text.`)); return; }
      const rows = r.matches.map(m => {
        const box = h("input", { type: "checkbox", checked: m.sure && m.current !== m.verdict });
        const c = TOM[m.verdict];
        return { m, box, el: h("label", { class: "rep-tom-r" }, box,
          h("div", {}, h("div", {}, h("b", {}, [m.producer, m.name, m.vintage].filter(Boolean).join(" ")), " ",
              h("span", { class: "pill", style: `background:${c}2e;color:${c};font-weight:600` }, m.verdict),
              m.current && m.current !== m.verdict ? h("span", { class: "muted small" }, ` (was ${m.current})`) : null,
              m.current === m.verdict ? h("span", { class: "muted small" }, " already set") : null),
            h("div", { class: "muted small" }, m.vintage_note || (m.sure ? "" : "Partial name match: check it's the same wine"), m.vintage_note || !m.sure ? " · " : "", "“", m.snippet, "”"))) };
      });
      const saveBtn = h("button", { onclick: async () => {
        const pick = rows.filter(x => x.box.checked);
        for (const { m } of pick) await api(`api/wines/${m.wine_id}`, { method: "PATCH", body: Object.assign({ tom_verdict: m.verdict }, m.url ? { tom_url: m.url } : {}) });
        toast(`Saved ${pick.length} verdict${pick.length === 1 ? "" : "s"}`); viewReports("wines");
      } }, "Save ticked");
      out.append(h("div", { class: "muted small" }, `${r.matches.length} of our ${r.checked} wines found. Ticked ones are exact name matches; check the rest.`),
        ...rows.map(x => x.el), saveBtn);
    }
  }

  function winesTab(body, data) {
    const f = Object.assign({}, BLANK, JSON.parse(sessionStorage.getItem("rep_filters") || "{}"));
    const countries = [...new Set(data.wines.map(r => r.country).filter(Boolean))].sort();
    const grapes = [...new Set(data.wines.flatMap(r => (r.blend || r.main_grape || "").split(", ")).filter(Boolean))].sort();
    const sel = (k, opts, label) => { const s = h("select", { title: label }, opts.map(([v, l]) => h("option", { value: v, selected: f[k] === v }, l)));
      s.addEventListener("change", () => { f[k] = s.value; draw(); }); return s; };
    const num = (k, ph) => { const i = h("input", { value: f[k], placeholder: ph, inputmode: "numeric" });
      i.addEventListener("input", () => { f[k] = i.value.trim(); draw(); }); return i; };
    const search = h("input", { value: f.q, placeholder: "Search producer, grape, region, notes, shelf…", class: "rep-search" });
    search.addEventListener("input", () => { f.q = search.value; clearTimeout(search.t); search.t = setTimeout(draw, 120); });
    const views = data.views || [];
    const viewSel = h("select", { class: "rep-views" }, h("option", { value: "" }, views.length ? "Saved views" : "No saved views"), views.map((v, i) => h("option", { value: i }, v.name)));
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
    const count = h("span", { class: "rep-count-line" });
    const more = h("details", { class: "rep-more" }, h("summary", {}, "More filters"),
      h("div", { class: "rep-fgrid" },
        sel("af", [["", "With or without alcohol"], ["yes", "Alcohol-free only"]]),
        sel("open", [["", "Open or unopened"], ["open", "Open bottles"], ["closed", "Unopened"]]),
        sel("price", [["", "Any price"], ["u15", "Under £15"], ["15to40", "£15–£40"], ["o40", "Over £40"]]),
        sel("conf", [["", "Any research"], ["low", "Estimated or unsure"]]),
        sel("stock", [["in", "In stock"], ["all", "Including drunk"]]),
        h("div", { class: "rep-vint" }, h("span", {}, "Vintage"), num("from", "from"), h("span", {}, "–"), num("to", "to"))));
    if (f.af || f.open || f.price || f.conf || f.stock !== "in" || f.from || f.to) more.open = true;
    const filters = h("div", { class: "card rep-filters" },
      h("div", { class: "rep-ftop" }, search, viewSel, save,
        h("button", { class: "small ghost", onclick: () => { Object.assign(f, BLANK); sessionStorage.removeItem("rep_filters"); viewReports("wines"); } }, "Clear"),
        h("button", { class: "small", onclick: () => csv(applyFilters(data.wines, f)) }, "Spreadsheet"),
        h("button", { class: "small", onclick: () => tomPanel(filters) }, "Match Tom's list")),
      h("div", { class: "rep-fgrid" },
        sel("type", [["", "All types"], ...data.types]), sel("grape", [["", "All grapes"], ...grapes.map(g => [g, g])]),
        sel("country", [["", "All countries"], ...countries.map(c => [c, c])]),
        sel("window", [["", "Any drinking window"], ["past", "Past its best"], ["soon", "Drink soon"], ["peak", "At its peak"], ["ready", "Ready"], ["young", "Too young"]]),
        sel("badge", [["", "Any mark"], ["special", "Special"], ["acclaimed", "Critically acclaimed"], ["award", "Award winner"], ["notable", "Notable producer"], ["tom", "Tom Gilbey: CLASS"], ["tom_any", "Tom Gilbey: any verdict"]]),
        sel("sort", [["urgency", "Drink first"], ["vintage", "Vintage, newest"], ["score", "Score, highest"], ["price", "Price, highest"], ["added", "Recently added"], ["name", "Name, A–Z"]])),
      more, count);
    body.append(filters, list);
    function draw() {
      sessionStorage.setItem("rep_filters", JSON.stringify(f));
      const rows = applyFilters(data.wines, f);
      const val = rows.reduce((a, r) => a + (r.value || 0), 0);
      count.textContent = `${rows.length} wine${rows.length === 1 ? "" : "s"} · ${rows.reduce((a, r) => a + r.in_stock, 0)} bottles` + (val ? ` · ${money(val)}` : "");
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

  const FIELD = { drink_from: "Drink from", drink_to: "Drink until", peak_from: "Best from", peak_to: "Best until", wine_type: "Type",
    main_grape: "Main grape", blend: "Blend", grapes: "Grapes", tasting_notes: "Tasting notes", about: "About", profile: "How it tastes",
    food_pairing: "Food", abv: "ABV", acclaim: "Acclaim", alcohol_free: "Alcohol-free" };
  function nice(field, v) {
    if (v == null || v === "") return "—";
    if (field === "profile") { try { const p = JSON.parse(v); return ["body", "sweetness", "acidity", "tannin", "bubbles"].filter(k => p[k]).map(k => `${k[0].toUpperCase() + k.slice(1)} ${p[k]}/5`).join(" · "); } catch (_) { return v; } }
    if (field === "acclaim") { try { return JSON.parse(v).map(a => cleanAcc(a.text)).join(" · ") || "—"; } catch (_) { return v; } }
    if (field === "wine_type") return { champagne: "Champagne", sparkling: "Sparkling", white: "White", rose: "Rosé", orange: "Orange", red: "Red", dessert: "Dessert", fortified: "Fortified" }[v] || v;
    return String(v);
  }
  const toggle = (checked) => { const i = h("input", { type: "checkbox", class: "rep-switch" }); i.checked = !!checked; return i; };

  async function overnightTab(body) {
    const [st, ch] = await Promise.all([api("api/curate"), api("api/curate/changes?days=14")]);
    const last = st.last;
    const runN = h("input", { value: "5", inputmode: "numeric", class: "rep-num" });
    const runBtn = h("button", { class: "primary small", onclick: async () => {
      runBtn.disabled = true;
      try { const r = await api("api/curate/run?limit=" + (parseInt(runN.value, 10) || 5), { method: "POST" });
        toast(r.started ? "Started: refresh in a minute or two to see what it did" : "Already running"); }
      catch (e) { toast(e.message, true); } runBtn.disabled = false;
    } }, "Run now");
    const limit = h("input", { value: st.limit, inputmode: "numeric", class: "rep-num" });
    const hour = h("input", { value: st.hour, inputmode: "numeric", class: "rep-num" });
    const on = toggle(st.enabled);
    const pIn = h("input", { value: st.prices.price_in, class: "rep-num" }), pOut = h("input", { value: st.prices.price_out, class: "rep-num" }), pS = h("input", { value: st.prices.price_search, class: "rep-num" });
    const deepOn = toggle(st.deep);
    const deepN = h("input", { value: st.deep_limit, inputmode: "numeric", class: "rep-num" });
    const MODELS = [["claude-sonnet-5-5", "Sonnet 5.5"], ["claude-opus-5-5", "Opus 5.5"]];
    const deepModel = h("select", { class: "rep-sel" }, MODELS.map(([v, l]) => {
      const p = (st.model_prices || {})[v];
      return h("option", { value: v, selected: st.deep_model === v }, l + (p ? ` · $${p[0]} / $${p[1]}` : ""));
    }));
    const deepBtn = h("button", { class: "small", onclick: async () => {
      deepBtn.disabled = true;
      try { const r = await api("api/curate/run?deep=1&limit=" + (parseInt(deepN.value, 10) || 5), { method: "POST" });
        toast(r.started ? "Second pass started: refresh in a few minutes" : "Already running"); }
      catch (e) { toast(e.message, true); } deepBtn.disabled = false;
    } }, "Run it now");
    const saveSet = h("button", { class: "small", onclick: async () => {
      await api("api/curate", { method: "PUT", body: { enabled: on.checked, limit: parseInt(limit.value, 10) || 25, hour: parseInt(hour.value, 10) || 2,
        price_in: parseFloat(pIn.value) || 0, price_out: parseFloat(pOut.value) || 0, price_search: parseFloat(pS.value) || 0,
        deep: deepOn.checked, deep_limit: parseInt(deepN.value, 10) || 0, deep_model: deepModel.value } });
      toast("Saved");
    } }, "Save settings");
    const runs = st.runs || [];
    const month = runs.filter(r => r.at > Date.now() / 1000 - 30 * 86400);
    const monthWines = month.reduce((a, r) => a + r.checked, 0), monthCost = month.reduce((a, r) => a + (r.cost || 0), 0);
    const stat = (n, l) => h("div", { class: "rep-stat" }, h("b", {}, n), h("span", {}, l));
    const summary = h("div", { class: "card stack" },
      h("div", { class: "row between" }, h("h3", { style: "margin:0" }, "Morning summary"), st.running ? h("span", { class: "rep-wpill", style: "--c:#0a84ff" }, "Running now") : null),
      last ? [h("div", { class: "rep-stats" }, stat(last.checked, "wines checked"), stat(last.updated, "updated"), stat((last.soon || []).length, "now drink soon"),
          stat(last.errors || 0, "failed"), st.route === "direct" ? stat(usd(last.cost), "cost") : null),
        h("div", { class: "muted small" }, `${last.source || "Nightly research"} · ${when(last.at)}` + (last.took_s ? ` · took ${Math.round(last.took_s / 60) || 1} min` : "")),
        (last.soon || []).length ? h("div", { class: "small" }, h("b", {}, "Now drink soon: "), last.soon.join(", ")) : null,
        (last.past || []).length ? h("div", { class: "small" }, h("b", {}, "Now past their best: "), last.past.join(", ")) : null]
        : h("div", { class: "muted" }, "The research hasn't run yet. It runs nightly, or use Run now below."),
      h("div", { class: "muted small" }, `${st.waiting} wine${st.waiting === 1 ? "" : "s"} waiting. ` + (st.route === "direct"
        ? `Researching through the Anthropic API (${st.model}).` : "Researching through Home Assistant: add an Anthropic API key in the add-on's Configuration to see costs.")));
    const settings = h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Run and schedule"),
      h("div", { class: "rep-form" },
        h("label", {}, "Research now"), h("div", { class: "rep-inline" }, h("span", {}, "the next"), runN, h("span", {}, "wines"), runBtn),
        h("label", {}, "Every night"), h("div", { class: "rep-inline" }, on, h("span", {}, "at"), hour, h("span", {}, ":00, up to"), limit, h("span", {}, "wines")),
        h("label", {}, "Second pass"), h("div", { class: "stack", style: "gap:6px" },
          h("div", { class: "rep-inline" }, deepOn, h("span", {}, "then up to"), deepN, h("span", {}, "unsure wines, with"), deepModel),
          h("div", { class: "rep-inline" }, h("span", { class: "muted small" }, `${st.deep_waiting} waiting · twice the searches, the barcode and shop pages`), deepBtn)),
        h("label", {}, "Searches ($)"), h("div", { class: "rep-inline" }, pS, h("span", { class: "muted small" }, "per 1,000 · tokens are priced by model"))),
      h("div", { class: "row", style: "justify-content:flex-end" }, saveSet));
    const costs = h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Runs and costs"),
      runs.length ? [h("div", { class: "rep-stats" }, stat(monthWines, "wines in 30 days"), stat(usd(monthCost), "estimated cost"),
          stat(monthWines ? usd(monthCost / monthWines) : "—", "per wine")),
        h("table", { class: "rep-table" }, h("tr", {}, ["When", "Run", "Wines", "Updated", "Searches", "Tokens", "Cost"].map(t => h("th", {}, t))),
          runs.slice(0, 20).map(r => h("tr", {}, h("td", {}, when(r.at)), h("td", {}, (r.source || "") + (r.deep && !/second pass/i.test(r.source || "") ? ` (+${r.deep} second pass)` : "")), h("td", {}, r.checked), h("td", {}, r.updated),
            h("td", {}, r.usage ? r.usage.searches : ""), h("td", {}, r.usage ? Math.round((r.usage.input + r.usage.output) / 1000) + "k" : ""),
            h("td", {}, r.route === "direct" ? usd(r.cost) : "via HA")))) ] : h("div", { class: "muted" }, "No runs yet."));
    // What changed: one block per wine per run, newest first.
    const groups = [];
    ch.changes.forEach(c => {
      const g = groups.find(x => x.wine_id === c.wine_id && Math.abs(x.at - c.at) < 600);
      if (g) g.items.push(c); else groups.push({ wine_id: c.wine_id, at: c.at, name: [c.producer, c.name, c.vintage].filter(Boolean).join(" "), source: c.source, items: [c] });
    });
    const changes = h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, `What it changed · last 14 days`),
      groups.length ? groups.slice(0, 80).map(g => h("div", { class: "rep-chg" },
        h("div", { class: "rep-chg-h" }, h("a", { href: "#/wine/" + g.wine_id }, g.name), h("span", { class: "muted small" }, `${g.source} · ${when(g.at)}`)),
        g.items.map(c => h("div", { class: "rep-chg-r" + (c.undone ? " undone" : "") },
          h("span", { class: "k" }, FIELD[c.field] || c.field.replace(/_/g, " ")),
          h("span", { class: "v", title: nice(c.field, c.new) }, c.old ? h("s", { class: "muted" }, nice(c.field, c.old)) : null, c.old ? " → " : "", nice(c.field, c.new)),
          c.undone ? h("span", { class: "muted small" }, "Undone") : h("button", { class: "linkish", onclick: async () => {
            await api(`api/changes/${c.id}/undo`, { method: "POST" }); toast("Undone, and left alone from now on"); viewReports("overnight"); } }, "Undo")))))
        : h("div", { class: "muted" }, "Nothing changed yet."));
    body.append(h("div", { class: "rep-grid2" }, summary, settings), costs, changes);
  }

  async function stockTab(body, data) {
    const inS = data.wines.filter(r => r.in_stock);
    const hasValue = inS.some(r => r.value);
    const group = (key, label) => {
      const m = {};
      inS.forEach(r => { const k = (typeof key === "function" ? key(r) : r[key]) || "Not set"; (m[k] = m[k] || { wines: 0, bottles: 0, value: 0 }); m[k].wines++; m[k].bottles += r.in_stock; m[k].value += r.value || 0; });
      return h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, label),
        h("table", { class: "rep-table" }, h("tr", {}, ["", "Wines", "Bottles", hasValue ? "Value" : null].filter(x => x !== null).map(t => h("th", {}, t))),
          Object.entries(m).sort((a, b) => b[1].bottles - a[1].bottles).map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", {}, v.wines), h("td", {}, v.bottles), hasValue ? h("td", {}, money(v.value)) : null))));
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
    body.append(h("div", { class: "muted" }, "Wines in stock whose type isn't confirmed, or whose drinking window is still a guess after research. " +
      "Everyday wines get their style's usual window and don't appear here. Open one to check it; saving it marks it as yours."));
    const groups = {};
    rows.forEach(r => (groups[r.look_reason] = groups[r.look_reason] || []).push(r));
    Object.entries(groups).forEach(([why, rs]) => body.append(h("h3", { class: "rep-h" }, `${why} (${rs.length})`), h("div", { class: "rep-list" }, rs.map(r => row(r, data.year)))));
    if (!rows.length) body.append(h("div", { class: "card muted" }, "Nothing needs a look."));
  }

  // What's in: bottles by category, and by kind within each (reds, whites, Champagne; IPA, lager; gin, rum…).
  async function inventoryTab(body) {
    const inv = (await api("api/reports/inventory")).groups;
    const total = inv.reduce((a, g) => a + g.bottles, 0);
    const COL = { champagne: "#ffd60a", sparkling: "#e5c07b", white: "#f2e6b0", rose: "#ff8fab", orange: "#ff9f0a", red: "#c0392b", dessert: "#d4a017", fortified: "#8e3b46" };
    const unit = k => k === "keg" ? ["keg", "kegs"] : ["bottle", "bottles"];
    body.append(h("div", { class: "rep-inv-tot" }, h("b", {}, total), h("span", {}, " bottles, cans and kegs in"),
      h("span", { class: "muted" }, " · " + inv.map(g => `${g.bottles} ${g.label.toLowerCase()}`).join(" · "))));
    const grid = h("div", { class: "rep-inv" });
    inv.forEach(g => {
      const [one, many] = unit(g.key);
      const max = Math.max(...g.subs.map(x => x.bottles), 1);
      grid.append(h("div", { class: "card rep-inv-c" + (g.key === "wine" ? " wide" : "") },
        h("div", { class: "rep-inv-h" }, h("h3", {}, g.label), h("div", { class: "rep-inv-n" }, h("b", {}, g.bottles), h("span", {}, g.bottles === 1 ? one : many))),
        h("div", { class: "muted small" }, `${g.items} different` + (g.open ? ` · ${g.open} open` : "")),
        g.subs.length ? h("div", { class: "rep-inv-subs" }, g.subs.map(x => {
          const go = g.key === "wine" && x.key !== "unset" ? () => {
            sessionStorage.setItem("rep_filters", JSON.stringify(Object.assign({}, BLANK, { type: x.key }))); location.hash = "#/reports/wines"; } : null;
          return h(go ? "button" : "div", { class: "rep-inv-s" + (go ? " go" : ""), onclick: go, style: `--c:${COL[x.key] || "#8e8e93"}` },
            h("span", { class: "l" }, x.label), h("span", { class: "bar" }, h("i", { style: `width:${Math.round(x.bottles / max * 100)}%` })),
            h("span", { class: "c" }, h("b", {}, x.bottles), x.items !== x.bottles ? h("span", { class: "muted" }, ` · ${x.items} kinds`) : null));
        })) : null));
    });
    body.append(grid);
  }

  W.viewReports = viewReports;
})();
