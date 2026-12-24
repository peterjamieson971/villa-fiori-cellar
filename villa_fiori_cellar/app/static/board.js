/* The kitchen tablet's Wine board: what to open tonight, what's urgent, find a bottle, pair with dinner. Read-only. */
(function () {
  // A screen that can't run the launcher (e.g. a Nest Hub showing an HA dashboard, where this page sits in an
  // iframe with its own storage) passes its display key as #key=… ; the fragment never reaches the server or logs.
  const HASH_KEY = new URLSearchParams(location.hash.slice(1)).get("key") || "";
  let STORED = "";
  try { STORED = localStorage.getItem("cellar_display_key") || ""; } catch (e) { /* storage blocked in some iframes */ }
  // Never save a #key to storage: this browser would then count as that screen everywhere on home.apj.me, and
  // the role watcher on Home Assistant's pages would start steering its tabs to the screen's role.
  const KEY = HASH_KEY || STORED;
  let TOKEN = "";     // an admin looking at it on a Mac
  try { TOKEN = sessionStorage.getItem("cellar_admin_token") || ""; } catch (e) { /* storage blocked */ }
  const app = document.getElementById("app");
  const WIN = { past: ["Past its best", "#ff453a"], soon: ["Drink soon", "#ff9f0a"], peak: ["At its peak", "#30d158"], ready: ["Ready", "#30d158"], young: ["Too young", "#0a84ff"] };
  const BADGE = { special: "Special", acclaimed: "Acclaimed", award: "Award winner", notable: "Notable producer" };
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v); else if (k === "class") el.className = v; else el.setAttribute(k, v);
    }
    kids.flat(Infinity).forEach(c => { if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(String(c))); });
    return el;
  }
  async function api(path, opts = {}) {
    const headers = KEY ? { "X-Display-Key": KEY } : { "X-Admin-Token": TOKEN };
    let body = opts.body;
    if (body) { headers["Content-Type"] = "application/json"; body = JSON.stringify(body); }
    const r = await fetch("api/" + path, { method: opts.method || "GET", headers, body });
    const d = await r.json().catch(() => null);
    if (!r.ok) throw new Error((d && d.detail) || "Request failed");
    return d;
  }
  const title = r => [r.producer, r.name && r.name !== r.producer ? r.name : "", r.vintage].filter(Boolean).join(" ");
  const pic = (r, cls) => r.label_image ? h("img", { src: "api/labels/" + r.label_image, alt: "" }) : h("span", { class: "ph" }, "🍷");
  const pill = r => { const [t, c] = WIN[r.window] || ["", ""]; return t ? h("span", { class: "pill", style: `background:${c}33;color:${c}` }, t) : null; };
  const sub = r => [r.type_label, r.blend || r.main_grape, r.where.length ? r.where[0] : ""].filter(Boolean).join(" · ");
  const item = r => h("div", { class: "item glass" }, pic(r), h("div", { class: "grow" },
    h("div", { class: "t" }, title(r), r.badges.slice(0, 1).map(b => h("span", { class: "badge" }, BADGE[b]))), h("div", { class: "s" }, sub(r))), pill(r));

  let data, filter = "", list;
  // Element.append() does not take an array: spread it, or the page shows "[object HTMLDivElement]".
  const fill = (el, kids) => { el.innerHTML = ""; el.append(...[kids].flat(Infinity).filter(Boolean)); };
  function showList(rows, empty) { fill(list, rows.length ? rows.slice(0, 30).map(item) : h("div", { class: "empty glass" }, empty)); }

  async function load() {
    if (!KEY && !TOKEN) { app.innerHTML = ""; app.append(h("div", { class: "empty glass" }, "Open this on a screen paired with the Cellar.")); return; }
    data = await api("reports/wines");
    const c = data.counts;
    const inStock = data.wines.filter(r => r.in_stock > 0);
    const counter = (k, n, label, col) => h("div", { class: "count glass" + (filter === k ? " on" : ""), style: `--c:${col}`, onclick: () => {
      filter = filter === k ? "" : k; render(); } }, h("b", {}, n), h("span", {}, label));
    list = h("div", { class: "list" });
    const q = h("input", { placeholder: "Do we have a Sancerre?" });
    q.addEventListener("input", () => {
      const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
      if (!words.length) { render(); return; }
      showList(inStock.filter(r => words.every(w => [title(r), r.type_label, r.main_grape, r.blend, r.region, r.country].join(" ").toLowerCase().includes(w))), "None of those in the cellar.");
    });
    const dish = h("input", { placeholder: "What's for dinner? e.g. roast lamb" });
    const pairBtn = h("button", { onclick: async () => {
      if (dish.value.trim().length < 2) return;
      pairBtn.disabled = true; pairBtn.textContent = "Thinking…";
      try { const r = await api("reports/pair", { method: "POST", body: { dish: dish.value.trim() } });
        fill(list, r.picks.length ? r.picks.map(p => h("div", { class: "item glass" }, pic(p), h("div", { class: "grow" },
          h("div", { class: "t" }, title(p)), h("div", { class: "s" }, sub(p)), h("div", { class: "why" }, p.why)), pill(p))) : h("div", { class: "empty glass" }, "Nothing in the cellar suits that."));
      } catch (e) { fill(list, h("div", { class: "empty glass" }, e.message)); }
      pairBtn.disabled = false; pairBtn.textContent = "Pair";
    } }, "Pair");
    function render() {
      app.innerHTML = "";
      app.append(
        h("h2", {}, "Open next"),
        h("div", { class: "picks" }, data.tonight.length ? data.tonight.map(r => h("div", { class: "pick glass" }, pic(r),
          h("div", { class: "grow" }, h("div", { class: "t" }, title(r)), h("div", { class: "s" }, sub(r)), h("div", { class: "why" }, r.reason))))
          : h("div", { class: "empty glass", style: "grid-column:1/-1" }, "Nothing urgent: everything is in its window.")),
        h("h2", {}, "The cellar"),
        h("div", { class: "counts" }, counter("soon", c.soon, "Drink soon", "#ff9f0a"), counter("past", c.past, "Past best", "#ff453a"),
          counter("peak", c.peak, "At peak", "#30d158"), counter("open", c.open, "Open bottles", "#bf5af2")),
        h("h2", {}, "Find or pair"),
        h("div", { class: "tools" }, h("div", { class: "tool glass" }, q), h("div", { class: "tool glass" }, dish, pairBtn)),
        h("div", { style: "height:12px" }), list);
      if (filter === "open") showList(inStock.filter(r => r.open), "Nothing open.");
      else if (filter) showList(inStock.filter(r => r.window === filter).sort((a, b) => b.badges.length - a.badges.length), "None right now.");
      else showList(data.drink_now, "Nothing needs drinking soon.");
    }
    render();
  }
  load().catch(e => { app.innerHTML = ""; app.append(h("div", { class: "empty glass" }, e.message)); });
  setInterval(() => { if (!document.querySelector("input:focus") && !document.hidden) load().catch(() => {}); }, 10 * 60 * 1000);
})();
