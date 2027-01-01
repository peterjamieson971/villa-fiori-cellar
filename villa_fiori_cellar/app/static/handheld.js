/* The bar handheld: Orders · Scan · Levels · Bar, plus the Add stock wizard.
   Built for the Farset F20U (360 × 720, one hand, side scan button). Used in the "Bar – service" role.
   On Orders, scanning a bottle or the PerfectDraft label serves the oldest waiting drink of that kind. */
"use strict";
(function () {
  const Cel = window.Cellar;
  const S = { tab: "orders", orders: [], seen: null, open: new Set(), scan: null, flow: null, wiz: null, barOpen: true, who: "Me", ov: "queue", gOpen: new Set() };
  let root, main, nav;

  /* ---------------------------------------------------------------- bits */

  const ICON = {
    orders: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    scan: '<path d="M4 8V5h3M17 5h3v3M20 16v3h-3M7 19H4v-3"/><path d="M8 9v6M11 9v6M14 9v6M17 9v6"/>',
    levels: '<path d="M5 20V11M12 20V4M19 20v-6"/>',
    bar: '<path d="M7 3h10l-1 8a4 4 0 0 1-8 0z"/><path d="M12 15v6M8 21h8"/>',
    pour: '<path d="M10 2h4v3.5l2.5 3V20a2 2 0 0 1-2 2h-5a2 2 0 0 1-2-2V8.5l2.5-3z"/><path d="M7.5 12h9"/>',
    plus: '<path d="M12 5v14M5 12h14"/>', minus: '<path d="M5 12h14"/>',
    move: '<path d="M4 12h14M13 7l5 5-5 5"/>', pin: '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    back: '<path d="M15 5l-7 7 7 7"/>', check: '<path d="M5 12l5 5 9-10"/>', phone: '<rect x="7" y="2" width="10" height="20" rx="2.5"/><path d="M11 18h2"/>',
    bag: '<path d="M5 7h14l-1.5 11a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2z"/><path d="M9 7V5a3 3 0 0 1 6 0v2"/>',
    chev: '<path d="M9 5l7 7-7 7"/>',
    camera: '<path d="M4 8h3l2-3h6l2 3h3a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z"/><circle cx="12" cy="13.5" r="3.5"/>',
    tally: '<rect x="5" y="4" width="14" height="17" rx="2.5"/><path d="M9 4V2.5h6V4M8.5 12.5l2.5 2.5 4.5-5"/>',
    search: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    spark: '<path d="M12 3l1.8 4.7 4.7 1.8-4.7 1.8L12 16l-1.8-4.7-4.7-1.8 4.7-1.8z"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>',
  };
  function ic(name, size = 24, color = "currentColor", w = 2) {
    const s = document.createElement("span");
    s.style.display = "inline-flex";
    s.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[name]}</svg>`;
    return s;
  }
  const TINT = {
    wine: ["#d94a64", "#7d1a33"], beer: ["#ffc94a", "#e38b12"], cider: ["#c5e86c", "#5c9a1f"], keg: ["#5ac8fa", "#2f6fbf"], spirit: ["#d6a05c", "#8a5523"],
    mixer: ["#5ee7df", "#21a3c4"], soft: ["#c86dd7", "#6a3093"], red: ["#e0475b", "#8e1b35"], white: ["#f7d774", "#d9a23a"],
    "rosé": ["#ffb0b8", "#ef6f87"], sparkling: ["#f3e7a9", "#c9b56a"],
  };
  const KPATH = {
    wine: "M22 6h20l-1 14c-1 8-6 12-9 12s-8-4-9-12zM32 32v18M24 54h16", beer: "M18 14h22v34a4 4 0 0 1-4 4H22a4 4 0 0 1-4-4zM40 22h5a5 5 0 0 1 5 5v8a5 5 0 0 1-5 5h-5",
    cider: "M24 8h12v8l4 8v26a4 4 0 0 1-4 4H24a4 4 0 0 1-4-4V24l4-8zM20 32h20", keg: "M16 12h32v40H16zM16 22h32M16 42h32", spirit: "M18 22h28l-3 30H21zM20 34h24", mixer: "M20 10h24v44H20zM20 20h24M20 44h24", soft: "M20 10h24v44H20zM20 20h24M20 44h24",
  };
  function grad(cat, colour) { const [a, b] = TINT[(colour || "").toLowerCase()] || TINT[cat] || TINT.wine; return `linear-gradient(160deg, ${a}, ${b})`; }
  function kindIcon(cat, size = 22) {
    const s = document.createElement("span");
    s.style.display = "inline-flex";
    s.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 64 64" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${KPATH[cat] || KPATH.wine}"/></svg>`;
    return s;
  }
  function picture(w, wpx = 64, hpx = 84) {
    const box = h("div", { class: "hh-pic", style: `width:${wpx}px;height:${hpx}px;background:${w.label_image ? "#2c2c2e" : grad(w.category, w.colour)}` });
    box.append(w.label_image ? h("img", { src: "api/labels/" + w.label_image, alt: "" }) : kindIcon(w.category || "wine", Math.round(wpx * 0.45)));
    return box;
  }
  const tomPill = w => w && w.tom_verdict ? h("span", { class: "hh-pill hh-tom " + { "CLASS WITH BELLS ON": "bells", CLASS: "green", PASS: "grey", ARSE: "red" }[w.tom_verdict] },
    { "CLASS WITH BELLS ON": "★ Bells On", CLASS: "Class", PASS: "Pass", ARSE: "Arse" }[w.tom_verdict]) : null;      // Tom Gilbey's rating
  const title = w => [w.producer, w.name && w.name !== w.producer ? w.name : ""].filter(Boolean).join(" ") || "Unnamed";
  const K = cat => KINDS[cat] || KINDS.wine;

  /* ---------------------------------------------------------------- feel: flash, buzz, tick */

  let audio = null;
  document.addEventListener("pointerdown", () => { try { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); audio.resume(); } catch (_) {} });
  function tone(freqs, dur = 0.09) {
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      freqs.forEach((f, i) => {
        const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime + i * (dur + 0.03);
        o.frequency.value = f; o.type = "sine";
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.2, t + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
        o.connect(g).connect(audio.destination); o.start(t); o.stop(t + dur + 0.02);
      });
    } catch (_) { /* no sound */ }
  }
  let bannerTimer = null;
  function feedback(ok, text, sub, action) {
    document.querySelectorAll(".hh-flash,.hh-banner").forEach(e => e.remove());
    const warn = ok === "warn", cls = warn ? "warn" : ok ? "ok" : "bad";   // warn: taken, but worth a look
    if (warn) ok = false;
    root.append(h("div", { class: "hh-flash " + cls }));
    if (navigator.vibrate) navigator.vibrate(ok ? 35 : [90, 60, 90]);
    tone(ok ? [1320] : [330, 260], ok ? 0.07 : 0.12);
    const b = h("div", { class: "hh-banner " + cls },
      ic(ok || warn ? "check" : "x", 22, warn ? "#ff9f0a" : ok ? "#30d158" : "#ff6961", 3),
      h("div", { class: "grow" }, text, sub ? h("small", {}, sub) : null),
      action ? h("button", { onclick: () => { b.remove(); action[1](); } }, action[0]) : null);
    root.append(b);
    clearTimeout(bannerTimer);
    bannerTimer = setTimeout(() => b.remove(), action ? 5000 : 2600);
  }
  function chime() { try { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); orderSound(audio); } catch (_) {} if (navigator.vibrate) navigator.vibrate([120, 60, 120, 60, 260]); }

  /* ---------------------------------------------------------------- sheets */

  function sheet(heading, ...kids) {
    const bg = h("div", { class: "hh-sheet-bg", onclick: e => { if (e.target === bg) bg.close(); } });
    bg.close = () => bg.remove();
    bg.append(h("div", { class: "hh-sheet" }, h("div", { class: "grab" }),
      heading ? h("button", { class: "hh-sheet-x", "aria-label": "Close", onclick: () => bg.close() }, "✕") : null,
      heading ? h("h3", {}, heading) : null, ...kids));
    root.append(bg);
    return bg;
  }
  // Choose one of up to five pictures found online.
  function pickSheet(options) {
    return new Promise(resolve => {
      let done = false;
      const choose = v => { done = true; s.close(); resolve(v); };
      const s = sheet("Choose a picture",
        h("div", { class: "hh-s", style: "font-size:14px;margin-top:-4px" }, `${options.length} found. Tap the best one.`),
        h("div", { class: "hh-pics" }, options.map(o => h("button", { onclick: () => choose(o.image) },
          h("img", { src: "api/labels/" + o.image, alt: "" }), h("span", {}, o.source)))),
        h("button", { class: "hh-btn big wide", onclick: () => choose(null) }, "None of these"));
      const restore = s.close; s.close = () => { restore(); if (!done) { done = true; resolve(null); } };
    });
  }
  function ask(msg, yes, danger) {
    return new Promise(res => {
      const s = sheet(null, h("div", { style: "font-size:17px;line-height:1.4;padding:4px 2px" }, msg),
        h("button", { class: "hh-btn big wide " + (danger ? "danger" : "primary"), onclick: () => { s.close(); res(true); } }, yes),
        h("button", { class: "hh-btn big wide", onclick: () => { s.close(); res(false); } }, "Cancel"));
    });
  }

  /* ---------------------------------------------------------------- shell */

  function start() {
    document.body.classList.add("hh-body");
    const app = document.getElementById("app");
    app.innerHTML = "";
    main = h("div", { class: "hh-main" });
    nav = h("nav", { class: "hh-nav" });
    status = h("div", { class: "hh-status" });
    root = h("div", { class: "hh" }, status, main, nav);
    app.append(root);
    startStatus();
    onScan(handleScan);
    scanCatcher();                  // ready for the scanner without tapping a box first
    refreshOrders(false).then(() => show(S.tab));
    if (new URLSearchParams(location.search).has("find")) findMe();
    clearInterval(S.poll);
    S.poll = setInterval(() => refreshOrders(true), 30000);
  }
  /* A thin status bar across the top (Android's own is hidden in kiosk mode): the time, whether the bar is
     open and at which guest level, and the handheld's battery. */
  let status, batt = null;
  const SHORT_LEVELS = { house: "House", good: "Good", special: "Special" };
  function drawStatus() {
    if (!status) return;
    const now = new Date();
    const time = now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    const lvl = S.barOpen && S.level ? " · " + (SHORT_LEVELS[S.level] || S.level) : "";
    let right = null;
    if (batt && batt.level != null) {
      const pct = Math.round(batt.level * 100);
      const low = pct <= 20 && !batt.charging;
      right = h("span", { class: "hh-batt" + (low ? " low" : "") },
        batt.charging ? h("span", { class: "hh-bolt" }, "⚡") : null,
        `${pct}%`,
        h("span", { class: "hh-batt-ico" }, h("span", { style: `width:${Math.max(6, pct)}%` })));
    }
    status.replaceChildren(
      h("span", { class: "hh-time" }, time),
      h("span", { class: "hh-barstate " + (S.barOpen ? "bs-open" : "bs-shut") }, h("span", { class: "hh-dot" }), (S.barOpen ? "Bar open" : "Bar closed") + lvl),
      right || h("span"));
  }
  async function startStatus() {
    drawStatus();
    try {
      if (navigator.getBattery) {
        const b = await navigator.getBattery();
        const upd = () => { batt = { level: b.level, charging: b.charging }; drawStatus(); };
        ["levelchange", "chargingchange"].forEach(ev => b.addEventListener(ev, upd));
        upd();
      } else if (window.fully && fully.getBatteryLevel) {
        const upd = () => { batt = { level: fully.getBatteryLevel() / 100, charging: !!(fully.isPlugged && fully.isPlugged()) }; drawStatus(); };
        upd(); setInterval(upd, 60000);
      }
    } catch (_) { /* no battery reading: the bar just leaves it out */ }
    // tick on the minute
    const tick = () => { drawStatus(); setTimeout(tick, 60000 - (Date.now() % 60000) + 50); };
    setTimeout(tick, 60000 - (Date.now() % 60000) + 50);
  }

  /* "Find the handheld" (Home Assistant opens this page with ?find): a full-screen flashing "Here I am" with
     a loud alarm until someone taps the screen, or for two minutes at most. */
  function findMe() {
    history.replaceState(null, "", location.pathname + location.search.replace(/[?&]find(=[^&]*)?/, "").replace(/^&/, "?") + location.hash);
    const audio = new Audio("static/find-me.mp3");
    audio.loop = true; audio.volume = 1;
    let beeper = null;
    audio.play().catch(() => {
      // if the page may not play the file, beep with the page's own sound instead
      try {
        const ac = new (window.AudioContext || window.webkitAudioContext)();
        const beep = () => { [0, 0.18, 0.36].forEach(t => { const o = ac.createOscillator(), g = ac.createGain();
          o.frequency.value = t === 0.18 ? 2900 : 2200; g.gain.value = 0.9; o.connect(g).connect(ac.destination);
          o.start(ac.currentTime + t); o.stop(ac.currentTime + t + 0.15); }); };
        beep(); beeper = setInterval(beep, 900);
      } catch (_) {}
    });
    const buzz = setInterval(() => { if (navigator.vibrate) navigator.vibrate([400, 200, 400]); }, 1200);
    const ov = h("div", { class: "hh-find" },
      h("div", { class: "hh-find-big" }, "Here I am!"),
      h("div", { class: "hh-find-sub" }, "Tap anywhere to stop the alarm"));
    const stop = () => { audio.pause(); audio.src = ""; clearInterval(beeper); clearInterval(buzz); clearTimeout(cap);
      if (navigator.vibrate) navigator.vibrate(0); ov.remove(); feedback(true, "Found", "Alarm stopped"); };
    ov.addEventListener("pointerdown", stop, { once: true });
    const cap = setTimeout(stop, 120000);
    root.append(ov);
  }

  function drawNav() {
    nav.innerHTML = "";
    const n = S.orders.length;
    [["orders", "Orders"], ["pour", "Pour"], ["scan", "Scan"], ["levels", "Levels"], ["bar", "Bar"]].forEach(([k, l]) => nav.append(
      h("button", { class: S.tab === k ? "on" : "", onclick: () => { if (k === "scan" && S.tab === "scan") S.scan = null; show(k); } },
        ic(k), l, k === "orders" && n ? h("span", { class: "hh-badge" }, String(n)) : null)));
  }
  async function show(tab) {
    S.tab = tab;
    root.classList.toggle("full", tab === "add");
    drawNav();
    const keep = main.scrollTop;
    const fresh = main.dataset.tab !== tab;
    main.dataset.tab = tab;
    const views = { orders: viewOrders, pour: viewPour, scan: viewScan, levels: viewLevels, bar: viewBar, add: viewAdd };
    const content = await views[tab]().catch(e => [h("div", { class: "hh-empty" }, h("b", {}, "Something went wrong"), e.message)]);
    if (S.tab !== tab) return;
    main.innerHTML = "";
    main.append(...[].concat(content).flat(Infinity).filter(Boolean));
    main.scrollTop = fresh ? 0 : keep;
  }
  const head = (t, right, sub) => [h("div", { class: "hh-title" }, h("h1", {}, t), right || null), sub ? h("div", { class: "hh-sub" }, sub) : null];
  function barPill() {
    return h("span", { class: "hh-pill " + (S.barOpen ? "green" : "grey") }, h("span", { class: "hh-dot" }), S.barOpen ? "Bar open" : "Bar closed");
  }

  /* ---------------------------------------------------------------- scanning */

  async function handleScan(code) {
    if (S.tab === "add") return wizScan(code);
    if (S.tab === "orders") return serveScan(code);
    if (S.tab === "pour") return pourIt({ code });
    if (S.tab !== "scan") S.tab = "scan";
    if (!S.flow && !S.scan) { startFlow("enquire"); return flowScan(code); }
    if (S.flow) return flowScan(code);
    return scanLookup(code);
  }

  async function serveScan(code) {
    let r;
    try { r = await api("api/orders/scan", { method: "POST", body: { code } }); }
    catch (e) { feedback(false, e.message); return; }
    if (r.served) {
      const what = tapWord(r.serve) + r.title;
      feedback(true, `${what} for ${r.guest}`, r.order.status === "ready" ? "Order ready to take over" : "Marked made");
      await refreshOrders(false); show("orders");
      return;
    }
    if (r.reason === "not_ordered") {
      feedback(false, "Not in any order", r.title, r.kind === "item" ? ["Open", () => { S.tab = "scan"; scanLookup(code); }] : null);
    } else if (r.reason === "shelf") {
      feedback(false, "That's a shelf label", "Use the Scan tab to put stock away");
    } else {
      feedback(false, "Unknown barcode", code, ["Add it", () => startWizard(code)]);
    }
  }

  async function scanLookup(code) {
    let r;
    try { r = await api("api/scan?code=" + encodeURIComponent(code)); } catch (e) { feedback(false, e.message); return; }
    if (r.type === "shelf") {
      feedback(true, r.where, "What's on this shelf");
      S.scan = { type: "shelf", r };
    } else if (r.type === "wine") {
      feedback(true, title(r.wine));
      S.scan = { type: "wine", w: r.wine };
    } else if (r.type === "tap") {
      feedback(true, r.tap.name, "Opening the Bar tab");
      show("bar"); return;
    } else {
      feedback(false, "Not in stock yet", code, ["Add it", () => startWizard(code)]);
      S.scan = null;
    }
    show("scan");
  }

  /* ---------------------------------------------------------------- Orders */

  async function refreshOrders(notify) {
    let data, st;
    try { [data, st] = await Promise.all([api("api/orders"), api("api/settings")]); } catch (_) { return; }
    S.barOpen = st.bar_open;
    S.level = st.guest_level;
    drawStatus();
    const ids = new Set(data.orders.map(o => o.id));
    if (S.seen && notify) {
      const fresh = data.orders.filter(o => !S.seen.has(o.id));
      if (fresh.length) {
        chime();
        if (S.tab !== "orders") feedback(true, `New order from ${fresh[0].guest || "a guest"}`, null, ["Show", () => show("orders")]);
      }
    }
    S.seen = new Set([...(S.seen || []), ...ids]);
    S.orders = data.orders;
    if (nav) drawNav();
  }

  // Orders has three views: the queue to make, the guests here tonight, and tonight's session so far.
  function ordersSeg() {
    const seg = h("div", { class: "hh-segc" });
    [["queue", "Queue"], ["guests", "Guests"], ["tonight", "Tonight"]].forEach(([k, l]) => seg.append(
      h("button", { class: S.ov === k ? "on" : "", onclick: () => { S.ov = k; show("orders"); } }, l,
        k === "queue" && S.orders.length ? h("span", { class: "n" }, String(S.orders.length)) : null)));
    return seg;
  }
  async function viewOrders() {
    if (S.ov === "guests") return viewGuests();
    if (S.ov === "tonight") return viewTonight();
    const orders = S.orders;
    const drinks = orders.reduce((a, o) => a + o.lines.filter(l => !l.made).reduce((b, l) => b + (l.qty || 1), 0), 0);
    const out = head("Orders", null, orders.length ? `${orders.length} order${orders.length > 1 ? "s" : ""} · ${drinks} drink${drinks === 1 ? "" : "s"} to make` : null);
    out.push(ordersSeg());
    if (!orders.length) {
      out.push(h("div", { class: "hh-empty" }, ic("orders", 44, "rgba(235,235,245,0.3)", 1.6), h("b", {}, "No orders"),
        S.barOpen ? "New orders from the iPad and guests' phones arrive here with a chime." : "The bar is closed. Open it on the Bar tab."));
      return out;
    }
    out.push(h("div", { class: "hh-sec" }, "Next up"), orderCard(orders[0], true));
    if (orders.length > 1) out.push(h("div", { class: "hh-sec" }, "Also waiting"), orders.slice(1).map(o => orderCard(o, false)));
    out.push(h("div", { class: "hh-note", style: "margin-top:6px" }, "Scan a bottle or the PerfectDraft label to serve it."));
    return out;
  }

  const clock = t => new Date(t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const since = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? "just now" : m < 60 ? `${m} min` : m < 60 * 36 ? `${Math.floor(m / 60)} h ${m % 60 ? (m % 60) + " min" : ""}`.trim() : `${Math.round(m / 1440)} days`; };

  async function viewGuests() {
    const G = await api("api/guests");
    const out = head("Orders", null, `${G.online} here on the Wi-Fi now · ${G.drinks} drink${G.drinks === 1 ? "" : "s"} ${G.session.open ? "this session" : "today"}`);
    out.push(ordersSeg());
    if (!G.guests.length) {
      out.push(h("div", { class: "hh-empty" }, ic("phone", 44, "rgba(235,235,245,0.3)", 1.6), h("b", {}, "No guests yet"),
        "Guests show up here when they open the menu on their phone, or have a drink from the iPad or the handheld."));
      return out;
    }
    G.guests.forEach(g => {
      const openList = S.gOpen.has(g.key);
      const lines = g.lines.slice().reverse();
      const shown = openList ? lines : lines.slice(0, 3);
      const status = g.online === true ? h("span", { class: "hh-pill green" }, h("span", { class: "hh-dot" }), "Here now")
        : g.kind === "phone" ? h("span", { class: "hh-pill grey" }, "Seen " + ago(g.last_seen)) : null;
      out.push(h("div", { class: "hh-card pad" },
        h("div", { class: "hh-who" },
          h("span", { class: "hh-avatar" }, g.kind === "phone" && !g.named ? ic("phone", 18, "#0a84ff") : g.name[0].toUpperCase()),
          h("div", { style: "flex:1;min-width:0" }, h("div", { style: "font-size:19px;font-weight:700" }, g.named ? g.name : "Someone (no name yet)"),
            h("div", { class: "hh-s" }, [g.kind === "phone" ? g.device + " on Stagger Inn" : "At the bar · " + g.device, g.waiting ? `${g.waiting} waiting` : ""].filter(Boolean).join(" · "))),
          status),
        h("div", { class: "row between", style: "margin-top:2px" },
          h("span", { class: "hh-big", style: "font-size:24px;margin:0" }, `${g.drinks} drink${g.drinks === 1 ? "" : "s"}`),
          g.since ? h("span", { class: "hh-s" }, "Since " + clock(g.since)) : null),
        shown.length ? h("div", { class: "hh-list" }, shown.map(l => h("div", { class: "hh-li" },
          h("span", { class: "t" }, `${l.qty > 1 ? l.qty + " × " : ""}${l.name}`),
          h("span", { class: "hh-s" }, `${l.serve} · ${l.via} · ${clock(l.at)}`)))) : h("div", { class: "hh-s" }, "Nothing ordered yet."),
        lines.length > 3 ? h("button", { class: "hh-btn small", style: "align-self:flex-start;background:none;color:#409cff;padding:0", onclick: () => {
          openList ? S.gOpen.delete(g.key) : S.gOpen.add(g.key); show("orders"); } }, openList ? "Show less" : `Show all ${lines.length}`) : null));
    });
    out.push(h("div", { class: "hh-note" }, "Phones show here while the Guest Door app is open. Drinks poured on the handheld say Handheld."));
    return out;
  }

  async function viewTonight() {
    const data = await api("api/sessions");
    const out = head("Orders");
    out.push(ordersSeg());
    if (data.current) out.push(journalView(data.current));
    else out.push(h("div", { class: "hh-card pad" }, h("div", { style: "font-size:17px;font-weight:600" }, "The bar's closed"),
      h("div", { class: "hh-s" }, "Opening the bar starts a new session. Closing it writes the journal below.")));
    const past = data.sessions.filter(s => s.closed_at);
    if (past.length) {
      out.push(h("div", { class: "hh-sec" }, "Past sessions"), h("div", { class: "hh-card" }, past.map(s => h("button", { class: "hh-row", onclick: async () => {
        const j = await api("api/sessions/" + s.id); sheet(sessionName(j.session), journalView(j, true));
      } },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, sessionName(s)),
          h("div", { class: "hh-s" }, `${s.totals.drinks} drinks · ${s.totals.guests} guests` + (s.reorder ? ` · ${s.reorder} to buy` : ""))),
        ic("chev", 16, "rgba(235,235,245,0.4)", 2.4)))));
    }
    return out;
  }
  function sessionName(s) {
    const d = new Date(s.opened_at * 1000);
    const day = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "short" });
    return `${day}, ${clock(s.opened_at)}` + (s.closed_at ? `–${clock(s.closed_at)}` : " onwards");
  }
  // One session: totals, what was drunk, who drank it, bottles opened and finished, and what to buy.
  function journalView(j, inSheet) {
    const t = j.totals;
    const box = h("div", { style: "display:flex;flex-direction:column;gap:10px" });
    box.append(h("div", { class: "hh-card pad" },
      h("div", { class: "hh-s" }, j.session.open ? `Open since ${clock(j.session.opened_at)} · ${since(j.session.opened_at)}` : sessionName(j.session)),
      h("div", { class: "hh-stats" },
        h("div", {}, h("b", {}, String(t.drinks)), "drinks"), h("div", {}, h("b", {}, String(t.guests)), "guests"),
        h("div", {}, h("b", {}, String(t.orders)), "orders"), h("div", {}, h("b", {}, String(t.handheld)), "poured"))));
    if (j.reorder.length) box.append(h("div", { class: "hh-sec" }, j.session.open ? "To buy (so far)" : "Reorder list"),
      h("div", { class: "hh-card" }, j.reorder.map(b => h("div", { class: "hh-row" },
        h("span", { style: "width:34px;height:34px;border-radius:10px;background:rgba(255,69,58,0.18);display:flex;align-items:center;justify-content:center;flex:none" }, ic("bag", 18, "#ff453a", 2.2)),
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, (b.qty ? b.qty + " × " : "") + b.title), h("div", { class: "hh-s" }, b.why))))));
    if (j.drinks.length) box.append(h("div", { class: "hh-sec" }, "What was drunk"),
      h("div", { class: "hh-card" }, j.drinks.map(d => h("div", { class: "hh-row" },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, d.name), h("div", { class: "hh-s" }, d.serve)),
        h("span", { class: "hh-n" }, String(d.qty))))));
    if (j.guests.length) box.append(h("div", { class: "hh-sec" }, "Who had what"),
      h("div", { class: "hh-card" }, j.guests.map(g => h("div", { class: "hh-row" },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, g.name), h("div", { class: "hh-s" }, summarise(g.lines) + " · " + g.via.join(", "))),
        h("span", { class: "hh-n" }, String(g.drinks))))));
    const bottles = [...j.finished.map(b => [b, "finished"]), ...j.opened.map(b => [b, "opened"])];
    if (bottles.length) box.append(h("div", { class: "hh-sec" }, "Bottles"),
      h("div", { class: "hh-card" }, bottles.map(([b, what]) => h("div", { class: "hh-row" },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, b.title), h("div", { class: "hh-s" }, `${b.qty} ${what}`))))));
    if (!t.drinks) box.append(h("div", { class: "hh-note" }, "Nothing poured yet."));
    // Nothing in the summary may shrink: squeezed into the sheet's height, the cards were cut off and there
    // was nothing left to scroll. The sheet itself scrolls instead.
    [...box.children].forEach(c => { c.style.flexShrink = "0"; });
    return box;
  }
  function summarise(lines) {
    const m = new Map();
    lines.forEach(l => m.set(l.name, (m.get(l.name) || 0) + l.qty));
    return [...m].map(([n, q]) => (q > 1 ? q + " × " : "") + n).join(", ");
  }

  function statusPill(s) {
    return { new: h("span", { class: "hh-pill orange" }, "New"), making: h("span", { class: "hh-pill blue" }, "Making"),
      ready: h("span", { class: "hh-pill green" }, "Made") }[s] || h("span", { class: "hh-pill grey" }, s);
  }
  function ago(t) { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? "just now" : m < 60 ? `${m} min ago` : `${Math.round(m / 60)} h ago`; }

  function orderCard(o, next) {
    const who = (o.guest || "Guest").trim();
    const card = h("div", { class: "hh-card pad" + (next ? " next" : "") },
      h("div", { class: "hh-who" },
        h("span", { class: "hh-avatar" }, o.phone ? ic("phone", 18, "#0a84ff") : who[0].toUpperCase()),
        h("div", { style: "flex:1;min-width:0" }, h("div", { style: "font-size:20px;font-weight:700" }, who),
          h("div", { class: "hh-s" }, `${o.via ? o.via + " · " : ""}#${o.id} · ${ago(o.created_at)}`)),
        statusPill(o.status)),
      o.note ? h("div", { class: "hh-s" }, "Note: " + o.note) : null,
      o.lines.map(l => lineRow(o, l)));
    const foot = h("div", { class: "row", style: "justify-content:space-between;margin-top:2px" },
      h("button", { class: "hh-btn small", style: "background:none;color:#ff6961;padding:0 4px", onclick: async () => {
        if (!(await ask(`Cancel ${who}'s order?`, "Cancel order", true))) return;
        await api(`api/orders/${o.id}/status`, { method: "POST", body: { status: "cancelled" } }); await refreshOrders(false); show("orders");
      } }, "Cancel order"),
      o.status === "ready"
        ? h("button", { class: "hh-btn good", onclick: async () => {
            await api(`api/orders/${o.id}/status`, { method: "POST", body: { status: "done" } });
            feedback(true, `${who}'s order served`); await refreshOrders(false); show("orders");
          } }, ic("check", 18, "currentColor", 3), "Served")
        : null);
    card.append(foot);
    return card;
  }

  function serveText(l) {
    if (l.kind === "tap") return l.serve === "glass" ? "Glass · Ninja SLUSHi" : (l.serve === "half" ? "Half pint" : "Pint") + " · PerfectDraft";
    if (l.kind === "cocktail") return l.recipe ? `${l.recipe.glass ? l.recipe.glass + " glass" : "Cocktail"} · tap for the recipe` : "Cocktail";
    const s = l.serve ? l.serve.replace(/ · /g, ", ") : (l.category === "wine" ? "Bottle" : "");
    return [s ? s[0].toUpperCase() + s.slice(1) : "", l.mixer ? "with " + l.mixer : ""].filter(Boolean).join(" ");
  }

  function lineRow(o, l) {
    const scannable = !l.made && (l.kind === "tap" || l.kind === "item");
    const open = S.open.has(l.id) && l.recipe && !l.made;
    const made = async () => {
      try {
        const r = await api(`api/orders/${o.id}/lines/${l.id}/made`, { method: "POST" });
        feedback(true, `${l.name} for ${o.guest || "Guest"}`, r.status === "ready" ? "Order ready to take over" : "Marked made");
        await refreshOrders(false); show("orders");
      } catch (e) { feedback(false, e.message); }
    };
    return h("div", { class: "hh-line" + (l.made ? " made" : "") },
      h("div", { class: "hh-line-top" },
        h("button", { class: "hh-line-name", onclick: () => { if (!l.recipe) return; S.open.has(l.id) ? S.open.delete(l.id) : S.open.add(l.id); show("orders"); } },
          h("b", {}, `${l.qty > 1 ? l.qty + " × " : ""}${l.name}`),
          h("div", { class: "hh-s" }, serveText(l)),
          l.where && !l.made && l.kind === "item" ? h("div", { class: "hh-where" }, ic("pin", 12, "#ff9f0a", 2.4), l.where) : null,
          scannable ? h("div", { class: "hh-scanhint" }, ic("scan", 14, "#409cff", 2.2), l.kind === "tap" ? (l.serve === "glass" ? "Scan the slushy machine's label" : "Scan the PerfectDraft label") : "Scan the bottle") : null),
        l.made ? h("button", { class: "hh-made done", disabled: true }, "Made ✓")
          : h("button", { class: "hh-made" + (scannable ? " alt" : ""), onclick: made }, "Made")),
      open ? recipeBox(l) : null);
  }

  function recipeBox(l) {
    const r = l.recipe, q = l.qty || 1;
    return h("div", { class: "hh-recipe" },
      h("div", { class: "row between hh-s" }, h("span", {}, q > 1 ? `Recipe for ${q}` : "Recipe"), h("span", {}, r.glass ? r.glass + " glass" : "")),
      r.ingredients.filter(i => !["water"].includes(String(i.type).toLowerCase())).map(i => h("div", { class: "hh-ing" },
        h("div", { style: "flex:1;min-width:0" },
          h("div", { class: "hh-t" }, i.type[0].toUpperCase() + i.type.slice(1)),
          i.bottle ? h("div", { class: "hh-s" }, i.bottle + (i.opened ? " · open bottle" : "")) : null,
          i.where ? h("div", { class: "hh-where" }, ic("pin", 12, "#ff9f0a", 2.4), i.where) : null),
        h("div", { class: "hh-ml" }, i.ml ? `${i.ml * q} ml` : (i.amount || "")))),
      r.method || r.garnish ? h("div", { class: "hh-method" }, [r.method ? r.method.replace(/\s(\d+)\.\s/g, "\n$1. ").trim() : "", r.garnish ? "Garnish: " + r.garnish : ""].filter(Boolean).join("\n")) : null);
  }

  /* ---------------------------------------------------------------- Pour (no order: friends, or a beer for me) */

  async function viewPour() {
    const rec = await api("api/pour/recent").catch(() => ({ poured: [], names: [] }));
    const names = ["Me", "Friends", ...rec.names.filter(n => !["Me", "Friends", "Bar"].includes(n))].slice(0, 6);
    if (!names.includes(S.who)) names.push(S.who);
    const out = head("Pour", null, "Take a drink off stock without an order.");
    out.push(h("div", { class: "hh-sec" }, "Who's it for?"),
      h("div", { class: "hh-chips" }, names.map(n => h("button", { class: "hh-chip" + (S.who === n ? " on" : ""), onclick: () => { S.who = n; show("pour"); } }, n)),
        h("button", { class: "hh-chip", onclick: () => {
          const inp = h("input", { placeholder: "Their name", style: "width:100%;height:52px;border-radius:14px;border:none;background:#2c2c2e;color:#fff;font-size:18px;padding:0 14px;outline:none;box-sizing:border-box" });
          const sh = sheet("Who's it for?", inp, h("button", { class: "hh-btn primary big wide", onclick: () => { if (inp.value.trim()) { S.who = inp.value.trim(); sh.close(); show("pour"); } } }, "Done"));
          setTimeout(() => inp.focus(), 100);
        } }, "+ Name")));
    out.push(h("div", { class: "hh-ready", style: "padding:26px 20px 22px" },
      h("div", { class: "hh-ring", style: "width:110px;height:110px" }, h("span", { style: "width:86px;height:86px" }, ic("pour", 42, "#0a84ff", 1.8))),
      h("div", {}, h("div", { style: "font-size:21px;font-weight:700" }, `Scan what you're pouring`),
        h("div", { class: "hh-s", style: "font-size:15px;margin-top:6px;line-height:1.4" }, "A bottle, or the PerfectDraft label", h("br"), "for a pint or a half.")),
      h("div", { class: "hh-pill blue" }, "For " + S.who)));
    out.push(h("button", { class: "hh-btn wide", onclick: chooseSheet }, "Choose without scanning"));
    if (rec.poured.length) {
      out.push(h("div", { class: "hh-sec" }, "Poured tonight · tap one to take it back"), h("div", { class: "hh-card" }, rec.poured.map(p => h("button", { class: "hh-row", onclick: () => undoSheet(p) },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, `${p.qty > 1 ? p.qty + " × " : ""}${p.kind === "tap" ? tapWord(p.serve) : ""}${p.name}`),
          h("div", { class: "hh-s" }, [p.kind === "item" && p.serve ? p.serve[0].toUpperCase() + p.serve.slice(1) : "", "for " + p.guest].filter(Boolean).join(" · "))),
        h("span", { class: "hh-s" }, ago(p.created_at))))));
    }
    return out;
  }

  // PerfectDraft: a pint or a half. The slushy machine: a glass (nobody wants a pint of frozen daiquiri).
  function tapWord(serve) { return serve === "half" ? "Half of " : serve === "pint" ? "Pint of " : serve === "glass" ? "Glass of " : ""; }

  function undoSheet(p) {
    const what = `${p.qty > 1 ? p.qty + " × " : ""}${p.kind === "tap" ? tapWord(p.serve) : ""}${p.name}`;
    const sh = sheet("Take this back?",
      h("div", { class: "hh-t", style: "font-size:18px" }, what),
      h("div", { class: "hh-s", style: "margin:4px 0 16px" }, "For " + p.guest + " · " + ago(p.created_at) + ". It goes back on stock and off tonight's list."),
      h("button", { class: "hh-btn big wide", style: "background:#ff453a;color:#fff", onclick: async () => {
        sh.close();
        try { await api("api/pour/" + p.id + "/undo", { method: "POST" }); feedback(true, "Taken back", what); }
        catch (e) { feedback(false, e.message); }
        show("pour");
      } }, "Take it back"),
      h("button", { class: "hh-btn wide", style: "margin-top:10px", onclick: () => sh.close() }, "Keep it"));
  }

  async function pourIt(body) {
    let r;
    try { r = await api("api/pour", { method: "POST", body: Object.assign({ guest: S.who }, body) }); }
    catch (e) { feedback(false, e.message); return; }
    if (r.poured) {
      const what = tapWord(r.serve) + r.title;
      feedback(true, (r.qty > 1 ? r.qty + " × " : "") + what, "For " + r.guest + " · off stock");
      if (S.tab === "pour") show("pour");
      return;
    }
    if (r.reason === "choose") {
      const n = stepper(1, 1, 24);
      const sh = sheet(r.title, h("div", { class: "hh-s" }, "How's it served?"),
        h("div", { class: "hh-grid2" }, r.choices.map(([v, l]) => h("button", { class: "hh-btn primary big", onclick: () => {
          sh.close(); pourIt({ kind: r.kind, ref_id: r.ref_id, serve: v, qty: n.value() });
        } }, l))),
        h("div", { class: "row between" }, h("span", { class: "hh-t" }, "How many?"), n));
    } else if (r.reason === "none_left") feedback(false, "None left in stock", r.title);
    else if (r.reason === "shelf") feedback(false, "That's a shelf label");
    else feedback(false, "Unknown barcode", r.code, ["Add it", () => startWizard(r.code)]);
  }

  async function chooseSheet() {
    const [{ taps }, ck] = await Promise.all([api("api/taps"), api("api/cocktails")]);
    const list = h("div", { class: "hh-card" });
    const q = h("input", { placeholder: "Search what's in stock", style: "width:100%;height:46px;border-radius:12px;border:none;background:#2c2c2e;color:#fff;font-size:16px;padding:0 14px;outline:none;box-sizing:border-box" });
    const pick = body => { sh.close(); pourIt(body); };
    const fixed = [
      ...taps.filter(t => t.item).map(t => h("button", { class: "hh-row", onclick: () => pick({ kind: "tap", ref_id: t.id }) },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, title(t.item)), h("div", { class: "hh-s" }, t.name)))),
      ...ck.cocktails.filter(c => c.available).map(c => h("button", { class: "hh-row", onclick: () => pick({ kind: "cocktail", ref_id: c.id }) },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, c.name), h("div", { class: "hh-s" }, "Cocktail")))),
    ];
    let t;
    const load = async () => {
      const { wines } = await api("api/wines?stock=in&q=" + encodeURIComponent(q.value));
      list.innerHTML = "";
      if (!q.value.trim()) list.append(...fixed);
      wines.filter(w => w.category !== "keg").slice(0, 30).forEach(w => list.append(h("button", { class: "hh-row", onclick: () => pick({ kind: "item", ref_id: w.id }) },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, title(w)), h("div", { class: "hh-s" }, [K(w.category).label, w.style].filter(Boolean).join(" · "))), tomPill(w),
        h("span", { class: "hh-s" }, String(w.in_stock)))));
    };
    q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(load, 200); });
    const sh = sheet("Pour for " + S.who, q, list);
    load();
  }

  /* ---------------------------------------------------------------- Scan */

  /* Scan: three workflows, one scan at a time, never a keyboard.
     Add stock:  scan a location, OK; then each bottle scanned adds one there (a new barcode goes through the
                 label photo and a short "is this right?" OK). End, or scan the same location again, to finish.
     Move:       scan where it is, the bottle, where it's going; OK. Ready for the next bottle from there.
     Remove:     scan the location, the bottle; Confirm. Ready for the next bottle from there.
     Scanning something else while nothing has been chosen just shows what it is (a shelf's contents, an item). */
  const FLOWS = {
    add: { title: "Add stock", first: "Scan the location label", sub: "The shelf or fridge you're putting things on", done: "added", icon: "plus", cls: "add" },
    move: { title: "Move", first: "Scan where it is now", sub: "The location label it's on", done: "moved", icon: "move", cls: "move" },
    remove: { title: "Remove", first: "Scan the location label", sub: "Where you're taking it from", done: "removed", icon: "minus", cls: "remove" },
    enquire: { title: "Enquire", first: "Scan a location or an item", sub: "See what's there, or all about an item", icon: "search", cls: "enquire" },
    check: { title: "Stock check", icon: "tally", cls: "check" },
  };
  function startFlow(mode, opts) {
    S.flow = Object.assign({ mode, step: mode === "enquire" ? "scan" : "shelf", shelf: null, count: 0, recent: [], w: null, to: null, photo: false }, opts || {});
    S.scan = null; S.menu = null; show("scan");
  }
  function endFlow() {
    const F = S.flow; S.flow = null;
    if (F && F.count && FLOWS[F.mode].done) feedback(true, `Finished: ${F.count} ${FLOWS[F.mode].done}`, F.shelf && F.shelf.where);
    show("scan");
  }
  const onShelf = (w, shelfId) => ((w.locations || []).find(l => l.shelf_id === shelfId) || {}).n || 0;
  const shelfOf = r => ({ id: r.shelf.id, where: r.where, kind: r.shelf.kind, n: (r.wines || []).reduce((a, w) => a + (w.n || 0), 0) });

  async function flowScan(code) {
    const F = S.flow;
    if (F.mode === "check") return checkScan(code);
    let r;
    try { r = await api("api/scan?code=" + encodeURIComponent(code)); } catch (e) { feedback(false, e.message); return; }
    if (F.mode === "enquire") return enquireShow(r, code);
    if (F.step === "confirm-shelf" || F.step === "confirm") { feedback(false, "Tap OK or Cancel first"); return; }
    if (r.type === "tap") { feedback(false, "That's the " + r.tap.name + " label", "Scan a location or an item"); return; }
    const shelf = r.type === "shelf" ? shelfOf(r) : null;
    if (F.mode === "add") {
      if (F.step === "shelf") {
        if (!shelf) { feedback(false, "Scan a location label first", "Then the items"); return; }
        F.pending = shelf; F.step = "confirm-shelf"; feedback(true, shelf.where); show("scan"); return;
      }
      if (shelf) {                                   // a location while loading
        if (shelf.id === F.shelf.id) { endFlow(); return; }
        const ok = await ask(`Switch to ${shelf.where}? You've added ${F.count} to ${F.shelf.where}.`, "Switch location");
        if (ok) { F.shelf = shelf; F.count = 0; F.recent = []; feedback(true, "Now adding to " + shelf.where); show("scan"); }
        return;
      }
      if (r.type === "wine") return flowAdd(r.wine);
      startWizard(code, true);                       // a new barcode: identify it, then it's added here
      return;
    }
    // Move and Remove
    if (F.step === "shelf") {
      if (!shelf) { feedback(false, "Scan a location label first", F.mode === "move" ? "Where it is now" : "Where you're taking it from"); return; }
      F.shelf = shelf; F.step = "bottle"; feedback(true, shelf.where); show("scan"); return;
    }
    if (F.step === "bottle") {
      if (shelf) {
        if (shelf.id !== F.shelf.id) { F.shelf = shelf; feedback(true, (F.mode === "move" ? "Now moving from " : "Now taking from ") + shelf.where); show("scan"); }
        else feedback(false, F.photo ? "Take a photo of the item now" : "Scan the item now");
        return;
      }
      if (r.type !== "wine") { feedback(false, "That's not in stock", code); return; }
      return flowPickBottle(r.wine);
    }
    if (F.step === "to") {
      if (!shelf) { feedback(false, "Scan the new location's label", "Where it's going"); return; }
      if (shelf.id === F.shelf.id) { feedback(false, "That's where it is now", "Scan where it's going"); return; }
      F.to = shelf; F.step = "confirm"; feedback(true, shelf.where); show("scan"); return;
    }
  }

  async function flowAdd(w) {
    const F = S.flow;
    if (F.mode === "check") return checkAdopt(w);      // a stock check only counts; nothing is added yet
    try {
      const out = await api("api/bottles", { method: "POST", body: { wine_id: w.id, shelf_id: F.shelf.id, count: 1 } });
      F.count++; F.recent.unshift({ id: out.id, title: title(out), shelf: F.shelf.id });
      F.recent = F.recent.slice(0, 5);
      feedback(true, "+1 " + title(out), `${F.count} added to ${F.shelf.where}`);
    } catch (e) { feedback(false, e.message); }
    if (S.tab === "scan") show("scan");
  }
  async function flowUndo() {
    const F = S.flow, last = F && F.recent[0];
    if (!last) return;
    try {
      await api("api/bottles/remove", { method: "POST", body: { wine_id: last.id, shelf_id: last.shelf, count: 1, status: "removed", undo: true } });
      F.recent.shift(); F.count = Math.max(0, F.count - 1);
      feedback(true, "Undone", last.title);
    } catch (e) { feedback(false, e.message); }
    show("scan");
  }
  async function flowPickBottle(w) {
    const F = S.flow;
    if (!w.in_stock) { feedback(false, "None of these in stock", title(w)); return; }
    if (!onShelf(w, F.shelf.id)) {
      const here = (w.locations || []).filter(l => l.n > 0);
      const where = here.map(l => `${l.depot} · ${l.shelf}`).join(", ") || (w.unplaced ? "not on a shelf" : "nowhere");
      feedback(false, "Not on " + F.shelf.where, "It's on " + where);
      if (here.length !== 1) return;
      const l = here[0];
      const ok = await ask(`${title(w)} isn't on ${F.shelf.where}. It's on ${l.depot} · ${l.shelf}. Use that instead?`, "Use " + l.shelf);
      if (!ok) return;
      F.shelf = { id: l.shelf_id, where: `${l.depot} · ${l.shelf}`, kind: l.kind };
    }
    F.w = w; F.step = F.mode === "move" ? "to" : "confirm";
    feedback(true, title(w));
    show("scan");
  }
  async function flowConfirm() {
    const F = S.flow;
    try {
      if (F.mode === "move") {
        await api("api/bottles/move", { method: "POST", body: { wine_id: F.w.id, from_shelf: F.shelf.id, to_shelf: F.to.id, count: 1 } });
        feedback(true, "Moved " + title(F.w), `${F.shelf.where} → ${F.to.where}`);
      } else {
        await api("api/bottles/remove", { method: "POST", body: { wine_id: F.w.id, shelf_id: F.shelf.id, count: 1, status: "consumed" } });
        feedback(true, "Removed " + title(F.w), F.shelf.where);
      }
      F.count++;
    } catch (e) { feedback(false, e.message); return; }
    F.w = null; F.to = null; F.step = "bottle";            // ready for the next one from the same place
    show("scan");
  }

  /* Enquire: a location shows what's on it and what's happened there; an item shows all about it. */
  async function enquireShow(r, code) {
    const F = S.flow;
    if (r.type === "shelf") {
      let hist = [];
      try { hist = (await api(`api/shelves/${r.shelf.id}/history?limit=25`)).events; } catch (_) {}
      F.result = { type: "shelf", r, hist }; feedback(true, r.where);
    } else if (r.type === "wine") {
      F.result = { type: "wine", w: r.wine }; feedback(true, title(r.wine));
    } else if (r.type === "tap") {
      F.result = { type: "tap", tap: r.tap }; feedback(true, r.tap.name);
    } else {
      F.result = { type: "unknown", code }; feedback(false, "Stock not found", code);
    }
    show("scan");
  }
  const KIND_TXT = {
    added: ["Added", "green", "plus"], moved_in: ["Moved in", "blue", "move"], moved_out: ["Moved out", "grey", "move"],
    finished: ["Finished", "orange", "check"], removed: ["Taken off", "red", "minus"],
  };
  function when(ts) {
    const d = new Date(ts * 1000), now = new Date();
    const t = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    const days = Math.round((new Date(now.toDateString()) - new Date(d.toDateString())) / 864e5);
    if (days === 0) return "Today " + t;
    if (days === 1) return "Yesterday " + t;
    if (days < 7) return d.toLocaleDateString("en-GB", { weekday: "short" }) + " " + t;
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  }
  function historyList(events) {
    if (!events.length) return h("div", { class: "hh-note" }, "Nothing has happened here yet.");
    return h("div", { class: "hh-card" }, events.map(e => {
      const [label, tone] = KIND_TXT[e.kind] || [e.kind, "grey"];
      const sub = [when(e.ts), e.check ? "Stock check" : null, e.other ? (e.kind === "moved_in" ? "from " : "to ") + e.other : null].filter(Boolean).join(" · ");
      return h("div", { class: "hh-row hh-hist" },
        h("span", { class: "hh-pill " + tone }, label),
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, (e.n > 1 ? e.n + " × " : "") + (e.producer || e.name ? title(e) : e.what)), h("div", { class: "hh-s" }, sub)));
    }));
  }

  /* Photograph the item instead of scanning it: Claude reads the label and you pick the match. */
  async function findByPhoto(onPick, onNone) {
    const f = await new Promise(res => {
      const inp = h("input", { type: "file", accept: "image/*", capture: "environment", style: "display:none" });
      inp.addEventListener("change", () => res(inp.files[0] || null));
      root.append(inp); inp.click(); setTimeout(() => inp.remove(), 60000);
    });
    if (!f) return;
    const wait = sheet(null, h("div", { style: "display:flex;flex-direction:column;align-items:center;gap:14px;padding:20px" }, h("div", { class: "hh-spin" }), h("div", {}, "Claude is reading the label…")));
    let r;
    try {
      const fd = new FormData(); fd.append("image", await shrink(f), "label.jpg"); fd.append("barcode_value", ""); fd.append("category", "");
      r = await api("api/label", { method: "POST", body: fd });
    } catch (e) { wait.close(); feedback(false, e.message); return; }
    wait.close();
    const fl = r.fields || {};
    const seen = new Map();
    for (const q of [fl.producer, fl.name, [fl.producer, fl.name].filter(Boolean).join(" ")].filter(Boolean)) {
      try { const res = await api("api/wines?q=" + encodeURIComponent(q)); (res.wines || res).forEach(w => seen.set(w.id, w)); } catch (_) {}
    }
    const vin = String(fl.vintage || "");
    const hits = [...seen.values()].sort((a, b) => (String(b.vintage) === vin) - (String(a.vintage) === vin)).slice(0, 8);
    const label = [fl.producer, fl.name, fl.vintage].filter(Boolean).join(" ") || "the label";
    const s = sheet("Is it one of these?",
      h("div", { class: "hh-s", style: "font-size:14px;margin-top:-4px" }, "Claude read: " + label),
      hits.length ? h("div", { class: "hh-card" }, hits.map(w => h("button", { class: "hh-row", onclick: async () => { s.close(); onPick(await api("api/wines/" + w.id)); } },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, title(w)), h("div", { class: "hh-s" }, `${w.in_stock} in stock`)), ic("chev", 18, "rgba(235,235,245,.3)", 2.4)))) : h("div", { class: "hh-note" }, "Nothing like it in stock."),
      onNone ? h("button", { class: "hh-btn big wide", onclick: () => { s.close(); onNone(r); } }, "None of these: it's new") : null,
      h("button", { class: "hh-btn big wide", onclick: () => s.close() }, "Cancel"));
  }

  /* Scan home: four jobs, plus the same three by photo for items with no barcode.
     Scanning here without choosing does an Enquire. */
  function flowButton(mode, sub, photo) {
    const fl = FLOWS[mode];
    return h("button", { class: "hh-flowbtn " + fl.cls, onclick: () => startFlow(mode, { photo: !!photo }) },
      h("span", { class: "ic" }, ic(fl.icon, 28, "currentColor", 2.4)),
      h("span", { class: "tx" }, h("b", {}, fl.title), h("small", {}, sub)),
      ic("chev", 18, "rgba(235,235,245,.3)", 2.4));
  }
  async function viewScan() {
    if (S.flow) return flowView(S.flow);
    if (S.scan) {       // something opened from elsewhere (an order, a level, the wizard's "done")
      const out = head("Scan", h("button", { class: "hh-btn small", onclick: () => { S.scan = null; show("scan"); } }, "Done"));
      return out.concat(S.scan.type === "shelf" ? shelfView(S.scan.r) : itemView(S.scan.w));
    }
    if (S.menu === "photo") return [
      h("div", { class: "hh-top" }, h("button", { class: "hh-back", onclick: () => { S.menu = null; show("scan"); } }, ic("back", 20, "currentColor", 2.6), "Scan")),
      h("div", { class: "hh-title" }, h("h1", {}, "No item barcode")),
      h("div", { class: "hh-sub" }, "You scan the location label, then take a photo of the item instead of scanning it."),
      h("div", { class: "hh-flows" },
        flowButton("add", "Photo of each item you put away", true),
        flowButton("move", "From one place to another", true),
        flowButton("remove", "Take items out of stock", true)),
    ];
    const open = await api("api/stockcheck").then(r => r.open).catch(() => null);
    return head("Scan", null, "Choose what you're doing").concat([
      h("div", { class: "hh-flows home" },
        open ? resumeCard(open) : null,
        flowButton("add", "Put items away"),
        flowButton("move", "From one place to another"),
        flowButton("remove", "Take items out of stock"),
        flowButton("enquire", "A location, or an item"),
        open ? null : flowButton("check", "Count a shelf or a whole depot")),
      h("button", { class: "hh-flowbtn photo home", onclick: () => { S.menu = "photo"; show("scan"); } },
        h("span", { class: "ic" }, ic("camera", 26, "currentColor", 2.2)),
        h("span", { class: "tx" }, h("b", {}, "No item barcode"), h("small", {}, "Add, move or remove using a photo")),
        ic("chev", 18, "rgba(235,235,245,.3)", 2.4)),
    ]);
  }

  // Every flow screen: the job at the top, the next step in large text, and its buttons at the bottom.
  function flowView(F) {
    const fl = FLOWS[F.mode];
    if (F.mode === "check") return checkView(F);
    const top = h("div", { class: "hh-flowhead" },
      h("span", { class: "ic " + fl.cls }, ic(F.photo && F.mode !== "enquire" ? "camera" : fl.icon, 18, "currentColor", 2.6)),
      h("b", {}, fl.title + (F.photo ? " by photo" : "")));
    const prompt = (t, sub, icon) => h("div", { class: "hh-ready" }, h("div", { class: "hh-ring" }, h("span", {}, ic(icon || "scan", 48, "#0a84ff", 1.8))),
      h("div", {}, h("div", { class: "hh-big" }, t), sub ? h("div", { class: "hh-s hh-bigsub" }, sub) : null));
    const ctx = (label, where) => h("div", { class: "hh-context" }, ic("pin", 16, "#409cff", 2.4), h("span", { class: "grow" }, label + " ", h("b", {}, where)));
    const bar = (...btns) => h("div", { class: "hh-cta" }, ...btns.filter(Boolean));
    const big = (text, cls, fn, icon) => h("button", { class: "hh-btn big wide " + (cls || ""), onclick: fn }, icon ? ic(icon, 20, "currentColor", 2.4) : null, text);
    const finish = big(F.mode === "enquire" ? "Finish" : F.count ? `Finish · ${F.count} ${fl.done}` : "Finish", "good", () => endFlow(), "check");
    const count = (n, one, many) => n ? h("div", { class: "hh-count" }, h("b", {}, String(n)), h("span", {}, n === 1 ? one : many)) : null;
    const photoBtn = (pick, none) => big("Take a photo of the item", "primary", () => findByPhoto(pick, none), "camera");
    const photoLink = (pick, none) => h("button", { class: "hh-btn small tinted wide", onclick: () => findByPhoto(pick, none) }, ic("camera", 18, "currentColor", 2.2), "Won't scan? Find it by photo");

    if (F.mode === "enquire") return [top].concat(enquireView(F), [bar(finish)]);

    if (F.step === "shelf") return [top, prompt(fl.first, F.pendingCode ? "Where the new item is going. Then you'll photograph its label." : fl.sub), bar(big("Cancel", "", () => endFlow()))];

    if (F.mode === "add") {
      if (F.step === "confirm-shelf") {
        const p = F.pending;
        return [top, h("div", { class: "hh-card pad hh-confirm" },
            h("div", { class: "hh-s" }, "Put items on"),
            h("div", { class: "hh-big" }, p.where),
            h("div", { class: "hh-s" }, `${p.kind === "fridge" ? "Fridge" : "Dry storage"} · ${p.n} there now`)),
          bar(big("OK", "primary", () => {
              F.shelf = F.pending; F.pending = null; F.step = "bottles"; show("scan");
              if (F.pendingCode) { const c = F.pendingCode; F.pendingCode = null; startWizard(c, true); }
            }),
            big("Cancel", "", () => { F.pending = null; F.step = "shelf"; show("scan"); }))];
      }
      const p = F.photo
        ? prompt("Photograph the next item", "Each one adds one here.", "camera")
        : prompt("Scan the next item", "Each scan adds one. Scan this location again to finish.");
      p.classList.add("compact");
      return [top, ctx("Adding to", F.shelf.where),
        count(F.count, "added here", "added here") || h("div", { class: "hh-count" }, h("b", {}, "0"), h("span", {}, "added so far")),
        p,
        F.recent.length ? h("div", { class: "hh-card" }, F.recent.map((x, i) => h("div", { class: "hh-row" + (i ? " dim" : "") }, h("span", { class: "grow hh-t" }, x.title), h("span", { class: "hh-n" }, "+1")))) : null,
        F.photo ? null : photoLink(w => flowAdd(w), r => startWizardFromLabel(r)),
        F.photo ? null : h("button", { class: "hh-btn small tinted wide", onclick: () => startWizard("", true) }, ic("plus", 18, "currentColor", 2.4), "New item with no barcode"),
        bar(F.photo ? photoBtn(w => flowAdd(w), r => startWizardFromLabel(r)) : null,
          h("div", { class: "hh-grid2" },
            h("button", { class: "hh-btn big", disabled: !F.recent.length, onclick: flowUndo }, "Undo last"),
            h("button", { class: "hh-btn big good", onclick: () => endFlow() }, ic("check", 20, "currentColor", 2.4), "Finish")))];
    }

    // Move and Remove
    const verb = F.mode === "move" ? "Moving from" : "Removing from";
    if (F.step === "bottle") return [top, ctx(verb, F.shelf.where),
      count(F.count, F.mode === "move" ? "moved" : "removed", F.mode === "move" ? "moved" : "removed"),
      F.photo ? prompt("Photograph the item", F.mode === "move" ? "The one you're moving" : "The one you're taking out", "camera")
              : prompt("Scan the item", F.mode === "move" ? "The one you're moving" : "The one you're taking out"),
      F.photo ? null : photoLink(w => flowPickBottle(w)),
      bar(F.photo ? photoBtn(w => flowPickBottle(w)) : null, finish)];
    if (F.step === "to") return [top, ctx(verb, F.shelf.where),
      h("div", { class: "hh-card pad" }, h("div", { class: "hh-s" }, "Item"), h("div", { class: "hh-t", style: "font-size:18px" }, title(F.w))),
      prompt("Scan where it's going", "The new location's label"),
      bar(big("Cancel", "", () => { F.w = null; F.step = "bottle"; show("scan"); }))];
    if (F.step === "confirm") {
      const rowsEl = F.mode === "move"
        ? [h("div", { class: "hh-ft" }, h("span", {}, "From"), h("b", {}, F.shelf.where)), h("div", { class: "hh-ft" }, h("span", {}, "To"), h("b", {}, F.to.where))]
        : [h("div", { class: "hh-ft" }, h("span", {}, "From"), h("b", {}, F.shelf.where)), h("div", { class: "hh-ft" }, h("span", {}, "Left there after"), h("b", {}, String(Math.max(0, onShelf(F.w, F.shelf.id) - 1))))];
      return [top, h("div", { class: "hh-card pad hh-confirm" },
          h("div", { class: "hh-s" }, F.mode === "move" ? "Move one" : "Remove one"),
          h("div", { class: "hh-big" }, title(F.w)), ...rowsEl),
        bar(big(F.mode === "remove" ? "Confirm removal" : "OK", F.mode === "remove" ? "danger" : "primary", flowConfirm),
          big("Cancel", "", () => { F.w = null; F.to = null; F.step = "bottle"; show("scan"); }))];
    }
    return [top];
  }

  /* ---------------------------------------------------------------- Stock check
     Count a shelf, or a whole depot shelf by shelf: scan every bottle, then settle what doesn't match.
     The server keeps the count as it goes (api/stockcheck), so leaving, a flat battery or a restart loses
     nothing. Stock changes only when the review is applied, and that can be undone.
     F.step: shelf (scan a label) | scope (this shelf or the depot) | count | depot | review | result */
  let checkChain = Promise.resolve();
  function checkScan(code) {          // one scan at a time, in order, however fast they come
    return checkChain = checkChain.then(() => checkScanNow(code)).catch(e => feedback(false, e.message));
  }
  const many = (n, one, more) => `${n} ${n === 1 ? one : more || one + "s"}`;
  const fullTitle = x => x.title + (x.vintage ? " " + x.vintage : "");

  function checkTake(c) {             // the server's picture of the check decides which screen this is
    const F = S.flow;
    F.c = c; F.list = F.list && !!c.current;
    F.shelf = c.current ? { id: c.current.id, where: c.current.where } : null;
    F.step = c.status !== "open" ? "result" : c.current ? "count" : c.scope === "depot" ? "depot" : "review";
  }
  async function checkCall(path, body, quiet) {
    const F = S.flow;
    try { checkTake(await api(`api/stockcheck/${F.c.id}/${path}`, { method: "POST", body: body || {} })); }
    catch (e) { feedback(false, e.message); return false; }
    if (!quiet) await checkShow();
    return true;
  }
  async function checkShow() {
    const F = S.flow;
    if (F && F.step === "review") {
      try { F.rv = await api(`api/stockcheck/${F.c.id}/review`); } catch (e) { feedback(false, e.message); }
    }
    return show("scan");
  }
  async function checkResume(id) {
    startFlow("check"); checkTake(await api("api/stockcheck/" + id)); return checkShow();
  }
  function resumeCard(c) {
    const sub = c.scope === "depot" ? `${c.where} · ${c.done} of ${many(c.shelves.length, "shelf", "shelves")} done`
      : c.current ? `${c.where} · ${c.current.left} left` : `${c.where} · ready to review`;
    return h("button", { class: "hh-flowbtn check hh-resume", onclick: () => checkResume(c.id) },
      h("span", { class: "ic" }, ic("tally", 28, "currentColor", 2.2)),
      h("span", { class: "tx" }, h("b", {}, "Resume stock check"), h("small", {}, sub)),
      ic("chev", 18, "rgba(235,235,245,.3)", 2.4));
  }

  async function checkScanNow(code) {
    const F = S.flow;
    if (!F || F.mode !== "check") return;
    if (F.asking) { feedback(false, "Answer the question first"); return; }
    if (F.step === "result") { feedback(false, "This check is finished", "Tap Done first"); return; }
    if (F.step === "review") { feedback(false, "You're reviewing", F.c.scope === "depot" ? "Tap Count more to carry on scanning" : "Tap Count again to start the shelf again"); return; }
    if (F.step === "shelf" || F.step === "scope") {
      const r = await api("api/scan?code=" + encodeURIComponent(code));
      if (r.type !== "shelf") { feedback(false, "Scan a shelf label first", "Then the bottles on it"); return; }
      const d = (await api("api/depots")).depots.find(x => x.id === r.shelf.depot_id);
      F.pick = { id: r.shelf.id, where: r.where, depot: r.shelf.depot, n: shelfOf(r).n, checked: r.checked_at,
        shelves: d ? d.shelves.length : 1, all: d ? d.shelves.reduce((a, s) => a + s.bottles, 0) : 0 };
      F.step = "scope"; feedback(true, r.where); return show("scan");
    }
    let r;
    try { r = await api(`api/stockcheck/${F.c.id}/scan`, { method: "POST", body: { code, shelf_id: F.shelf ? F.shelf.id : null } }); }
    catch (e) { feedback(false, F.step === "depot" ? "Scan a shelf label first" : e.message, F.step === "depot" ? "Then the bottles on it" : null); return; }
    const was = F.shelf;
    checkTake(r.state);
    await checkEvent(r, was);
  }
  async function checkEvent(r, was) {
    const F = S.flow, cur = F.c.current, last = cur && cur.last;
    if (r.event === "ok") feedback(true, r.title, cur.left ? `${cur.left} left` : "That's everything we expected");
    else if (r.event === "extra") feedback("warn", r.title, last && last.want ? `Counted: ${last.got}, expected ${last.want}` : "Counted. Not expected on this shelf");
    else if (r.event === "unknown") feedback("warn", "New barcode, counted", "Photograph it now, or in the review", ["Photo", () => checkIdentify(r.code, F.shelf)]);
    else if (r.event === "untracked") feedback(false, r.title, "Always available, so it isn't counted");
    else if (r.event === "tap") feedback(false, "That's the " + r.title + " label", "Scan a bottle or a shelf");
    else if (r.event === "outside") feedback(false, r.shelf.where, F.c.scope === "depot" ? "Not in " + F.c.depot.name : "You're checking " + F.c.where);
    else if (r.event === "done") checkSaid(was);
    else if (r.event === "empty") return checkDone();
    else if (r.event === "other" || r.event === "again") return checkNext(r.shelf, r.event === "again");
    return checkShow();
  }
  function checkSaid(was) {
    const F = S.flow, s = F.c.shelves.find(x => was && x.id === was.id);
    if (s) feedback(s.short || s.extra ? "warn" : true, s.name + " done", shortExtra(s));
  }
  const shortExtra = s => [s.short ? s.short + " short" : null, s.extra ? s.extra + " extra" : null].filter(Boolean).join(", ") || "All there";
  async function checkAsk(msg, yes) {
    const F = S.flow; F.asking = true;
    const ok = await ask(msg, yes); F.asking = false; return ok;
  }
  async function checkDone() {
    const F = S.flow, cur = F.c.current, was = F.shelf;
    const none = !cur.scanned && cur.want > 0;
    if (none && !(await checkAsk(`Nothing scanned on ${cur.where}. The records have ${many(cur.want, "bottle")} there. Is it really empty?`, "Yes, it's empty"))) return;
    if (await checkCall("done", { shelf_id: cur.id, empty: none }, true)) { checkSaid(was); return checkShow(); }
  }
  async function checkNext(sh, again) {
    const F = S.flow, cur = F.c.current;
    if (again && !(await checkAsk(`You've already counted ${sh.name}. Count it again from the start?`, "Count it again"))) return;
    if (cur) {
      if (!(await checkAsk(`Finish ${cur.name} and start ${sh.name}?${cur.left ? ` ${cur.name} still has ${cur.left} left to scan.` : ""}`, "Start " + sh.name))) return;
      if (!(await checkCall("done", { shelf_id: cur.id, empty: true }, true))) return;
    }
    if (await checkCall("shelf", { shelf_id: sh.id })) feedback(true, sh.where);
  }
  async function checkCount(wineId) {  // one more of something that has no barcode, or won't scan
    const F = S.flow;
    try {
      const r = await api(`api/stockcheck/${F.c.id}/scan`, { method: "POST", body: { wine_id: wineId, shelf_id: F.shelf.id } });
      checkTake(r.state); await checkEvent(r, F.shelf);
    } catch (e) { feedback(false, e.message); }
  }
  // A barcode we don't have: photograph the label. Once the item exists, its scans count by themselves.
  function checkIdentify(code, shelf) { S.flow.adopt = code; S.flow.shelf = shelf; startWizard(code, true); }
  async function checkAdopt(w) {
    const F = S.flow, byCode = F.adopt; F.adopt = null;
    if (!byCode) return checkCount(w.id);
    checkTake(await api("api/stockcheck/" + F.c.id));
    feedback(true, title(w), "Identified and counted");
    return checkShow();
  }
  function numberSheet(x, start, save) {
    let n = start;
    const num = h("b", {}, String(n)), set = v => { n = Math.max(0, Math.min(500, v)); num.textContent = String(n); };
    const s = sheet("How many on this shelf?",
      h("div", { class: "hh-t", style: "margin-top:-4px" }, fullTitle(x)),
      x.want != null ? h("div", { class: "hh-s" }, x.want ? many(x.want, "bottle") + " on record" : "None on record here") : null,
      h("div", { class: "hh-num" }, h("button", { "aria-label": "One fewer", onclick: () => set(n - 1) }, "−"), num, h("button", { "aria-label": "One more", onclick: () => set(n + 1) }, "+")),
      h("div", { class: "hh-grid2" },
        x.want ? h("button", { class: "hh-btn", onclick: () => set(x.want) }, "All " + x.want) : h("button", { class: "hh-btn", onclick: () => set(0) }, "None"),
        h("button", { class: "hh-btn", onclick: () => set(n + 6) }, "+ 6")),
      h("button", { class: "hh-btn primary big wide", onclick: async () => { s.close(); await save(n); } }, "Save"));
  }
  const checkNumber = (x, start) => numberSheet(x, start, async n => {
    if (await checkCall("count", { shelf_id: S.flow.shelf.id, wine_id: x.wine_id, n })) feedback(true, fullTitle(x), `${n} counted`);
  });

  function checkView(F) {
    const big = (text, cls, fn, icon) => h("button", { class: "hh-btn big wide " + (cls || ""), onclick: fn }, icon ? ic(icon, 20, "currentColor", 2.4) : null, text);
    const bar = (...b) => h("div", { class: "hh-cta" }, ...b.filter(Boolean));
    const quit = () => { S.flow = null; show("scan"); };
    const top = pause => h("div", { class: "hh-flowhead" }, h("span", { class: "ic check" }, ic("tally", 18, "currentColor", 2.4)),
      h("b", { class: "grow" }, "Stock check"),
      pause ? h("button", { class: "hh-btn small", onclick: () => { quit(); feedback(true, "Saved", "Carry on from the Scan screen any time"); } }, "Pause") : null);
    const where = (t, s) => h("div", {}, h("div", { class: "hh-big" }, t), s ? h("div", { class: "hh-s", style: "font-size:14px" }, s) : null);
    const checked = t => t ? "last checked " + when(t).replace(/^(Today|Yesterday)/, c => c.toLowerCase()) : "never checked";
    const C = F.c;

    if (F.step === "shelf") {
      const past = h("div");
      api("api/stockcheck").then(({ recent }) => { if (recent.length) past.append(h("div", { class: "hh-sec", style: "margin-bottom:8px" }, "Past checks"),
        h("div", { class: "hh-card" }, recent.slice(0, 8).map(r => h("button", { class: "hh-row", onclick: () => checkResume(r.id) },
          h("div", { class: "grow" }, h("div", { class: "hh-t" }, r.where), h("div", { class: "hh-s" }, when(r.finished_at) + " · " + (r.status === "undone" ? "undone" : checkSummary(r.result)))),
          ic("chev", 18, "rgba(235,235,245,.3)", 2.4))))); }).catch(() => {});
      return [top(), h("div", { class: "hh-ready" }, h("div", { class: "hh-ring" }, h("span", {}, ic("scan", 48, "#0a84ff", 1.8))),
          h("div", {}, h("div", { class: "hh-big" }, "Scan a shelf label"), h("div", { class: "hh-s hh-bigsub" }, "Then choose that shelf, or its whole depot"))),
        past, bar(big("Cancel", "", quit))];
    }
    if (F.step === "scope") {
      const p = F.pick;
      const go = scope => async () => {
        try { checkTake(await api("api/stockcheck/start", { method: "POST", body: { shelf_id: p.id, scope } })); } catch (e) { feedback(false, e.message); return; }
        checkShow();
      };
      return [top(), h("div", { class: "hh-card pad hh-confirm" }, h("div", { class: "hh-s" }, "You scanned"), h("div", { class: "hh-big" }, p.where),
          h("div", { class: "hh-s" }, `${many(p.n, "bottle")} on record · ${checked(p.checked)}`)),
        h("div", { class: "hh-flows" },
          h("button", { class: "hh-flowbtn check", onclick: go("shelf") }, h("span", { class: "tx" }, h("b", {}, "Check this shelf"), h("small", {}, many(p.n, "bottle"))), ic("chev", 18, "rgba(235,235,245,.3)", 2.4)),
          p.shelves > 1 ? h("button", { class: "hh-flowbtn check", onclick: go("depot") }, h("span", { class: "tx" }, h("b", {}, "Check the whole depot"), h("small", {}, `${p.depot}: ${many(p.shelves, "shelf", "shelves")}, ${many(p.all, "bottle")}`)), ic("chev", 18, "rgba(235,235,245,.3)", 2.4)) : null),
        bar(big("Cancel", "", quit))];
    }

    if (F.step === "count") {
      const k = C.current, L = k.last, over = k.counted.filter(x => x.got > x.want);
      const row = (x, n, extra) => h("button", { class: "hh-row", onclick: () => x.wine_id ? checkNumber(x, extra ? x.got : x.got + 1) : checkIdentify(x.code, F.shelf) },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, fullTitle(x)),
          h("div", { class: "hh-s" }, !x.wine_id ? "New barcode: tap to photograph it" : extra ? (x.want ? `${x.got} counted, ${x.want} expected` : "Not expected here") : x.barcode ? `${x.got} of ${x.want} scanned` : `${x.got} of ${x.want} · no barcode, tap to count it`)),
        h("span", { class: "hh-n" + (extra ? " hh-over" : "") }, n));
      const list = !F.list ? null : [
        k.remaining.length ? [h("div", { class: "hh-sec" }, "Still to scan"), h("div", { class: "hh-card" }, k.remaining.map(x => row(x, String(x.want - x.got))))] : null,
        over.length || k.unknown.length ? [h("div", { class: "hh-sec" }, "Extra"), h("div", { class: "hh-card" },
          over.map(x => row(x, "+" + (x.got - x.want), true)), k.unknown.map(u => row({ code: u.code, title: "Barcode " + u.code }, "+" + u.n, true)))] : null];
      return [top(true), where(k.where, C.scope === "depot" ? `Shelf ${C.done + 1} of ${C.shelves.length}` : null),
        h("div", { class: "hh-left" + (k.left ? "" : " all") }, h("b", {}, k.left ? String(k.left) : k.want ? "All there" : k.scanned ? String(k.scanned) : "0"),
          h("span", {}, k.left ? "left to scan" : k.want ? "" : k.scanned ? "found, none expected" : "expected here")),
        k.want ? h("div", { class: "hh-bar hh-prog" }, h("div", { style: `width:${Math.round(100 * k.found / k.want)}%;background:${k.left ? "var(--tint)" : "var(--green)"}` })) : null,
        h("div", { class: "hh-s", style: "font-size:14px;padding:0 4px" }, (k.want ? `${k.found} of ${k.want} scanned` : "Scan anything that's on it") + (k.scanned > k.found ? ` · ${k.scanned - k.found} extra` : "")),
        L ? h("button", { class: "hh-card pad hh-last", onclick: () => L.wine_id ? checkNumber(L, L.got) : checkIdentify(L.code, F.shelf) },
          h("div", { class: "hh-s" }, "Last scanned"),
          h("div", { class: "row between" }, h("span", { class: "hh-t", style: "font-size:18px" }, fullTitle(L)), h("span", { class: "hh-pill " + (L.got > L.want ? "orange" : "green") }, L.want ? `${L.got} of ${L.want}` : many(L.got, "extra", "extra"))),
          h("div", { class: "hh-s" }, L.wine_id ? "Tap to set how many" : "Tap to photograph the label")) : null,
        k.remaining.length || over.length || k.unknown.length ? h("button", { class: "hh-btn tinted wide", onclick: () => { F.list = !F.list; show("scan"); } }, F.list ? "Hide the list" : k.left ? `Show the ${k.left} left` : "Show the extras") : null,
        list,
        h("button", { class: "hh-btn small tinted wide", onclick: () => { F.adopt = null; findByPhoto(w => checkCount(w.id), r => startWizardFromLabel(r)); } }, ic("camera", 18, "currentColor", 2.2), "Won't scan? Find it by photo"),
        bar(h("div", { class: "hh-grid2" },
          h("button", { class: "hh-btn big", disabled: !L, onclick: () => checkCall("undo-scan", { shelf_id: k.id }) }, "Undo last"),
          h("button", { class: "hh-btn big good", onclick: checkDone }, ic("check", 20, "currentColor", 2.4), "Shelf done")))];
    }

    if (F.step === "depot") {
      const all = C.done === C.shelves.length;
      return [top(true), where(C.depot.name, `${C.done} of ${many(C.shelves.length, "shelf", "shelves")} done`),
        all ? null : h("div", { class: "hh-context" }, ic("scan", 16, "#409cff", 2.4), h("span", { class: "grow" }, h("b", {}, "Scan the next shelf's label"))),
        h("div", { class: "hh-card" }, C.shelves.map(s => h("button", { class: "hh-row", onclick: () => checkNext(s, s.status === "done") },
          s.status === "done" ? ic("check", 20, "#30d158", 3) : h("span", { class: "hh-todo" }),
          h("div", { class: "grow" }, h("div", { class: "hh-t" }, s.name), h("div", { class: "hh-s" }, s.status === "done" ? `${s.scanned} counted` : `${many(s.want, "bottle")} · ${checked(s.checked_at)}`)),
          s.status === "done" ? h("span", { class: "hh-pill " + (s.short || s.extra ? "orange" : "green") }, shortExtra(s)) : ic("chev", 18, "rgba(235,235,245,.3)", 2.4)))),
        bar(C.done ? big(all ? "Review" : "Review what's done", all ? "primary" : "", () => { F.step = "review"; checkShow(); }) : null,
          big("Drop this check", "danger", () => checkDrop(quit)))];
    }
    if (F.step === "review") return checkReview(F, { top, bar, big, where, quit });

    // result
    const R = C.result || { lines: [] };
    return [top(), where(C.where, when(C.finished_at)),
      h("div", { class: "hh-left all" + (C.status === "undone" ? " off" : "") }, h("b", { class: "sm" }, C.status === "undone" ? "Undone" : R.left ? "Updated" : "Stock is up to date")),
      C.status === "undone" ? h("div", { class: "hh-s" }, "Stock was put back as it was before this check. This is what it had found.") : null,
      h("div", { class: "hh-card" }, [["Counted", R.counted], ["Moved from another shelf", R.moved], ["Given a shelf", R.placed], ["Added", R.added], ["Marked as drunk", R.drunk], ["Taken off as a correction", R.corrected], ["Left as it was", R.left]]
        .filter(([l, n]) => n || l === "Counted").map(([l, n]) => h("div", { class: "hh-row" }, h("span", { class: "grow" }, l), h("span", { class: "hh-n" }, String(n || 0))))),
      R.lines.length ? [h("div", { class: "hh-sec" }, "What changed"), h("div", { class: "hh-card" }, R.lines.map(x => h("div", { class: "hh-row" },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, (x.n > 1 ? x.n + " × " : "") + fullTitle(x)), h("div", { class: "hh-s" }, x.text + " · " + x.where)))))] : null,
      bar(C.status === "applied" && R.lines.length ? big("Undo this check", "", async () => {
          if (await checkAsk("Put stock back as it was before this check?", "Undo it") && await checkCall("undo")) feedback(true, "Undone", "Stock is as it was before");
        }) : null, big("Done", "primary", quit))];
  }
  const checkSummary = R => [`${R.counted} counted`, R.moved && R.moved + " moved", R.added && R.added + " added", R.drunk + R.corrected && (R.drunk + R.corrected) + " taken off"].filter(Boolean).join(", ");
  async function checkDrop(quit) {
    if (!(await checkAsk("Drop this stock check? The count is lost, and stock stays as it is.", "Drop it"))) return;
    try { await api(`api/stockcheck/${S.flow.c.id}/discard`, { method: "POST", body: {} }); } catch (e) { feedback(false, e.message); return; }
    quit(); feedback(true, "Dropped", "Nothing was changed");
  }

  // The review: only what doesn't match. Missing bottles are asked about one by one; the rest come with the likely answer.
  function checkReview(F, { top, bar, big, where, quit }) {
    const V = F.rv || { lines: [], need: 0, changes: 0 }, id = F.c.id;
    const send = async (path, body) => { try { F.rv = await api(`api/stockcheck/${id}/${path}`, { method: "POST", body }); } catch (e) { feedback(false, e.message); return checkShow(); } return show("scan"); };
    const say = (l, doing, which) => send("answer", { key: l.key, do: doing, which: which || l.which || null });
    const HEAD = {
      changed: l => `Changed since you counted · ${l.shelf.where}`, missing: l => `Missing from ${l.shelf.where}`, new: l => `New barcode on ${l.shelf.where}`,
      move: l => "In the wrong place", elsewhere: l => `Extra on ${l.shelf.where}`, unplaced: l => "In stock, but not on any shelf", extra: l => `Extra on ${l.shelf.where}`,
    };
    const choose = l => { const s = sheet(fullTitle(l), h("div", { class: "hh-s", style: "margin-top:-4px" }, HEAD[l.kind](l)),
      l.options.map(o => h("button", { class: "hh-btn big wide" + (o.do === l.do ? " primary" : ""), onclick: () => { s.close(); say(l, o.do); } }, o.label))); };
    const seg = (opts, on, pick) => h("div", { class: "hh-seg" }, opts.map(([v, t]) => h("button", { class: v === on ? "on" : "", onclick: () => pick(v) }, t)));
    const card = l => {
      const name = h("div", { class: "hh-t", style: "font-size:18px" }, (l.n > 1 ? l.n + " × " : "") + fullTitle(l) + (l.of > 1 ? ` · ${l.i}\u00a0of\u00a0${l.of}` : ""));
      const body = l.kind === "changed" ? [h("div", { class: "hh-s" }, `You counted ${l.counted}. The records went from ${l.was} to ${l.now} since. How many are there now?`),
          big("Count it again", "primary", () => numberSheet({ title: l.title, vintage: l.vintage, want: l.now }, l.now, n => send("recount", { shelf_id: l.shelf.id, wine_id: l.wine_id, n })))]
        : l.kind === "missing" ? [h("div", { class: "hh-s" }, "What happened to it?"),
          seg([["drunk", "Drunk"], ["correction", "Correction"], ["keep", "Leave it"]], l.do, v => say(l, v)),
          l.which_options && l.do && l.do !== "keep" ? seg([["open", "The open one"], ["sealed", "A sealed one"]], l.which, v => say(l, l.do, v)) : null]
        : l.kind === "new" ? [h("div", { class: "hh-s" }, l.do === "ignore" ? "Ignoring it" : "We don't have this barcode. Photograph the label to add it."),
          h("div", { class: "hh-grid2" }, h("button", { class: "hh-btn primary", onclick: () => checkIdentify(l.code, l.shelf) }, ic("camera", 18, "currentColor", 2.2), "Photo"),
            h("button", { class: "hh-btn" + (l.do === "ignore" ? " good" : ""), onclick: () => say(l, "ignore") }, l.do === "ignore" ? "Ignored" : "Ignore it"))]
        : [h("div", { class: "hh-s" }, l.kind === "move" ? `On record on ${l.from.where}, found on ${l.to.where}` : l.kind === "unplaced" ? `Found on ${l.shelf.where}`
            : l.kind === "elsewhere" ? (l.do ? "On record on another shelf" : "On record in more than one place. Where did it come from?") : "Not on record anywhere else"),
          h("button", { class: "hh-answer" + (l.do ? "" : " ask"), onclick: () => choose(l) }, h("span", { class: "grow" }, l.do ? l.options.find(o => o.do === l.do).label : "Choose"), ic("chev", 16, "currentColor", 2.6))];
      return h("div", { class: "hh-card pad hh-diff " + (l.need ? "need" : l.kind) }, h("div", { class: "hh-s" }, HEAD[l.kind](l)), name, body);
    };
    const n = V.lines.length;
    return [top(true), where(n ? many(n, "difference") : "Everything matches", n ? (V.need ? `${V.need} still to answer` : "All answered. Nothing changes until you apply it.") : `${many(V.counted || 0, "bottle")} counted, and the records agree`),
      n ? V.lines.map(card) : h("div", { class: "hh-ready" }, h("div", { class: "hh-ring still" }, h("span", {}, ic("check", 48, "#30d158", 2.4)))),
      bar(big(V.need ? `${V.need} still to answer` : V.changes ? `Apply ${many(V.changes, "change")}` : "Finish", "primary", async () => {
          if (V.need) { const el = main.querySelector(".hh-diff.need"); if (el) el.scrollIntoView({ behavior: "smooth", block: "center" }); return; }
          try { checkTake(await api(`api/stockcheck/${id}/apply`, { method: "POST", body: { sig: V.sig } })); } catch (e) { feedback(false, e.message); return checkShow(); }
          feedback(true, V.changes ? "Stock updated" : "Stock check done", F.c.where); main.scrollTop = 0; await show("scan"); main.scrollTop = 0;
        }),
        h("div", { class: "hh-grid2" },
          h("button", { class: "hh-btn", onclick: async () => {
            if (F.c.scope === "depot") { F.step = "depot"; return show("scan"); }
            if (await checkAsk(`Count ${F.c.where} again from the start?`, "Count it again")) checkCall("shelf", { shelf_id: F.c.shelves[0].id });
          } }, F.c.scope === "depot" ? "Count more" : "Count again"),
          h("button", { class: "hh-btn danger", onclick: () => checkDrop(quit) }, "Drop check")))];
  }

  function enquireView(F) {
    const R = F.result;
    const ask = h("div", { class: "hh-context" }, ic("scan", 16, "#409cff", 2.4), h("span", { class: "grow" }, "Scan another location or item any time"));
    if (!R) return [h("div", { class: "hh-ready" }, h("div", { class: "hh-ring" }, h("span", {}, ic("search", 48, "#0a84ff", 1.8))),
      h("div", {}, h("div", { class: "hh-big" }, "Scan a location or an item"), h("div", { class: "hh-s hh-bigsub" }, "A location shows what's on it and its history. An item shows all about it."))),
      h("button", { class: "hh-btn small tinted wide", onclick: () => findByPhoto(w => { F.result = { type: "wine", w }; show("scan"); }) }, ic("camera", 18, "currentColor", 2.2), "No barcode? Find it by photo")];
    if (R.type === "shelf") return [ask].concat(shelfView(R.r), [h("div", { class: "hh-sec" }, "History"), historyList(R.hist)]);
    if (R.type === "wine") return [ask].concat(itemView(R.w));
    if (R.type === "tap") return [ask, h("div", { class: "hh-card pad" }, h("div", { class: "hh-big" }, R.tap.name), h("div", { class: "hh-s" }, "A draught or slushy machine label"))];
    return [ask, h("div", { class: "hh-card pad hh-confirm hh-notfound" },
        h("span", { class: "ic" }, ic("x", 26, "currentColor", 2.6)),
        h("div", { class: "hh-big" }, "Stock not found"),
        h("div", { class: "hh-s" }, "Barcode " + R.code + " isn't anything we have.")),
      h("button", { class: "hh-btn big wide primary", onclick: () => startFlow("add", { pendingCode: R.code }) }, ic("plus", 20, "currentColor", 2.4), "Add it to stock"),
      h("div", { class: "hh-note" }, "You'll scan where it's going first, then photograph the label.")];
  }

  function shelfView(r) {
    return [
      h("div", {}, h("div", { style: "font-size:22px;font-weight:700" }, r.where),
        h("div", { class: "hh-s", style: "font-size:14px" }, `${r.shelf.kind === "fridge" ? "Fridge" : "Dry storage"} · ${r.wines.length} kind${r.wines.length === 1 ? "" : "s"}`),
        h("div", { class: "hh-s", style: "font-size:14px" }, r.checked_at ? "Last checked " + when(r.checked_at).replace(/^(Today|Yesterday)/, c => c.toLowerCase()) : "Never stock checked")),
      r.wines.length ? h("div", { class: "hh-card" }, r.wines.map(w => h("button", { class: "hh-row", onclick: async () => {
          const full = await api("api/wines/" + w.id);
          if (S.flow && S.flow.mode === "enquire") S.flow.result = { type: "wine", w: full }; else S.scan = { type: "wine", w: full };
          show("scan"); } },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, title(w)), w.vintage ? h("div", { class: "hh-s" }, w.vintage) : null), tomPill(w),
        h("span", { class: "hh-n" }, String(w.n))))) : h("div", { class: "hh-note" }, "Nothing here at the moment."),
      h("div", { class: "hh-grid2" },
        h("button", { class: "hh-btn small tinted", onclick: e => officeLabel("shelves=" + r.shelf.id, e.currentTarget, "this label") }, "Print label"),
        r.shelf.depot_id ? h("button", { class: "hh-btn small tinted", onclick: e => officeLabel("depot=" + r.shelf.depot_id, e.currentTarget, "the whole " + (r.shelf.depot || "depot")) }, "Print depot labels") : null),
    ];
  }

  // A fresh shelf label from the office printer (the Canon), no print dialog.
  async function officeLabel(query, btn, what) {
    const was = btn.textContent; btn.disabled = true; btn.textContent = "Sending…";
    try {
      const r = await api("api/labels/print?" + query, { method: "POST" });
      feedback(true, "Sent to the printer", `${r.labels} label${r.labels === 1 ? "" : "s"} · ${r.printer || "office printer"}`);
    } catch (e) { feedback(false, "Couldn't print " + what, e.message); }
    btn.textContent = was; btn.disabled = false;
  }

  function itemView(w) {
    const k = K(w.category);
    const locs = w.locations || [];
    const card = h("div", { class: "hh-card" },
      h("div", { style: "display:flex;gap:14px;padding:16px" }, picture(w),
        h("div", { style: "flex:1;min-width:0" },
          h("div", { style: "font-size:20px;font-weight:700;line-height:1.2" }, title(w)),
          h("div", { class: "hh-s", style: "font-size:14px;margin-top:3px" }, [k.label, w.style, w.vintage, w.size_ml ? (w.size_ml >= 1000 ? w.size_ml / 1000 + " L" : w.size_ml + " ml") : ""].filter(Boolean).join(" · ")),
          h("div", { style: "font-size:15px;font-weight:600;margin-top:8px" }, `${w.in_stock} ${units(w, w.in_stock)} in stock`))),
      locs.map(l => h("div", { class: "hh-row" }, h("span", { class: "hh-pill " + (l.kind === "fridge" ? "fridge" : "dry") }, l.kind === "fridge" ? "Fridge" : "Dry"),
        h("span", { class: "grow" }, `${l.depot} · ${l.shelf}`), h("span", { class: "hh-n", style: "font-size:17px" }, String(l.n)))),
      w.tom_verdict ? h("div", { class: "hh-row" }, h("span", { class: "grow hh-s" }, "Tom Gilbey" + (w.tom_vintage && w.tom_vintage !== "NV" && w.tom_vintage !== w.vintage ? ` · tasted the ${w.tom_vintage}` : "")), tomPill(w)) : null,
      w.unplaced ? h("div", { class: "hh-row" }, h("span", { class: "grow hh-s" }, "Not on a shelf"), h("span", { class: "hh-n", style: "font-size:17px" }, String(w.unplaced))) : null,
      w.opened ? h("div", { class: "hh-row" }, h("span", { class: "grow hh-s" }, `Open bottle · about ${w.opened_ml} ml left`),
        h("button", { class: "hh-btn small", onclick: () => levelSheet(w) }, "Correct")) : null);
    return [card,
      h("div", { class: "hh-grid2" },
        h("button", { class: "hh-btn primary hh-action", onclick: () => addSheet(w) }, ic("plus", 22, "currentColor", 2.4), "Add"),
        h("button", { class: "hh-btn hh-action", onclick: () => takeSheet(w) }, ic("minus", 22, "currentColor", 2.4), "Take out"),
        h("button", { class: "hh-btn hh-action", onclick: () => moveSheet(w) }, ic("move", 22, "currentColor", 2.2), "Move"),
        h("button", { class: "hh-btn hh-action", onclick: () => parSheet(w) }, ic("levels", 22, "currentColor", 2.2), "Levels")),
      h("button", { class: "hh-btn hh-action wide", style: "margin-top:10px", onclick: () => countSheet(w) }, ic("levels", 22, "currentColor", 2.2), "Count: set what's at each place")];
  }
  async function reopen(id) {
    const w = await api("api/wines/" + id);
    if (S.flow && S.flow.mode === "enquire") S.flow.result = { type: "wine", w }; else S.scan = { type: "wine", w };
    show("scan");
  }

  function addSheet(w) {
    const split = splitPicker(w, `How many ${units(w, 2)}, and where?`);
    const go = h("button", { class: "hh-btn primary big wide", onclick: async () => {
      go.disabled = true;
      try { await putAway(w, split); s.close(); feedback(true, "Added to stock", title(w)); reopen(w.id); }
      catch (e) { feedback(false, e.message); go.disabled = false; }
    } }, "Add to stock");
    const s = sheet("Add " + title(w), split, go);
    onScan(async code => { const r = await api("api/scan?code=" + encodeURIComponent(code)).catch(() => null);
      if (r && r.type === "shelf") { split.takeShelf(r.shelf.id); feedback(true, r.where); } });
    const restore = s.close; s.close = () => { restore(); onScan(handleScan); };
  }
  /* Count: set what's actually at each place. Scan a shelf label to jump to it (or add it). */
  function countSheet(w) {
    const rows = (w.locations || []).map(l => [l.shelf_id, l.n]);
    if (w.unplaced) rows.push([null, w.unplaced]);
    const split = splitPicker(w, "What's actually there?", { rows, min: 0, count: true });
    const go = h("button", { class: "hh-btn primary big wide", onclick: async () => {
      go.disabled = true;
      try {
        const out = await api(`api/wines/${w.id}/stock`, { method: "POST", body: { locations: split.value() } });
        const c = out.changes || {};
        const bits = [c.moved && `${c.moved} moved`, c.added && `${c.added} added`, c.removed && `${c.removed} taken off`].filter(Boolean);
        s.close(); feedback(true, bits.length ? "Stock updated" : "No changes", bits.join(", ")); reopen(w.id);
      } catch (e) { feedback(false, e.message); go.disabled = false; }
    } }, "Save count");
    const s = sheet("Count " + title(w),
      h("div", { class: "hh-s", style: "font-size:14px;margin-top:-4px" }, "Set the number at each place. 0 takes them off as a correction, not as drunk."),
      split, go);
    onScan(async code => { const r = await api("api/scan?code=" + encodeURIComponent(code)).catch(() => null);
      if (r && r.type === "shelf") { split.takeShelf(r.shelf.id); feedback(true, r.where); } else feedback(false, "Scan a shelf label here"); });
    const restore = s.close; s.close = () => { restore(); onScan(handleScan); };
  }
  function takeSheet(w) {
    if (!w.in_stock) { feedback(false, "None in stock"); return; }
    const from = h("select", {}, (w.locations || []).map(l => h("option", { value: l.shelf_id }, `${l.depot} · ${l.shelf} (${l.n})`)),
      w.unplaced ? h("option", { value: "" }, `Not on a shelf (${w.unplaced})`) : null);
    const n = stepper(1, 1, w.in_stock);
    const s = sheet("Take out " + title(w),
      h("div", { class: "hh-form" }, h("label", { class: "hh-field" }, h("span", {}, "From"), from)),
      h("div", { class: "row between" }, h("span", { class: "hh-t" }, "How many?"), n),
      h("button", { class: "hh-btn primary big wide", onclick: async () => {
        try { await api("api/bottles/remove", { method: "POST", body: { wine_id: w.id, shelf_id: from.value ? +from.value : null, count: n.value(), status: "consumed" } });
          s.close(); feedback(true, `Took out ${n.value()}`, title(w)); reopen(w.id); } catch (e) { feedback(false, e.message); }
      } }, "Take out"));
  }
  async function moveSheet(w) {
    if (!w.in_stock) { feedback(false, "None in stock to move"); return; }
    const { depots } = await api("api/depots");
    const from = h("select", {}, (w.locations || []).map(l => h("option", { value: l.shelf_id }, `${l.depot} · ${l.shelf} (${l.n})`)),
      w.unplaced ? h("option", { value: "" }, `Not on a shelf (${w.unplaced})`) : null);
    const to = h("select", {}, depots.map(d => h("optgroup", { label: d.name }, d.shelves.map(sh => h("option", { value: sh.id }, `${d.name} · ${sh.name}`)))));
    const n = stepper(1, 1, w.in_stock);
    const s = sheet("Move " + title(w),
      h("div", { class: "hh-form" }, h("label", { class: "hh-field" }, h("span", {}, "From"), from), h("label", { class: "hh-field" }, h("span", {}, "To"), to)),
      h("div", { class: "row between" }, h("span", { class: "hh-t" }, "How many?"), n),
      h("button", { class: "hh-btn primary big wide", onclick: async () => {
        try { await api("api/bottles/move", { method: "POST", body: { wine_id: w.id, from_shelf: from.value ? +from.value : null, to_shelf: +to.value, count: n.value() } });
          s.close(); feedback(true, `Moved ${n.value()}`, to.selectedOptions[0].textContent); reopen(w.id); } catch (e) { feedback(false, e.message); }
      } }, "Move"));
  }
  async function parSheet(w) {
    const { depots } = await api("api/pars?wine_id=" + w.id);
    const rows = depots.map(d => ({ d, min: stepper(d.min ?? 0, 0, 999), target: stepper(d.target ?? 0, 0, 999) }));
    const s = sheet("Levels for " + title(w),
      h("div", { class: "hh-s", style: "font-size:14px;margin-top:-4px" }, "Top up when it drops below the first number, back up to the second. 0 and 0 stops tracking."),
      rows.map(r => h("div", { class: "hh-card pad" },
        h("div", { class: "row between" }, h("span", { class: "hh-t" }, r.d.depot), h("span", { class: "hh-s" }, `${r.d.count} there now`)),
        h("div", { class: "row between" }, h("span", { class: "hh-s" }, "Top up below"), r.min),
        h("div", { class: "row between" }, h("span", { class: "hh-s" }, "Fill up to"), r.target))),
      h("button", { class: "hh-btn primary big wide", onclick: async () => {
        try {
          for (const r of rows) {
            const mn = r.min.value(), tg = r.target.value();
            if (mn !== (r.d.min ?? 0) || tg !== (r.d.target ?? 0)) await api("api/pars", { method: "PUT", body: { wine_id: w.id, depot_id: r.d.depot_id, min_qty: mn, target_qty: tg } });
          }
          s.close(); feedback(true, "Levels saved", title(w)); if (S.tab === "levels") show("levels");
        } catch (e) { feedback(false, e.message); }
      } }, "Save levels"));
  }
  function levelSheet(w) {
    const size = w.size_ml || 700;
    const s = sheet("How much is left?", h("div", { class: "hh-s" }, `${title(w)} · open bottle`),
      h("div", { class: "hh-grid2" }, [[1, "Full"], [0.75, "¾"], [0.5, "½"], [0.25, "¼"]].map(([f, l]) =>
        h("button", { class: "hh-btn big", onclick: async () => { await api("api/bottles/level", { method: "POST", body: { wine_id: w.id, level_ml: Math.round(size * f) } }); s.close(); feedback(true, "Level set", l); reopen(w.id); } }, l))),
      h("button", { class: "hh-btn danger big wide", onclick: async () => { await api("api/bottles/level", { method: "POST", body: { wine_id: w.id, level_ml: 0 } }); s.close(); feedback(true, "Bottle finished"); reopen(w.id); } }, "Empty"));
  }

  /* ---------------------------------------------------------------- Add stock wizard */

  function startWizard(barcode, flow) {
    S.wiz = { step: 1, barcode: barcode || "", kind: null, fields: {}, label: "", photo: "", item: null, reading: false, flow: !!(flow && S.flow && S.flow.shelf) };
    show("add");
  }
  // "None of these: it's new" after a label photo: start from what Claude read, at the check step.
  function startWizardFromLabel(r) {
    const f = r.fields || {};
    const kind = KINDS[f.category] ? f.category : "wine";
    S.wiz = { step: 3, barcode: "", kind, fields: Object.assign({}, f, { category: kind }), label: r.label_image || "", photo: r.photo || "", box: r.label_box || null,
      item: null, reading: false, readOk: !r.error, flow: !!(S.flow && S.flow.shelf) };
    show("add");
  }
  // Flow mode: the new item goes on the loaded location, one bottle, and we're back to scanning.
  async function wizFlowSave(z) {
    const f = z.fields;
    let item = z.item;
    if (!item && f.barcode) { const r = await api("api/scan?code=" + encodeURIComponent(f.barcode)).catch(() => null); if (r && r.type === "wine") item = r.wine; }
    if (!item) item = await api("api/wines", { method: "POST", body: Object.assign({}, f, { label_image: z.label || "", size_ml: f.size_ml ? +f.size_ml : null }) });
    S.wiz = null; S.tab = "scan";
    await flowAdd(item);
  }
  function wizScan(code) {
    const z = S.wiz;
    if (!z) return;
    if (z.step === 4 && z.split) {
      api("api/scan?code=" + encodeURIComponent(code)).then(r => { if (r.type === "shelf") { z.split.takeShelf(r.shelf.id); feedback(true, r.where); } else feedback(false, "Scan a shelf label here"); });
    } else if (z.step <= 2) { z.barcode = code; feedback(true, "Barcode " + code); show("add"); }
  }
  async function viewAdd() {
    const z = S.wiz;
    const top = h("div", { class: "hh-top" },
      h("button", { class: "hh-back", onclick: () => { if (z.step === 1 || z.step === 5) { S.wiz = null; show("scan"); } else { z.step--; show("add"); } } },
        ic("back", 20, "currentColor", 2.6), z.step === 1 || z.step === 5 ? (z.step === 5 ? "Close" : "Cancel") : "Back"),
      h("div", { class: "hh-dots" }, [1, 2, 3, 4].map(i => h("span", { class: (i <= z.step ? "on" : "") + (i === Math.min(z.step, 4) ? " cur" : "") }))));
    return [top].concat(await [null, wiz1, wiz2, wiz3, wiz4, wiz5][z.step](z));
  }
  function wiz1(z) {
    const link = h("div");
    if (z.barcode) api("api/wines?nobarcode=1").then(({ wines }) => {
      if (!wines.length) return;
      link.append(h("div", { class: "hh-sec" }, "Or is it one of these?"),
        h("div", { class: "hh-card" }, wines.slice(0, 10).map(w => h("button", { class: "hh-row", onclick: async () => {
          try {
            await api("api/wines/" + w.id, { method: "PATCH", body: { barcode: z.barcode } });
            if (z.flow) { S.wiz = null; S.tab = "scan"; await flowAdd(w); return; }
            feedback(true, "Barcode saved", title(w)); S.wiz = null; reopen(w.id);
          } catch (e) { feedback(false, e.message); }
        } }, h("span", { class: "grow hh-t" }, title(w)), h("span", { class: "hh-n" }, String(w.in_stock))))));
    }).catch(() => {});
    return [h("h1", { style: "font-size:28px" }, "What are you adding?"),
      h("div", { class: "hh-sub" }, z.barcode ? `Barcode ${z.barcode} isn't in stock yet.` : "No barcode? No problem."),
      h("div", { class: "hh-grid2" }, Object.entries(KINDS).map(([key, k]) => h("button", { class: "hh-kind", onclick: () => {
        z.kind = key; z.fields = { category: key, barcode: z.barcode, size_ml: k.fixedSize || (k.sizes ? k.sizes[0][0] : "") }; z.step = 2; show("add");
      } }, h("span", { class: "ic", style: "background:" + grad(key) }, kindIcon(key)), h("b", {}, k.label), h("small", {}, k.sub)))), link];
  }
  function wiz2(z) {
    const k = K(z.kind);
    const cam = h("input", { type: "file", accept: "image/*", capture: "environment", style: "display:none" });
    const pick = h("input", { type: "file", accept: "image/*", style: "display:none" });
    const frame = h("div", { class: "hh-frame" }, "Fit the front label", h("br"), "inside the frame");
    const read = async f => {
      if (!f) return;
      z.reading = true;
      frame.innerHTML = "";
      const msg = h("div", { style: "position:relative;z-index:1;display:flex;flex-direction:column;align-items:center;gap:12px" }, h("div", { class: "hh-spin" }), h("span", {}, "Sending the photo…"));
      frame.append(h("img", { src: URL.createObjectURL(f), alt: "" }), msg);
      const t0 = Date.now();
      const tick = setInterval(() => { msg.lastChild.textContent = `Claude is reading the label… ${Math.round((Date.now() - t0) / 1000)} s`; }, 1000);
      try {
        const fd = new FormData();
        fd.append("image", await shrink(f), "label.jpg");
        fd.append("barcode_value", z.barcode || "");
        fd.append("category", z.kind);
        const r = await api("api/label", { method: "POST", body: fd });
        clearInterval(tick);
        if (S.wiz !== z || z.step !== 2) return;
        z.label = r.label_image || ""; z.photo = r.photo || ""; z.box = r.label_box || null;
        Object.entries(r.fields || {}).forEach(([key, v]) => { if (v) z.fields[key] = v; });
        z.fields.category = z.kind;
        if (k.fixedSize) z.fields.size_ml = k.fixedSize;
        z.readOk = !r.error;
        if (r.error) feedback(false, "Couldn't read the label", "Fill it in by hand"); else feedback(true, "Label read", `${Math.round((Date.now() - t0) / 1000)} seconds`);
        if (!r.error && k.enrich) enrich(z);
        z.step = 3; show("add");
      } catch (e) { clearInterval(tick); feedback(false, e.message); show("add"); }
    };
    cam.addEventListener("change", () => read(cam.files[0]));
    // Live camera in the frame: hold the bottle up and it takes the picture itself. The camera app otherwise.
    let takeBtn;
    const takeLive = async () => {
      if (takeBtn.disabled) return;
      takeBtn.disabled = true; takeBtn.textContent = "Camera on…";
      let got;
      try { got = Cel.liveLabel ? await Cel.liveLabel({ mount: frame, title: "Hold the label in the frame" }) : undefined; }
      finally { takeBtn.disabled = false; takeBtn.textContent = "Take photo"; }
      if (got === undefined) { cam.value = ""; cam.click(); return; }
      if (!got) return;
      if (got.barcode && !z.barcode) { z.barcode = got.barcode; z.fields.barcode = got.barcode; }
      read(got.blob);
    };
    pick.addEventListener("change", () => read(pick.files[0]));
    return [h("h1", { style: "font-size:28px" }, "Photograph the label"),
      h("div", { class: "hh-sub" }, "Claude reads it and fills in the details."),
      frame,
      h("div", { class: "hh-cta" }, takeBtn = h("button", { class: "hh-btn primary big wide", onclick: () => takeLive() }, "Take photo")), cam, pick];
  }
  function enrich(z) {
    const f = z.fields;
    api("api/enrich", { method: "POST", body: { producer: f.producer || "", name: f.name || "", vintage: f.vintage || "", region: f.region || "", country: f.country || "", style: f.style || "", category: f.category } })
      .then(r => {
        const added = [];
        Object.entries(r.fields || {}).forEach(([key, v]) => { if (v && !z.fields[key]) { z.fields[key] = v; added.push(key); } });
        if (z.item && added.length) api("api/wines/" + z.item.id, { method: "PATCH", body: Object.fromEntries(added.map(a => [a, z.fields[a]])) }).catch(() => {});
        if (S.tab === "add" && z.step === 3 && added.length) { z.enriched = true; show("add"); }
      }).catch(() => {});
  }
  function wiz3(z) {
    const k = K(z.kind), f = z.fields;
    if (z.flow && !z.editing) {
      const LBL = { producer: k.producer, name: k.name, vintage: k.vintage || "Vintage", style: "Style", wine_type: "Type", main_grape: "Grape", region: "Region", country: "Country", abv: "ABV" };
      const typeName = t => ((window.WINE_TYPES || []).find(x => x[0] === t) || [, t])[1];
      const rows = Object.keys(LBL).filter(key => f[key] && (k.fields.includes(key) || key === "producer" || key === "name"))
        .map(key => h("div", { class: "hh-ft" }, h("span", {}, LBL[key]), h("b", {}, key === "wine_type" ? typeName(f[key]) : String(f[key]))));
      if (f.size_ml && !k.fixedSize) rows.push(h("div", { class: "hh-ft" }, h("span", {}, "Size"), h("b", {}, f.size_ml >= 1000 ? f.size_ml / 1000 + " L" : f.size_ml + " ml")));
      const ok = h("button", { class: "hh-btn primary big wide", onclick: async () => {
        if (!f.producer && !f.name) { z.editing = true; feedback(false, `Add the ${k.producer.toLowerCase()} or ${k.name.toLowerCase()}`); show("add"); return; }
        if ((z.kind === "spirit" || z.kind === "mixer") && !f.style) { z.editing = true; feedback(false, "Add the style", "Cocktails need it"); show("add"); return; }
        ok.disabled = true; ok.textContent = "Adding…";
        try { await wizFlowSave(z); } catch (e) { feedback(false, e.message); ok.disabled = false; ok.textContent = "OK"; }
      } }, "OK");
      return [h("h1", { style: "font-size:26px" }, "Is this right?"),
        z.readOk ? h("div", { class: "hh-pill green", style: "align-self:flex-start;font-size:14px;padding:8px 12px" }, ic("check", 14, "currentColor", 3), "Claude read the label") : null,
        h("div", { style: "display:flex;gap:12px;align-items:center" }, picture({ label_image: z.label, category: z.kind, colour: f.colour }, 72, 96),
          h("div", { style: "font-size:19px;font-weight:700;line-height:1.25" }, title(f))),
        h("div", { class: "hh-card pad" }, rows.length ? rows : h("div", { class: "hh-s" }, "Nothing read yet")),
        h("div", { class: "hh-s", style: "font-size:14px" }, S.flow.mode === "check" ? "OK counts it on " + S.flow.shelf.where + "." : "OK adds one to " + S.flow.shelf.where + "."),
        h("div", { class: "hh-cta" }, ok, h("button", { class: "hh-btn big wide", onclick: () => { z.editing = true; show("add"); } }, "Edit details"))];
    }
    const LABEL = { producer: k.producer, name: k.name, vintage: k.vintage || "Vintage", style: "Style", colour: "Colour", wine_type: "Type", main_grape: "Main grape", alcohol_free: "Alcohol-free", region: "Region", country: "Country", grapes: "Grapes", abv: "ABV", drink_from: "Drink from", drink_to: "Drink until" };
    const inputs = {};
    const field = key => {
      if (key === "size_ml") return null;
      let inp;
      if (key === "wine_type") {
        if (!f.wine_type && f.colour) f.wine_type = { red: "red", white: "white", "rosé": "rose", rose: "rose", sparkling: "sparkling", sweet: "dessert", fortified: "fortified" }[(f.colour || "").toLowerCase()] || "";
        inp = h("select", {}, [["", "Choose"], ...window.WINE_TYPES].map(([t, l]) => h("option", { value: t, selected: f.wine_type === t }, l)));
        inp.addEventListener("change", () => { f.wine_type = inp.value; f.colour = window.WT_COLOUR[inp.value] || f.colour; });
        inputs[key] = inp;
        return h("label", { class: "hh-field" }, h("span", {}, "Type"), inp);
      }
      if (key === "alcohol_free") {
        const on = f.alcohol_free === true || f.alcohol_free === "yes" || /^0([.,]0+)?\s*%?$/.test((f.abv || "").trim());
        f.alcohol_free = on ? "yes" : "no";
        inp = h("select", {}, [["no", "No"], ["yes", "Yes: 0.5% or less"]].map(([t, l]) => h("option", { value: t, selected: f.alcohol_free === t }, l)));
        inp.addEventListener("change", () => { f.alcohol_free = inp.value; });
        inputs[key] = inp;
        return h("label", { class: "hh-field" }, h("span", {}, "Alcohol-free"), inp);
      }
      if (key === "colour") {
        inp = h("select", {}, ["", "red", "white", "rosé", "sparkling", "sweet", "fortified"].map(c => h("option", { value: c, selected: (f.colour || "").toLowerCase() === c }, c ? c[0].toUpperCase() + c.slice(1) : "Choose")));
      } else inp = h("input", { value: f[key] || "", placeholder: key === "style" ? (k.stylePh || "") : "",
        ...(key === "barcode" ? { inputmode: "numeric", pattern: "[0-9]*" } : key === "vintage" || key === "abv" ? { inputmode: "decimal" } : {}) });
      inp.addEventListener("input", () => { f[key] = inp.value; });
      inp.addEventListener("change", () => { f[key] = inp.value; });
      inputs[key] = inp;
      return h("label", { class: "hh-field" }, h("span", {}, LABEL[key] || key), inp);
    };
    const pic = h("div", { style: "display:flex;gap:12px;align-items:center" },
      picture({ label_image: z.label, category: z.kind, colour: f.colour }, 72, 96),
      h("div", { style: "display:flex;flex-direction:column;gap:6px" },
        h("span", { class: "hh-s" }, z.label ? (z.webPic ? "Picture from the web" : "Picture: from your photo") : "No picture yet"),
        h("button", { class: "hh-btn small tinted", onclick: async e => {
          e.target.disabled = true; e.target.textContent = "Searching…";
          try { const r = await api("api/web-images", { method: "POST", body: { producer: f.producer || "", name: f.name || "", vintage: f.vintage || "", region: f.region || "", country: f.country || "", style: f.style || "", category: f.category, barcode: f.barcode || z.barcode || "" } });
            const pick = await pickSheet(r.options);
            if (pick) { z.label = pick; z.webPic = true; feedback(true, "Picture chosen"); }
            show("add"); }
          catch (err) { feedback(false, err.message); e.target.disabled = false; e.target.textContent = "Find a clean one online"; }
        } }, "Find a clean one online"),
        z.photo && Cel.cropEditor ? h("button", { class: "hh-btn small tinted", onclick: async () => {
          const name = await Cel.cropEditor(z.photo, z.box);
          if (name) { z.label = name; z.webPic = false; feedback(true, "Cropped"); show("add"); }
        } }, "Crop it myself") : null));
    const menu = h("input", { value: f.description || "", placeholder: "One line guests see" });
    menu.addEventListener("input", () => { f.description = menu.value; });
    const sizes = k.sizes ? h("div", { class: "hh-chips" }, k.sizes.map(([ml, l]) => h("button", { class: "hh-chip" + (+f.size_ml === ml ? " on" : ""), onclick: () => { f.size_ml = ml; show("add"); } }, l))) : null;
    return [h("h1", { style: "font-size:28px" }, "Check the details"),
      z.readOk ? h("div", { class: "hh-pill green", style: "align-self:flex-start;font-size:14px;padding:8px 12px" }, ic("check", 14, "currentColor", 3), z.enriched ? "Claude filled this in and added notes" : "Claude read the label") : null,
      pic,
      h("div", { class: "hh-form" }, k.fields.map(field)),
      sizes ? h("div", { class: "hh-sec", style: "margin-top:2px" }, "Size") : null, sizes,
      k.fixedSize ? h("div", { class: "hh-note", style: "text-align:left" }, "PerfectDraft kegs are always 6 litres.") : null,
      k.noMenu ? null : h("div", { class: "hh-form" }, h("label", { class: "hh-field" }, h("span", {}, "Menu line"), menu)),
      h("div", { class: "hh-cta" }, h("button", { class: "hh-btn primary big wide", onclick: () => {
        if (!f.producer && !f.name) { feedback(false, `Add the ${k.producer.toLowerCase()} or ${k.name.toLowerCase()}`); return; }
        if ((z.kind === "spirit" || z.kind === "mixer") && !f.style) { feedback(false, "Add the style", "Cocktails need it"); return; }
        if (z.flow) { z.editing = false; show("add"); return; }
        z.step = 4; show("add");
      } }, z.flow ? "Done" : "Next"))];
  }
  function wiz4(z) {
    const k = K(z.kind);
    z.split = splitPicker({ category: z.kind }, `How many ${k.many}?`);
    const f = z.fields;
    const go = h("button", { class: "hh-btn primary big wide", onclick: async () => {
      go.disabled = true; go.textContent = "Saving…";
      try {
        let item = z.item;
        if (!item && f.barcode) { const r = await api("api/scan?code=" + encodeURIComponent(f.barcode)).catch(() => null); if (r && r.type === "wine") item = r.wine; }
        if (!item) {
          const body = Object.assign({}, f, { label_image: z.label || "", size_ml: f.size_ml ? +f.size_ml : null });
          item = await api("api/wines", { method: "POST", body });
        }
        z.item = item;
        const out = await putAway(item, z.split);
        z.done = { n: z.split.value().reduce((a, p) => a + p.count, 0), item: out };
        z.step = 5; show("add");
      } catch (e) { feedback(false, e.message); go.disabled = false; go.textContent = "Add to stock"; }
    } }, "Add to stock");
    return [h("h1", { style: "font-size:28px" }, "How many, and where?"),
      h("div", { class: "hh-sub" }, title(f) + (f.size_ml && !k.fixedSize ? ` · ${f.size_ml} ml` : "")),
      z.split, h("div", { class: "hh-cta" }, go)];
  }
  function wiz5(z) {
    const k = K(z.kind);
    return [h("div", { class: "hh-done" },
      h("span", { class: "hh-tick" }, ic("check", 44, "#fff", 3)),
      h("div", { style: "font-size:24px;font-weight:700" }, `Added ${z.done.n} ${z.done.n === 1 ? k.one : k.many}`),
      h("div", { class: "hh-s", style: "font-size:15px" }, title(z.done.item)),
      h("button", { class: "hh-btn primary big wide", style: "margin-top:14px", onclick: () => { S.wiz = null; S.scan = null; show("scan"); } }, "Scan the next one"),
      h("button", { class: "hh-btn big wide", onclick: () => startWizard("") }, "Add another without a barcode"))];
  }

  /* ---------------------------------------------------------------- Levels */

  async function viewLevels() {
    const [L, O, F] = await Promise.all([api("api/levels"), api("api/levels/open"), api("api/levels/finished")]);
    const low = L.depots.reduce((a, d) => a + d.low, 0);
    const out = head("Levels", null, `${O.summary.open} open · ${low ? low + " below level" : "all at level"}` + (O.summary.flags ? ` · ${O.summary.flags} to check` : ""));
    out.push(openNow(O), finishedNow(F));
    if (L.moves.length || L.buys.length) {
      out.push(h("div", { class: "hh-sec" }, "Restock"), h("div", { class: "hh-card" },
        L.moves.map(m => h("div", { class: "hh-row" },
          h("span", { style: "width:34px;height:34px;border-radius:10px;background:rgba(10,132,255,0.18);display:flex;align-items:center;justify-content:center;flex:none" }, ic("move", 18, "#0a84ff", 2.4)),
          h("div", { class: "grow" }, h("div", { class: "hh-t" }, `Move ${m.qty} × ${m.title}`), h("div", { class: "hh-s" }, `${m.from} → ${m.to}`)),
          h("button", { class: "hh-btn small primary", onclick: async () => {
            try { const r = await api("api/levels/move", { method: "POST", body: { wine_id: m.wine_id, from_depot: m.from_depot, to_depot: m.to_depot, qty: m.qty } });
              feedback(true, `Moved ${r.moved} to ${m.to}`, m.title); show("levels"); } catch (e) { feedback(false, e.message); }
          } }, "Moved"))),
        L.buys.map(b => h("div", { class: "hh-row" },
          h("span", { style: "width:34px;height:34px;border-radius:10px;background:rgba(255,69,58,0.18);display:flex;align-items:center;justify-content:center;flex:none" }, ic("bag", 18, "#ff453a", 2.2)),
          h("div", { class: "grow" }, h("div", { class: "hh-t" }, `Buy ${b.qty} × ${b.title}`), h("div", { class: "hh-s" }, `For the ${b.for.toLowerCase()} · none spare`)),
          h("span", { class: "hh-pill red" }, "Buy")))));
    } else if (L.depots.some(d => d.items.some(i => i.min != null))) {
      out.push(h("div", { class: "hh-card pad", style: "flex-direction:row;align-items:center" }, ic("check", 20, "#30d158", 3), "Everything is at its level."));
    }
    L.depots.forEach(d => {
      out.push(h("div", { class: "hh-h2" }, d.name, d.serve_first ? h("span", { class: "hh-pill green", style: "font-size:12px;padding:3px 9px" }, "Serves the bar") : null));
      out.push(d.items.length ? h("div", { class: "hh-card" }, d.items.map(it => {
        const lowRow = it.status === "low" || it.status === "empty";
        const pct = it.target ? Math.min(100, Math.round(100 * it.count / it.target)) : 0;
        return h("button", { class: "hh-row", onclick: async () => parSheet(await api("api/wines/" + it.wine_id)) },
          h("div", { class: "grow" }, h("div", { class: "hh-t" }, it.title),
            h("div", { class: "hh-s" }, (K(it.category).label) + (it.min != null ? ` · keep ${it.min}–${it.target}` : " · no level set")),
            it.min != null ? h("div", { class: "hh-bar" }, h("div", { style: `width:${pct}%;background:${lowRow ? "#ff453a" : "#30d158"}` })) : null),
          h("span", { class: "hh-n" + (lowRow ? " low" : "") }, String(it.count)));
      })) : h("div", { class: "hh-note", style: "text-align:left" }, "Nothing here yet."));
    });
    out.push(h("div", { class: "hh-note" }, "Tap any row to set its level."));
    return out;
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

  function finishedNow(F) {
    if (!F.bottles.length) return [];
    return [h("div", { class: "hh-sec" }, "Recently finished"), h("div", { class: "hh-card" }, F.bottles.slice(0, 12).map(b => h("div", { class: "hh-row" },
      h("div", { class: "grow" }, h("div", { class: "hh-t" }, b.title),
        h("div", { class: "hh-s", style: b.run_out ? "color:#ff6961" : "" }, `Finished ${ago(b.removed_at)}` + (b.run_out ? " · run out" : ` · ${b.left_in_stock} more in stock`))),
      h("button", { class: "hh-btn small tinted", onclick: () => {
        const s = sheet(`How much is left in the ${b.title}?`,
          h("div", { class: "hh-s" }, "It goes back in stock as an open bottle, and back on the guest menu."),
          h("div", { class: "hh-grid2" }, leftChoices(b).map(([label, ml]) => h("button", { class: "hh-btn", onclick: async () => {
            try { await api(`api/bottles/${b.bottle_id}/restore`, { method: "POST", body: { level_ml: ml } }); s.close(); feedback(true, b.title + " is back", label + " left"); show("levels"); }
            catch (e) { feedback(false, e.message); } } }, label))));
      } }, "Not empty")))),
      h("div", { class: "hh-note", style: "text-align:left" }, "Marked finished by mistake? Tap Not empty and say what's left.")];
  }

  // What's open right now: the machines, then every opened bottle with how long it's been open.
  function openNow(O) {
    const out = [h("div", { class: "hh-sec" }, "Open now")];
    const row = (title, sub, pct, flag, colour, actions) => h("div", { class: "hh-row", style: "align-items:flex-start" },
      h("div", { class: "grow" }, h("div", { class: "hh-t" }, title), h("div", { class: "hh-s" }, sub),
        h("div", { class: "hh-bar" }, h("div", { style: `width:${pct}%;background:${colour}` })),
        flag ? h("div", { class: "hh-s", style: "color:#ff9f0a;margin-top:4px" }, flag) : null,
        actions ? h("div", { class: "row", style: "gap:8px;margin-top:8px" }, actions) : null),
      h("span", { class: "hh-n" + (pct < 15 ? " low" : "") }, pct + "%"));
    const finishBtn = (label, msg, yes, go, done) => h("button", { class: "hh-btn small", style: "color:#ff6961", onclick: async () => {
      if (!(await ask(msg, yes, true))) return;
      try { await go(); feedback(true, done); show("levels"); } catch (e) { feedback(false, e.message); } } }, label);
    const adjustBtn = b => h("button", { class: "hh-btn small", onclick: () => {
      const s = sheet(`How much is left in the ${b.title}?`, h("div", { class: "hh-s" }, `Now about ${b.left_ml} ml (${b.pct}%).`),
        h("div", { class: "hh-grid2" }, leftChoices(b).map(([label, ml]) => h("button", { class: "hh-btn", onclick: async () => {
          try { await api(`api/bottles/${b.bottle_id}/level`, { method: "POST", body: { level_ml: ml } }); s.close(); feedback(true, b.title, label + " left"); show("levels"); }
          catch (e) { feedback(false, e.message); } } }, label))));
    } }, "Adjust");
    const ms = O.machines.map(m => m.empty
      ? h("div", { class: "hh-row" }, h("div", { class: "grow" }, h("div", { class: "hh-t" }, m.name), h("div", { class: "hh-s" }, "Empty")))
      : row(`${m.name}: ${m.title}`, [`${m.servings_left} ${m.servings_left === 1 ? m.serving : m.serving === "glass" ? "glasses" : m.serving + "s"} left`, m.since ? `on ${since(m.since)}` : ""].filter(Boolean).join(" · "),
          m.pct, m.flag, m.kind === "slushy" ? "#5ac8fa" : "#ffd60a",
          [finishBtn(m.kind === "slushy" ? "It's empty" : "Keg finished",
            m.kind === "slushy" ? `Slushy machine empty? ${m.title} comes off the guest menu.` : `Keg finished? ${m.title} comes off the guest menu until a new keg goes on.`,
            m.kind === "slushy" ? "It's empty" : "Keg finished",
            () => api(`api/taps/${m.id}`, { method: "PATCH", body: m.kind === "slushy" ? { empty: true } : { item_id: 0 } }),
            m.kind === "slushy" ? "Slushy machine empty" : "Keg off")]));
    out.push(h("div", { class: "hh-card" }, ms));
    if (!O.bottles.length) { out.push(h("div", { class: "hh-note", style: "text-align:left" }, "No bottles open.")); return out; }
    const groups = [["wine", "Wine"], ["spirit", "Spirits"], ["mixer", "Mixers"], ["soft", "Soft drinks"], ["beer", "Beer"], ["cider", "Cider"]];
    groups.forEach(([cat, label]) => {
      const bs = O.bottles.filter(b => b.category === cat);
      if (!bs.length) return;
      out.push(h("div", { class: "hh-h2", style: "font-size:17px" }, label));
      out.push(h("div", { class: "hh-card" }, bs.map(b => row(b.title,
        [b.servings_left != null ? `${b.servings_left} ${b.servings_left === 1 ? b.serving : b.serving === "glass" ? "glasses" : b.serving + "s"} left` : `${b.left_ml} ml left`,
         b.opened_at ? "open " + since(b.opened_at) : "opened before tracking began",
         b.last_poured_at ? "last poured " + ago(b.last_poured_at) : "", b.where].filter(Boolean).join(" · "),
        b.pct, b.flag, b.pct < 15 ? "#ff453a" : "#30d158",
        [adjustBtn(b), finishBtn("Finished", `Finished the ${b.title}? It comes off stock.`, "Finished",
          () => api(`api/bottles/${b.bottle_id}/level`, { method: "POST", body: { level_ml: 0 } }), b.title + " finished")]))));
    });
    return out;
  }

  /* ---------------------------------------------------------------- Bar */

  const LEVELS = { house: "House only", good: "House and Good", special: "Everything except Private" };
  // Pick what guests can order (the handheld itself always sees everything).
  function levelSheet0(current, heading) {
    return new Promise(resolve => {
      let done = false;
      const pick = v => { done = true; s.close(); resolve(v); };
      const s = sheet(heading,
        h("div", { class: "hh-s", style: "font-size:14px;margin-top:-4px" }, "What can guests order tonight on the guest door, phones and the bar iPad? You can always pour anything here."),
        Object.entries(LEVELS).map(([v, l]) => h("button", { class: "hh-btn big wide" + (v === current ? " primary" : ""), onclick: () => pick(v) }, l)));
      const restore = s.close; s.close = () => { restore(); if (!done) { done = true; resolve(null); } };
    });
  }

  async function viewBar() {
    const [{ taps }, ck, kegs, st, menu] = await Promise.all([api("api/taps"), api("api/cocktails"),
      api("api/wines?category=keg&stock=in").catch(() => ({ wines: [] })), api("api/settings"),
      api("api/menu").catch(() => ({ wine: [], open_wines: [] }))]);
    S.barOpen = st.bar_open;
    const sw = h("button", { class: "hh-card pad", style: "flex-direction:row;align-items:center;border:none;color:#fff;text-align:left;width:100%", onclick: async () => {
      const want = !S.barOpen;
      if (!want && !(await ask("Close the bar? Guests can't order, and the Stagger Inn Wi-Fi loses internet.", "Close the bar", true))) return;
      let level = null;
      if (want) { level = await levelSheet0(st.guest_level, "Open the bar"); if (!level) return; }
      try { const r = await api("api/service/bar", { method: "POST", body: { open: want, guest_level: level } }); S.barOpen = r.bar_open;
        if (level) S.level = level;
        drawStatus();
        feedback(true, r.bar_open ? "Bar open" : "Bar closed", r.bar_open ? "Guests: " + LEVELS[level] : "Tonight's journal is saved"); show("bar");
        // Tonight's summary, with a clear way out: before, the only way to close it was to tap the thin
        // strip above it, so it looked as if every button had stopped working.
        if (r.journal) { const js = sheet("Tonight at The Stagger Inn", journalView(r.journal, true),
          h("button", { class: "hh-btn primary big wide", style: "margin-top:6px", onclick: () => js.close() }, "Done")); } }
      catch (e) { feedback(false, e.message); }
    } },
      h("div", { style: "flex:1;min-width:0" }, h("div", { style: "font-size:17px;font-weight:600" }, S.barOpen ? "Bar open" : "Bar closed"),
        h("div", { class: "hh-s" }, S.barOpen ? "Guests can order · Stagger Inn Wi-Fi has internet" : "Ordering off · Stagger Inn Wi-Fi blocked")),
      h("span", { class: "hh-switch" + (S.barOpen ? " on" : "") }));
    const lvl = S.barOpen ? h("button", { class: "hh-row", style: "width:100%;border:none;background:#1c1c1e;border-radius:14px;color:#fff;margin-top:-2px", onclick: async () => {
      const v = await levelSheet0(st.guest_level, "What can guests order?");
      if (!v) return;
      try { await api("api/service/bar", { method: "POST", body: { open: true, guest_level: v } }); feedback(true, "Guests: " + LEVELS[v]); show("bar"); }
      catch (e) { feedback(false, e.message); }
    } }, h("span", { class: "grow hh-s" }, "Guests can order"), h("span", { style: "font-weight:600" }, (LEVELS[st.guest_level] || "") + " ›")) : null;
    const out = head("Bar").concat([sw, lvl]);
    taps.forEach(t => out.push(h("div", { class: "hh-sec" }, t.name), t.kind === "slushy" ? slushyCard(t, ck.cocktails) : tapCard(t, kegs.wines)));
    // Open wine: what guests see first under "Off the grape". Finish a bottle here to take it off.
    const openW = (menu.open_wines || []).map(id => (menu.wine || []).find(w => w.id === id)).filter(Boolean);
    out.push(h("div", { class: "row between", style: "margin-top:6px" }, h("span", { class: "hh-sec", style: "margin:0" }, "Open wine"),
      h("span", { class: "hh-s" }, openW.length ? "Guests see these first" : "")));
    out.push(openW.length ? h("div", { class: "hh-card" }, openW.map(w => h("div", { class: "hh-row" },
      h("div", { class: "grow" }, h("div", { class: "hh-t" }, title(w)),
        h("div", { class: "hh-s" }, `${w.type_label || (w.colour || "wine").replace(/^./, c => c.toUpperCase())}${w.main_grape ? " · " + w.main_grape : ""} · about ${w.glasses_left} ${w.section === "fizz" ? "flute" : "glass"}${w.glasses_left === 1 ? "" : w.section === "fizz" ? "s" : "es"} left`),
        w.open_days != null ? h("div", { class: "hh-s", style: w.open_state === "past" ? "color:#ff453a" : w.open_state === "last" ? "color:#ff9f0a" : "" },
          (w.open_days < 1 ? "Opened today" : `Opened ${Math.round(w.open_days)} day${Math.round(w.open_days) === 1 ? "" : "s"} ago`)
          + (w.open_state === "past" ? (w.section === "fizz" ? " · probably flat" : " · taste before pouring") : w.open_state === "last" ? " · last good day" : "")) : null),
      h("button", { class: "hh-btn", onclick: async () => {
        if (!(await ask(`Finished with ${title(w)}? It comes off the open list and out of stock.`, "Finished"))) return;
        try { await api("api/bottles/level", { method: "POST", body: { wine_id: w.id, level_ml: 0 } }); feedback(true, title(w), "Bottle finished"); show("bar"); }
        catch (e) { feedback(false, e.message); }
      } }, "Finished")))) : h("div", { class: "hh-note", style: "text-align:left" }, "No wine open. Pouring a glass opens a bottle, and it shows here."));
    out.push(h("div", { class: "row between", style: "margin-top:6px" }, h("span", { class: "hh-sec", style: "margin:0" }, "Cocktails"),
      h("span", { class: "hh-s" }, `${ck.cocktails.filter(c => c.active).length} on the menu`)));
    out.push(ck.cocktails.length ? h("div", { class: "hh-card" }, ck.cocktails.map(c => h("button", { class: "hh-row", onclick: async () => {
      await api(`api/cocktails/${c.id}`, { method: "PATCH", body: { active: !c.active } }); feedback(true, c.name, c.active ? "Off the menu" : "On the menu"); show("bar");
    } },
      h("div", { class: "grow" }, h("div", { class: "hh-t" }, c.name, c.special ? h("span", { class: "hh-pill blue", style: "font-size:11px;padding:2px 8px;margin-left:6px" }, "Special") : null),
        h("div", { class: "hh-s", style: c.available ? "" : "color:#ff9f0a" }, c.available ? c.ingredients.filter(i => i.ml).map(i => i.type).join(", ") : "Can't make now: no " + c.missing.join(", "))),
      h("span", { class: "hh-switch" + (c.active ? " on" : "") })))) : h("div", { class: "hh-note", style: "text-align:left" }, "No cocktails yet. Scan in spirits and mixers, then ask Claude."));
    const gen = h("button", { class: "hh-btn primary big wide", onclick: async () => {
      gen.disabled = true; gen.textContent = "Claude is writing cocktails…";
      try { const r = await api("api/cocktails/generate", { method: "POST", body: { count: 8 } }); feedback(true, r.added ? `${r.added} new cocktails` : "No new cocktails this time"); show("bar"); }
      catch (e) { feedback(false, e.message); gen.disabled = false; gen.textContent = "Ask Claude for new cocktails"; }
    } }, ic("spark", 18, "currentColor", 2.2), "Ask Claude for new cocktails");
    out.push(gen, h("div", { class: "hh-note" }, "Claude only uses what's in stock right now, plus what's ticked below."));
    // In the kitchen: fruit, juice, eggs and so on. Not counted as stock, but cocktails can use them.
    const pan = await api("api/pantry").catch(() => null);
    if (pan) {
      const have = new Set(pan.have);
      const save = async () => { try { await api("api/pantry", { method: "PUT", body: { items: [...have] } }); } catch (e) { feedback(false, e.message); } };
      const chips = h("div", { class: "hh-chips", style: "flex-wrap:wrap" });
      const draw = () => {
        chips.innerHTML = "";
        [...new Set([...pan.suggestions, ...have])].forEach(x => chips.append(h("button", { class: "hh-chip" + (have.has(x) ? " on" : ""), onclick: async () => {
          have.has(x) ? have.delete(x) : have.add(x); draw(); await save();
        } }, x[0].toUpperCase() + x.slice(1))));
        chips.append(h("button", { class: "hh-chip", onclick: () => {
          const inp = h("input", { placeholder: "e.g. passion fruit", style: "width:100%;height:52px;border-radius:14px;border:none;background:#2c2c2e;color:#fff;font-size:18px;padding:0 14px;outline:none;box-sizing:border-box" });
          const sh = sheet("Something else in the kitchen", inp, h("button", { class: "hh-btn primary big wide", onclick: async () => {
            const v = inp.value.trim().toLowerCase(); if (!v) return; sh.close(); have.add(v); if (!pan.suggestions.includes(v)) pan.suggestions.push(v); draw(); await save();
          } }, "Add"));
          setTimeout(() => inp.focus(), 100);
        } }, "+ Add"));
      };
      draw();
      out.push(h("div", { class: "row between", style: "margin-top:6px" }, h("span", { class: "hh-sec", style: "margin:0" }, "In the kitchen"),
        h("span", { class: "hh-s" }, "Tick what you've got")), h("div", { class: "hh-card pad" }, chips),
        h("div", { class: "hh-note" }, "Fruit, juice, eggs and so on: not counted, but cocktails can use them. Untick when you run out."));
    }
    return out;
  }

  function tapCard(t, kegs) {
    const pct = t.item ? Math.max(0, Math.min(100, Math.round(100 * t.left_ml / t.keg_ml))) : 0;
    const card = h("div", { class: "hh-card pad" });
    card.append(t.item
      ? h("div", { style: "display:flex;gap:16px;align-items:center" },
          h("div", { class: "hh-keg" }, h("div", { style: `height:${pct}%` })),
          h("div", { style: "flex:1;min-width:0" }, h("div", { style: "font-size:19px;font-weight:700;line-height:1.2" }, title(t.item)),
            h("div", { class: "hh-big" }, `${(t.left_ml / 1000).toFixed(1)} L`),
            h("div", { class: "hh-s" }, `About ${t.left_pints} pints left`)))
      : h("div", { class: "hh-s", style: "font-size:15px" }, "Nothing on tap. Put a keg on from the store below."));
    if (t.item) card.append(h("div", { class: "hh-grid2" },
      h("button", { class: "hh-btn", onclick: () => litresSheet(t) }, "Set litres"),
      h("button", { class: "hh-btn", onclick: async () => {
        if (!(await ask("Keg finished? Draught comes off the guest menu until a new keg goes on.", "Keg finished"))) return;
        await api(`api/taps/${t.id}`, { method: "PATCH", body: { item_id: 0 } }); feedback(true, "Keg off"); show("bar");
      } }, "Keg finished")));
    card.append(h("div", { class: "hh-s", style: "display:flex;align-items:center;gap:6px" }, ic("scan", 14, "rgba(235,235,245,0.6)", 2.2), `Scan label ${t.code} on the machine to serve`));
    const spare = kegs.reduce((a, k) => a + k.in_stock, 0);
    card.append(h("div", { style: "border-top:0.5px solid rgba(84,84,88,0.6);padding-top:12px;display:flex;flex-direction:column;gap:10px" },
      h("div", { class: "row between hh-s" }, h("span", {}, "Keg store"), h("span", {}, `${spare} spare`)),
      kegs.length ? kegs.map(k => h("div", { class: "row" },
        h("div", { style: "flex:1;min-width:0" }, h("div", { class: "hh-t" }, title(k)), h("div", { class: "hh-s" }, `${k.in_stock} in store`)),
        h("button", { class: "hh-btn small tinted", onclick: async () => {
          const msg = t.item && t.left_ml > 200 ? `Swap to ${title(k)}? About ${(t.left_ml / 1000).toFixed(1)} L is still in the current keg.` : `Put ${title(k)} on the PerfectDraft? One keg comes out of the store.`;
          if (!(await ask(msg, "Put on tap"))) return;
          try { await api(`api/taps/${t.id}`, { method: "PATCH", body: { item_id: k.id, new_keg: true, from_stock: true } }); feedback(true, title(k) + " on tap"); show("bar"); }
          catch (e) { feedback(false, e.message); }
        } }, "Put on tap"))) : h("div", { class: "hh-s" }, "No kegs in the store. Scan one in as a PerfectDraft keg.")));
    return card;
  }
  /* The Ninja SLUSHi: what's in it, glasses left, a new batch, empty. */
  function slushyCard(t, cocktails) {
    const card = h("div", { class: "hh-card pad" });
    const pct = t.item ? Math.max(0, Math.min(100, Math.round(100 * t.left_ml / t.keg_ml))) : 0;
    card.append(t.item
      ? h("div", { style: "display:flex;gap:16px;align-items:center" },
          h("div", { class: "hh-keg slushy" }, h("div", { style: `height:${pct}%` })),
          h("div", { style: "flex:1;min-width:0" }, h("div", { style: "font-size:19px;font-weight:700;line-height:1.2" }, t.item.name),
            h("div", { class: "hh-big" }, `${t.left_glasses} glass${t.left_glasses === 1 ? "" : "es"}`),
            h("div", { class: "hh-s" }, `About ${(t.left_ml / 1000).toFixed(1)} L left`)))
      : h("div", { class: "hh-s", style: "font-size:15px" }, "Empty. Start a batch and it goes on the guest menu."));
    card.append(h("div", { class: "hh-grid2" },
      h("button", { class: "hh-btn" + (t.item ? "" : " primary"), onclick: () => slushyBatch(t, cocktails) }, t.item ? "New batch" : "Start a batch"),
      t.item ? h("button", { class: "hh-btn", onclick: async () => {
        if (!(await ask(`Slushy machine empty? ${t.item.name} comes off the guest menu.`, "It's empty"))) return;
        await api(`api/taps/${t.id}`, { method: "PATCH", body: { empty: true } }); feedback(true, "Slushy machine empty"); show("bar");
      } }, "It's empty") : null));
    if (t.item) {
      const find = h("button", { class: "hh-btn small tinted", onclick: async () => {
        find.disabled = true; find.textContent = "Searching…";
        try {
          const r = await api(`api/taps/${t.id}/picture?choices=1`, { method: "POST" });
          const pick = await pickSheet(r.options);
          if (pick) { await api(`api/taps/${t.id}`, { method: "PATCH", body: { image: pick } }); feedback(true, "Picture chosen", t.item.name); }
          show("bar"); }
        catch (e) { feedback(false, e.message); find.disabled = false; find.textContent = "Find a picture"; }
      } }, t.image ? "Find another picture" : "Find a picture");
      card.append(h("div", { class: "row", style: "gap:12px;align-items:center" },
        t.image ? h("img", { src: "api/labels/" + t.image, alt: "", style: "width:56px;height:56px;border-radius:12px;object-fit:cover" }) : null,
        h("div", { class: "grow hh-s" }, t.image ? "On the guest menu" : "No picture yet; one is being looked for"), find));
    }
    card.append(h("div", { class: "hh-s", style: "display:flex;align-items:center;gap:6px" }, ic("scan", 14, "rgba(235,235,245,0.6)", 2.2), `Scan label ${t.code} on the machine to serve`));
    return card;
  }
  function slushyBatch(t, cocktails) {
    let pick = null;
    const field = "width:100%;height:46px;border-radius:12px;border:none;background:#2c2c2e;color:#fff;font-size:16px;padding:0 14px;outline:none;box-sizing:border-box";
    const name = h("input", { placeholder: "Or type it, e.g. Irn-Bru slushy", style: field });
    const notes = h("input", { placeholder: "A line for the menu (optional)", style: field });
    const litres = h("input", { type: "number", inputmode: "decimal", step: "0.1", min: "0.5", max: "4.5", value: (t.keg_ml / 1000).toFixed(1), style: field + ";text-align:center;font-weight:700" });
    const list = h("div", { class: "hh-card" });
    const draw = () => {
      list.innerHTML = "";
      cocktails.filter(c => c.available).forEach(c => list.append(h("button", { class: "hh-row", onclick: () => { pick = pick === c.id ? null : c.id; if (pick) name.value = ""; draw(); } },
        h("div", { class: "grow" }, h("div", { class: "hh-t" }, c.name), h("div", { class: "hh-s" }, c.ingredients.filter(i => i.ml).map(i => i.type).join(", "))),
        h("span", { class: "hh-switch" + (pick === c.id ? " on" : "") }))));
      if (!list.children.length) list.append(h("div", { class: "hh-row" }, h("div", { class: "hh-s" }, "No cocktails can be made from stock right now.")));
    };
    draw();
    name.addEventListener("input", () => { if (name.value) { pick = null; draw(); } });
    const s = sheet("What's in the slushy machine?",
      h("div", { class: "hh-s" }, "Pick a cocktail and its spirits come off stock, scaled up to the batch. Or type anything."),
      list, name, notes,
      h("div", { class: "hh-s" }, "Litres in the machine (the Ninja SLUSHi takes up to 1.9)"), litres,
      h("button", { class: "hh-btn primary big wide", onclick: async () => {
        const v = parseFloat(litres.value);
        if (!pick && !name.value.trim()) { feedback(false, "Pick a cocktail or type a name"); return; }
        if (isNaN(v) || v < 0.3 || v > 4.5) { feedback(false, "Between 0.3 and 4.5 litres"); return; }
        try {
          const r = await api(`api/taps/${t.id}`, { method: "PATCH", body: { new_keg: true, cocktail_id: pick, label: name.value.trim() || null, notes: notes.value.trim(), keg_ml: Math.round(v * 1000) } });
          s.close(); feedback(true, r.item.name, "In the slushy machine"); show("bar");
        } catch (e) { feedback(false, e.message); }
      } }, "Start the batch"));
  }

  function litresSheet(t) {
    const inp = h("input", { type: "number", inputmode: "decimal", step: "0.1", min: "0", max: "6", value: (t.left_ml / 1000).toFixed(1),
      style: "width:100%;height:64px;border-radius:14px;border:none;background:#2c2c2e;color:#fff;font-size:32px;font-weight:700;text-align:center;outline:none" });
    const s = sheet("Litres left", h("div", { class: "hh-s" }, "Copy the number from the PerfectDraft's screen."), inp,
      h("button", { class: "hh-btn primary big wide", onclick: async () => {
        const v = parseFloat(inp.value);
        if (isNaN(v) || v < 0 || v > 6) { feedback(false, "Between 0 and 6 litres"); return; }
        await api(`api/taps/${t.id}`, { method: "PATCH", body: { adjust_left_ml: Math.round(v * 1000) } }); s.close(); feedback(true, `${v.toFixed(1)} L left`); show("bar");
      } }, "Save"));
    setTimeout(() => inp.focus(), 100);
  }

  /* ---------------------------------------------------------------- live updates */

  async function event(msg) {
    if (msg.type === "orders") {
      await refreshOrders(true);
      if (S.tab === "orders") show("orders");
    }
  }

  function stop() {
    clearInterval(S.poll);
    document.body.classList.remove("hh-body");
  }

  Cel.hh = { start, stop, event };
  Cel.serviceEvent = event;
})();
