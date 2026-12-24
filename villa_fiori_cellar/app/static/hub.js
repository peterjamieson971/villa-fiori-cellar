/* Kitchen Hub Wine page: what's open, what to drink, what's just come in, and the whole cellar. Touch only, read-only. */
(function () {
  // The Nest Hub shows this inside a Home Assistant dashboard frame, so its display key comes in the address after "#".
  // It is never saved: a saved key would make this browser count as that screen everywhere on the site.
  const HASH_KEY = new URLSearchParams(location.hash.slice(1)).get("key") || "";
  let STORED = "", TOKEN = "";
  try { STORED = localStorage.getItem("cellar_display_key") || ""; } catch (e) { /* storage blocked in a frame */ }
  try { TOKEN = sessionStorage.getItem("cellar_admin_token") || ""; } catch (e) { /* storage blocked in a frame */ }
  const KEY = HASH_KEY || STORED;
  const app = document.getElementById("app");
  const WIN = { past: ["Past its best", "#ff453a"], soon: ["Drink soon", "#ff9f0a"], peak: ["At its peak", "#30d158"],
    ready: ["Ready", "#30d158"], young: ["Too young", "#0a84ff"] };

  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v); else if (k === "class") el.className = v; else el.setAttribute(k, v);
    }
    kids.flat(Infinity).forEach(c => { if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(String(c))); });
    return el;
  }
  async function api(path) {
    const r = await fetch("api/" + path, { headers: KEY ? { "X-Display-Key": KEY } : { "X-Admin-Token": TOKEN } });
    const d = await r.json().catch(() => null);
    if (!r.ok) throw new Error(r.status === 401 ? "This screen isn't paired with the Cellar yet." : ((d && d.detail) || "Couldn't reach the Cellar"));
    return d;
  }
  const title = r => [r.producer, r.name && r.name !== r.producer ? r.name : "", r.vintage].filter(Boolean).join(" ");
  const pic = r => r.label_image ? h("img", { src: "api/labels/" + r.label_image, alt: "", loading: "lazy" }) : h("span", { class: "ph" }, "🍷");
  const pill = r => { const [t, c] = WIN[r.window] || ["", ""]; return t ? h("span", { class: "pill", style: `background:${c}33;color:${c}` }, t) : null; };
  const grape = r => r.blend || r.main_grape || "";
  function ago(ts) {
    if (!ts) return "";
    const days = Math.floor((Date.now() / 1000 - ts) / 86400);
    return days <= 0 ? "today" : days === 1 ? "yesterday" : days < 14 ? `${days} days ago` : days < 60 ? `${Math.round(days / 7)} weeks ago` : `${Math.round(days / 30)} months ago`;
  }
  const where = r => (r.where && r.where.length ? r.where[0] : "");

  let data = null, tab = "open", type = "";
  const lists = {
    open: { label: "Open now", col: "#bf5af2", empty: "Nothing open at the moment.",
      rows: d => d.inStock.filter(r => r.open > 0).sort((a, b) => (a.opened_at || 0) - (b.opened_at || 0)),
      sub: r => ["Opened " + (ago(r.opened_at) || "recently"), r.type_label, where(r)] },
    drink: { label: "Drink soon", col: "#ff9f0a", empty: "Nothing needs drinking soon.",
      rows: d => d.inStock.filter(r => r.window === "past" || r.window === "soon").sort((a, b) => a.urgency - b.urgency || (a.drink_to || "9999").localeCompare(b.drink_to || "9999")),
      sub: r => [r.type_label, grape(r), r.drink_to ? "drink by " + r.drink_to : ""] },
    peak: { label: "At its peak", col: "#30d158", empty: "Nothing at its peak right now.",
      rows: d => d.inStock.filter(r => r.window === "peak").sort((a, b) => b.badges.length - a.badges.length || (b.score || 0) - (a.score || 0)),
      sub: r => [r.type_label, grape(r), r.region] },
    added: { label: "Added this month", col: "#64d2ff", empty: "Nothing added in the last 30 days.",
      rows: d => d.inStock.filter(r => r.last_added && Date.now() / 1000 - r.last_added < 30 * 86400).sort((a, b) => b.last_added - a.last_added),
      sub: r => ["Added " + ago(r.last_added), r.type_label, grape(r)] },
    cellar: { label: "In the cellar", col: "#ffd08a", empty: "None of those in the cellar.",
      rows: d => d.inStock.filter(r => !type || r.wine_type === type).sort((a, b) => (a.type_label || "").localeCompare(b.type_label || "") || title(a).localeCompare(title(b))),
      sub: r => [r.type_label, grape(r), where(r)] },
  };
  const count = k => k === "cellar" ? data.inStock.reduce((n, r) => n + r.in_stock, 0) : lists[k].rows(data).length;

  function item(r, k) {
    return h("div", { class: "item card" }, pic(r),
      h("div", { class: "grow" }, h("div", { class: "t" }, title(r)), h("div", { class: "s" }, lists[k].sub(r).filter(Boolean).join(" · "))),
      h("div", { class: "side" }, pill(r), r.in_stock > 1 ? h("span", { class: "n" }, "×" + r.in_stock) : null));
  }
  function render() {
    const left = h("div", { class: "left" }, h("h2", {}, "Open next"),
      h("div", { class: "picks" }, data.tonight.length ? data.tonight.map(r => h("div", { class: "pick card" }, pic(r),
        h("div", { class: "grow" }, h("div", { class: "t" }, title(r)), h("div", { class: "s" }, [r.type_label, grape(r)].filter(Boolean).join(" · ")),
          h("div", { class: "why" }, r.reason))))
        : h("div", { class: "empty card" }, "Nothing urgent: everything is in its window.")));
    const tabs = h("div", { class: "tabs" }, Object.entries(lists).map(([k, l]) =>
      h("div", { class: "tab card" + (tab === k ? " on" : ""), style: `--c:${l.col}`, onclick: () => { tab = k; type = ""; render(); } },
        h("b", {}, count(k)), h("span", {}, k === "cellar" ? "Bottles in the cellar" : l.label))));
    const kids = [tabs];
    if (tab === "cellar" && data.types.length > 1) {
      kids.push(h("div", { class: "chips" }, [["", "All"], ...data.types].map(([k, label]) =>
        h("div", { class: "chip" + (type === k ? " on" : ""), onclick: () => { type = k; render(); } }, label))));
    }
    const rows = lists[tab].rows(data);
    kids.push(h("div", { class: "list" }, rows.length ? rows.map(r => item(r, tab)) : h("div", { class: "empty card" }, lists[tab].empty)));
    app.innerHTML = "";
    app.append(left, h("div", { class: "right" }, kids));
  }
  async function load() {
    if (!KEY && !TOKEN) throw new Error("This screen isn't paired with the Cellar yet.");
    const d = await api("reports/wines");
    d.inStock = d.wines.filter(r => r.in_stock > 0);
    data = d;
    if (tab === "open" && !lists.open.rows(d).length) tab = "drink";
    render();
  }
  load().catch(e => { app.innerHTML = ""; app.style.display = "block"; app.append(h("div", { class: "empty card" }, e.message)); });
  setInterval(() => { if (!document.hidden && data) load().catch(() => {}); }, 5 * 60 * 1000);
})();
