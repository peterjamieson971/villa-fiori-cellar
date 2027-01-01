/* Villa Fiori Cellar — screens shared by the admin app (index.html) and displays (launcher.html). */
"use strict";

const backParam = new URLSearchParams(location.search).get("back");
if (backParam) sessionStorage.setItem("cellar_back", backParam);

// Tablet mode: the kitchen tablet opens the app as /cellar/?tablet=<its home page>. The app then drops its
// own frame (top bar, big title, background) and draws the tablet's own header (Back tile, title card),
// so it looks like one more tablet page. Only the query string switches it on; nothing is saved.
const tabletParam = new URLSearchParams(location.search).get("tablet");
if (tabletParam && (window.CELLAR_MODE || "admin") === "admin") document.documentElement.classList.add("tab");

const C = {
  mode: window.CELLAR_MODE || "admin",          // "admin" or "display"
  tablet: tabletParam && tabletParam.startsWith("/") ? tabletParam : "",  // tablet page Back returns to (same site only)
  back: sessionStorage.getItem("cellar_back") || "",  // where the Back button goes (e.g. the Kitchen dashboard)
  key: localStorage.getItem("cellar_display_key") || "",
  token: sessionStorage.getItem("cellar_admin_token") || "",
  settings: null,
};

/* ------------------------------------------------------------------ helpers */

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

async function api(path, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (C.token) headers["X-Admin-Token"] = C.token;
  if (C.mode === "display" && C.key) headers["X-Display-Key"] = C.key;
  let body = opts.body;
  if (body && !(body instanceof FormData) && typeof body !== "string") {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const r = await fetch(path.replace(/^\//, ""), { method: opts.method || "GET", headers, body });
  if (r.status === 401 && C.mode === "admin") { await login(); return api(path, opts); }
  let data = null;
  try { data = await r.json(); } catch (_) { /* empty body */ }
  if (!r.ok) throw new Error((data && data.detail) || `Request failed (${r.status})`);
  return data;
}

let toastTimer;
function toast(msg, err = false) {
  document.querySelectorAll(".toast").forEach(t => t.remove());
  const t = h("div", { class: "toast" + (err ? " err" : "") }, msg);
  document.body.append(t);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.remove(), err ? 5000 : 2600);
}

function wineTitle(w) {
  return [w.producer, w.name && w.name !== w.producer ? w.name : "", w.vintage].filter(Boolean).join(" · ") || "Unnamed wine";
}

function colourPill(c) {
  if (!c) return null;
  const cls = c.toLowerCase().startsWith("ros") ? "rose" : c.toLowerCase();
  return h("span", { class: "pill " + cls }, c);
}

function stepper(value = 1, min = 1, max = 120) {
  const input = h("input", { type: "number", value, min, max, inputmode: "numeric" });
  const set = v => { input.value = Math.max(min, Math.min(max, v)); };
  const el = h("span", { class: "stepper" },
    h("button", { type: "button", onclick: () => set(+input.value - 1) }, "−"),
    input,
    h("button", { type: "button", onclick: () => set(+input.value + 1) }, "+"));
  el.value = () => Math.max(min, Math.min(max, parseInt(input.value || String(min), 10) || min));
  el.set = set;
  return el;
}

function dialog(title, ...content) {
  const close = () => ov.remove();
  const ov = h("div", { class: "overlay", onclick: e => { if (e.target === ov) close(); } },
    h("div", { class: "dialog" }, h("h2", {}, title), ...content));
  document.body.append(ov);
  ov.close = close;
  return ov;
}

/* Choose one of up to five pictures found online. Resolves the chosen picture's name, or null. */
function pickPicture(options, heading = "Choose a picture") {
  return new Promise(resolve => {
    let done = false;
    const choose = v => { done = true; d.close(); resolve(v); };
    const d = dialog(heading,
      h("div", { class: "muted small", style: "margin-bottom:10px" }, `${options.length} found. Tap the best one.`),
      h("div", { class: "pic-grid" }, options.map(o => h("button", { class: "pic-opt", onclick: () => choose(o.image) },
        h("img", { src: "api/labels/" + o.image, alt: "" }), h("span", {}, o.source)))),
      h("div", { class: "row", style: "justify-content:flex-end;margin-top:14px" },
        h("button", { onclick: () => choose(null) }, "None of these")));
    d.classList.add("wide-dialog");
    const close = d.close; d.close = () => { close(); if (!done) { done = true; resolve(null); } };
  });
}

/* Crop a label photo by hand: drag the box, or its corners and edges, over the label.
   photo: the full photo's name; box: where to start, [left, top, width, height] in percent.
   Resolves the new cropped picture's name, or null if cancelled. */
function cropEditor(photo, box) {
  let [L, T, W, H] = box && box.length === 4 ? box : [15, 10, 70, 80];
  return new Promise(resolve => {
    const img = h("img", { src: "api/labels/" + photo, draggable: false, class: "crop-img" });
    const rect = h("div", { class: "crop-rect" },
      ...["n", "s", "e", "w", "nw", "ne", "sw", "se"].map(k => h("span", { class: "crop-h " + k, "data-h": k })));
    const stage = h("div", { class: "crop-stage" }, img, rect);
    const draw = () => Object.assign(rect.style, { left: L + "%", top: T + "%", width: W + "%", height: H + "%" });
    draw();
    let drag = null;
    const pct = e => { const r = stage.getBoundingClientRect(); return [(e.clientX - r.left) / r.width * 100, (e.clientY - r.top) / r.height * 100]; };
    stage.addEventListener("pointerdown", e => {
      const hnd = e.target.dataset && e.target.dataset.h;
      if (!hnd && e.target !== rect) {          // tap outside the box: start a new box there
        const [x, y] = pct(e);
        L = x; T = y; W = 0; H = 0;
        drag = { h: "se", x, y, L, T, W, H };
      } else {
        const [x, y] = pct(e);
        drag = { h: hnd || "move", x, y, L, T, W, H };
      }
      stage.setPointerCapture(e.pointerId);
      e.preventDefault();
    });
    stage.addEventListener("pointermove", e => {
      if (!drag) return;
      const [x, y] = pct(e), dx = x - drag.x, dy = y - drag.y;
      let l = drag.L, t = drag.T, r = drag.L + drag.W, b = drag.T + drag.H;
      if (drag.h === "move") { l += dx; r += dx; t += dy; b += dy;
        const sx = l < 0 ? -l : r > 100 ? 100 - r : 0, sy = t < 0 ? -t : b > 100 ? 100 - b : 0;
        l += sx; r += sx; t += sy; b += sy; }
      else {
        if (drag.h.includes("w")) l += dx;
        if (drag.h.includes("e")) r += dx;
        if (drag.h.includes("n")) t += dy;
        if (drag.h.includes("s")) b += dy;
      }
      const clamp = v => Math.max(0, Math.min(100, v));
      l = clamp(l); r = clamp(r); t = clamp(t); b = clamp(b);
      L = Math.min(l, r); W = Math.abs(r - l); T = Math.min(t, b); H = Math.abs(b - t);
      draw();
    });
    const end = () => { drag = null; };
    stage.addEventListener("pointerup", end);
    stage.addEventListener("pointercancel", end);
    const use = h("button", { class: "primary", onclick: async () => {
      if (W < 4 || H < 4) { toast("Drag a box around the label first", true); return; }
      use.disabled = true; use.textContent = "Cropping…";
      try {
        const r = await api(`api/labels/${photo}/crop`, { method: "POST", body: { left: L, top: T, width: W, height: H } });
        d.close(); resolve(r.image);
      } catch (e) { toast(e.message, true); use.disabled = false; use.textContent = "Use this crop"; }
    } }, "Use this crop");
    const d = dialog("Crop to the label",
      h("div", { class: "muted small", style: "margin-bottom:10px" }, "Drag the box or its edges so it just covers the label. Tap outside it to draw a new one."),
      stage,
      h("div", { class: "row", style: "justify-content:flex-end;margin-top:14px" },
        h("button", { onclick: () => { d.close(); resolve(null); } }, "Cancel"), use));
    d.classList.add("crop-dialog");
  });
}

/* Print labels on this screen, not in a new tab: a new tab opened from inside Home Assistant (the iPad,
   the kitchen tablet) isn't signed in, so Home Assistant refuses it with 401 before it reaches us. */
async function printLabels(query) {
  const headers = {};
  if (C.token) headers["X-Admin-Token"] = C.token;
  if (C.mode === "display" && C.key) headers["X-Display-Key"] = C.key;
  let r = await fetch("labels?" + query, { headers });
  if (r.status === 401 && C.mode === "admin") { await login(); return printLabels(query); }
  if (!r.ok) { toast("Couldn't load the labels (" + r.status + ")", true); return; }
  const doc = new DOMParser().parseFromString(await r.text(), "text/html");
  const grid = doc.querySelector(".grid");
  const css = [...doc.querySelectorAll("style")].map(x => x.textContent).join("\n");
  const small = /size=50x30/.test(query);
  const base = query.replace(/&?size=50x30/, "");
  const n = grid ? grid.children.length : 0;
  document.querySelectorAll(".print-sheet").forEach(e => e.remove());
  const sheet = h("div", { class: "print-sheet" },
    h("style", {}, css + "\n@media print { body > *:not(.print-sheet) { display: none !important; } .print-sheet { position: static !important; overflow: visible !important; } .print-sheet .tools { display: none !important; } }"),
    h("div", { class: "tools" },
      h("button", { onclick: () => sheet.remove() }, "Close"),
      h("span", { class: "grow" }, `${n} label${n === 1 ? "" : "s"}`),
      h("div", { class: "seg" },
        h("button", { class: small ? "" : "on", onclick: () => small && printLabels(base) }, "A4 sheet"),
        h("button", { class: small ? "on" : "", onclick: () => !small && printLabels(base + "&size=50x30") }, "Label printer")),
      small ? null : h("button", { class: "primary", onclick: e => officePrint(base, e.currentTarget) }, "🖨️ Office printer"),
      h("button", { class: small ? "primary" : "", onclick: () => window.print() }, small ? "🖨️ Print" : "Print dialog…")),
    h("div", { class: "hint" }, small
      ? "Label printer: one 50 × 30 mm label per page. On ordinary paper, choose A4 sheet."
      : "A4 sheet: three labels across, cut along the dashed lines. Office printer sends it straight to the Canon."));
  if (grid) sheet.append(grid);
  document.body.append(sheet);
}

/* Send the A4 sheet straight to the office printer (the Canon) over the network: no print dialog,
   and a few kilobytes instead of a screenshot of the page. */
async function officePrint(query, btn) {
  const was = btn.textContent;
  btn.disabled = true; btn.textContent = "Sending…";
  try {
    const r = await api("api/labels/print?" + query, { method: "POST" });
    toast(`Sent ${r.labels} label${r.labels === 1 ? "" : "s"} (${r.pages} page${r.pages === 1 ? "" : "s"}) to the ${r.printer || "printer"}`);
    btn.textContent = "✓ Sent";
    setTimeout(() => { btn.textContent = was; btn.disabled = false; }, 4000);
  } catch (e) {
    toast(e.message, true);
    btn.textContent = was; btn.disabled = false;
  }
}

function confirmBox(msg, yes = "Yes") {
  return new Promise(res => {
    const d = dialog(msg,
      h("div", { class: "row", style: "justify-content:flex-end;margin-top:16px" },
        h("button", { onclick: () => { d.close(); res(false); } }, "Cancel"),
        h("button", { class: "primary", onclick: () => { d.close(); res(true); } }, yes)));
  });
}

/* ------------------------------------------------------------------ scanner
   The handheld's scanner types the barcode followed by Enter, like a fast keyboard.
   We watch every key; a burst of 4+ characters at scanner speed ending in Enter is a scan.
   If the burst landed in a text box, it is taken back out so the field isn't polluted. */

let scanHandler = null;
function onScan(fn) { scanHandler = fn; }
(function installScanner() {
  let buf = "", times = [];
  document.addEventListener("keydown", e => {
    const t = performance.now();
    if (e.key === "Enter") {
      const fast = buf.length >= 4 && times.length > 1 && (times[times.length - 1] - times[0]) / (times.length - 1) < 45;
      if (fast && scanHandler) {
        e.preventDefault();
        const code = buf;
        const el = document.activeElement;
        if (el && "value" in el && typeof el.value === "string" && el.value.endsWith(code)) {
          el.value = el.value.slice(0, -code.length);
        }
        buf = ""; times = [];
        scanHandler(code.trim());
        if (window.__hideKb) { setTimeout(window.__hideKb, 150); setTimeout(window.__hideKb, 700); }
        return;
      }
      buf = ""; times = [];
      return;
    }
    if (e.key.length !== 1) return;
    if (times.length && t - times[times.length - 1] > 120) { buf = ""; times = []; }
    buf += e.key; times.push(t);
  }, true);
})();

/* The new-order sound: your own sound if one has been uploaded in Settings, otherwise the built-in chime.
   Fetched once per page (again after a change), decoded and played through the page's audio. */
let orderSoundBuf = null, orderSoundTried = false;
function orderSoundReset() { orderSoundBuf = null; orderSoundTried = false; }
async function orderSound(ac) {
  try {
    if (!orderSoundTried) {
      orderSoundTried = true;
      const r = await fetch("api/order-sound", { cache: "no-store" });
      if (r.ok) orderSoundBuf = await ac.decodeAudioData(await r.arrayBuffer());
    }
  } catch (_) { orderSoundBuf = null; }
  if (!orderSoundBuf) return orderFanfare(ac);
  try {
    const src = ac.createBufferSource(), g = ac.createGain();
    g.gain.value = 1; src.buffer = orderSoundBuf; src.connect(g).connect(ac.destination); src.start();
  } catch (_) { orderFanfare(ac); }
}

/* The "new order" sound: a short rising fanfare (C, E, G) that lands on a ringing bell chord, with a light
   echo so it fills the room. About two seconds; used by the kitchen screen and the handheld. */
function orderFanfare(ac) {
  try {
    const now = ac.currentTime + 0.02;
    const out = ac.createGain(); out.gain.value = 1.35;
    const echo = ac.createDelay(); echo.delayTime.value = 0.18;
    const fb = ac.createGain(); fb.gain.value = 0.28;
    const wet = ac.createGain(); wet.gain.value = 0.35;
    out.connect(ac.destination); out.connect(echo); echo.connect(fb).connect(echo); echo.connect(wet).connect(ac.destination);
    // A note with a bell-like edge: the main tone plus quieter overtones, each fading at its own rate.
    const note = (f, at, len, vol) => {
      [[1, 1, "triangle"], [2, 0.35, "sine"], [3, 0.12, "sine"], [4.2, 0.06, "sine"]].forEach(([m, v, type]) => {
        const o = ac.createOscillator(), g = ac.createGain();
        o.type = type; o.frequency.value = f * m;
        g.gain.setValueAtTime(0.0001, now + at);
        g.gain.exponentialRampToValueAtTime(vol * v, now + at + 0.012);
        g.gain.exponentialRampToValueAtTime(0.0001, now + at + len / (m > 1 ? m * 0.7 : 1));
        o.connect(g).connect(out); o.start(now + at); o.stop(now + at + len + 0.05);
      });
    };
    note(523.25, 0.00, 0.35, 0.16);     // C5
    note(659.25, 0.13, 0.35, 0.16);     // E5
    note(783.99, 0.26, 0.40, 0.17);     // G5
    [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => note(f, 0.42 + i * 0.012, 1.7, i === 3 ? 0.16 : 0.11));   // the chord, with C6 on top
  } catch (_) { /* no sound */ }
}

/* The handheld's scanner types into whatever box has focus, so with nothing focused a scan went nowhere,
   and tapping a box brought up the keyboard. Keep an invisible box focused whenever no real box is: it takes
   scans but never shows the keyboard (inputmode "none"). Tapping a real box still works as normal. */
function scanCatcher() {
  if (document.getElementById("scan-catcher")) return;
  const box = document.createElement("input");
  box.id = "scan-catcher";
  box.setAttribute("inputmode", "none");
  box.setAttribute("autocomplete", "off");
  box.setAttribute("autocorrect", "off");
  box.setAttribute("autocapitalize", "off");
  box.setAttribute("spellcheck", "false");
  box.setAttribute("aria-hidden", "true");
  box.tabIndex = -1;
  box.style.cssText = "position:fixed;left:0;bottom:0;width:1px;height:1px;opacity:0;border:0;padding:0;margin:0;pointer-events:none;caret-color:transparent;";
  document.body.append(box);
  // Fully Kiosk (with its JavaScript interface on) can put the keyboard away. A scan into this box should
  // never leave a keyboard up, whatever the scanner's own keyboard decides to do.
  const hideKb = () => { try { if (window.fully && fully.hideKeyboard && document.activeElement === box) fully.hideKeyboard(); } catch (_) {} };
  window.__hideKb = hideKb;
  const take = () => {
    const code = box.value.replace(/[\r\n]+/g, "").trim();
    box.value = "";
    if (code.length >= 3 && scanHandler) scanHandler(code);
    setTimeout(hideKb, 150); setTimeout(hideKb, 700);
  };
  // A scanner that sends keys is caught by the shared listener above; one that pastes the text in
  // ends with a line break or an Enter, caught here.
  // Nobody types into this box, so text arriving here is a scan: take it at the Enter, or once it stops
  // arriving if the scanner sends no Enter at all (a text box drops line breaks).
  let quiet;
  box.addEventListener("input", () => { clearTimeout(quiet); quiet = setTimeout(take, 250); });
  box.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); clearTimeout(quiet); take(); } });
  const editable = el => el && el !== box && (el.isContentEditable || (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) && !el.disabled && !el.readOnly
    && !/^(button|checkbox|radio|range|file|submit|color)$/i.test(el.type || "")));
  const grab = () => {
    if (document.hidden || editable(document.activeElement)) return;
    if (document.activeElement === box) return;
    // Focus it read-only first: Android doesn't raise the keyboard for a read-only box, then it takes text again.
    box.readOnly = true;
    try { box.focus({ preventScroll: true }); } catch (_) {}
    setTimeout(() => { box.readOnly = false; hideKb(); }, 30);
  };
  const soon = () => setTimeout(grab, 60);
  document.addEventListener("focusout", soon, true);
  document.addEventListener("click", soon, true);
  document.addEventListener("visibilitychange", soon);
  window.addEventListener("focus", soon);
  setInterval(grab, 1500);        // pages redrawn under us can drop focus without an event
  grab();
  // For two minutes after the app opens, log what arrives from the scanner (keys, text, focus) so a scan
  // that goes nowhere can be traced.
  const seen = [];
  const t0 = Date.now();
  const note = (what, e) => {
    if (Date.now() - t0 > 120000) return;
    const el = document.activeElement;
    seen.push(`${((Date.now() - t0) / 1000).toFixed(1)}s ${what} key=${e.key || ""} code=${e.keyCode || ""} data=${JSON.stringify(e.data || "")} into=${el ? (el.id || el.tagName) : "none"} box="${box.value}"`);
  };
  ["keydown", "keyup", "beforeinput", "input", "compositionend", "paste"].forEach(t => document.addEventListener(t, e => note(t, e), true));
  document.addEventListener("focusin", e => note("focus→" + (e.target.id || e.target.tagName), e), true);
  const flush = () => {
    if (!seen.length) return;
    api("api/client-log", { method: "POST", body: { what: "scanner", lines: seen.splice(0) } }).catch(() => {});
  };
  const fl = setInterval(() => { flush(); if (Date.now() - t0 > 125000) clearInterval(fl); }, 3000);
  seen.push("start: focused " + (document.activeElement ? (document.activeElement.id || document.activeElement.tagName) : "none") + ", hasFocus " + document.hasFocus());
}

/* ------------------------------------------------------------------ admin login */

let loginPromise = null;
function login() {
  if (loginPromise) return loginPromise;
  loginPromise = new Promise(resolve => {
    const pin = h("input", { type: "password", inputmode: "numeric", autocomplete: "off", placeholder: "PIN" });
    const err = h("div", { class: "muted small" });
    const go = async () => {
      try {
        const r = await fetch("api/admin/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pin: pin.value }) });
        if (!r.ok) throw new Error("Wrong PIN");
        C.token = (await r.json()).token;
        sessionStorage.setItem("cellar_admin_token", C.token);
        d.close(); loginPromise = null; resolve();
      } catch (e) { err.textContent = e.message; pin.value = ""; pin.focus(); }
    };
    pin.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
    const d = dialog("Admin PIN", pin, err,
      h("div", { class: "row", style: "justify-content:flex-end;margin-top:14px" }, h("button", { class: "primary", onclick: go }, "Unlock")));
    setTimeout(() => pin.focus(), 50);
  });
  return loginPromise;
}

/* ------------------------------------------------------------------ layout */

const root = () => document.getElementById("app");

function page(title, ...content) {
  const r = root();
  r.innerHTML = "";
  if (C.mode === "admin" && C.tablet) {
    r.append(tabletHeader(title));
  } else if (C.mode === "admin") {
    const hs = location.hash || "";
    const up = hs.startsWith("#/wine/") ? (sessionStorage.getItem("rep_back") || "#/wines") : hs.startsWith("#/depot/") ? "#/depots" : hs.startsWith("#/toms-list") ? "#/wines" : hs.startsWith("#/receipt") ? "#/stock" : "#/";
    const back = title ? h("a", { class: "btn adm-back", href: up, title: "Back", "aria-label": "Back" }) : null;
    if (back) back.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M15 5l-7 7 7 7"/></svg>';
    const mark = h("span", { class: "mark" });
    mark.innerHTML = '<svg width="18" height="18" viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"><path d="M14 12h36L32 32z"/><path d="M32 32v18M24 54h16"/></svg>';
    r.append(h("header", { class: "top" }, back,
      h("a", { class: "brand", href: "#/" }, mark, "The Stagger Inn"),
      title ? h("span", { class: "crumb" }, title) : null,
      h("span", { class: "spacer" }),
      barSwitch()));
    if (title) content.unshift(h("div", { class: "adm-title" }, h("h1", {}, ADM_TITLES[title] || title)));
  }
  if (C.mode !== "admin") {
    const nav = [["Orders", () => window.Cellar.viewOrders()], ["Stock", () => viewStock()], ["Levels", () => window.Cellar.viewLevels()], ["Bar", () => window.Cellar.viewBar()]];
    r.append(h("header", { class: "top svc" },
      h("span", { class: "brand" }, "Bar service"),
      h("span", { class: "spacer" }),
      nav.map(([l, go]) => h("button", { class: "small " + (title === l ? "primary" : "ghost"), onclick: go }, l))));
  }
  r.append(h("main", { "data-view": title || "Home" }, ...content));
  window.scrollTo(0, 0);
}

const ADM_TITLES = { Stock: "Stock in & out", Bar: "Bar & cocktails", Receipt: "Import a receipt" };

/* The tablet's header: Back tile, title card, bar switch. On the bar home Back returns to the tablet's own
   page (HA navigates without reloading); everywhere else it goes up within the app. */
const TAB_SUBS = { rate: "What we thought, and what to buy next", till: "Ordering for guests: everything, Private included", receipt: "Photos of a shop receipt set what we paid", orders: "Queue, guests and tonight", bar: "PerfectDraft, slushy, cocktails", levels: "What's open, what's low",
  reports: "Drink now, windows, research", stock: "Scan bottles and shelves", wines: "Everything you keep", wine: "Stock list",
  depots: "Fridges, racks, labels", depot: "Depots & shelves", displays: "Screens and their roles", settings: "Guest level and alerts" };
function tabletHome(e) {
  if (e) e.preventDefault();
  try {
    const top = window.top;
    top.history.pushState(null, "", C.tablet);
    top.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  } catch (_) { window.top.location.href = C.tablet; }
}
function tabletHeader(title) {
  const hs = location.hash || "";
  const view = (hs.match(/^#\/([^/]*)/) || [])[1] || "";
  const up = hs.startsWith("#/wine/") ? (sessionStorage.getItem("rep_back") || "#/wines") : hs.startsWith("#/depot/") ? "#/depots" : hs.startsWith("#/toms-list") ? "#/wines" : hs.startsWith("#/receipt") ? "#/stock" : "#/";
  const back = title ? h("a", { class: "tb-back", href: up }) : h("a", { class: "tb-back", href: C.tablet, onclick: tabletHome });
  back.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12H5M11 5l-7 7 7 7"/></svg><span>Back</span>';
  const name = title ? (ADM_TITLES[title] || title) : "Bar & wine";
  const sub = title ? (TAB_SUBS[view] || "The Stagger Inn") : "The Stagger Inn";
  return h("header", { class: "tb-head" }, back,
    h("div", { class: "tb-title" }, h("b", {}, name), h("small", {}, sub)),
    h("div", { class: "tb-bar" }, barSwitch()));
}

const GUEST_LEVELS = [
  ["house", "House only", "Everyday bottles and drinks"],
  ["good", "House and Good", "The usual for friends"],
  ["special", "Everything except Private", "A special night: Special bottles too"],
];
const levelName = v => (GUEST_LEVELS.find(l => l[0] === v) || [, v])[1];

/* Opening the bar: choose what guests can order tonight (guest door, phones and the bar iPad).
   The handheld always sees and can pour everything. Resolves the level, or null if cancelled. */
function openBarDialog(current) {
  return new Promise(resolve => {
    const pick = v => { d.close(); resolve(v); };
    const d = dialog("Open the bar",
      h("div", { class: "muted", style: "margin-bottom:12px" }, "What can guests order tonight? The handheld can always pour anything."),
      h("div", { class: "stack" }, GUEST_LEVELS.map(([v, l, sub]) =>
        h("button", { class: "level-pick" + (v === current ? " on" : ""), onclick: () => pick(v) },
          h("b", {}, l), h("span", { class: "muted small" }, sub), v === current ? h("span", { class: "small", style: "margin-left:auto" }, "Last time") : null))),
      h("div", { class: "row", style: "justify-content:flex-end;margin-top:14px" },
        h("button", { onclick: () => { d.close(); resolve(null); } }, "Cancel")));
  });
}

async function setBar(open) {
  const body = { bar_open: open };
  if (open) {
    const cur = (C.settings && C.settings.guest_level) || "good";
    const level = await openBarDialog(cur);
    if (!level) return null;
    body.guest_level = level;
  }
  const s = await api("api/settings", { method: "PATCH", body });
  C.settings = s;
  toast(s.bar_open ? `Bar open · guests can order ${levelName(s.guest_level)}` : "Bar closed: tonight's journal is under Orders, Past sessions");
  return s;
}

function barSwitch() {
  const input = h("input", { type: "checkbox" });
  const dot = h("span", { class: "dot" });
  const label = h("span", {}, "Bar");
  const sw = h("label", { class: "switch", title: "Bar open" }, input, h("span"));
  const show = open => { input.checked = open; label.textContent = open ? "Bar open" : "Bar closed"; dot.classList.toggle("on", open); };
  api("api/settings").then(s => { C.settings = s; show(s.bar_open); }).catch(() => {});
  input.addEventListener("change", async () => {
    const want = input.checked;
    try {
      const s = await setBar(want);
      if (!s) { input.checked = !want; return; }
      show(s.bar_open);
      if (!location.hash || location.hash === "#/") viewHome();
    } catch (e) { toast(e.message, true); input.checked = !want; }
  });
  return h("span", { class: "adm-bar" }, dot, label, sw);
}

/* ------------------------------------------------------------------ home */

const TILE_ICONS = {
  star: '<path d="M12 3.2l2.7 5.6 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1L3.2 9.7l6.1-.9z"/>',
  stock: '<path d="M4 8V5h3M17 5h3v3M20 16v3h-3M7 19H4v-3"/><path d="M8 9v6M11 9v6M14 9v6M17 9v6"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
  levels: '<path d="M5 20V11M12 20V4M19 20v-6"/>',
  orders: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
  till: '<rect x="3" y="10" width="18" height="10" rx="2"/><path d="M7 10V5h10v5"/><path d="M8 14h2M12 14h2M16 14h0M8 17h8"/>',
  bar: '<path d="M5 4h14l-7 8z"/><path d="M12 12v7M8 20h8"/>',
  depots: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M4 15h16"/>',
  displays: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
};

function viewHome() {
  const hr = new Date().getHours();
  const hello = hr >= 4 && hr < 12 ? "Good morning" : hr >= 12 && hr < 17 ? "Good afternoon" : "Good evening";
  const status = h("div", { class: "adm-status closed" }, h("img", { src: "static/bar.jpg", alt: "" }),
    h("div", { class: "k" }, "The bar"), h("h2", {}, "…"));
  const stat = (href, label) => {
    const b = h("b", {}, "–");
    const a = h("a", { class: "adm-stat", href }, b, h("span", {}, label));
    return { a, set: (n, alert) => { b.textContent = String(n); a.classList.toggle("alert", !!alert); } };
  };
  const sOrders = stat("#/orders", "orders to make"), sGuests = stat("#/orders", "guests here now"),
        sDrinks = stat("#/orders", "drinks this session"), sCheck = stat("#/levels", "open bottles to check");
  page("",
    C.tablet ? null : h("div", { class: "adm-title" }, h("div", { class: "eb" }, hello), h("h1", {}, "The Stagger Inn")),
    h("div", { class: "adm-hero" }, status, h("div", { class: "adm-stats" }, sOrders.a, sGuests.a, sDrinks.a, sCheck.a)),
    h("div", { class: "adm-sec" }, "Behind the bar"),
    h("div", { class: "tiles" },
      tile("#/till", "till", "#ffb340", "Take an order", "For orders given out loud"),
      tile("#/orders", "orders", "#ff9f0a", "Orders", "Queue, guests and tonight"),
      tile("#/bar", "bar", "#d94a64", "Bar & cocktails", "PerfectDraft, slushy, cocktails"),
      tile("#/levels", "levels", "#30d158", "Levels", "What's open, what's low"),
      tile("#/reports", "list", "#ffd60a", "Wine reports", "Drink now, windows, research"),
      tile("#/rate", "star", "#ffd60a", "Rate & reorder", "Our ratings, what to buy"),
      tile("#/stock", "stock", "#0a84ff", "Stock in & out", "Scan bottles and shelves")),
    h("div", { class: "adm-sec", style: "margin-top:22px" }, "Set-up"),
    h("div", { class: "tiles" },
      tile("#/wines", "list", "#bf5af2", "Stock list", "Everything you keep"),
      tile("#/depots", "depots", "#64d2ff", "Depots & shelves", "Fridges, racks, labels"),
      tile("#/displays", "displays", "#5e5ce6", "Displays", "Screens and their roles"),
      tile("#/settings", "settings", "#8e8e93", "Settings", "Guest level and alerts")));
  // Live numbers for the hero.
  Promise.all([api("api/settings"), api("api/orders").catch(() => ({ orders: [] })), api("api/guests").catch(() => null),
               api("api/sessions").catch(() => ({ current: null })), api("api/levels/open").catch(() => null), api("api/taps").catch(() => ({ taps: [] }))])
    .then(([st, o, g, ss, op, tp]) => {
      C.settings = st;
      const open = st.bar_open;
      status.classList.toggle("closed", !open);
      const tapNow = (tp.taps || []).filter(t => t.item);
      const line = tapNow.map(t => t.kind === "slushy" ? `${t.item.name} in the slushy machine` : `${[t.item.producer, t.item.name].filter(Boolean).join(" ")} on draught`).join(" · ");
      status.innerHTML = "";
      // Element.append() writes null as the text "null", so the missing guests chip (bar closed) is filtered out.
      const statusParts = [h("img", { src: "static/bar.jpg", alt: "" }),
        h("div", { class: "k" }, open ? "The bar is open" : "The bar is closed"),
        h("h2", {}, open ? (ss.current ? `Open since ${new Date(ss.current.session.opened_at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : "Open") : "Lights off"),
        h("div", { class: "s" }, open ? (line || "Nothing on draught or in the slushy machine.") : "Guests can't order, and the Stagger Inn Wi-Fi has no internet."),
        open ? h("button", { class: "small level-chip", onclick: async () => {
          const cur = (C.settings && C.settings.guest_level) || "good";
          const v = await new Promise(res => {
            const d = dialog("What can guests order?",
              h("div", { class: "stack" }, GUEST_LEVELS.map(([lv, l, sub]) => h("button", { class: "level-pick" + (lv === cur ? " on" : ""), onclick: () => { d.close(); res(lv); } }, h("b", {}, l), h("span", { class: "muted small" }, sub)))),
              h("div", { class: "row", style: "justify-content:flex-end;margin-top:14px" }, h("button", { onclick: () => { d.close(); res(null); } }, "Cancel")));
          });
          if (!v) return;
          try { C.settings = await api("api/settings", { method: "PATCH", body: { guest_level: v } }); toast("Guests can now order " + levelName(v)); viewHome(); }
          catch (e) { toast(e.message, true); }
        } }, "Guests: " + levelName((C.settings && C.settings.guest_level) || "good") + " ›") : null,
        h("button", { class: "go " + (open ? "" : "primary"), onclick: async () => {
          try { if (await setBar(!open)) viewHome(); }
          catch (e) { toast(e.message, true); }
        } }, open ? "Close the bar" : "Open the bar")];
      status.append(...statusParts.filter(Boolean));
      sOrders.set(o.orders.length, o.orders.length > 0);
      sGuests.set(g ? g.online : 0);
      sDrinks.set(ss.current ? ss.current.totals.drinks : 0);
      sCheck.set(op ? op.summary.flags : 0, op && op.summary.flags > 0);
    }).catch(() => {});
}
function tile(href, icon, colour, title, sub) {
  const ico = h("span", { class: "ico", style: `background:linear-gradient(160deg, ${colour}, ${colour}cc);color:${colour}` });
  ico.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${TILE_ICONS[icon]}</svg>`;
  return h("a", { class: "tile", href }, ico, h("span", {}, h("div", { class: "big" }, title), h("div", { class: "muted small" }, sub)));
}

/* ------------------------------------------------------------------ receipt import
   Photos of a shop receipt (up to four for a long one). Claude lists the lines, works out the price per
   bottle after any multi-buy, and matches each drink to the stock list. Nothing changes until Save: then
   the price paid per bottle is updated (in the change log, so it can be undone) and, if ticked, the guest
   level follows the price (under £15 House, £15–40 Good, over £40 Special; Private is never changed). */

const TIER_NAMES = { house: "House", good: "Good", special: "Special", private: "Private" };
async function viewReceipt() {
  const photos = [];
  const thumbs = h("div", { class: "rc-thumbs" });
  const file = h("input", { type: "file", accept: "image/*", multiple: true, style: "display:none" });
  const cam = h("input", { type: "file", accept: "image/*", capture: "environment", style: "display:none" });
  const readBtn = h("button", { class: "primary", disabled: true }, "Read the receipt");
  const drawThumbs = () => {
    thumbs.innerHTML = "";
    photos.forEach((p, i) => thumbs.append(h("div", { class: "rc-thumb" }, h("img", { src: URL.createObjectURL(p), alt: "" }),
      h("button", { class: "small", title: "Remove", onclick: () => { photos.splice(i, 1); drawThumbs(); } }, "×"))));
    readBtn.disabled = !photos.length;
    readBtn.textContent = photos.length > 1 ? `Read the receipt (${photos.length} photos)` : "Read the receipt";
  };
  const add = async list => {
    for (const f of list) { if (photos.length < 4) photos.push(await shrink(f, 2200)); }
    if (list.length && photos.length >= 4) toast("Up to four photos for one receipt");
    drawThumbs();
  };
  file.addEventListener("change", () => { add([...file.files]); file.value = ""; });
  cam.addEventListener("change", () => { add([...cam.files]); cam.value = ""; });
  const result = h("div", { id: "rc-result" });
  readBtn.onclick = async () => {
    readBtn.disabled = true;
    result.innerHTML = "";
    result.append(h("div", { class: "card" }, h("div", { class: "spinner" }), h("div", { class: "muted", style: "text-align:center" }, "Reading the receipt…")));
    try {
      const fd = new FormData();
      photos.forEach((p, i) => fd.append("images", p, `receipt-${i + 1}.jpg`));
      const [r, list] = await Promise.all([api("api/receipts/read", { method: "POST", body: fd }), api("api/wines?stock=any")]);
      result.innerHTML = "";
      result.append(receiptReview(r, list.wines || list));
      result.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) { result.innerHTML = ""; toast(e.message, true); }
    readBtn.disabled = !photos.length;
  };
  let past = null;
  try { past = (await api("api/receipts")).receipts; } catch (_) { past = []; }
  page("Receipt",
    h("div", { class: "card" },
      h("h3", {}, "Photograph the receipt"),
      h("div", { class: "muted small", style: "margin:4px 0 14px" }, "Flat and well lit, the whole width in the picture. A long receipt can be up to four photos, top to bottom. Nothing changes until you check the matches and press Save."),
      thumbs,
      h("div", { class: "row", style: "margin-top:12px" },
        h("button", { onclick: () => cam.click() }, "Take a photo"),
        h("button", { onclick: () => file.click() }, "Choose photos"),
        h("span", { class: "grow" }), readBtn),
      file, cam),
    result,
    past && past.length ? h("div", { class: "card" }, h("h3", {}, "Receipts imported"),
      h("div", { class: "muted small", style: "margin:2px 0 4px" }, "Tap one to change a match or a price."),
      h("div", { class: "list", style: "margin-top:8px" }, past.map(p => h("button", { class: "item rc-past", onclick: async () => {
        try {
          const [r, list] = await Promise.all([api("api/receipts/" + p.id), api("api/wines?stock=any")]);
          result.innerHTML = ""; result.append(receiptReview(r, list.wines || list));
          result.scrollIntoView({ behavior: "smooth", block: "start" });
        } catch (e) { toast(e.message, true); }
      } },
        h("div", { class: "grow" }, h("div", { class: "title" }, p.retailer || "Receipt"),
          h("div", { class: "muted small" }, [p.bought_on ? new Date(p.bought_on + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "",
            `${p.matched} of ${p.lines} lines matched`].filter(Boolean).join(" · "))),
        p.total != null ? h("span", { class: "count" }, "£" + Number(p.total).toFixed(2)) : null)))) : null);
}

function receiptReview(r, wines) {
  const sorted = [...wines].filter(w => !w.untracked).sort((a, b) => wineTitle(a).localeCompare(wineTitle(b)));
  const money = v => v == null || v === "" ? "–" : "£" + Number(v).toFixed(2);
  const drinks = r.lines.filter(l => l.drink), other = r.lines.filter(l => !l.drink);
  const rows = [];
  const rowFor = l => {
    const sel = h("select", {}, h("option", { value: "" }, "Not one of ours / skip"),
      sorted.map(w => h("option", { value: w.id, selected: w.id === l.wine_id }, wineTitle(w))));
    const price = h("input", { type: "number", step: "0.01", min: "0", value: l.unit_price == null ? "" : Number(l.unit_price).toFixed(2), inputmode: "decimal", class: "rc-price" });
    const tierBox = h("input", { type: "checkbox" });
    const tierLbl = h("span", {});
    const now = h("div", { class: "muted small" });
    const refresh = () => {
      const w = wines.find(x => String(x.id) === sel.value);
      const p = parseFloat(price.value);
      const t = isNaN(p) ? null : p < 15 ? "house" : p <= 40 ? "good" : "special";
      now.textContent = w ? `Now ${money(w.price)} · ${TIER_NAMES[w.tier] || w.tier}` : "";
      const can = w && t && w.tier !== "private" && w.tier !== t;
      tierBox.disabled = !can; if (!can) tierBox.checked = false;
      tierLbl.textContent = !w ? "" : w.tier === "private" ? "Private stays Private" : !t ? "" : w.tier === t ? `Already ${TIER_NAMES[t]}` : `Make it ${TIER_NAMES[t]}`;
    };
    sel.onchange = refresh; price.oninput = refresh;
    const el = h("div", { class: "rc-row" + (l.wine_id ? "" : " unmatched") },
      h("div", { class: "rc-what" }, h("div", { class: "title" }, l.product || l.text),
        h("div", { class: "muted small" }, [l.text, l.qty > 1 ? `× ${l.qty}` : "", l.note].filter(Boolean).join(" · "))),
      h("div", { class: "rc-match" }, sel, now),
      h("label", { class: "rc-p" }, h("span", {}, "£ each"), price),
      h("label", { class: "row rc-tier" }, tierBox, tierLbl));
    refresh();
    rows.push({ l, sel, price, tierBox });
    return el;
  };
  const save = h("button", { class: "primary" }, r.saved ? "Save changes" : "Save prices");
  save.onclick = async () => {
    save.disabled = true;
    const lines = r.lines.map(l => {
      const x = rows.find(y => y.l === l);
      if (!x) return { id: l.id, text: l.text, product: l.product, drink: l.drink, qty: l.qty, unit_price: l.unit_price, wine_id: null };
      const p = parseFloat(x.price.value);
      return { id: l.id, text: l.text, product: l.product, drink: l.drink, qty: l.qty, unit_price: isNaN(p) ? null : p,
        wine_id: x.sel.value ? Number(x.sel.value) : null, set_tier: x.tierBox.checked };
    });
    try {
      const out = r.saved
        ? await api(`api/receipts/${r.id}/lines`, { method: "POST", body: { lines } })
        : await api("api/receipts/apply", { method: "POST", body: { retailer: r.retailer, date: r.date, total: r.total, images: r.images, lines } });
      toast(`Saved: ${out.prices} price${out.prices === 1 ? "" : "s"}` + (out.tiers ? `, ${out.tiers} guest level${out.tiers === 1 ? "" : "s"}` : ""));
      viewReceipt();
    } catch (e) { toast(e.message, true); save.disabled = false; }
  };
  const matched = drinks.filter(l => l.wine_id).length;
  return h("div", {},
    h("div", { class: "card" },
      h("div", { class: "row between" },
        h("div", {}, h("h3", { style: "margin:0" }, r.retailer || "Receipt"),
          h("div", { class: "muted small" }, [r.date ? new Date(r.date + "T12:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" }) : "No date found",
            r.total != null ? "Total " + money(r.total) : "", `${drinks.length} drink${drinks.length === 1 ? "" : "s"}, ${matched} matched`].filter(Boolean).join(" · "))),
        save),
      r.error ? h("div", { class: "muted", style: "margin-top:10px" }, r.error) : null),
    drinks.length ? h("div", { class: "card" }, h("h3", {}, "Drinks"),
      h("div", { class: "muted small", style: "margin:2px 0 10px" }, "Check each match and price. Choose \"Not one of ours\" for anything that isn't in the stock list."),
      h("div", { class: "rc-list" }, drinks.map(rowFor))) : null,
    other.length ? h("details", { class: "card rc-other" }, h("summary", {}, `${other.length} other line${other.length === 1 ? "" : "s"} (food and the rest), left out`),
      h("div", { class: "rc-list" }, other.map(rowFor))) : null);
}

/* ------------------------------------------------------------------ stock in & out */

const stock = { mode: "add", shelf: null };

/* ------------------------------------------------------------------ camera barcodes
   The kitchen tablet has no scanner, only a camera. Home Assistant is on plain http, where browsers don't
   allow live camera video, so it takes a photo and the barcode is read here on the screen (ZXing, loaded
   only when first needed). Whatever is read goes to the same place a scanner's would. */

let zxingLoading = null;
function loadZXing() {
  if (window.ZXing) return Promise.resolve();
  return zxingLoading || (zxingLoading = new Promise((res, rej) => {
    const s = document.createElement("script");
    s.src = "static/zxing.min.js";
    s.onload = res;
    s.onerror = () => { zxingLoading = null; rej(new Error("Couldn't load the barcode reader")); };
    document.head.append(s);
  }));
}

async function readBarcode(file) {
  await loadZXing();
  const Z = window.ZXing;
  const hints = new Map();
  hints.set(Z.DecodeHintType.TRY_HARDER, true);
  hints.set(Z.DecodeHintType.POSSIBLE_FORMATS, [Z.BarcodeFormat.EAN_13, Z.BarcodeFormat.EAN_8, Z.BarcodeFormat.UPC_A,
    Z.BarcodeFormat.UPC_E, Z.BarcodeFormat.CODE_128, Z.BarcodeFormat.CODE_39, Z.BarcodeFormat.ITF, Z.BarcodeFormat.QR_CODE]);
  const reader = new Z.MultiFormatReader();
  reader.setHints(hints);
  let img;
  try { img = await createImageBitmap(file, { imageOrientation: "from-image" }); }
  catch (_) { img = await createImageBitmap(file); }
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  // Phone photos are big and the barcode small: try a few sizes, and turned on its side.
  for (const max of [1600, 1100, 2400, 800]) {
    for (const turn of [0, 90]) {
      const k = Math.min(1, max / Math.max(img.width, img.height));
      const w = Math.round(img.width * k), hgt = Math.round(img.height * k);
      canvas.width = turn ? hgt : w; canvas.height = turn ? w : hgt;
      ctx.save();
      if (turn) { ctx.translate(hgt, 0); ctx.rotate(Math.PI / 2); }
      ctx.drawImage(img, 0, 0, w, hgt);
      ctx.restore();
      try {
        const bits = new Z.BinaryBitmap(new Z.HybridBinarizer(new Z.HTMLCanvasElementLuminanceSource(canvas)));
        const text = reader.decode(bits).getText();
        if (checkDigitOK(text.trim())) return text;
      } catch (_) { /* not at this size or angle */ }
    }
  }
  return null;
}

/* Live camera: point it at a barcode and it beeps and carries on, no button to press. Browsers only allow
   live camera video on a secure page (https, or a Chrome flag for this address), so this is used whenever
   it's allowed and the photo button otherwise. Uses the built-in BarcodeDetector where there is one
   (Chrome on Android), ZXing on video frames where not. */
/* Every camera this page opens is remembered and closed when the page goes away (app closed, reloaded,
   sent to the background or the screen turned off). On the handheld a camera left open by a page that
   has gone keeps the whole camera system busy until the device is restarted. */
const openStreams = new Set();
function closeAllCameras() {
  openStreams.forEach(s => { try { s.getTracks().forEach(t => t.stop()); } catch (_) {} });
  openStreams.clear();
}
if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia && !navigator.mediaDevices.__cellarWrapped) {
  const gum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async (c) => {
    const s = await gum(c);
    openStreams.add(s);
    s.getTracks().forEach(t => t.addEventListener("ended", () => { if (!s.getTracks().some(x => x.readyState === "live")) openStreams.delete(s); }));
    return s;
  };
  navigator.mediaDevices.__cellarWrapped = true;
  window.addEventListener("pagehide", closeAllCameras);
  window.addEventListener("beforeunload", closeAllCameras);
  document.addEventListener("visibilitychange", () => { if (document.hidden) closeAllCameras(); });
  document.addEventListener("freeze", closeAllCameras);
}

const liveCameraOK = () => !!(window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);

function beep() {
  try {
    const a = new (window.AudioContext || window.webkitAudioContext)();
    const o = a.createOscillator(), g = a.createGain();
    o.frequency.value = 1760; o.type = "square";
    g.gain.setValueAtTime(0.0001, a.currentTime); g.gain.exponentialRampToValueAtTime(0.18, a.currentTime + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, a.currentTime + 0.12);
    o.connect(g).connect(a.destination); o.start(); o.stop(a.currentTime + 0.13);
    setTimeout(() => a.close(), 300);
  } catch (_) { /* no sound */ }
  if (navigator.vibrate) navigator.vibrate(40);
}

// EAN-13, EAN-8, UPC-A and UPC-E style numbers carry a check digit: a misread usually breaks it.
function checkDigitOK(code) {
  if (!/^\d+$/.test(code) || ![8, 12, 13, 14].includes(code.length)) return true;   // not a product number
  const d = code.split("").map(Number), last = d.pop();
  let sum = 0;
  d.reverse().forEach((n, i) => { sum += n * (i % 2 === 0 ? 3 : 1); });
  return (10 - (sum % 10)) % 10 === last;
}

async function liveScan(title = "Point the camera at a barcode") {
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: false,
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } } });
  } catch (e) {
    toast(e.name === "NotAllowedError" ? "Live camera not allowed here, so take a photo instead (Fully: turn on Enable Webcam Access)." : "Couldn't start the live camera, so take a photo instead.", true);
    return undefined;   // tells the button to fall back to a photo
  }
  const video = h("video", { playsinline: true, muted: true, autoplay: true, class: "live-video" });
  video.srcObject = stream;
  const status = h("div", { class: "live-status" }, title);
  const track = stream.getVideoTracks()[0];
  let torchOn = false;
  const caps = track.getCapabilities ? track.getCapabilities() : {};
  const torch = caps.torch ? h("button", { class: "small", onclick: async () => {
    torchOn = !torchOn; try { await track.applyConstraints({ advanced: [{ torch: torchOn }] }); } catch (_) {} torch.textContent = torchOn ? "Light off" : "Light on";
  } }, "Light on") : null;
  let done = false, timer = null;
  return new Promise(resolve => {
    const finish = code => {
      if (done) return;
      done = true; clearTimeout(timer);
      stream.getTracks().forEach(t => t.stop());
      ov.remove();
      resolve(code);
    };
    const ov = h("div", { class: "live-overlay" },
      h("div", { class: "live-frame" }, video, h("div", { class: "live-guide" })),
      status,
      h("div", { class: "row", style: "justify-content:center;gap:10px" }, torch,
        h("button", { class: "small", onclick: () => finish(null) }, "Cancel")));
    document.body.append(ov);
    let detector = null;
    if ("BarcodeDetector" in window) {
      try { detector = new window.BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a", "upc_e", "code_128", "code_39", "itf", "qr_code"] }); } catch (_) { detector = null; }
    }
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    let reader = null, lastRead = null, misses = 0;
    const tick = async () => {
      if (done) return;
      if (video.readyState >= 2) {
        try {
          let code = null;
          if (detector) {
            const found = await detector.detect(video);
            if (found.length) code = found[0].rawValue;
          } else {
            if (!reader) {
              await loadZXing();
              const Z = window.ZXing, hints = new Map();
              hints.set(Z.DecodeHintType.TRY_HARDER, true);
              hints.set(Z.DecodeHintType.POSSIBLE_FORMATS, [Z.BarcodeFormat.EAN_13, Z.BarcodeFormat.EAN_8, Z.BarcodeFormat.UPC_A,
                Z.BarcodeFormat.UPC_E, Z.BarcodeFormat.CODE_128, Z.BarcodeFormat.CODE_39, Z.BarcodeFormat.ITF, Z.BarcodeFormat.QR_CODE]);
              reader = new Z.MultiFormatReader(); reader.setHints(hints);
            }
            const Z = window.ZXing;
            const k = Math.min(1, 1000 / video.videoWidth);
            canvas.width = Math.round(video.videoWidth * k); canvas.height = Math.round(video.videoHeight * k);
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            try { code = reader.decode(new Z.BinaryBitmap(new Z.HybridBinarizer(new Z.HTMLCanvasElementLuminanceSource(canvas)))).getText(); }
            catch (_) { code = null; }
          }
          // Only accept a code read the same way on two frames in a row, with a valid check digit:
          // a single glimpse at an angle is where the wrong numbers come from.
          code = code ? code.trim() : null;
          if (code && !checkDigitOK(code)) code = null;
          if (code && code === lastRead) { beep(); status.textContent = "Got it"; ov.classList.add("hit"); setTimeout(() => finish(code), 250); return; }
          if (code) { lastRead = code; status.textContent = "Hold still…"; }
          else if (lastRead && ++misses > 4) { lastRead = null; misses = 0; status.textContent = title; }
        } catch (_) { /* keep looking */ }
      }
      timer = setTimeout(tick, detector ? 120 : 220);
    };
    video.addEventListener("loadeddata", tick, { once: true });
    // The camera said it opened but no picture has come: close it and say so (liveLabel reopens it once).
    setTimeout(() => {
      if (settled || video.videoWidth) return;
      diag.push(`no picture after 4.5 s (readyState ${video.readyState}, track ${track.readyState}${track.muted ? ", muted" : ""})`);
      report();
      finish("no picture");
    }, 4500);
  });
}

/* Live label camera: hold the bottle up and it takes the picture by itself once the label is steady and in
   focus, with a beep, the way the barcode scanner does. A shutter button is there for anyone in a hurry.
   While it waits it also looks for the bottle's barcode, so a bottle added without scanning still gets one.
   mount: an element to show the camera in (the handheld's frame); without it, a full-screen viewfinder.
   Resolves { blob, barcode }, null if cancelled, or undefined if the live camera isn't allowed here. */
/* Open a camera, but give up after a few seconds: some handheld cameras never answer at all, which left
   the Take photo button doing nothing. */
function openCamera(video, ms = 6000) {
  return new Promise((resolve, reject) => {
    let done = false;
    const timer = setTimeout(() => { done = true; const e = new Error("the camera didn't answer"); e.name = "Timeout"; reject(e); }, ms);
    navigator.mediaDevices.getUserMedia({ audio: false, video }).then(st => {
      clearTimeout(timer);
      if (done) { st.getTracks().forEach(t => t.stop()); return; }   // answered too late: let it go
      resolve(st);
    }, e => { clearTimeout(timer); if (!done) reject(e); });
  });
}

/* The rear camera's id, remembered once found. Camera names are only shown once camera access has been
   granted, so if they're blank, open the default camera for a moment to unlock them. */
/* Give up on a camera step that never finishes: when the handheld's camera system is jammed, even asking
   for the list of cameras never comes back, which left "Starting the camera…" up for ever. */
function inTime(p, ms, what) {
  return Promise.race([p, new Promise((_, rej) => setTimeout(() => { const e = new Error(what + " didn't answer"); e.name = "Timeout"; rej(e); }, ms))]);
}

async function rearCameraId() {
  try {
    const saved = localStorage.getItem("cellar_rear_cam2");
    const list = async () => (await inTime(navigator.mediaDevices.enumerateDevices(), 3000, "camera list")).filter(d => d.kind === "videoinput");
    let cams = await list();
    if (saved && cams.some(c => c.deviceId === saved)) return saved;
    if (cams.length < 2) return null;
    if (!cams.some(c => c.label)) {
      try { const t = await openCamera(true, 4000); t.getTracks().forEach(x => x.stop()); } catch (_) { return null; }
      await new Promise(r => setTimeout(r, 600));        // let the camera close before opening another
      cams = await list();
    }
    // The main rear camera: Android numbers it lowest ("camera2 0, facing back"); others facing back are
    // extra lenses or the barcode reader and may never answer.
    const num = c => parseInt((c.label.match(/camera2 (\d+)/) || [])[1] || "9", 10);
    const back = cams.filter(c => /back|rear|environment|facing back/i.test(c.label)).sort((a, b) => num(a) - num(b))[0]
      || cams.find(c => c.label && !/front|user|selfie/i.test(c.label));
    if (back) { try { localStorage.setItem("cellar_rear_cam2", back.deviceId); } catch (_) {} }
    return back ? back.deviceId : null;
  } catch (_) { return null; }
}

/* One live camera at a time. A second tap on Take photo while the camera was starting opened the camera a
   second time over the first, which left a black frame from then on. Extra taps are now ignored, anything
   left open is closed first, and if no picture arrives the camera is reopened once before giving up. */
let liveBusy = false;
async function liveLabel(opts = {}) {
  if (liveBusy) return null;                       // already open or opening: ignore the extra tap
  liveBusy = true;
  try {
    let got = await liveLabelOnce(opts);
    if (got === "no picture") {
      closeAllCameras();
      await new Promise(r => setTimeout(r, 700));
      got = await liveLabelOnce(opts, true);
    }
    if (got === "no picture") {
      toast("The camera opened but sent no picture, so take a photo instead.", true);
      return undefined;
    }
    return got;
  } finally { liveBusy = false; }
}

async function liveLabelOnce({ mount = null, title = "Hold the front label inside the frame" } = {}, retry = false) {
  if (!liveCameraOK()) return undefined;
  closeAllCameras();                                // nothing left over from an earlier go
  if (mount) mount.querySelectorAll(".live-inline").forEach(e => e.remove());
  toast(retry ? "Trying the camera again…" : "Starting the camera…");
  const diag = [];
  const report = () => api("api/client-log", { method: "POST", body: { what: "label camera", lines: diag } }).catch(() => {});
  try {
    const cams = (await inTime(navigator.mediaDevices.enumerateDevices(), 3000, "camera list")).filter(d => d.kind === "videoinput");
    diag.push("cameras: " + cams.map(c => `${c.label || "(no name)"} [${c.deviceId.slice(0, 6)}]`).join(" | "));
  } catch (e) {
    // The camera system isn't answering at all: say so and go to the camera app instead of waiting for ever.
    diag.push("camera list failed: " + e.name + " " + (e.message || ""));
    report();
    toast("The camera isn't answering (restarting the handheld clears this), so take a photo instead.", true);
    return undefined;
  }
  // Pick the rear camera by name where the browser will tell us (Android calls it "camera2 0, facing back"),
  // then try a standard size, then let that camera choose. Some handheld cameras send garbled frames at sizes
  // they don't really do, refuse others, and won't open at all when asked for "the camera facing the room".
  const rearId = await rearCameraId();
  const pick = rearId ? { deviceId: { exact: rearId } } : { facingMode: { ideal: "environment" } };
  // Sizes the handheld's main rear camera gives a clean picture at (its camera test: everything except
  // 2560 x 1440, which comes out striped). With a named rear camera, never fall back to "any camera": the
  // handheld's second back-facing camera never answers and jams the camera system.
  const tries = rearId
    ? [{ ...pick, width: { ideal: 1920 }, height: { ideal: 1080 } }, { ...pick, width: { ideal: 1280 }, height: { ideal: 960 } }]
    : [{ ...pick, width: { ideal: 1920 }, height: { ideal: 1080 } }, { ...pick }, true];
  let stream, lastErr;
  diag.push("rear camera id: " + (rearId ? rearId.slice(0, 6) : "none"));
  for (const video of tries) {
    try {
      stream = await openCamera(video, 5000);
      const st = stream.getVideoTracks()[0];
      const set = st.getSettings ? st.getSettings() : {};
      diag.push(`opened ${JSON.stringify(video)}: ${st.label} ${set.width}x${set.height} ${set.facingMode || ""}`);
      break;
    } catch (e) {
      diag.push(`failed ${JSON.stringify(video)}: ${e.name} ${e.message || ""}`);
      lastErr = e;
      if (e.name === "NotAllowedError") break;
      await new Promise(r => setTimeout(r, 300));
    }
  }
  report();
  if (!stream) {
    const e = lastErr || {};
    toast(e.name === "NotAllowedError" ? "Live camera not allowed here, so take a photo instead (Fully: turn on Enable Webcam Access)."
      : `Couldn't start the live camera (${e.name || "error"}${e.message ? ": " + e.message : ""}), so take a photo instead.`, true);
    return undefined;
  }
  const video = h("video", { playsinline: true, muted: true, autoplay: true, class: "live-video" });
  video.srcObject = stream;
  video.play().catch(() => {});
  const track = stream.getVideoTracks()[0];
  try { await track.applyConstraints({ advanced: [{ focusMode: "continuous" }] }); } catch (_) { /* not supported */ }
  const status = h("div", { class: "live-status" }, title);
  const ring = h("div", { class: "live-hold" });
  const guide = h("div", { class: "live-guide label" }, ring);
  let torchOn = false;
  const caps = track.getCapabilities ? track.getCapabilities() : {};
  const torch = caps.torch ? h("button", { class: "small", onclick: async () => {
    torchOn = !torchOn; try { await track.applyConstraints({ advanced: [{ torch: torchOn }] }); } catch (_) {} torch.textContent = torchOn ? "Light off" : "Light on";
  } }, "Light on") : null;
  let done = false, timer = null, barcode = "", auto = false;
  const stats = [], miss = { move: 0, focus: 0, dark: 0 };   // what auto-capture saw, logged at the end
  return new Promise(resolve => {
    const stop = () => { done = true; clearTimeout(timer); stream.getTracks().forEach(t => t.stop()); };
    let settled = false;
    const finish = res => {
      if (settled) return;
      settled = true; stop();
      if (stats.length) {
        const q = (k, p) => { const v = stats.map(r => r[k]).sort((a, b) => a - b); return v[Math.min(v.length - 1, Math.floor(p * v.length))].toFixed(1); };
        diag.push(`auto-capture: ${res && res.auto ? "took it itself" : res ? "picture taken by hand" : "cancelled"} after ${stats.length} frames; ` +
          `movement median ${q(0, .5)} / best 10% ${q(0, .1)}; sharpness median ${q(1, .5)} (best ${q(2, .9)}); brightness ${q(3, .5)}; ` +
          `held back by movement ${miss.move}, focus ${miss.focus}, dark ${miss.dark}`);
        report();
      }
      if (ov) ov.remove();
      if (mount) { mount.classList.remove("live-on", "hit"); inline.remove(); }
      resolve(res);
    };
    const snap = () => {
      if (done || !video.videoWidth) return;
      const c = document.createElement("canvas");
      c.width = video.videoWidth; c.height = video.videoHeight;
      c.getContext("2d").drawImage(video, 0, 0);
      beep();
      status.textContent = "Got it";
      (ov || mount).classList.add("hit");
      stop();
      c.toBlob(async blob => {
        // No barcode seen live (no built-in detector)? Look for one in the photo itself, but don't hold things up.
        if (!barcode) {
          status.textContent = "Got it · checking for a barcode…";
          try { barcode = (await Promise.race([readBarcode(blob), new Promise(r => setTimeout(() => r(null), 2500))]) || "").trim(); }
          catch (_) { barcode = ""; }
          if (barcode && !/^\d{8,14}$/.test(barcode)) barcode = "";     // only a product barcode (EAN/UPC)
        }
        setTimeout(() => finish({ blob, barcode, auto }), 150);
      }, "image/jpeg", 0.9);
    };
    const shutter = h("button", { class: "primary live-shutter", onclick: snap, "aria-label": "Take the picture" });
    const cancel = h("button", { class: "small", onclick: () => finish(null) }, "Cancel");
    let ov = null, inline = null;
    if (mount) {
      inline = h("div", { class: "live-inline" }, video, guide, h("div", { class: "live-inline-bar" }, status, h("div", { class: "row" }, torch, cancel, shutter)));
      mount.classList.add("live-on");
      mount.append(inline);
    } else {
      ov = h("div", { class: "live-overlay" },
        h("div", { class: "live-frame" }, video, guide),
        status,
        h("div", { class: "row", style: "justify-content:center;gap:14px;align-items:center" }, torch, cancel, shutter));
      document.body.append(ov);
    }
    let detector = null;
    if ("BarcodeDetector" in window) {
      try { detector = new window.BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a", "upc_e"] }); } catch (_) { detector = null; }
    }
    // Steady and sharp: compare each small frame with the last (movement) and measure edge contrast (focus).
    const W = 240;
    const cv = document.createElement("canvas"), cx = cv.getContext("2d", { willReadFrequently: true });
    let prev = null, steady = 0, best = 0, n = 0;
    const t0 = Date.now();
    const NEED = 5;                  // steady frames, about 0.65 s
    const tick = async () => {
      if (done) return;
      if (video.readyState >= 2 && video.videoWidth) {
        n++;
        const H = Math.round(W * video.videoHeight / video.videoWidth);
        cv.width = W; cv.height = H;
        // only the guide area counts: the middle of the picture
        cx.drawImage(video, video.videoWidth * 0.12, video.videoHeight * 0.18, video.videoWidth * 0.76, video.videoHeight * 0.64, 0, 0, W, H);
        const px = cx.getImageData(0, 0, W, H).data;
        const g = new Uint8Array(W * H);
        for (let i = 0, j = 0; j < g.length; i += 4, j++) g[j] = (px[i] * 77 + px[i + 1] * 150 + px[i + 2] * 29) >> 8;
        let move = 0, sharp = 0, mean = 0;
        for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
          const k = y * W + x;
          sharp += Math.abs(g[k + 1] - g[k - 1]) + Math.abs(g[k + W] - g[k - W]);
          mean += g[k];
          if (prev) move += Math.abs(g[k] - prev[k]);
        }
        const area = (W - 2) * (H - 2);
        sharp /= area; move /= area; mean /= area;
        best = Math.max(best * 0.995, sharp);
        prev = g;
        // Handheld-friendly: a hand is never perfectly still and the lens keeps nudging its focus, so the old
        // limits (movement under 4.5, sharpness within 18% of the best) were almost never met on the handheld.
        const still = move < 7.5, focused = sharp > 7 && sharp >= best * 0.7, lit = mean > 30;
        steady = (still && focused && lit && Date.now() - t0 > 1000) ? steady + 1 : (still && focused && lit ? steady : Math.max(0, steady - 2));
        stats.push([move, sharp, best, mean]);
        if (!still) miss.move++; else if (!focused) miss.focus++; else if (!lit) miss.dark++;
        ring.style.setProperty("--p", Math.min(1, steady / NEED));
        if (!lit) status.textContent = torch ? "Too dark: turn the light on" : "Too dark: find more light";
        else if (!still) status.textContent = title;
        else if (!focused) status.textContent = "Hold still while it focuses…";
        else status.textContent = steady ? "Hold it there…" : title;
        if (steady >= NEED) { auto = true; snap(); return; }
        if (detector && !barcode && n % 3 === 0) {
          try { const f = await detector.detect(video); if (f.length) { barcode = f[0].rawValue.trim(); beep(); toast("Barcode " + barcode + " read too"); } } catch (_) { /* keep going */ }
        }
      }
      timer = setTimeout(tick, 130);
    };
    video.addEventListener("loadeddata", tick, { once: true });
  });
}

// A big "Scan with the camera" button that hands what it reads to whoever is listening for scans:
// a live viewfinder that beeps when it sees a barcode where the page allows it, a photo otherwise.
function cameraButton(label = "Scan with the camera") {
  const file = h("input", { type: "file", accept: "image/*", capture: "environment", style: "display:none" });
  const btn = h("button", { class: "primary cam-btn", onclick: async () => {
    if (liveCameraOK()) {
      const handler = scanHandler;
      const code = await liveScan();
      if (code && handler) handler(code);
      if (code !== undefined) return;
      // The live camera was refused: carry on with a photo instead.
    }
    file.value = ""; file.click();
  } });
  const setLabel = t => { btn.innerHTML = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/></svg>'; btn.append(t); };
  setLabel(label);
  file.addEventListener("change", async () => {
    const f = file.files[0];
    if (!f) return;
    btn.disabled = true; setLabel("Reading the barcode…");
    try {
      const code = await readBarcode(f);
      if (code) { if (scanHandler) scanHandler(code.trim()); }
      else toast("Couldn't find a barcode in that photo. Get a little closer, keep it flat and in focus, and try again.", true);
    } catch (e) { toast(e.message, true); }
    btn.disabled = false; setLabel(label);
  });
  return h("span", { class: "cam-wrap" }, btn, file);
}

/* Scan one code with the camera and hand it back (live viewfinder where allowed, a photo otherwise).
   Resolves the code, or null if cancelled or nothing was found. */
function scanOnce(title) {
  return new Promise(async resolve => {
    if (liveCameraOK()) {
      const code = await liveScan(title);
      if (code !== undefined) { resolve(code || null); return; }
    }
    const file = h("input", { type: "file", accept: "image/*", capture: "environment", style: "display:none" });
    document.body.append(file);
    file.addEventListener("change", async () => {
      const f = file.files[0]; file.remove();
      if (!f) { resolve(null); return; }
      try {
        const code = await readBarcode(f);
        if (!code) toast("Couldn't find a barcode in that photo. Get a little closer and try again.", true);
        resolve(code ? code.trim() : null);
      } catch (e) { toast(e.message, true); resolve(null); }
    });
    file.click();
  });
}

/* A small barcode button beside a shelf list: scan a shelf label and it picks that shelf. */
function shelfScanButton(select, onPick) {
  return h("button", { class: "small scan-shelf", title: "Scan the shelf label", "aria-label": "Scan the shelf label", onclick: async e => {
    e.preventDefault();
    const code = await scanOnce("Point the camera at the shelf label");
    if (!code) return;
    const r = await api("api/scan?code=" + encodeURIComponent(code)).catch(err => { toast(err.message, true); return null; });
    if (!r) return;
    if (r.type !== "shelf") { toast("That's not a shelf label", true); return; }
    const opt = [...select.options].find(o => o.value === String(r.shelf.id));
    if (!opt) { toast(r.where + " isn't one of the choices here", true); return; }
    select.value = String(r.shelf.id);
    select.dispatchEvent(new Event("change"));
    toast(r.where);
    if (onPick) onPick(r.shelf);
  } }, h("span", { class: "scan-ic", html: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M7 8v8M10 8v8M13 8v8M16.5 8v8"/></svg>' }), "Scan");
}

function viewStock() {
  const modeBtns = [["add", "Add stock"], ["out", "Take out"], ["move", "Move"]].map(([m, l]) =>
    h("button", { class: stock.mode === m ? "primary small" : "small", onclick: () => { stock.mode = m; viewStock(); } }, l));
  modeBtns.push(h("button", { class: "small", onclick: () => { location.hash = "#/receipt"; } }, "Import a receipt"));
  const manual = h("input", { placeholder: "Or type a barcode", inputmode: "numeric", pattern: "[0-9]*", autocomplete: "off" });
  manual.addEventListener("keydown", e => { if (e.key === "Enter" && manual.value.trim()) { handleScan(manual.value.trim()); manual.value = ""; } });
  const photoBtn = h("button", { onclick: () => newItemFlow("") }, "＋ Add something without a barcode");
  const context = stock.shelf
    ? h("div", { class: "context" },
        h("span", { class: "grow" }, "Shelf: ", h("b", {}, stock.shelf.where),
          h("div", { class: "small muted" }, stock.mode === "add" ? "Everything you scan now goes on this shelf." : "")),
        h("button", { class: "small ghost", onclick: () => { stock.shelf = null; viewStock(); } }, "Clear"))
    : null;
  const prompt = {
    add: stock.shelf ? "Scan an item to put it on this shelf" : "Scan an item, or a shelf first",
    out: "Scan what you're taking out",
    move: "Scan what you're moving",
  }[stock.mode];
  page("Stock",
    h("div", { class: "row", style: "margin-bottom:14px" }, ...modeBtns),
    context,
    h("div", { class: "scanbox live" }, h("div", { class: "big" }, prompt),
      h("div", { class: "muted small", style: "margin:6px 0 16px" },
        C.mode === "admin" ? (liveCameraOK() ? "Point the camera at the barcode or shelf label: it beeps when it has it." : "Take a photo of the barcode or shelf label. A plug-in scanner works too.") : "Press the scan button on the side of the handheld"),
      cameraButton()),
    h("div", { class: "stack", style: "margin-top:14px" }, manual, photoBtn),
    h("div", { id: "stock-result", style: "margin-top:16px" }));
  onScan(handleScan);
}

function stockResult(...kids) {
  const el = document.getElementById("stock-result");
  if (!el) return;
  el.innerHTML = "";
  el.append(...kids);
}

// "Scanned 5012… · Wrong number? Scan again" above whatever a scan brought up.
function rescanBar(code) {
  const el = document.getElementById("stock-result");
  if (!el || !el.firstChild || el.querySelector(".rescan-bar")) return;
  el.prepend(h("div", { class: "rescan-bar" },
    h("span", { class: "grow" }, "Scanned ", h("b", {}, code)),
    h("button", { class: "small", onclick: async () => {
      const again = await scanOnce("Scan the barcode again");
      if (again) handleScan(again);
    } }, "Wrong number? Scan again")));
}

async function handleScan(code) {
  await handleScanInner(code);
  if (!/^VFC-/i.test(code)) setTimeout(() => rescanBar(code), 0);
}

async function handleScanInner(code) {
  let r;
  try { r = await api("api/scan?code=" + encodeURIComponent(code)); }
  catch (e) { toast(e.message, true); return; }
  if (r.type === "shelf") {
    stock.shelf = { id: r.shelf.id, where: r.where };
    viewStock();
    stockResult(shelfCard(r));
    return;
  }
  if (r.type === "wine") return wineScanned(r.wine);
  if (stock.mode !== "add") { toast("That barcode isn't in stock yet", true); return; }
  newItemFlow(code);
}

function shelfCard(r) {
  return h("div", { class: "card" },
    h("h2", {}, r.where),
    r.wines.length
      ? h("div", { class: "list" }, r.wines.map(w => h("div", { class: "item" },
          h("div", { class: "grow" }, h("div", { class: "title" }, wineTitle(w))), colourPill(w.colour), h("span", { class: "count" }, w.n))))
      : h("div", { class: "muted" }, "Empty shelf."));
}

async function wineScanned(w) {
  if (stock.mode === "add" && stock.shelf) {
    try {
      const out = await api("api/bottles", { method: "POST", body: { wine_id: w.id, shelf_id: stock.shelf.id, count: 1 } });
      toast(`Added 1 ${units(w, 1)} of ${wineTitle(w)} → ${stock.shelf.where}`);
      stockResult(wineCard(out));
    } catch (e) { toast(e.message, true); }
    return;
  }
  if (stock.mode === "out") return takeOutFlow(w);
  if (stock.mode === "move") return moveFlow(w);
  addBottlesFlow(w);
}

/* Tom Gilbey's ratings, the same everywhere on our own screens. */
const TOM = { "CLASS WITH BELLS ON": ["Class with Bells On", "#ffd60a"], CLASS: ["Class", "#30d158"], PASS: ["Pass", "#a1a1a8"], ARSE: ["Arse", "#ff453a"] };
function tomPill(rating, before) {
  const [l, c] = TOM[rating] || [rating, "#8e8e93"];
  return h("span", { class: "pill tom-pill", style: `background:${c}2e;color:${c};border-color:${c}55;font-weight:600;white-space:nowrap`, title: "Tom Gilbey's rating" },
    (before || "") + (rating === "CLASS WITH BELLS ON" ? "★ " : "") + l);
}
window.tomPill = tomPill; window.TOM = TOM;
// What we gave it ourselves.
const ourPill = w => w.our_stars ? h("span", { class: "pill", style: "background:#ffd60a2e;color:#ffd60a;border-color:#ffd60a55;font-weight:600;white-space:nowrap", title: "Our rating" }, `Us: ${"★".repeat(w.our_stars)}`) : null;
window.ourPill = ourPill;
const tomTasted = (w, his) => !his || !his.vintage || his.vintage === "NV" || his.vintage === String(w.vintage || "") ? "" : `He tasted the ${his.vintage}`;

function wineCard(w, extra) {
  const isWine = (w.category || "wine") === "wine" && w.wine_type;
  let marks = null;
  if (isWine && window.windowStatus) {
    const [st, words] = window.windowStatus(w);
    const col = { young: "#0a84ff", ready: "#30d158", peak: "#1f9d55", soon: "#ff9f0a", past: "#ff453a" }[st] || "#8e8e93";
    marks = h("div", { class: "wine-marks" }, h("span", { class: "pill", style: `background:${col}2e;color:${col};font-weight:600` }, words),
      window.badgesOf(w).map(([t, c]) => h("span", { class: "pill", style: `background:${c}2e;color:${c};font-weight:600` }, t)),
      w.our_stars ? ourPill(w) : null,
      w.tom_verdict ? tomPill(w.tom_verdict, "Tom: ") : null,
      w.alcohol_free ? h("span", { class: "pill", style: "background:#64d2ff2e;color:#64d2ff;font-weight:600" }, "Alcohol-free") : null);
  }
  return h("div", { class: "card" },
    h("div", { class: "row between" }, h("h2", { style: "margin:0" }, wineTitle(w)),
      isWine ? h("span", { class: "pill", style: "font-weight:600" }, window.wineTypeLabel(w.wine_type)) : colourPill(w.colour)),
    isWine ? h("div", { class: "wine-sub" }, [w.blend || w.main_grape, [w.region, w.country].filter(Boolean).join(", "), w.abv].filter(Boolean).join(" · "))
      : [h("div", { class: "muted small", style: "margin:4px 0 10px" }, [w.region, w.country].filter(Boolean).join(", ")),
         h("div", { class: "muted small", style: "margin:-6px 0 8px" }, kindOf(w).icon + " " + kindOf(w).label + (w.style ? " · " + w.style : ""))],
    marks,
    h("div", {}, h("b", {}, w.in_stock), ` ${units(w, w.in_stock)} in stock`),
    w.locations && w.locations.length
      ? h("div", { class: "list", style: "margin-top:10px" }, w.locations.map(l =>
          h("div", { class: "item" }, h("span", { class: "pill " + l.kind }, l.kind === "fridge" ? "Fridge" : "Dry"),
            h("div", { class: "grow" }, `${l.depot} · ${l.shelf}`), h("span", { class: "count" }, l.n))))
      : null,
    w.unplaced ? h("div", { class: "muted small", style: "margin-top:8px" }, `${w.unplaced} not on a shelf yet`) : null,
    w.last_bought ? h("div", { class: "muted small", style: "margin-top:8px" }, "Last bought" + (w.last_bought.retailer ? " at " + w.last_bought.retailer : "") +
      (w.last_bought.bought_on ? ", " + new Date(w.last_bought.bought_on + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "") +
      (w.last_bought.unit_price != null ? ` · £${Number(w.last_bought.unit_price).toFixed(2)} each` : "")) : null,
    w.opened ? levelControl(w) : null,
    extra || null);
}

function levelControl(w) {
  // Correct the open bottle's level by eye: quarters of the bottle.
  const size = w.size_ml || 700;
  const row = h("div", { class: "row", style: "margin-top:10px" }, h("span", { class: "small muted" }, `Open bottle: about ${w.opened_ml} ml left. Set:`));
  [[1, "Full"], [0.75, "¾"], [0.5, "½"], [0.25, "¼"], [0, "Empty"]].forEach(([f, l]) => row.append(
    h("button", { class: "small", onclick: async () => {
      try { await api("api/bottles/level", { method: "POST", body: { wine_id: w.id, level_ml: Math.round(size * f) } }); toast("Level set"); location.hash === "#/wine/" + w.id ? viewWine(w.id) : null; }
      catch (e) { toast(e.message, true); } } }, l)));
  return row;
}

function pickShelfThen(title, done) {
  // Wait for a shelf scan, or let them choose from the list.
  const list = h("div", { class: "list", style: "margin-top:12px" }, h("div", { class: "spinner" }));
  const d = dialog(title, h("div", { class: "scanbox live" }, h("div", { class: "big", style: "margin-bottom:14px" }, "Scan the shelf label"), cameraButton("Photo of the shelf label")),
    h("div", { class: "muted small", style: "margin-top:10px" }, "or choose:"), list,
    h("div", { class: "row", style: "justify-content:flex-end;margin-top:12px" },
      h("button", { onclick: () => { d.close(); onScan(handleScan); done(null, true); } }, "Cancel")));
  const prev = scanHandler;
  onScan(async code => {
    const r = await api("api/scan?code=" + encodeURIComponent(code)).catch(e => ({ type: "error", e }));
    if (r.type !== "shelf") { toast("That's not a shelf label", true); return; }
    d.close(); onScan(prev); done({ id: r.shelf.id, where: r.where });
  });
  api("api/depots").then(({ depots }) => {
    list.innerHTML = "";
    if (!depots.length) list.append(h("div", { class: "muted" }, "No depots yet. Add them under Depots & shelves."));
    depots.forEach(dep => dep.shelves.forEach(s => list.append(
      h("button", { class: "item", style: "width:100%", onclick: () => { d.close(); onScan(prev); done({ id: s.id, where: `${dep.name} · ${s.name}` }); } },
        h("span", { class: "pill " + dep.kind }, dep.kind === "fridge" ? "Fridge" : "Dry"),
        h("span", { class: "grow", style: "text-align:left" }, `${dep.name} · ${s.name}`),
        h("span", { class: "muted small" }, `${s.bottles} in`)))));
  });
}

/* Where are they going? One or more locations, each with its own quantity.
   opts.rows: [[shelfId, n], …] to start from (counting what's there); opts.min: lowest number per row;
   opts.count: scanning a shelf label picks that row, or adds one for it, rather than filling the last row. */
function splitPicker(w, label, opts = {}) {
  const min = opts.min ?? 1;
  const el = h("div", { class: "stack" });
  const rowsEl = h("div", { class: "stack" });
  const total = h("div", { class: "muted small" });
  let shelves = [];
  const rows = [];
  const unit = n => units(w, n);
  const refresh = () => {
    const n = rows.reduce((a, r) => a + r.qty.value(), 0);
    total.textContent = opts.count ? `${n} ${unit(n)} in all${n === w.in_stock ? "" : ` (was ${w.in_stock})`}`
      : rows.length > 1 ? `${n} ${unit(n)} in all` : "";
  };
  const addRow = (shelfId, qty = 1) => {
    const sel = h("select", {}, h("option", { value: "" }, "Not on a shelf yet"),
      shelves.map(g => h("optgroup", { label: g.depot }, g.shelves.map(sh =>
        h("option", { value: sh.id, selected: sh.id === shelfId }, `${g.depot} · ${sh.name}`)))));
    const q = stepper(qty, min, 500);
    const r = { sel, qty: q };
    const rm = h("button", { class: "small ghost", title: "Remove", onclick: () => {
      if (opts.count) { q.set(0); refresh(); return; }
      if (rows.length === 1) return;
      rows.splice(rows.indexOf(r), 1); row.remove(); refresh(); } }, "✕");
    const row = h("div", { class: "split-row" }, sel, C.mode === "admin" ? shelfScanButton(sel) : null, q, rm);
    r.row = row;
    q.addEventListener("click", refresh);
    q.addEventListener("input", refresh);
    rows.push(r); rowsEl.append(row); refresh();
    return r;
  };
  el.append(h("label", {}, label || "Where are they going?"), rowsEl,
    h("div", { class: "row between" },
      h("button", { class: "small", onclick: () => addRow(null, Math.max(min, 1)) }, "+ Another location"), total),
    h("div", { class: "muted small" }, C.mode === "admin"
      ? "Tap Scan beside a location to read its shelf label with the camera."
      : opts.count ? "Scan a shelf label to jump to it, or add it if it isn't listed." : "Scan a shelf label to fill in the last location."));
  el.ready = api("api/depots").then(({ depots }) => {
    shelves = depots.map(d => ({ depot: d.name, shelves: d.shelves }));
    if (opts.rows && opts.rows.length) opts.rows.forEach(([id, n]) => addRow(id, n));
    else addRow(stock.shelf ? stock.shelf.id : null, opts.count ? 0 : Math.max(min, 1));
  });
  el.takeShelf = id => {
    if (opts.count) {
      const hit = rows.find(r => r.sel.value === String(id)) || addRow(id, 1);
      hit.row.classList.remove("flash"); void hit.row.offsetWidth; hit.row.classList.add("flash");
      hit.row.scrollIntoView({ block: "nearest", behavior: "smooth" });
      refresh();
      return;
    }
    const r = rows[rows.length - 1]; if (r) r.sel.value = String(id);
  };
  el.value = () => rows.map(r => ({ shelf_id: r.sel.value ? +r.sel.value : null, count: r.qty.value() }));
  return el;
}

async function putAway(w, split) {
  // One POST per location; then say where it all went.
  const parts = split.value().filter(p => p.count > 0);
  let out = null;
  for (const p of parts) out = await api("api/bottles", { method: "POST", body: { wine_id: w.id, shelf_id: p.shelf_id, count: p.count } });
  const n = parts.reduce((a, p) => a + p.count, 0);
  toast(`Added ${n} ${units(w, n)} of ${wineTitle(w)}${parts.length > 1 ? ` across ${parts.length} locations` : ""}`);
  return out;
}

function shelfScanInto(split) {
  onScan(async code => {
    const r = await api("api/scan?code=" + encodeURIComponent(code)).catch(() => null);
    if (r && r.type === "shelf") { split.takeShelf(r.shelf.id); toast(r.where); }
    else handleScan(code);
  });
}

function addBottlesFlow(w) {
  const split = splitPicker(w, `How many ${units(w, 2)}, and where?`);
  stockResult(wineCard(w, h("div", { class: "stack", style: "margin-top:14px" }, split,
    h("button", { class: "primary wide", onclick: async e => {
      e.target.disabled = true;
      try { const out = await putAway(w, split); viewStock(); stockResult(wineCard(out)); }
      catch (err) { toast(err.message, true); e.target.disabled = false; }
    } }, "Add to stock"))));
  shelfScanInto(split);
}

function takeOutFlow(w) {
  if (!w.in_stock) { stockResult(wineCard(w)); toast("None of these left in stock", true); return; }
  const qty = stepper(1, 1, w.in_stock);
  const locs = w.locations.length > 1
    ? h("select", {}, w.locations.map(l => h("option", { value: l.shelf_id }, `${l.depot} · ${l.shelf} (${l.n})`)))
    : null;
  stockResult(wineCard(w, h("div", { class: "stack", style: "margin-top:14px" },
    locs ? h("label", {}, "From which shelf?") : null, locs ? h("div", { class: "split-row" }, locs, shelfScanButton(locs)) : null,
    h("label", {}, "How many?"), qty,
    h("button", { class: "primary wide", onclick: async () => {
      const shelf_id = locs ? +locs.value : (w.locations[0] ? w.locations[0].shelf_id : null);
      try {
        const out = await api("api/bottles/remove", { method: "POST", body: { wine_id: w.id, shelf_id, count: qty.value(), status: "consumed" } });
        toast(`Taken out: ${qty.value()} × ${wineTitle(w)}`); stockResult(wineCard(out));
      } catch (e) { toast(e.message, true); }
    } }, "Take out"))));
}

function moveFlow(w) {
  if (!w.in_stock) { toast("None of these in stock to move", true); return; }
  const from = h("select", {},
    w.locations.map(l => h("option", { value: l.shelf_id }, `${l.depot} · ${l.shelf} (${l.n})`)),
    w.unplaced ? h("option", { value: "" }, `Not on a shelf (${w.unplaced})`) : null);
  const qty = stepper(1, 1, w.in_stock);
  stockResult(wineCard(w, h("div", { class: "stack", style: "margin-top:14px" },
    h("label", {}, "Moving from"), h("div", { class: "split-row" }, from, shelfScanButton(from)), h("label", {}, "How many?"), qty,
    h("button", { class: "primary wide", onclick: () => pickShelfThen("Moving to which shelf?", async (shelf, cancelled) => {
      if (cancelled) return;
      try {
        const out = await api("api/bottles/move", { method: "POST", body: { wine_id: w.id, from_shelf: from.value ? +from.value : null, to_shelf: shelf.id, count: qty.value() } });
        toast(`Moved ${qty.value()} → ${shelf.where}`); stockResult(wineCard(out));
      } catch (e) { toast(e.message, true); }
    }) }, "Choose the new shelf"))));
}

/* ------------------------------------------------------------------ what kind of thing */

const WINE_TYPES = [["champagne", "Champagne"], ["sparkling", "Sparkling (Prosecco, Cava…)"], ["white", "White"], ["rose", "Rosé"],
  ["orange", "Orange"], ["red", "Red"], ["dessert", "Dessert"], ["fortified", "Fortified (port, sherry)"]];
const WT_COLOUR = { champagne: "sparkling", sparkling: "sparkling", white: "white", rose: "rosé", orange: "white", red: "red", dessert: "sweet", fortified: "fortified" };
const wineTypeLabel = t => ((WINE_TYPES.find(x => x[0] === t) || [0, ""])[1]).replace(/ \(.*\)$/, "");
window.WINE_TYPES = WINE_TYPES; window.WT_COLOUR = WT_COLOUR; window.wineTypeLabel = wineTypeLabel;

const KINDS = {
  wine:   { label: "Wine", sub: "Red, white, rosé, sparkling, sweet", icon: "🍷", one: "bottle", many: "bottles",
            producer: "Producer", name: "Wine", vintage: "Vintage",
            fields: ["producer", "name", "vintage", "wine_type", "region", "country", "grapes", "main_grape", "abv", "alcohol_free", "size_ml", "drink_from", "drink_to"],
            sizes: [[750, "75 cl"], [1500, "Magnum"], [375, "Half"]], notes: true, food: true, enrich: true },
  beer:   { label: "Beer", sub: "Bottles and cans", icon: "🍺", one: "bottle or can", many: "bottles or cans",
            producer: "Brewery", name: "Beer", stylePh: "IPA, lager, stout",
            fields: ["producer", "name", "style", "country", "abv", "alcohol_free", "size_ml"],
            sizes: [[330, "330 ml"], [440, "440 ml"], [500, "500 ml"], [568, "Pint"]], notes: true, enrich: true },
  cider:  { label: "Cider", sub: "Bottles and cans, perry too", icon: "🍏", one: "bottle or can", many: "bottles or cans",
            producer: "Cider maker", name: "Cider", stylePh: "Apple, cloudy, fruit cider, perry",
            fields: ["producer", "name", "style", "country", "abv", "alcohol_free", "size_ml"],
            sizes: [[500, "500 ml"], [440, "440 ml"], [330, "330 ml"], [568, "Pint"]], notes: true, enrich: true },
  keg:    { label: "PerfectDraft keg", sub: "6 litre draught keg", icon: "🛢️", one: "keg", many: "kegs",
            producer: "Brewery", name: "Beer", stylePh: "Lager, pale ale, stout",
            fields: ["producer", "name", "style", "country", "abv"], fixedSize: 6000, notes: true, enrich: true },
  spirit: { label: "Spirit or liqueur", sub: "Gin, whisky, rum, vermouth…", icon: "🥃", one: "bottle", many: "bottles",
            producer: "Brand", name: "Name", vintage: "Age or edition",
            stylePh: "London dry gin, Islay single malt whisky, sweet vermouth",
            styleHelp: "Claude's cocktails use this, so call it what a bartender would.",
            fields: ["producer", "name", "style", "vintage", "region", "country", "abv", "alcohol_free", "size_ml"],
            sizes: [[700, "70 cl"], [1000, "1 L"], [500, "50 cl"], [350, "35 cl"]], notes: true, enrich: true },
  mixer:  { label: "Mixer, juice or syrup", sub: "Tonic, soda, lime juice…", icon: "🧃", one: "bottle", many: "bottles",
            producer: "Brand", name: "Name", stylePh: "tonic water, soda water, lime juice, sugar syrup",
            styleHelp: "Cocktails and spirit-with-a-mixer orders use this name.",
            fields: ["producer", "name", "style", "size_ml"],
            sizes: [[200, "200 ml"], [500, "500 ml"], [1000, "1 L"]], noMenu: true },
  soft:   { label: "Soft drink", sub: "Lemonade, cola, pressé…", icon: "🥤", one: "bottle or can", many: "bottles or cans",
            producer: "Brand", name: "Name", stylePh: "lemonade, cola, elderflower pressé",
            fields: ["producer", "name", "style", "size_ml"],
            sizes: [[330, "330 ml"], [275, "275 ml"], [750, "75 cl"]] },
};
const CATEGORY_NAMES = Object.fromEntries(Object.entries(KINDS).map(([k, v]) => [k, v.label]));
const kindOf = w => KINDS[(w && w.category) || "wine"] || KINDS.wine;
const units = (w, n) => { const k = kindOf(w); return n === 1 ? k.one : k.many; };

function kindPicker(title, note, pick) {
  return h("div", { class: "card" },
    h("h2", {}, title),
    note ? h("div", { class: "muted small", style: "margin-bottom:12px" }, note) : null,
    h("div", { class: "kinds" }, Object.entries(KINDS).map(([k, v]) =>
      h("button", { class: "kind", onclick: () => pick(k) },
        h("span", { class: "ic" }, v.icon),
        h("span", { class: "tx" }, h("b", {}, v.label), h("span", {}, v.sub))))));
}

/* New item: what is it → photo of the label → Claude fills the form → save → onto a shelf. */
function newItemFlow(barcodeValue, kind) {
  barcodeValue = barcodeValue || "";
  if (!kind) {
    stockResult(kindPicker("What are you adding?",
      barcodeValue ? `Barcode ${barcodeValue} isn't in stock yet.` : "",
      k => newItemFlow(barcodeValue, k)));
    if (barcodeValue) linkBarcodeCard(barcodeValue);
    return;
  }
  const K = KINDS[kind];
  const camera = h("input", { type: "file", accept: "image/*", capture: "environment", style: "display:none" });
  const gallery = h("input", { type: "file", accept: "image/*", style: "display:none" });
  const status = h("div", { class: "stack" });
  const bcLine = h("div", { class: "muted small row", style: "margin-top:4px;align-items:center;gap:10px" });
  const drawBc = () => bcLine.replaceChildren(
    h("span", {}, barcodeValue ? ["Barcode ", h("b", {}, barcodeValue)] : "No barcode"),
    h("button", { class: "small ghost", onclick: async () => {
      const code = await scanOnce("Scan the bottle's barcode");
      if (!code) return;
      const r = await api("api/scan?code=" + encodeURIComponent(code)).catch(() => null);
      if (r && r.type === "wine") { handleScan(code); return; }     // it's something already in stock
      barcodeValue = code; drawBc();
    } }, barcodeValue ? "Wrong? Scan again" : "Scan its barcode"));
  drawBc();
  const blank = () => ({ barcode: barcodeValue, category: kind, size_ml: K.fixedSize || (K.sizes ? K.sizes[0][0] : "") });
  stockResult(h("div", { class: "card" },
    h("div", { class: "row between" },
      h("h2", { style: "margin:0" }, `${K.icon} New ${K.label.toLowerCase()}`),
      h("button", { class: "small ghost", onclick: () => newItemFlow(barcodeValue) }, "Change type")),
    bcLine,
    h("div", { class: "stack", style: "margin-top:12px" },
      h("button", { class: "gold wide", onclick: async () => {
        const got = await liveLabel();
        if (got === undefined) { camera.value = ""; camera.click(); return; }   // no live camera here: the camera app
        if (!got) return;
        if (got.barcode && !barcodeValue) { barcodeValue = got.barcode; drawBc(); }
        onFile(got.blob);
      } }, liveCameraOK() ? "📷 Photograph the label (hold it up, it takes it)" : "📷 Photograph the label"),
      h("div", { class: "grid2" },
        h("button", { class: "ghost", onclick: () => gallery.click() }, "🖼 Choose a photo"),
        h("button", { class: "ghost", onclick: () => itemForm(blank(), "") }, "⌨️ Type it in"))),
    status, camera, gallery));

  const onFile = async f => {
    if (!f) return;
    status.innerHTML = "";
    const msg = h("div", { class: "muted", style: "text-align:center" }, "Sending the photo…");
    let done = false;
    const giveUp = h("button", { class: "wide ghost", style: "margin-top:8px",
      onclick: () => { done = true; clearInterval(tick); itemForm(blank(), ""); } }, "Fill it in by hand instead");
    status.append(h("div", { class: "spinner" }), msg, giveUp);
    const t0 = Date.now();
    const tick = setInterval(() => {
      const s = Math.round((Date.now() - t0) / 1000);
      msg.textContent = s < 4 ? "Sending the photo…" : `Claude is reading the label… ${s} s`;
      if (s >= 90) { clearInterval(tick); msg.textContent = "This is taking too long. Fill it in by hand, or try another photo."; }
    }, 1000);
    try {
      const fd = new FormData();
      fd.append("image", await shrink(f), "label.jpg");
      fd.append("barcode_value", barcodeValue || "");
      fd.append("category", kind);
      const r = await api("api/label", { method: "POST", body: fd });
      clearInterval(tick);
      if (done) return;
      if (r.error) toast(r.error, true);
      const got = Object.assign(blank(), Object.fromEntries(Object.entries(r.fields || {}).filter(([, v]) => v)), { category: kind });
      if (K.fixedSize) got.size_ml = K.fixedSize;
      itemForm(got, r.label_image, { photo: r.photo, box: r.label_box, enrich: !r.error && K.enrich });
    } catch (e) { clearInterval(tick); if (!done) { status.innerHTML = ""; toast(e.message, true); } }
  };
  camera.addEventListener("change", () => onFile(camera.files[0]));
  gallery.addEventListener("change", () => onFile(gallery.files[0]));
}
const newWineFlow = newItemFlow;   // older name

/* A new barcode might belong to something already saved without one (e.g. Coca-Cola added by name):
   offer those, and one tap saves the barcode on it. */
async function linkBarcodeCard(code) {
  const { wines } = await api("api/wines?nobarcode=1").catch(() => ({ wines: [] }));
  const el = document.getElementById("stock-result");
  if (!wines.length || !el) return;
  el.append(h("div", { class: "card", style: "margin-top:12px" },
    h("h3", { style: "margin-top:0" }, "Or is it one of these?"),
    h("div", { class: "muted small", style: "margin-bottom:8px" }, `Saved without a barcode. Tap one to give it ${code}.`),
    h("div", { class: "list" }, wines.slice(0, 12).map(w => h("button", { class: "item", style: "width:100%;text-align:left", onclick: async () => {
      try {
        await api("api/wines/" + w.id, { method: "PATCH", body: { barcode: code } });
        toast(`${wineTitle(w)} now has barcode ${code}`);
        wineScanned(await api("api/wines/" + w.id));
      } catch (e) { toast(e.message, true); }
    } }, h("span", { class: "grow" }, h("div", { class: "title" }, wineTitle(w)), h("div", { class: "sub" }, CATEGORY_NAMES[w.category] || "")),
      h("span", { class: "count" }, w.in_stock))))));
}

async function shrink(file, max = 1600) {
  // Phone cameras make 4–12 MB photos; 1600 px is plenty to read a label.
  try {
    const img = await createImageBitmap(file);
    const scale = Math.min(1, max / Math.max(img.width, img.height));
    const c = document.createElement("canvas");
    c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    return await new Promise(res => c.toBlob(res, "image/jpeg", 0.85));
  } catch (_) { return file; }
}

/* The form adapts to the kind: a keg doesn't need a vintage, a mixer doesn't go on the menu. */
const FIELD_LABELS = { colour: "Colour", wine_type: "Type", main_grape: "Main grape", alcohol_free: "Alcohol-free", region: "Region", country: "Country", grapes: "Grapes", abv: "ABV",
  size_ml: "Size (ml)", drink_from: "Drink from", drink_to: "Drink until", style: "Style" };

function wineFields(w) {
  const el = h("div", { class: "stack" });
  let inputs = {};
  let kind = w.category || "wine";
  const draw = values => {
    const K = KINDS[kind] || KINDS.wine;
    inputs = {};
    el.innerHTML = "";
    inputs.category = h("select", {}, Object.entries(KINDS).map(([v, k]) => h("option", { value: v, selected: kind === v }, `${k.icon}  ${k.label}`)));
    inputs.category.addEventListener("change", () => { const v = el.read(); kind = inputs.category.value; draw(v); });
    const box = (k, label, input, help) => h("div", { class: k === "style" ? "span2" : "" }, h("label", {}, label), input,
      help ? h("div", { class: "muted small", style: "margin-top:4px" }, help) : null);
    const cells = K.fields.map(k => {
      const v = values[k] ?? "";
      if (k === "colour") {
        inputs[k] = h("select", {}, ["", "red", "white", "rosé", "sparkling", "sweet", "fortified"].map(c => h("option", { value: c, selected: String(v).toLowerCase() === c }, c ? c[0].toUpperCase() + c.slice(1) : "—")));
        return box(k, "Colour", inputs[k]);
      }
      if (k === "wine_type") {
        const cur = v || "";
        inputs[k] = h("select", {}, [["", "—"], ...WINE_TYPES].map(([t, l]) => h("option", { value: t, selected: cur === t }, l)));
        return box(k, "Type", inputs[k]);
      }
      if (k === "alcohol_free") {
        inputs[k] = h("select", {}, [["no", "No"], ["yes", "Yes: 0.5% or less"]].map(([t, l]) => h("option", { value: t, selected: (v === true || v === 1 || v === "yes") === (t === "yes") }, l)));
        return box(k, "Alcohol-free", inputs[k]);
      }
      if (k === "main_grape") {
        inputs[k] = h("input", { value: v, placeholder: "e.g. Sauvignon Blanc, or the first grape of a blend" });
        return box(k, "Main grape", inputs[k]);
      }
      if (k === "size_ml") {
        inputs[k] = h("input", { value: v, inputmode: "numeric" });
        const chips = h("div", { class: "row", style: "margin-top:6px;gap:6px" }, (K.sizes || []).map(([ml, l]) =>
          h("button", { class: "small ghost", type: "button", onclick: () => { inputs[k].value = ml; } }, l)));
        return h("div", {}, h("label", {}, "Size (ml)"), inputs[k], chips);
      }
      const label = k === "producer" ? K.producer : k === "name" ? K.name : k === "vintage" ? K.vintage : FIELD_LABELS[k];
      inputs[k] = h("input", { value: v, placeholder: k === "style" ? (K.stylePh || "") : "" });
      return box(k, label, inputs[k], k === "style" ? K.styleHelp : "");
    });
    inputs.description = h("input", { value: values.description || "", placeholder: "One line guests see on the menu" });
    if (K.notes) inputs.tasting_notes = h("textarea", {}, values.tasting_notes || "");
    if (K.food) inputs.food_pairing = h("input", { value: values.food_pairing || "" });
    if (kind === "wine") {
      inputs.about = h("textarea", { placeholder: "A short paragraph guests see about the producer and the place" }, values.about || "");
      inputs.starred = h("input", { type: "checkbox", checked: !!values.starred });
    }
    inputs.price = h("input", { type: "number", step: "0.01", inputmode: "decimal", value: values.price ?? "" });
    inputs.tier = h("select", {}, h("option", { value: "" }, "Set from price"),
      ["house", "good", "special", "private"].map(t => h("option", { value: t, selected: values.tier === t }, t[0].toUpperCase() + t.slice(1))));
    inputs.barcode = h("input", { value: values.barcode || "" });
    const softish = kind === "soft" || kind === "mixer";
    if (softish) {
      inputs.options = h("input", { value: values.options || "", placeholder: "e.g. Still, Sparkling" });
      inputs.untracked = h("input", { type: "checkbox", style: "width:22px;height:22px" });
      inputs.untracked.checked = !!(values.untracked === true || values.untracked === 1 || values.untracked === "1");
      if (kind === "soft") {
        inputs.also_mixer = h("input", { type: "checkbox", style: "width:22px;height:22px" });
        inputs.also_mixer.checked = !!(values.also_mixer === true || values.also_mixer === 1 || values.also_mixer === "1");
      }
    }
    el.append(...[
      softish ? h("div", { class: "card stack", style: "padding:12px" },
        h("div", {}, h("label", {}, "Choices guests pick from"), inputs.options,
          h("div", { class: "muted small", style: "margin-top:4px" }, "Separate with commas: one menu item, and guests choose, e.g. Black, With milk, Latte.")),
        h("label", { class: "row", style: "gap:10px;align-items:center;text-transform:none;letter-spacing:0" }, inputs.untracked,
          h("span", {}, "Always available: don't count stock (coffee, tea, tap water)")),
        kind === "soft" ? h("label", { class: "row", style: "gap:10px;align-items:center;text-transform:none;letter-spacing:0" }, inputs.also_mixer,
          h("span", {}, "Also a mixer: offer it with spirits (e.g. Coca-Cola)")) : null) : null,
      h("div", {}, h("label", {}, "Type"), inputs.category),
      h("div", { class: "grid2" }, cells),
      K.fixedSize ? h("div", { class: "muted small" }, "PerfectDraft kegs are always 6 litres (about 10 pints).") : null,
      K.noMenu ? null : h("div", {}, h("label", {}, "Menu line"), inputs.description),
      K.notes ? h("div", {}, h("label", {}, "Tasting notes"), inputs.tasting_notes) : null,
      K.food ? h("div", {}, h("label", {}, "Food"), inputs.food_pairing) : null,
      inputs.about ? h("div", {}, h("label", {}, "About this wine"), inputs.about) : null,
      inputs.starred ? h("label", { class: "row", style: "gap:8px;align-items:center" }, inputs.starred, h("span", {}, "Special: one of ours (a bottle we're saving, a gift, a favourite)")) : null,
      h("div", { class: "grid2" },
        h("div", {}, h("label", {}, `Price paid per ${K.one} (£)`), inputs.price),
        h("div", {}, h("label", {}, "Who can see it"), inputs.tier)),
      h("div", {}, h("label", {}, "Barcode"), inputs.barcode)].filter(Boolean));
  };
  el.fill = data => {
    // Only fill boxes that are still empty, so nothing typed in the meantime is overwritten.
    const filled = [];
    for (const [k, v] of Object.entries(data || {})) {
      if (v && inputs[k] && inputs[k].tagName !== "SELECT" && !inputs[k].value.trim()) { inputs[k].value = v; filled.push(k); }
    }
    return filled;
  };
  el.read = () => {
    const out = {};
    for (const [k, inp] of Object.entries(inputs)) out[k] = inp.type === "checkbox" ? inp.checked : inp.value.trim();
    out.price = out.price === "" ? null : parseFloat(out.price);
    out.size_ml = KINDS[kind].fixedSize || (out.size_ml ? parseInt(out.size_ml, 10) : null);
    if (out.wine_type && WT_COLOUR[out.wine_type]) out.colour = WT_COLOUR[out.wine_type];
    if (!out.tier) delete out.tier;
    return out;
  };
  el.kind = () => kind;
  draw(w);
  return el;
}

function itemForm(w, labelImage, opts = {}) {
  const fields = wineFields(w);
  let picture = labelImage || "";
  let saved = null;               // the item once saved, so step 2 can still add to it
  const conf = w.confidence && w.confidence !== "high"
    ? h("div", { class: "pill", style: "margin-bottom:10px" }, `Claude's confidence: ${w.confidence}. Please check the details.`) : null;
  const img = h("img", { class: "label-thumb", src: picture ? "api/labels/" + picture : "", style: picture ? "" : "display:none" });
  const picNote = h("div", { class: "muted small" });
  const setPicture = (name, note) => {
    picture = name; img.src = "api/labels/" + name; img.style.display = ""; picNote.textContent = note || "";
    if (saved) api("api/wines/" + saved.id, { method: "PATCH", body: { label_image: name } }).catch(() => {});
  };
  const findBtn = h("button", { class: "small", onclick: async () => {
    findBtn.disabled = true; findBtn.textContent = "Searching…";
    try {
      const r = await api("api/web-images", { method: "POST", body: fields.read() });
      const pick = await pickPicture(r.options);
      if (pick) { setPicture(pick, "From " + (r.options.find(o => o.image === pick) || {}).source); toast("Picture chosen"); }
    } catch (e) { toast(e.message, true); }
    findBtn.disabled = false; findBtn.textContent = "🔎 Find a clean picture online";
  } }, "🔎 Find a clean picture online");
  const picButtons = h("div", { class: "row" },
    opts.photo && opts.photo !== labelImage ? h("button", { class: "small", onclick: () => setPicture(opts.photo, "Your full photo") }, "Use the full photo") : null,
    opts.photo && opts.photo !== labelImage && labelImage ? h("button", { class: "small", onclick: () => setPicture(labelImage, "Label, cropped from your photo") }, "Use the cropped label") : null,
    opts.photo ? h("button", { class: "small", onclick: async () => {
      const name = await cropEditor(opts.photo, opts.box);
      if (name) setPicture(name, "Cropped by you");
    } }, "✂️ Crop it myself") : null,
    findBtn);
  if (labelImage && opts.photo && labelImage !== opts.photo) picNote.textContent = "Label, cropped from your photo";

  const enrichNote = h("div", { class: "small", style: "color:var(--gold)" });
  if (opts.enrich) {
    enrichNote.textContent = fields.kind() === "wine" ? "Claude is adding grapes, tasting notes and the drinking window…" : "Claude is adding tasting notes and a menu line…";
    const f = fields.read();
    api("api/enrich", { method: "POST", body: { producer: f.producer, name: f.name, vintage: f.vintage || "", region: f.region || "", country: f.country || "", style: f.style || "", category: f.category } })
      .then(r => {
        const added = fields.fill(r.fields);
        enrichNote.textContent = added.length ? "✓ Details added. Check them before saving." : "";
        if (saved && added.length) {
          const patch = {};
          for (const k of Object.keys(r.fields)) if (r.fields[k] && !saved[k]) patch[k] = r.fields[k];
          if (Object.keys(patch).length) api("api/wines/" + saved.id, { method: "PATCH", body: patch })
            .then(() => toast("Details added to " + wineTitle(saved))).catch(() => {});
        }
      })
      .catch(() => { enrichNote.textContent = "Claude couldn't add details this time; you can type them in."; });
  }

  const split = splitPicker({ category: w.category }, `How many ${KINDS[w.category || "wine"].many}, and where?`);
  let saveBtn;
  stockResult(h("div", { class: "card stack" },
    h("h2", {}, "Check the details"), conf,
    img, picNote, picButtons,
    enrichNote,
    fields,
    split,
    saveBtn = h("button", { class: "primary wide", onclick: async () => {
      if (saveBtn.disabled) return;
      const data = Object.assign(fields.read(), { label_image: picture || "" });
      const K = KINDS[data.category] || KINDS.wine;
      if (!data.producer && !data.name) { toast(`Add at least the ${K.producer.toLowerCase()} or the ${K.name.toLowerCase()}`, true); return; }
      if ((data.category === "mixer" || data.category === "spirit") && !data.style) { toast("Add the style. Cocktails need it.", true); return; }
      saveBtn.disabled = true; saveBtn.textContent = "Saving…";
      const reset = () => { saveBtn.disabled = false; saveBtn.textContent = "Save and add to stock"; };
      let item = saved;
      if (!item && data.barcode) {
        // Already saved (an earlier try, or another device)? Add to that rather than making a second one.
        const r = await api("api/scan?code=" + encodeURIComponent(data.barcode)).catch(() => null);
        if (r && r.type === "wine") { item = saved = r.wine; toast(`Already saved as ${wineTitle(item)}. Adding to it.`); }
      }
      if (!item) {
        try { item = await api("api/wines", { method: "POST", body: data }); saved = item; }
        catch (e) { toast(e.message, true); reset(); return; }
      }
      try {
        const out = await putAway(item, split);
        reset();
        viewStock();
        stockResult(wineCard(out));
      } catch (e) { toast(e.message, true); reset(); }
    } }, "Save and add to stock")));
  shelfScanInto(split);
}
const wineForm = itemForm;

/* ------------------------------------------------------------------ wines */

async function viewWines() {
  sessionStorage.removeItem("rep_back");
  const q = h("input", { placeholder: "Search name, brand, style, region…", value: sessionStorage.getItem("cellar_q") || "" });
  const onlyIn = h("input", { type: "checkbox", checked: sessionStorage.getItem("cellar_in") !== "0" });
  const list = h("div", { class: "list" }, h("div", { class: "spinner" }));
  let cat = sessionStorage.getItem("cellar_cat") || "", tomOnly = "";
  const catRow = h("div", { class: "row", style: "margin-bottom:12px" });
  const drawCats = () => {
    catRow.innerHTML = "";
    [["", "All"], ["wine", "Wine"], ["beer", "Beer"], ["cider", "Cider"], ["keg", "Kegs"], ["spirit", "Spirits"], ["mixer", "Mixers"], ["soft", "Soft"]].forEach(([v, l]) =>
      catRow.append(h("button", { class: "small " + (cat === v ? "primary" : ""), onclick: () => { cat = v; sessionStorage.setItem("cellar_cat", v); drawCats(); load(); } }, l)));
    catRow.append(h("button", { class: "small tom-btn " + (cat === "tom" ? "primary" : ""), onclick: () => { cat = "tom"; tomOnly = ""; sessionStorage.setItem("cellar_cat", cat); drawCats(); load(); } }, "★ Tom's Picks"));
  };
  drawCats();
  page("Stock list", catRow,
    h("div", { class: "row", style: "margin-bottom:12px" }, h("div", { style: "flex:1;min-width:220px" }, q),
      h("label", { class: "row", style: "margin:0;color:var(--text)" }, h("span", { class: "switch" }, onlyIn, h("span")), "In stock only")),
    list);
  const load = async () => {
    sessionStorage.setItem("cellar_q", q.value);
    sessionStorage.setItem("cellar_in", onlyIn.checked ? "1" : "0");
    if (cat === "tom") {
      const data = await api("api/tom");
      if (cat === "tom") drawPicks(list, data, { q: q.value, inStock: onlyIn.checked, only: tomOnly, pick: v => { tomOnly = tomOnly === v ? "" : v; load(); }, again: load });
      return;
    }
    const { wines } = await api(`api/wines?q=${encodeURIComponent(q.value)}&stock=${onlyIn.checked ? "in" : "any"}&category=${cat}`);
    list.innerHTML = "";
    if (!wines.length) list.append(h("div", { class: "muted" }, "Nothing here yet. Use Stock in & out to scan the first bottle."));
    wines.forEach(w => list.append(h("a", { class: "item", href: "#/wine/" + w.id },
      h("div", { class: "grow" }, h("div", { class: "title" }, wineTitle(w)),
        h("div", { class: "sub" }, [CATEGORY_NAMES[w.category] || "", w.style || w.region, w.tier !== "house" ? w.tier : "",
          w.opened ? `open bottle ~${w.opened_ml} ml left` : ""].filter(Boolean).join(" · "))),
      ourPill(w),
      w.tom_verdict ? tomPill(w.tom_verdict) : null,
      colourPill(w.colour), w.untracked ? h("span", { class: "pill" }, "Always") : h("span", { class: "count" }, w.in_stock))));
  };
  let t; q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(load, 250); });
  onlyIn.addEventListener("change", load);
  onScan(code => { q.value = code; load(); });
  load();
}

/* Tom's Picks: our wines on Tom Gilbey's list, his best first, and any that need a yes or no. */
function drawPicks(list, data, o) {
  const words = o.q.toLowerCase().split(/\s+/).filter(Boolean);
  const show = w => (!o.inStock || w.in_stock > 0) && words.every(x => `${w.title} ${w.region || ""} ${(TOM[w.tom_verdict] || [""])[0]}`.toLowerCase().includes(x));
  const rated = data.wines.filter(show), checks = data.checks.filter(show);
  list.innerHTML = "";
  const when = t => new Date(t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  list.append(h("div", { class: "row between tom-head" },
    h("span", { class: "muted small" }, data.last ? `${data.size.toLocaleString("en-GB")} wines on his list · updated ${when(data.last.at)}` : "No list uploaded yet"),
    h("a", { class: "small", href: "#/toms-list" }, data.last ? "Upload a new list" : "Upload his list")));
  if (!data.size) return;
  const n = k => rated.filter(w => w.tom_verdict === k).length;
  list.append(h("div", { class: "row tom-counts" }, Object.keys(TOM).map(k => h("button", { class: "small" + (o.only === k ? " primary" : ""), onclick: () => o.pick(k) }, `${TOM[k][0]}: ${n(k)}`))));
  checks.forEach(w => list.append(tomCheck(w, o.again)));
  const rows = rated.filter(w => !o.only || w.tom_verdict === o.only);
  rows.forEach(w => list.append(h("a", { class: "item", href: "#/wine/" + w.id },
    h("div", { class: "grow" }, h("div", { class: "title" }, w.title), h("div", { class: "sub" }, [window.wineTypeLabel(w.wine_type), w.region, tomTasted(w, w.tom)].filter(Boolean).join(" · "))),
    tomPill(w.tom_verdict), h("span", { class: "count" }, w.in_stock))));
  if (!rows.length) list.append(h("div", { class: "muted", style: "padding:12px 0" }, rated.length || checks.length ? "None with that rating." : `None of our wines${o.inStock ? " in stock" : ""} match${o.q ? " that search" : ""}.`));
}
function tomCheck(w, again) {
  const say = yes => async () => { try { await api("api/tom/answer", { method: "POST", body: { wine_id: w.id, url: w.tom.url, yes } }); toast(yes ? "Rated" : "Left off"); again(); } catch (e) { toast(e.message, true); } };
  return h("div", { class: "item tom-check" },
    h("div", { class: "grow" }, h("div", { class: "title" }, "Is this the same wine? ", w.title),
      h("div", { class: "sub" }, `${w.why}. He gave it `, tomPill(w.tom.rating), " ", h("a", { href: w.tom.url, target: "_blank", rel: "noopener" }, "See his page"))),
    h("button", { class: "small primary", onclick: say(true) }, "Yes"), h("button", { class: "small", onclick: say(false) }, "No"));
}

// On a wine's own page: what he said, and putting a wrong match right.
function tomCard(w, done) {
  const post = async (path, body, msg) => { try { await api("api/tom/" + path, { method: "POST", body }); toast(msg); done(); } catch (e) { toast(e.message, true); } };
  const find = async () => {
    const q = h("input", { placeholder: "Search his list", value: w.producer || w.name || "" }), out = h("div", { class: "list", style: "max-height:50vh;overflow:auto" });
    const d = dialog("Which one is it?", h("div", { class: "stack" }, q, out, h("button", { onclick: () => d.close() }, "Cancel")));
    const load = async () => {
      const { wines } = await api("api/tom/search?q=" + encodeURIComponent(q.value));
      out.innerHTML = "";
      if (!wines.length) out.append(h("div", { class: "muted" }, q.value.trim() ? "Nothing on his list by that name." : "Type part of the name."));
      wines.forEach(x => out.append(h("button", { class: "item", style: "width:100%;text-align:left", onclick: () => { d.close(); post("answer", { wine_id: w.id, url: x.url, yes: true }, "Matched"); } },
        h("div", { class: "grow" }, h("div", { class: "title" }, x.name), h("div", { class: "sub" }, [x.vintage, x.region, x.shop].filter(Boolean).join(" · "))), tomPill(x.rating))));
    };
    let t; q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(load, 250); });
    load(); q.focus();
  };
  if (!w.tom) return h("div", { class: "card row between" }, h("span", { class: "muted" }, "Not rated by Tom Gilbey, as far as we can tell."), h("button", { class: "small", onclick: find }, "Find it on his list"));
  return h("div", { class: "card stack" },
    h("div", { class: "row between" }, h("h3", { style: "margin:0" }, "Tom Gilbey says"), tomPill(w.tom.rating)),
    w.tom.review ? h("div", {}, w.tom.review) : null,
    h("div", { class: "muted small" }, ["“" + w.tom.name + "”", w.tom.vintage && w.tom.vintage !== "NV" ? "He tasted the " + w.tom.vintage : "", w.tom.shop, w.tom.listed ? "" : "Not in his latest list"].filter(Boolean).join(" · ")),
    h("div", { class: "row" }, h("a", { class: "small", href: w.tom.url, target: "_blank", rel: "noopener" }, "His page"),
      h("button", { class: "small", onclick: () => post("answer", { wine_id: w.id, url: w.tom.url, yes: false }, "Taken off this wine") }, "Wrong wine"),
      h("button", { class: "small", onclick: find }, "Choose another")));
}

/* Upload a new export of his list: see what it will change, then save it. Made for the Mac. */
async function viewTomList() {
  const out = h("div", { class: "stack" });
  const file = h("input", { type: "file", accept: ".csv,text/csv", style: "display:none" });
  const drop = h("div", { class: "tom-drop", role: "button", tabindex: "0", onclick: () => file.click(), onkeydown: e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); file.click(); } } }, h("b", {}, "Drop the export here, or choose a file"), h("span", { class: "muted small" }, "The CSV of tomgilbey.com. Nothing is saved until you say so."));
  const last = h("div", { class: "muted small" });
  const drawLast = d => { last.innerHTML = ""; if (!d.last) return;
    last.append(`Now using ${d.last.filename}: ${d.last.wines.toLocaleString("en-GB")} wines, uploaded ${new Date(d.last.at * 1000).toLocaleString("en-GB", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })}. `,
      d.last.can_undo ? h("button", { class: "small ghost", onclick: async () => {
        if (!(await confirmBox("Go back to the list from before this upload?", "Undo upload"))) return;
        try { drawLast(await api("api/tom/undo", { method: "POST", body: {} })); toast("Back to the list before"); } catch (e) { toast(e.message, true); } } }, "Undo this upload") : ""); };
  const take = async f => {
    if (!f) return;
    out.innerHTML = ""; out.append(h("div", { class: "spinner" }));
    const fd = new FormData(); fd.append("file", f, f.name);
    try { const p = await api("api/tom/preview", { method: "POST", body: fd }); out.innerHTML = ""; out.append(...tomPreview(p, () => { out.innerHTML = ""; }, d => { out.innerHTML = ""; drawLast(d); out.append(tomSaved(d)); })); }
    catch (e) { out.innerHTML = ""; out.append(h("div", { class: "card", style: "border-color:#ff453a88" }, h("b", {}, "That file wasn't used"), h("div", { class: "muted" }, e.message))); }
    file.value = "";
  };
  file.addEventListener("change", () => take(file.files[0]));
  ["dragenter", "dragover"].forEach(n => drop.addEventListener(n, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(n => drop.addEventListener(n, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => take(e.dataTransfer.files[0]));
  page("Tom's list", drop, file, last, out);
  try { drawLast(await api("api/tom")); } catch (_) { /* nothing yet */ }
}
function tomSaved(d) {
  const live = d.wines.filter(w => w.in_stock > 0), ask = d.checks.filter(w => w.in_stock > 0);
  return h("div", { class: "card stack" }, h("h3", { style: "margin:0" }, "Saved"),
    h("div", {}, `${live.length} wine${live.length === 1 ? "" : "s"} in stock ${live.length === 1 ? "has" : "have"} his rating` + (ask.length ? `, and ${ask.length} need${ask.length === 1 ? "s" : ""} a yes or no.` : ".")),
    h("div", {}, h("button", { class: "primary", onclick: () => { sessionStorage.setItem("cellar_cat", "tom"); sessionStorage.setItem("cellar_q", ""); location.hash = "#/wines"; } }, "See Tom's Picks")));
}
function tomPreview(p, cancel, saved) {
  const num = n => Number(n).toLocaleString("en-GB"), stat = (l, n) => h("div", { class: "row between" }, h("span", {}, l), h("b", {}, num(n)));
  const live = p.ours.rated.filter(w => w.in_stock > 0), ask = p.ours.checks.filter(w => w.in_stock > 0), moves = p.ours.changes.filter(w => w.in_stock > 0);
  const more = (title, rows) => rows.length ? h("details", { class: "card" }, h("summary", {}, `${title} (${rows.length})`), h("div", { class: "list", style: "margin-top:10px" }, rows)) : null;
  const chosen = {};
  const save = h("button", { class: "primary", onclick: async () => {
    save.disabled = true; save.textContent = "Saving…";
    try { const d = await api("api/tom/save", { method: "POST", body: { token: p.token, ratings: chosen } }); toast("Tom's list saved"); saved(d); }
    catch (e) { toast(e.message, true); save.textContent = "Save this list"; ready(); }
  } }, "Save this list");
  const ready = () => { save.disabled = p.clashes.some(c => !chosen[c.url]); };
  ready();
  return [
    p.short ? h("div", { class: "card", style: "border-color:#ff9f0a88" }, h("b", {}, "This looks like only part of his list"),
      h("div", { class: "muted" }, `It has ${num(p.wines)} wines and the last one had ${num(p.was)}. Wines missing from it keep the ratings they have.`)) : null,
    p.clashes.length ? h("div", { class: "card stack", style: "border-color:#ff9f0a88" }, h("b", {}, "These are in the file twice with different ratings. Which is right?"),
      p.clashes.map(c => { const row = h("div", { class: "row between" }); const draw = () => { row.replaceChildren(h("a", { href: c.url, target: "_blank", rel: "noopener" }, c.name),
        h("span", { class: "row" }, c.ratings.map(r => h("button", { class: "small" + (chosen[c.url] === r ? " primary" : ""), onclick: () => { chosen[c.url] = r; draw(); ready(); } }, TOM[r][0])))); }; draw(); return row; })) : null,
    h("div", { class: "tom-stats" },
      h("div", { class: "card stack" }, h("h3", {}, "The file"), stat("Wines read", p.wines), stat("Duplicates removed", p.duplicates), stat("Rows left out", p.left_out_n), stat("Worth a look", p.notes.length)),
      h("div", { class: "card stack" }, h("h3", {}, p.first ? "His list" : "Since last time"), p.first ? Object.keys(TOM).map(k => stat(TOM[k][0], p.ratings[k] || 0))
        : [stat("New on his list", p.added), stat("Rating changed", p.changed.length), stat("Not in this file", p.gone)]),
      h("div", { class: "card stack" }, h("h3", {}, "Your wines in stock"), stat("Rated", live.length), stat("To check", ask.length), p.first ? null : stat("Changing", moves.length))),
    !p.first && moves.length ? h("div", { class: "card" }, h("b", {}, "What changes for your wines"), h("div", { class: "list", style: "margin-top:10px" }, moves.map(m => h("div", { class: "item" }, h("div", { class: "grow title" }, m.title),
      m.from ? tomPill(m.from) : h("span", { class: "muted small" }, "Not rated"), h("span", {}, "→"), m.to ? tomPill(m.to) : h("span", { class: "muted small" }, "Not rated"))))) : null,
    h("div", { class: "row" }, save, h("button", { onclick: cancel }, "Cancel"), h("span", { class: "muted small" }, "Nothing is saved yet")),
    more("Your wines he's rated", live.map(w => h("div", { class: "item" }, h("div", { class: "grow title" }, w.title), tomPill(w.rating)))),
    more("To check after saving", ask.map(w => h("div", { class: "item" }, h("div", { class: "grow" }, h("div", { class: "title" }, w.title), h("div", { class: "sub" }, w.why)), tomPill(w.rating)))),
    more("Ratings he's changed", p.changed.map(w => h("div", { class: "item" }, h("div", { class: "grow title" }, w.name), tomPill(w.from), h("span", {}, "→"), tomPill(w.to)))),
    more("Worth a look", p.notes.map(w => h("div", { class: "item" }, h("div", { class: "grow" }, h("a", { class: "title", href: w.url, target: "_blank", rel: "noopener" }, w.name), h("div", { class: "sub" }, w.why))))),
    more("Rows left out", p.left_out.map(w => h("div", { class: "item" }, h("div", { class: "grow title" }, w.name), h("span", { class: "muted small" }, `Row ${w.row}: ${w.why}`))))].filter(Boolean);
}

function pictureEditor(w, fields) {
  // Change an item's picture after it's been added: search online, take a photo, or remove it.
  const img = h("img", { class: "label-thumb", src: w.label_image ? "api/labels/" + w.label_image : "", style: w.label_image ? "" : "display:none" });
  const none = h("div", { class: "muted small", style: w.label_image ? "display:none" : "" }, "No picture yet.");
  const note = h("div", { class: "muted small" });
  const set = async (name, msg) => {
    await api("api/wines/" + w.id, { method: "PATCH", body: { label_image: name } });
    w.label_image = name;
    img.src = name ? "api/labels/" + name : ""; img.style.display = name ? "" : "none"; none.style.display = name ? "none" : "";
    rm.style.display = name ? "" : "none"; crop.style.display = /^[0-9a-f]{32}/.test(name || "") ? "" : "none";
    note.textContent = msg || ""; toast(name ? "Picture saved" : "Picture removed");
  };
  const find = h("button", { class: "small", onclick: async () => {
    find.disabled = true; find.textContent = "Searching…"; note.textContent = "Claude is searching the web. This can take up to a minute.";
    try {
      const f = fields.read();
      const body = {};
      for (const k of ["producer", "name", "vintage", "region", "country", "style", "category", "barcode"]) body[k] = String(f[k] ?? w[k] ?? "");
      const r = await api("api/web-images", { method: "POST", body });
      note.textContent = "";
      const pick = await pickPicture(r.options);
      if (pick) await set(pick, "From " + (r.options.find(o => o.image === pick) || {}).source);
    } catch (e) { note.textContent = ""; toast(e.message, true); }
    find.disabled = false; find.textContent = "🔎 Find a picture online";
  } }, "🔎 Find a picture online");
  const file = h("input", { type: "file", accept: "image/*", style: "display:none" });
  const upload = async f => {
    if (!f) return;
    try {
      const fd = new FormData(); fd.append("image", await shrink(f), "photo.jpg");
      const r = await api("api/pictures", { method: "POST", body: fd });
      await set(r.image, "Your photo");
    } catch (e) { toast(e.message, true); }
    file.value = "";
  };
  file.addEventListener("change", () => upload(file.files[0]));
  const photo = h("button", { class: "small", onclick: () => file.click() }, "🖼 Choose a photo");
  const snapBtn = liveCameraOK() ? h("button", { class: "small", onclick: async () => {
    const got = await liveLabel({ title: "Hold the bottle up to the camera" });
    if (got && got.blob) upload(got.blob);
  } }, "📷 Take one") : null;
  const crop = h("button", { class: "small", style: w.label_image ? "" : "display:none", onclick: async () => {
    try {
      const r = await api("api/labels/" + w.label_image + "/original");
      if (!r.photo) { toast("The original photo isn't kept for this picture, so take a new one to crop.", true); return; }
      const name = await cropEditor(r.photo, null);
      if (name) await set(name, "Cropped by you");
    } catch (e) { toast(e.message, true); }
  } }, "✂️ Crop");
  const rm = h("button", { class: "small ghost", style: w.label_image ? "" : "display:none",
    onclick: async () => { if (await confirmBox("Remove this picture?", "Remove")) set("", ""); } }, "Remove");
  return h("div", { class: "stack" }, h("label", {}, "Picture"), img, none, h("div", { class: "row" }, find, snapBtn, photo, crop, rm), note, file);
}

async function viewWine(id) {
  const w = await api("api/wines/" + id);
  const fields = wineFields(w);
  page(wineTitle(w),
    wineCard(w, h("div", { class: "row", style: "margin-top:12px" },
      h("button", { class: "primary", onclick: () => stockEditor(w, () => viewWine(id)) }, "✏️ Adjust quantities & locations"))),
    window.Cellar.ourCard(w),
    w.category === "wine" ? tomCard(w, () => viewWine(id)) : null,
    w.category === "wine" ? await researchCard(w, () => viewWine(id)) : null,
    await window.Cellar.locationsCard(w),
    h("div", { class: "card stack" },
      pictureEditor(w, fields),
      fields,
      h("div", { class: "row between" },
        h("button", { class: "danger", onclick: async () => {
          if (!(await confirmBox(`Delete ${wineTitle(w)} and the ${w.in_stock} ${units(w, w.in_stock)} in stock?`, "Delete"))) return;
          await api("api/wines/" + id, { method: "DELETE" }); toast("Deleted"); location.hash = "#/wines";
        } }, "Delete"),
        h("button", { class: "primary", onclick: async () => {
          try { await api("api/wines/" + id + "?by=you", { method: "PATCH", body: fields.read() }); toast("Saved"); viewWine(id); }
          catch (e) { toast(e.message, true); }
        } }, "Save changes"))));
  onScan(handleScanFromAnywhere);
}

/* Adjust stock: set how many are at each location, as counted. Change a number, change the shelf to move
   them, add a location, or set one to 0. Opened bottles keep their level when they move. */
async function stockEditor(w, done) {
  const { depots } = await api("api/depots");
  const rowsEl = h("div", { class: "stack" });
  const total = h("div", { class: "muted small" });
  const rows = [];
  const before = w.in_stock;
  const refresh = () => {
    const n = rows.reduce((a, r) => a + r.qty.value(), 0);
    total.textContent = n === before ? `${n} ${units(w, n)} in all, as now` : `${n} ${units(w, n)} in all (was ${before})`;
  };
  const addRow = (shelfId, n) => {
    const sel = h("select", {}, h("option", { value: "" }, "Not on a shelf"),
      depots.map(d => h("optgroup", { label: d.name }, d.shelves.map(sh =>
        h("option", { value: sh.id, selected: sh.id === shelfId }, `${d.name} · ${sh.name}`)))));
    const qty = stepper(n, 0, 500);
    const r = { sel, qty };
    const rm = h("button", { class: "small ghost", title: "None here", onclick: () => { qty.set(0); refresh(); } }, "✕");
    const row = h("div", { class: "split-row" }, sel, shelfScanButton(sel), qty, rm);
    qty.addEventListener("click", refresh); qty.addEventListener("input", refresh);
    rows.push(r); rowsEl.append(row); refresh();
  };
  w.locations.forEach(l => addRow(l.shelf_id, l.n));
  if (w.unplaced) addRow(null, w.unplaced);
  if (!rows.length) addRow(null, 0);
  const save = h("button", { class: "primary", onclick: async () => {
    save.disabled = true;
    try {
      const locations = rows.map(r => ({ shelf_id: r.sel.value ? +r.sel.value : null, count: r.qty.value() }));
      const out = await api(`api/wines/${w.id}/stock`, { method: "POST", body: { locations } });
      const c = out.changes || {};
      const bits = [c.moved && `${c.moved} moved`, c.added && `${c.added} added`, c.removed && `${c.removed} taken off`].filter(Boolean);
      toast(bits.length ? "Stock updated: " + bits.join(", ") : "No changes");
      d.close(); if (done) done(out);
    } catch (e) { toast(e.message, true); save.disabled = false; }
  } }, "Save");
  const d = dialog("Adjust stock: " + wineTitle(w),
    h("div", { class: "muted small", style: "margin-bottom:10px" }, "Set what's actually at each place. Change the shelf to move them; 0 takes them off as a correction, not as drunk."),
    rowsEl,
    h("div", { class: "row between", style: "margin-top:10px" },
      h("button", { class: "small", onclick: () => addRow(null, 1) }, "+ Another location"), total),
    h("div", { class: "row", style: "justify-content:flex-end;margin-top:16px" },
      h("button", { onclick: () => d.close() }, "Cancel"), save));
  d.classList.add("wide-dialog");
}

function handleScanFromAnywhere(code) { location.hash = "#/stock"; setTimeout(() => handleScan(code), 50); }

/* ------------------------------------------------------------------ depots & shelves */

async function viewDepots() {
  const { depots } = await api("api/depots");
  page("Depots",
    h("div", { class: "row between", style: "margin-bottom:14px" },
      h("div", { class: "muted" }, "A depot is a fridge or dry storage (a rack or stand). Each shelf in it gets a barcode label."),
      h("button", { class: "primary", onclick: newDepot }, "+ New depot")),
    depots.length ? h("div", { class: "list" }, depots.map(d => h("a", { class: "item", href: "#/depot/" + d.id },
      h("span", { class: "pill " + d.kind }, d.kind === "fridge" ? "Fridge" : "Dry storage"),
      h("div", { class: "grow" }, h("div", { class: "title" }, d.name),
        h("div", { class: "sub" }, [d.room, `${d.shelves.length} shelves`].filter(Boolean).join(" · "))),
      h("span", { class: "count" }, d.bottles))))
      : h("div", { class: "card muted" }, "No depots yet. Add your first fridge or rack."),
    depots.length ? h("div", { style: "margin-top:14px" }, h("button", { onclick: () => printLabels("") }, "🖨️ Print every shelf label")) : null);
  onScan(handleScanFromAnywhere);
}

function newDepot() {
  const name = h("input", { placeholder: "e.g. Bar wine fridge" });
  const kind = h("select", {}, h("option", { value: "fridge" }, "Fridge storage"), h("option", { value: "dry" }, "Dry storage (rack or stand)"));
  const room = h("input", { placeholder: "e.g. Bar" });
  const shelves = stepper(4, 0, 60);
  const d = dialog("New depot",
    h("div", { class: "stack" },
      h("div", {}, h("label", {}, "Name"), name),
      h("div", {}, h("label", {}, "Type"), kind),
      h("div", {}, h("label", {}, "Room"), room),
      h("div", {}, h("label", {}, "Number of shelves"), shelves)),
    h("div", { class: "row", style: "justify-content:flex-end;margin-top:16px" },
      h("button", { onclick: () => d.close() }, "Cancel"),
      h("button", { class: "primary", onclick: async () => {
        if (!name.value.trim()) { toast("Give the depot a name", true); return; }
        try {
          const dep = await api("api/depots", { method: "POST", body: { name: name.value, kind: kind.value, room: room.value, shelves: shelves.value() } });
          d.close(); location.hash = "#/depot/" + dep.id;
        } catch (e) { toast(e.message, true); }
      } }, "Create")));
  setTimeout(() => name.focus(), 50);
}

async function viewDepot(id) {
  const { depots } = await api("api/depots");
  const d = depots.find(x => x.id === +id);
  if (!d) { location.hash = "#/depots"; return; }
  const name = h("input", { value: d.name });
  const kind = h("select", {}, h("option", { value: "fridge", selected: d.kind === "fridge" }, "Fridge storage"), h("option", { value: "dry", selected: d.kind === "dry" }, "Dry storage (rack or stand)"));
  const room = h("input", { value: d.room });
  const serve = h("input", { type: "checkbox", checked: !!d.serve_first });
  const addN = stepper(1, 1, 30);
  page(d.name,
    h("div", { class: "card stack" },
      h("div", { class: "grid2" }, h("div", {}, h("label", {}, "Name"), name), h("div", {}, h("label", {}, "Type"), kind)),
      h("div", {}, h("label", {}, "Room"), room),
      h("label", { class: "row", style: "color:var(--text)" }, h("span", { class: "switch" }, serve, h("span")),
        "Guest orders come from here first (the bar fridge)"),
      h("div", { class: "row between" },
        h("button", { class: "danger", onclick: async () => {
          if (!(await confirmBox(`Delete ${d.name} and its ${d.shelves.length} shelves?`, "Delete"))) return;
          try { await api("api/depots/" + id, { method: "DELETE" }); location.hash = "#/depots"; } catch (e) { toast(e.message, true); }
        } }, "Delete depot"),
        h("button", { class: "primary", onclick: async () => {
          try { await api("api/depots/" + id, { method: "PATCH", body: { name: name.value, kind: kind.value, room: room.value, serve_first: serve.checked } }); toast("Saved"); viewDepot(id); }
          catch (e) { toast(e.message, true); }
        } }, "Save"))),
    h("div", { class: "row between", style: "margin:18px 0 10px" },
      h("h3", { style: "margin:0" }, `Shelves (${d.shelves.length})`),
      h("button", { onclick: () => printLabels("depot=" + d.id) }, "🖨️ Print labels")),
    h("div", { class: "list" }, d.shelves.map(s => shelfRow(s, id))),
    h("div", { class: "row", style: "margin-top:12px" }, addN,
      h("button", { onclick: async () => {
        await api(`api/depots/${id}/shelves`, { method: "POST", body: { count: addN.value() } }); viewDepot(id);
      } }, "+ Add shelves")));
  onScan(handleScanFromAnywhere);
}

function shelfRow(s, depotId) {
  const nm = h("input", { value: s.name, style: "max-width:200px" });
  nm.addEventListener("change", async () => {
    try { await api("api/shelves/" + s.id, { method: "PATCH", body: { name: nm.value } }); toast("Renamed"); }
    catch (e) { toast(e.message, true); }
  });
  return h("div", { class: "item" },
    nm,
    h("img", { class: "barcode-img", src: `api/barcode.svg?code=${encodeURIComponent(s.code)}&module=1.4&height=40`, alt: s.code }),
    h("div", { class: "grow small muted" }, s.code),
    h("span", { class: "count" }, s.bottles),
    h("button", { class: "small", onclick: () => printLabels("shelves=" + s.id), title: "Print this label", "aria-label": "Print this label" }, "🖨️"),
    h("button", { class: "small danger", title: "Delete shelf", onclick: async () => {
      if (!(await confirmBox(`Delete ${s.name}?`, "Delete"))) return;
      try { await api("api/shelves/" + s.id, { method: "DELETE" }); viewDepot(depotId); } catch (e) { toast(e.message, true); }
    } }, "✕"));
}

/* ------------------------------------------------------------------ displays */

async function viewDisplays() {
  const data = await api("api/displays");
  let fully = [];
  try { fully = (await api("api/fully-devices")).devices; } catch (_) { /* HA not reachable */ }
  const roleOpts = sel => data.roles.map(r => h("option", { value: r.key, selected: r.key === sel }, r.name));
  const pending = data.displays.filter(d => !d.claimed);
  const claimed = data.displays.filter(d => d.claimed);
  const appUrl = (await api("api/settings").catch(() => ({}))).app_url || "";

  page("Displays",
    pending.length ? h("div", { class: "card" }, h("h3", {}, "New screens waiting"),
      h("div", { class: "list" }, pending.map(d => h("div", { class: "item" },
        h("span", { class: "pill", style: "font-size:20px;letter-spacing:.1em" }, d.pair_code),
        h("div", { class: "grow" }, h("div", { class: "title" }, "Unnamed screen"), h("div", { class: "sub" }, shortAgent(d.user_agent))),
        h("button", { class: "primary small", onclick: () => setupDisplay(d, data.roles, fully) }, "Set up"),
        h("button", { class: "small danger", onclick: async () => { await api("api/displays/" + d.id, { method: "DELETE" }); viewDisplays(); } }, "✕"))))) : null,
    claimed.length ? h("div", { class: "list" }, claimed.map(d => {
      const role = h("select", { style: "max-width:240px" }, roleOpts(d.role));
      role.addEventListener("change", async () => {
        try { await api("api/displays/" + d.id, { method: "PATCH", body: { role: role.value } }); toast(`${d.name} → ${role.selectedOptions[0].textContent}`); viewDisplays(); }
        catch (e) { toast(e.message, true); viewDisplays(); }
      });
      const act = (a, v) => api(`api/displays/${d.id}/action`, { method: "POST", body: { action: a, value: v } })
        .then(() => toast("Done")).catch(e => toast(e.message, true));
      const isFully = d.kind === "fully" && d.fully_device;
      const showing = d.effective_role !== d.role ? h("div", { class: "sub" }, "Showing Standby while the bar is closed") : null;
      return h("div", { class: "card" },
        h("div", { class: "row between" },
          h("div", { class: "row" }, h("span", { class: "dot" + (d.online ? " on" : "") }),
            h("b", { style: "font-size:19px" }, d.name),
            h("span", { class: "muted small" }, d.kind === "fully" ? "Fully Kiosk" : "Browser"),
            d.battery !== null && d.battery !== undefined ? h("span", { class: "muted small" }, `🔋 ${d.battery}%`) : null),
          role),
        showing,
        h("div", { class: "row", style: "margin-top:12px" },
          isFully ? h("button", { class: "small", onclick: () => act("wake") }, "Wake") : null,
          isFully ? h("button", { class: "small", onclick: () => act("sleep") }, "Sleep") : null,
          h("button", { class: "small", onclick: () => act("reload") }, "Reload"),
          d.role !== d.home_role ? h("button", { class: "small", onclick: () => act("home").then(viewDisplays) }, "Back to usual role") : null,
          h("span", { class: "spacer", style: "flex:1" }),
          h("button", { class: "small ghost", onclick: () => setupDisplay(d, data.roles, fully) }, "Edit")));
    })) : h("div", { class: "card muted" }, "No displays yet."),
    h("div", { class: "card small muted", style: "margin-top:16px" },
      h("b", { style: "color:var(--text)" }, "Adding a screen. "),
      "On the tablet or iPad, open ", h("b", { style: "color:var(--gold)" }, (appUrl || "this app's address") + "/d"),
      ". It shows a four-letter code; it then appears above as a new screen. On an iPad, add it to the Home Screen and lock it with Guided Access. On Android, set it as Fully Kiosk's start URL."));
  onScan(handleScanFromAnywhere);
}

function shortAgent(ua) {
  if (!ua) return "";
  if (/iPad|Macintosh.*Mobile/.test(ua)) return "iPad";
  if (/iPhone/.test(ua)) return "iPhone";
  if (/Android/.test(ua)) return (ua.match(/Android [\d.]+; ([^;)]+)/) || [, "Android"])[1];
  return ua.slice(0, 40);
}

function setupDisplay(d, roles, fully) {
  const name = h("input", { value: d.name || "", placeholder: "e.g. Bar iPad" });
  const kind = h("select", {}, h("option", { value: "browser", selected: d.kind !== "fully" }, "Browser (iPad, Safari)"), h("option", { value: "fully", selected: d.kind === "fully" }, "Fully Kiosk (Android)"));
  const dev = h("select", {}, h("option", { value: "" }, fully.length ? "Choose the tablet" : "No Fully Kiosk tablets in Home Assistant"),
    fully.map(f => h("option", { value: f.device_id, selected: f.device_id === d.fully_device }, f.name)));
  const devRow = h("div", {}, h("label", {}, "Which Fully Kiosk tablet is it?"), dev);
  const home = h("select", {}, roles.map(r => h("option", { value: r.key, selected: r.key === (d.home_role || "standby") }, r.name)));
  const alertBox = h("input", { type: "checkbox", checked: !!d.offline_alert, style: "width:22px;height:22px" });
  const sync = () => { devRow.style.display = kind.value === "fully" ? "" : "none"; };
  kind.addEventListener("change", sync); sync();
  const dl = dialog(d.claimed ? "Edit display" : `Set up screen ${d.pair_code}`,
    h("div", { class: "stack" },
      h("div", {}, h("label", {}, "Name"), name),
      h("div", {}, h("label", {}, "Type"), kind),
      devRow,
      h("div", {}, h("label", {}, "Usual role"), home),
      h("label", { class: "row", style: "gap:10px;align-items:center;text-transform:none;letter-spacing:0" }, alertBox,
        h("span", {}, "Alert my phone if it's offline for 10 minutes"))),
    h("div", { class: "row", style: "justify-content:space-between;margin-top:16px" },
      d.claimed ? h("button", { class: "danger", onclick: async () => {
        if (!(await confirmBox(`Remove ${d.name}? It will show a new pairing code.`, "Remove"))) return;
        await api("api/displays/" + d.id, { method: "DELETE" }); dl.close(); viewDisplays();
      } }, "Remove") : h("span"),
      h("span", { class: "row" },
        h("button", { onclick: () => dl.close() }, "Cancel"),
        h("button", { class: "primary", onclick: async () => {
          if (!name.value.trim()) { toast("Give it a name", true); return; }
          const body = { name: name.value, kind: kind.value, fully_device: kind.value === "fully" ? dev.value : "", home_role: home.value, claimed: true, offline_alert: alertBox.checked };
          if (!d.claimed) body.role = home.value;
          try { await api("api/displays/" + d.id, { method: "PATCH", body }); dl.close(); toast("Saved"); viewDisplays(); }
          catch (e) { toast(e.message, true); }
        } }, "Save"))));
}

/* ------------------------------------------------------------------ settings */

/* Settings: the sound the kitchen screen and the handheld play for a new order. */
function soundCard(s) {
  const card = h("div", { class: "card stack" });
  const draw = st => {
    const file = h("input", { type: "file", accept: "audio/*,.mp3,.wav,.ogg,.m4a", style: "display:none" });
    file.addEventListener("change", async () => {
      if (!file.files[0]) return;
      const fd = new FormData(); fd.append("sound", file.files[0]);
      try { const ns = await api("api/order-sound", { method: "POST", body: fd }); orderSoundReset(); toast("New order sound saved"); draw(ns); play(); }
      catch (e) { toast(e.message, true); }
    });
    const play = async () => {
      try { const ac = new (window.AudioContext || window.webkitAudioContext)(); await ac.resume(); await orderSound(ac); } catch (_) {}
    };
    card.replaceChildren(h("h3", {}, "New order sound"),
      h("div", {}, st.order_sound ? `Your sound: ${st.order_sound.name}` : "The built-in chime"),
      h("div", { class: "muted small" }, "Plays on the kitchen screen and the handheld when an order comes in. A change reaches the screens straight away."),
      h("div", { class: "row", style: "gap:8px;flex-wrap:wrap" },
        h("button", { onclick: play }, "Play it"),
        h("button", { onclick: () => file.click() }, st.order_sound ? "Use a different sound" : "Upload a sound"),
        st.order_sound ? h("button", { onclick: async () => {
          try { const ns = await api("api/order-sound", { method: "DELETE" }); orderSoundReset(); toast("Back to the built-in chime"); draw(ns); } catch (e) { toast(e.message, true); }
        } }, "Use the built-in chime") : null),
      file);
  };
  draw(s);
  return card;
}

async function viewSettings() {
  const s = await api("api/settings");
  const { roles } = await api("api/displays");
  const level = h("select", {},
    [["house", "House wines only"], ["good", "House and Good"], ["special", "Everything except Private"]]
      .map(([v, l]) => h("option", { value: v, selected: s.guest_level === v }, l)));
  level.addEventListener("change", async () => {
    await api("api/settings", { method: "PATCH", body: { guest_level: level.value } }); toast("Guest level saved");
  });
  page("Settings",
    h("div", { class: "card stack" }, h("h3", {}, "Guests"),
      h("div", {}, h("label", {}, "What guests can see on the bar menu"), level),
      h("div", { class: "muted small" }, "Private wines never appear on the guest menu.")),
    h("div", { class: "card stack" }, h("h3", {}, "Roles"),
      h("div", { class: "muted small" }, "Roles that open a Home Assistant dashboard use the address below (the part after your Home Assistant address)."),
      roles.map(r => {
        if (r.kind !== "dashboard") return h("div", { class: "row between" }, h("span", {}, r.name), h("span", { class: "muted small" }, r.kind === "off" ? "Screen off" : "Cellar page"));
        const url = h("input", { value: r.url, style: "max-width:320px" });
        url.addEventListener("change", async () => {
          try { await api("api/roles/" + r.key, { method: "PATCH", body: { url: url.value } }); toast("Saved"); }
          catch (e) { toast(e.message, true); url.value = r.url; }
        });
        return h("div", { class: "row between" }, h("span", {}, r.name), url);
      })),
    soundCard(s),
    h("div", { class: "card small muted stack" }, h("h3", {}, "About"),
      h("div", {}, "Home Assistant: ", s.ha_url),
      h("div", {}, "Displays open: ", s.app_url + "/d"),
      h("div", {}, "Label reading: ", s.ai_task_entity),
      h("div", {}, s.pin_set ? "Admin PIN is set." : "No admin PIN set. Set one in the add-on's Configuration tab.")));
  onScan(handleScanFromAnywhere);
}

/* ------------------------------------------------------------------ router (admin) */

async function route() {
  const hsh = location.hash || "#/";
  const [, view, arg] = hsh.match(/^#\/([^/]*)\/?(.*)$/) || [];
  onScan(handleScanFromAnywhere);
  if (view !== "till") { document.documentElement.classList.remove("till-on"); if (window.Cellar.leaveTill) window.Cellar.leaveTill(); }
  try {
    if (C.mode === "display") { viewStock(); return; }
    if (!view) return viewHome();
    if (view === "stock") return viewStock();
    if (view === "receipt") return await viewReceipt();
    if (view === "wines") return await viewWines();
    if (view === "wine") return await viewWine(arg);
    if (view === "toms-list") return await viewTomList();
    if (view === "depots") return await viewDepots();
    if (view === "depot") return await viewDepot(arg);
    if (view === "displays") return await viewDisplays();
    if (view === "settings") return await viewSettings();
    if (view === "orders") return await window.Cellar.viewOrders();
    if (view === "levels") return await window.Cellar.viewLevels();
    if (view === "reports") return await window.Cellar.viewReports(arg);
    if (view === "rate") return await window.Cellar.viewRate(arg);
    if (view === "bar") return await window.Cellar.viewBar();
    if (view === "till") { document.documentElement.classList.add("till-on"); return await window.Cellar.renderTill(root()); }
    viewHome();
  } catch (e) { toast(e.message, true); }
}

/* ------------------------------------------------------------------ version */
// The version these screens were built as. If the server is newer, this screen is stale: reload it.
const APP_VERSION = "0.1.120";
function versionTag() {
  let el = document.getElementById("app-version");
  if (!el) { el = document.createElement("div"); el.id = "app-version"; document.body.appendChild(el); }
  el.textContent = "v" + APP_VERSION;
  return el;
}
async function checkVersion() {
  versionTag();
  let st;
  try { st = await (await fetch("api/admin/status", { cache: "no-store" })).json(); } catch (_) { return; }
  if (!st.version || st.version === APP_VERSION) { sessionStorage.removeItem("cellar_reloaded"); return; }
  const tried = sessionStorage.getItem("cellar_reloaded");
  if (tried === st.version) { versionTag().textContent = `v${APP_VERSION} (server v${st.version}: pull down to refresh)`; return; }
  sessionStorage.setItem("cellar_reloaded", st.version);
  location.reload();
}
document.addEventListener("DOMContentLoaded", checkVersion);
setInterval(checkVersion, 5 * 60 * 1000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) checkVersion(); });

window.Cellar = { C, api, h, toast, tabletHeader, liveLabel, cropEditor, pickPicture, liveCameraOK, route, viewStock, onScan, page, confirmBox, handleScan, dialog, stepper, wineTitle, printLabels, shrink, mode: C.mode };


/* ------------------------------------------------------------------ research, acclaim and the change log */

const WIN_COLOURS = { young: "#0a84ff", ready: "#30d158", peak: "#1f9d55", soon: "#ff9f0a", past: "#ff453a" };
function windowStatus(w) {
  const y = new Date().getFullYear(), yr = v => { const m = String(v || "").match(/(19|20)\d\d/); return m ? +m[0] : null; };
  const f = yr(w.drink_from), t = yr(w.drink_to), pf = yr(w.peak_from), pt = yr(w.peak_to);
  if (!f && !t) return ["", "No drinking window yet"];
  if (f && y < f) return ["young", `Too young: from ${f}`];
  if (t && y > t) return ["past", `Past its best (closed ${t})`];
  if (t && t - y <= 1) return ["soon", `Drink soon: until ${t}`];
  if (pf && pt && pf <= y && y <= pt) return ["peak", "At its peak"];
  return ["ready", "Ready"];
}
function fairScore(a) {
  if (!a || a.kind !== "score" || typeof a.points !== "number" || a.points < 80 || a.points > 100) return false;
  return !/maroni|piacevolezza|\/99|gambero|bicchieri|stars|\/20\b|\/5\b/i.test((a.text || "") + " " + (a.source || ""));
}
function acclaimOf(w) { try { return JSON.parse(w.acclaim || "[]"); } catch (_) { return []; } }
function badgesOf(w) {
  const a = acclaimOf(w), out = [];
  if (w.starred) out.push(["Special", "#bf5af2"]);
  if (a.some(x => fairScore(x) && +x.points >= 92)) out.push(["Critically acclaimed", "#ffd60a"]);
  if (a.some(x => x.kind === "award" && /gold|trophy|platinum|best in show/i.test(x.text))) out.push(["Award winner", "#ff9f0a"]);
  if (a.some(x => x.kind === "producer" && /grand cru|premier cru|1er cru|classified growth|cru class|first growth|second growth|third growth|grande marque|grosses gew|vdp|premier grand cru/i.test(x.text || ""))) out.push(["Notable producer", "#64d2ff"]);
  return out;
}
window.windowStatus = windowStatus; window.badgesOf = badgesOf; window.acclaimOf = acclaimOf;

async function researchCard(w, refresh) {
  const { changes, suggestions } = await api(`api/wines/${w.id}/changes`).catch(() => ({ changes: [], suggestions: [] }));
  const [st, words] = windowStatus(w);
  let sources = [];
  try { sources = JSON.parse(w.window_sources || "[]"); } catch (_) { sources = []; }
  const FIELD = { drink_from: "Drink from", drink_to: "Drink until", peak_from: "Peak from", peak_to: "Peak until", wine_type: "Type",
    main_grape: "Main grape", blend: "Blend", grapes: "Grapes", tasting_notes: "Tasting notes", about: "About", profile: "Taste profile",
    food_pairing: "Food", abv: "ABV", acclaim: "Acclaim", alcohol_free: "Alcohol-free" };
  const short = v => { const t = String(v || "—"); return t.length > 60 ? t.slice(0, 57) + "…" : t; };
  const btn = h("button", { class: "primary", onclick: async () => {
    btn.disabled = true; btn.textContent = "Claude is researching… (up to a minute)";
    try { const r = await api(`api/wines/${w.id}/research`, { method: "POST" });
      toast(r.changed || r.suggested ? `${r.changed} updated${r.suggested ? `, ${r.suggested} to look at` : ""}` : "Nothing new found"); refresh(); }
    catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = "Research now"; }
  } }, "Research now");
  return h("div", { class: "card stack" },
    h("div", { class: "row between" }, h("h3", { style: "margin:0" }, "Drinking window & research"), btn),
    h("div", { class: "row", style: "gap:8px;flex-wrap:wrap;align-items:center" },
      h("span", { class: "pill", style: `background:${WIN_COLOURS[st] || "#636366"};color:#fff` }, words),
      w.drink_from || w.drink_to ? h("span", {}, `${w.drink_from || "?"} – ${w.drink_to || "?"}`) : null,
      w.peak_from && w.peak_to ? h("span", { class: "muted" }, `· peak ${w.peak_from}–${w.peak_to}`) : null,
      w.window_basis ? h("span", { class: "muted small" }, `· ${{ researched: "Researched", estimated: "Estimated", style: "Standard for its style", label: "From the label", you: "Set by you" }[w.window_basis] || w.window_basis}${w.window_confidence ? ", " + w.window_confidence + " confidence" : ""}`) : null),
    badgesOf(w).length || acclaimOf(w).length ? h("div", { class: "row", style: "gap:6px;flex-wrap:wrap" },
      badgesOf(w).map(([t, c]) => h("span", { class: "pill", style: `background:${c}33;color:${c}` }, t)),
      acclaimOf(w).map(a => { const t = String(a.text || "").replace(/\s*\(.*?\)\s*/g, " ").trim();
        return a.url ? h("a", { class: "pill", href: a.url, target: "_blank", rel: "noopener" }, t) : h("span", { class: "pill" }, t); })) : null,
    sources.length ? h("div", { class: "muted small" }, "Sources: ", sources.map((x, i) => [i ? " · " : "", h("a", { href: x.url, target: "_blank", rel: "noopener" }, x.title || x.url)])) : null,
    w.researched_at ? h("div", { class: "muted small" }, "Last researched " + new Date(w.researched_at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })) : h("div", { class: "muted small" }, "Not researched yet: the nightly job will get to it, or press Research now."),
    suggestions.length ? [h("h4", { style: "margin:8px 0 0" }, "Suggested changes"), suggestions.map(sg => h("div", { class: "split-row", style: "align-items:center" },
      h("div", { class: "grow" }, h("b", {}, FIELD[sg.field] || sg.field), `: ${short(sg.current)} → ${short(sg.proposed)}`, h("div", { class: "muted small" }, sg.reason)),
      h("button", { class: "small", onclick: async () => { await api(`api/suggestions/${sg.id}/reject`, { method: "POST" }); refresh(); } }, "Keep mine"),
      h("button", { class: "small primary", onclick: async () => { await api(`api/suggestions/${sg.id}/accept`, { method: "POST" }); refresh(); } }, "Use this")))] : null,
    changes.length ? h("details", {}, h("summary", { class: "muted" }, `Change history (${changes.length})`),
      h("div", { class: "stack", style: "margin-top:8px" }, changes.slice(0, 40).map(ch => h("div", { class: "split-row", style: "align-items:center" },
        h("div", { class: "grow small" }, h("b", {}, FIELD[ch.field] || ch.field), `: ${short(ch.old)} → ${short(ch.new)}`,
          h("div", { class: "muted small" }, `${ch.source} · ${new Date(ch.at * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}${ch.undone ? " · undone" : ""}`)),
        ch.undone ? null : h("button", { class: "small ghost", onclick: async () => { await api(`api/changes/${ch.id}/undo`, { method: "POST" }); toast("Undone, and left alone from now on"); refresh(); } }, "Undo"))))) : null);
}
