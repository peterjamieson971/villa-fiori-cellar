/* Villa Fiori Heating — one page, four tabs: Now, Rooms, Schedule, Settings. */
(() => {
  "use strict";
  const $app = document.getElementById("app");
  const params = new URLSearchParams(location.search);
  const TABLET = (params.get("tablet") || "").startsWith("/") ? params.get("tablet") : "";
  if (TABLET) document.documentElement.classList.add("tab");
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const S = { tab: "now", state: null, therm: [], sched: null, settings: null, hist: [], events: [] };

  // ---------------------------------------------------------------- helpers
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "html") el.innerHTML = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : String(kid));
    return el;
  }
  async function api(path, opts = {}) {
    const r = await fetch(path, { method: opts.method || "GET", headers: opts.body ? { "Content-Type": "application/json" } : {},
      body: opts.body ? JSON.stringify(opts.body) : undefined });
    if (!r.ok) { let d = r.statusText; try { d = (await r.json()).detail || d; } catch (_) {} throw new Error(typeof d === "string" ? d : JSON.stringify(d)); }
    return r.json();
  }
  function toast(msg) { const t = h("div", { class: "toast" }, msg); document.body.append(t); setTimeout(() => t.remove(), 2600); }
  const deg = v => v == null ? "–" : `${Number(v).toFixed(1)}°`;
  const hhmm = ts => new Date(ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  function ago(min) { if (min == null) return "never"; if (min < 1) return "just now"; if (min < 60) return `${min} min ago`; const hrs = Math.round(min / 60); return hrs < 48 ? `${hrs} h ago` : `${Math.round(hrs / 24)} days ago`; }
  const ICON = {
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M12 19l-7-7 7-7"/></svg>',
    flame: '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 2s5 5 5 10a5 5 0 0 1-10 0c0-2 1-3.5 2-4.5 0 2 1 3 2 3 0-3-1-5.5 1-8.5z"/></svg>',
  };

  function goHome() {
    try {
      top.history.pushState(null, "", TABLET);
      top.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    } catch (_) { top.location.href = TABLET; }
  }

  // ---------------------------------------------------------------- data
  async function load(what = ["state", "therm", "sched", "settings", "hist", "events"]) {
    const jobs = {
      state: () => api("api/state").then(r => S.state = r),
      therm: () => api("api/thermometers").then(r => S.therm = r.thermometers),
      sched: () => api("api/schedule").then(r => S.sched = r),
      settings: () => api("api/settings").then(r => S.settings = r),
      hist: () => api("api/history?hours=24").then(r => S.hist = r.samples),
      events: () => api("api/events?limit=40").then(r => S.events = r.events),
    };
    await Promise.all(what.map(w => jobs[w]().catch(e => console.warn(w, e))));
  }

  // ---------------------------------------------------------------- page
  function statusWords(st) {
    if (!st) return ["Starting…", ""];
    const room = st.source_name || "No thermometer";
    if (st.temp == null) return ["No reading", "pill"];
    if (st.mode === "off") return ["Off: the Hive is on its own schedule", "pill"];
    if (st.mode === "watch") return [st.demand ? "Would be heating" : "Warm enough", "pill watch"];
    return st.demand ? ["Heating", "pill heat"] : ["Warm enough", "pill ok"];
  }
  const MODE_WORD = { off: "Off", watch: "Watching", control: "In control" };

  function header() {
    const st = S.state;
    const [word] = statusWords(st);
    const kids = [];
    if (TABLET) kids.push(h("button", { class: "hcard back", onclick: goHome, html: ICON.back + "<span>Back</span>" }));
    kids.push(h("div", { class: "hcard title" }, h("b", {}, "Heating"),
      h("small", {}, st && st.temp != null ? `${st.source_name} ${deg(st.temp)} · ${word}` : word)));
    const mode = st ? st.mode : "watch";
    kids.push(h("button", { class: "hcard mode", onclick: () => { S.tab = "settings"; render(); } },
      h("span", { class: "dot " + mode }), MODE_WORD[mode] || mode));
    const head = h("div", { class: "head" }, kids);
    if (!TABLET) head.style.gridTemplateColumns = "1fr auto";
    return head;
  }

  function tabs() {
    const t = [["now", "Now"], ["rooms", "Rooms"], ["schedule", "Schedule"], ["settings", "Settings"]];
    return h("div", { class: "tabs" }, t.map(([k, label]) => h("button", { class: S.tab === k ? "on" : "", onclick: () => { S.tab = k; render(); } }, label)));
  }

  // ---------------------------------------------------------------- Now
  function viewNow() {
    const st = S.state || {};
    const [word, cls] = statusWords(st);
    const b = st.boiler || {};
    const hero = h("div", { class: "card" },
      h("div", { class: "sec" }, "Now"),
      h("div", { class: "hero" },
        h("div", { class: "big" }, st.temp == null ? "–" : Number(st.temp).toFixed(1), h("small", {}, "°")),
        h("div", {},
          h("div", { class: "room" }, st.source_name ? `${st.source_name}${st.note ? "" : ""}` : "No thermometer"),
          h("div", { style: "margin-top:8px" }, h("span", { class: cls, html: (st.demand ? ICON.flame : "") + word })),
        )),
      h("div", { class: "facts" },
        h("div", { class: "fact" }, h("span", {}, "Target"), h("b", {}, deg(st.target)), h("span", {}, st.target_why === "Schedule" && st.target_until ? `until ${hhmm(st.target_until)}` : (st.target_why || ""))),
        h("div", { class: "fact" }, h("span", {}, "Boiler"), h("b", {}, b.firing ? "Firing" : "Idle"), h("span", {}, b.preset === "boost" ? "Hive boosting" : (b.state ? `Hive ${b.state} at ${deg(b.setpoint)}` : ""))),
        h("div", { class: "fact" }, h("span", {}, "Hall (Hive)"), h("b", {}, deg(b.hall)), h("span", {}, "where the old thermostat reads")),
      ),
      st.note ? h("div", { class: "note" }, st.note) : null,
      st.reason ? h("div", { class: "muted", style: "margin-top:10px;font-size:14px" }, st.reason) : null,
    );

    const ov = st.override && st.override.until * 1000 > Date.now() ? st.override : null;
    const t = st.target || 20;
    const boost = h("div", { class: "card" },
      h("div", { class: "sec" }, ov ? `${ov.label} · until ${hhmm(ov.until)}` : "Warm it up"),
      h("div", { class: "btns" },
        h("button", { class: "btn heat", onclick: () => doBoost(Math.max(21, t), 60) }, `${Math.max(21, t).toFixed(0)}° for 1 hour`),
        h("button", { class: "btn heat", onclick: () => doBoost(Math.max(21, t), 120) }, `${Math.max(21, t).toFixed(0)}° for 2 hours`),
        h("button", { class: "btn", onclick: () => doBoost(Math.round((t + 1) * 2) / 2, null) }, `+1° until the next change`),
        h("button", { class: "btn", onclick: () => doBoost(Math.max(10, Math.round((t - 2) * 2) / 2), null) }, `Cooler until the next change`),
      ),
      ov ? h("button", { class: "btn primary", style: "width:100%;margin-top:10px", onclick: cancelBoost }, "Back to the schedule") : null);

    const right = h("div", {}, chartCard(), eventsCard(8));
    return h("div", { class: "grid2" }, h("div", {}, hero, boost), right);
  }
  async function doBoost(temp, minutes) {
    try { S.state = await api("api/boost", { method: "POST", body: { temp, minutes } }); toast(minutes ? `${temp}° for ${minutes / 60} h` : `${temp}° until the next change`); await load(["events", "hist"]); render(); }
    catch (e) { toast(e.message); }
  }
  async function cancelBoost() { S.state = await api("api/boost", { method: "DELETE" }); await load(["events"]); render(); }

  function chartCard() {
    const rows = S.hist.filter(r => r.temp != null || r.target != null);
    const card = h("div", { class: "card chart" }, h("div", { class: "sec" }, "Last 24 hours"));
    if (rows.length < 2) { card.append(h("div", { class: "muted" }, "The chart fills in as readings come in, one a minute.")); return card; }
    const W = 600, H = 190, P = 26;
    const t0 = Date.now() / 1000 - 24 * 3600, t1 = Date.now() / 1000;
    const vals = rows.flatMap(r => [r.temp, r.target]).filter(v => v != null);
    let lo = Math.floor(Math.min(...vals) - 0.5), hi = Math.ceil(Math.max(...vals) + 0.5);
    if (hi - lo < 4) { const m = (hi + lo) / 2; lo = Math.floor(m - 2); hi = Math.ceil(m + 2); }
    const x = ts => P + (ts - t0) / (t1 - t0) * (W - P - 6);
    const y = v => 8 + (hi - v) / (hi - lo) * (H - 30);
    let bands = "", tempPath = "", tgtPath = "";
    let start = null;
    rows.forEach((r, i) => {
      if (r.demand && start == null) start = r.ts;
      if ((!r.demand || i === rows.length - 1) && start != null) { bands += `<rect x="${x(start)}" y="8" width="${Math.max(1, x(r.ts) - x(start))}" height="${H - 30}" fill="rgba(255,138,61,0.16)"/>`; start = null; }
    });
    rows.forEach((r, i) => { if (r.temp != null) tempPath += `${tempPath ? "L" : "M"}${x(r.ts).toFixed(1)},${y(r.temp).toFixed(1)}`; });
    let prev = null;
    rows.forEach(r => { if (r.target == null) return; tgtPath += prev == null ? `M${x(r.ts).toFixed(1)},${y(r.target).toFixed(1)}` : `L${x(r.ts).toFixed(1)},${y(prev).toFixed(1)}L${x(r.ts).toFixed(1)},${y(r.target).toFixed(1)}`; prev = r.target; });
    let grid = "";
    for (let v = lo; v <= hi; v++) if ((v - lo) % (hi - lo > 8 ? 2 : 1) === 0) grid += `<line x1="${P}" x2="${W - 6}" y1="${y(v)}" y2="${y(v)}" stroke="rgba(255,255,255,0.07)"/><text x="${P - 6}" y="${y(v) + 4}" fill="#8796a8" font-size="11" text-anchor="end">${v}°</text>`;
    for (let k = 0; k <= 24; k += 6) { const ts = t0 + k * 3600; grid += `<text x="${x(ts)}" y="${H - 6}" fill="#8796a8" font-size="11" text-anchor="middle">${hhmm(ts)}</text>`; }
    card.append(h("div", { html: `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${grid}${bands}<path d="${tgtPath}" fill="none" stroke="#64b5f6" stroke-width="2" stroke-dasharray="5 4"/><path d="${tempPath}" fill="none" stroke="#fff" stroke-width="2.2"/></svg>` }),
      h("div", { class: "legend" }, h("span", {}, h("i", { style: "background:#fff" }), "Room"), h("span", {}, h("i", { style: "background:#64b5f6" }), "Target"),
        h("span", {}, h("i", { style: "background:rgba(255,138,61,.6);height:10px" }), "Heat wanted")));
    return card;
  }
  function eventsCard(n) {
    const card = h("div", { class: "card" }, h("div", { class: "sec" }, "What it's been doing"));
    const list = h("div", { class: "list" });
    const evs = S.events.slice(0, n);
    if (!evs.length) list.append(h("div", { class: "muted" }, "Nothing yet."));
    evs.forEach(e => list.append(h("div", { class: "ev" }, h("time", {}, new Date(e.ts * 1000).toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" })), h("span", {}, e.message))));
    card.append(list);
    return card;
  }

  // ---------------------------------------------------------------- Rooms
  function viewRooms() {
    const set = S.settings || {};
    const shown = S.therm.filter(t => t.shown || t.primary || t.fallback);
    const hidden = S.therm.filter(t => !(t.shown || t.primary || t.fallback));
    const row = t => h("div", { class: "item" },
      h("div", { class: "grow" },
        h("div", { class: "t" }, t.name),
        h("div", { class: "s" }, `${t.entity_id} · ${t.fresh ? "updated " + ago(t.age_min) : "not reporting (" + ago(t.age_min) + ")"}`)),
      t.primary ? h("span", { class: "tag primary" }, "Runs the heating") : null,
      t.fallback ? h("span", { class: "tag fallback" }, "Backup") : null,
      !t.fresh ? h("span", { class: "tag stale" }, "Quiet") : null,
      h("div", { class: "temp" }, deg(t.temp)),
      h("div", { class: "row", style: "gap:6px" },
        t.primary ? null : h("button", { class: "btn small primary", disabled: t.temp == null, onclick: () => saveSettings({ primary: t.entity_id }, `${t.name} now runs the heating`) }, "Use"),
        t.primary || t.fallback ? null : h("button", { class: "btn small", onclick: () => saveSettings({ fallback: t.entity_id }, `${t.name} is the backup`) }, "Backup"),
        t.primary || t.fallback ? null : h("button", { class: "btn small", onclick: () => toggleShown(t, false) }, "Hide")));
    const card = h("div", { class: "card" },
      h("div", { class: "sec" }, "Thermometers"),
      h("div", { class: "muted", style: "font-size:14px;margin-bottom:6px" }, "Pick the one that runs the heating. If it stops reporting, the backup takes over. New Zigbee thermometers appear here as soon as they're added to Home Assistant."),
      h("div", { class: "list" }, shown.map(row)));
    const extra = hidden.length ? h("div", { class: "card" }, h("div", { class: "sec" }, "Hidden"),
      h("div", { class: "list" }, hidden.map(t => h("div", { class: "item" }, h("div", { class: "grow" }, h("div", { class: "t" }, t.name), h("div", { class: "s" }, t.entity_id)),
        h("div", { class: "temp" }, deg(t.temp)), h("button", { class: "btn small", onclick: () => toggleShown(t, true) }, "Show"))))) : null;
    return h("div", {}, card, extra);
  }
  async function toggleShown(t, show) {
    const all = S.therm.map(x => x.entity_id);
    let rooms = (S.settings.rooms && S.settings.rooms.length) ? [...S.settings.rooms] : all;
    rooms = show ? [...new Set([...rooms, t.entity_id])] : rooms.filter(e => e !== t.entity_id);
    await saveSettings({ rooms }, show ? `${t.name} shown` : `${t.name} hidden`);
  }
  async function saveSettings(body, msg) {
    try { S.settings = await api("api/settings", { method: "POST", body }); await load(["state", "therm", "events"]); render(); if (msg) toast(msg); }
    catch (e) { toast(e.message); }
  }

  // ---------------------------------------------------------------- Schedule
  const COLD = 14, HOT = 23;
  function tempColour(t) { const f = Math.max(0, Math.min(1, (t - COLD) / (HOT - COLD))); const r = Math.round(60 + f * 195), g = Math.round(130 + (1 - Math.abs(f - .5) * 2) * 40 - f * 40), b = Math.round(230 - f * 190); return `rgb(${r},${g},${b})`; }
  function viewSchedule() {
    const sc = S.sched;
    if (!sc) return h("div", { class: "card" }, "Loading…");
    const today = (new Date().getDay() + 6) % 7;
    const nowAt = sc.now && sc.now.since ? sc.now.since : null;
    const card = h("div", { class: "card" }, h("div", { class: "sec" }, "Weekly schedule"),
      h("div", { class: "muted", style: "font-size:14px;margin-bottom:4px" }, "Each time is when that temperature starts. It holds until the next one, overnight included. Tap a day to change it."));
    const list = h("div", { class: "list" });
    sc.days.forEach(d => {
      const bar = h("div", { class: "bar" });
      const pts = d.points;
      const prevDay = sc.days[(d.day + 6) % 7].points;
      let lastT = prevDay.length ? prevDay[prevDay.length - 1].temp : 16;
      let lastM = 0;
      const mins = a => +a.slice(0, 2) * 60 + +a.slice(3);
      pts.forEach(p => { const m = mins(p.at); if (m > lastM) bar.append(h("span", { style: `width:${(m - lastM) / 14.4}%;background:${tempColour(lastT)}` })); lastM = m; lastT = p.temp; });
      bar.append(h("span", { style: `width:${(1440 - lastM) / 14.4}%;background:${tempColour(lastT)}` }));
      list.append(h("div", { class: "day" + (d.day === today ? " today" : ""), style: "cursor:pointer", onclick: () => editDay(d) },
        h("b", {}, d.name),
        h("div", {}, h("div", { class: "chips" }, pts.length ? pts.map(p => h("span", { class: "chip" + (nowAt && nowAt.day === d.day && nowAt.at === p.at ? " now" : "") }, `${p.at} · ${p.temp.toFixed(1)}°`)) : h("span", { class: "muted" }, "No changes: carries on from the day before")), bar),
        h("button", { class: "btn small" }, "Change")));
    });
    card.append(list);
    return card;
  }
  function editDay(d) {
    let pts = d.points.map(p => ({ ...p }));
    const scrim = h("div", { class: "scrim", onclick: e => { if (e.target === scrim) scrim.remove(); } });
    const sheet = h("div", { class: "sheet" });
    scrim.append(sheet);
    const step = (p, field, delta) => {
      if (field === "temp") p.temp = Math.max(5, Math.min(28, Math.round((p.temp + delta) * 2) / 2));
      else { let m = +p.at.slice(0, 2) * 60 + +p.at.slice(3) + delta; m = (m + 1440) % 1440; p.at = `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`; }
      draw();
    };
    const copyTargets = { "Weekdays": [0, 1, 2, 3, 4], "Weekend": [5, 6], "Every day": [0, 1, 2, 3, 4, 5, 6] };
    function draw() {
      sheet.replaceChildren(
        h("h2", {}, d.name),
        h("div", { class: "muted", style: "margin-bottom:10px" }, "Each row starts a temperature at that time."),
        ...pts.sort((a, b) => a.at.localeCompare(b.at)).map(p => h("div", { class: "pt" },
          h("div", { class: "stepper" }, h("button", { onclick: () => step(p, "at", -15) }, "−"), h("output", {}, p.at), h("button", { onclick: () => step(p, "at", 15) }, "+")),
          h("div", { class: "stepper" }, h("button", { onclick: () => step(p, "temp", -0.5) }, "−"), h("output", { style: `color:${tempColour(p.temp)}` }, `${p.temp.toFixed(1)}°`), h("button", { onclick: () => step(p, "temp", 0.5) }, "+")),
          h("button", { class: "btn small danger", onclick: () => { pts = pts.filter(x => x !== p); draw(); } }, "Remove"))),
        h("button", { class: "btn", style: "width:100%;margin:10px 0", onclick: () => {
          const last = pts.length ? pts[pts.length - 1] : { at: "06:00", temp: 19 };
          let m = Math.min(23 * 60 + 45, +last.at.slice(0, 2) * 60 + +last.at.slice(3) + (pts.length ? 60 : 0));
          pts.push({ at: `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`, temp: pts.length ? 18 : 19 }); draw();
        } }, "+ Add a change"),
        h("div", { class: "btns" },
          h("button", { class: "btn primary", onclick: () => saveDay(d.day, pts, scrim) }, "Save"),
          h("button", { class: "btn", onclick: () => scrim.remove() }, "Cancel")),
        h("div", { class: "sec", style: "margin-top:16px" }, `Copy ${d.name} to`),
        h("div", { class: "btns", style: "grid-template-columns:repeat(3,1fr)" }, Object.entries(copyTargets).map(([label, days]) =>
          h("button", { class: "btn small", onclick: () => copyDay(d.day, pts, days, label, scrim) }, label))));
    }
    draw();
    document.body.append(scrim);
  }
  async function saveDay(day, pts, scrim) {
    try { S.sched = await api(`api/schedule/${day}`, { method: "PUT", body: { points: pts } }); scrim.remove(); await load(["state", "events"]); render(); toast(`${DAYS[day]} saved`); }
    catch (e) { toast(e.message); }
  }
  async function copyDay(day, pts, days, label, scrim) {
    try { await api(`api/schedule/${day}`, { method: "PUT", body: { points: pts } }); S.sched = await api(`api/schedule/${day}/copy`, { method: "POST", body: { days } }); scrim.remove(); await load(["state", "events"]); render(); toast(`Copied to ${label.toLowerCase()}`); }
    catch (e) { toast(e.message); }
  }

  // ---------------------------------------------------------------- Settings
  function viewSettings() {
    const s = S.settings || {};
    const modes = [["off", "Off", "The Hive runs on its own"], ["watch", "Watch", "Works it out, changes nothing"], ["control", "In control", "Runs the boiler"]];
    const modeCard = h("div", { class: "card" }, h("div", { class: "sec" }, "Who's in charge"),
      h("div", { class: "seg" }, modes.map(([k, label, sub]) => h("button", { class: s.mode === k ? "on" : "", onclick: () => setMode(k) }, label, h("small", {}, sub)))),
      h("div", { class: "muted", style: "font-size:14px;margin-top:12px;line-height:1.5" },
        s.mode === "control"
          ? `The Hive is held at ${Number(s.floor).toFixed(0)}° as a safety net. When the chosen room needs heat, the app asks the Hive for a 30-minute boost and keeps renewing it; when the room is warm it cancels the boost. If the app ever stops, the boost runs out and the house sits at ${Number(s.floor).toFixed(0)}°.`
          : s.mode === "watch" ? "Watching: the app decides what it would do and logs it, but the Hive keeps running on its own schedule. A good way to check it behaves before letting it take over."
          : "Off: the app only records temperatures. The Hive runs on its own schedule."));
    const num = (key, label, sub, step, unit, min, max) => h("div", { class: "set" },
      h("div", {}, h("div", { style: "font-weight:600" }, label), h("div", { class: "s" }, sub)),
      h("div", { class: "stepper" },
        h("button", { onclick: () => saveSettings({ [key]: Math.max(min, Math.round((Number(s[key]) - step) * 10) / 10) }) }, "−"),
        h("output", {}, `${Number(s[key]).toFixed(step < 1 ? 1 : 0)}${unit}`),
        h("button", { onclick: () => saveSettings({ [key]: Math.min(max, Math.round((Number(s[key]) + step) * 10) / 10) }) }, "+")));
    const tuning = h("div", { class: "card" }, h("div", { class: "sec" }, "Temperatures and timing"), h("div", { class: "list" },
      num("floor", "Safety net", "What the Hive holds when no room needs heat, and if the app stops", 0.5, "°", 7, 19),
      num("away_temp", "Away", "Target while the house is set to Away", 0.5, "°", 7, 20),
      num("hysteresis", "Comes on", "How far below target before the heat comes on", 0.1, "°", 0.1, 2),
      num("overshoot", "Goes off", "How far above target before it goes off", 0.1, "°", 0, 2),
      num("min_on", "Shortest run", "Once the boiler starts, keep it on at least this long", 1, " min", 2, 30),
      num("min_off", "Shortest rest", "Once it stops, keep it off at least this long", 1, " min", 2, 30),
      num("stale_minutes", "Thermometer timeout", "Ignore a thermometer that hasn't reported for this long", 15, " min", 15, 240)));
    return h("div", { class: "grid2" }, h("div", {}, modeCard), h("div", {}, tuning, h("div", { class: "muted", style: "margin-top:10px;font-size:12px;text-align:right" }, `Version ${S.state ? S.state.version : ""}`)));
  }
  function setMode(k) {
    if (k !== "control") return saveSettings({ mode: k }, k === "off" ? "Off: the Hive is back on its own schedule" : "Watching only");
    const s = S.settings;
    const scrim = h("div", { class: "scrim" });
    scrim.append(h("div", { class: "sheet" },
      h("h2", {}, "Let the app run the heating?"),
      h("p", { class: "muted", style: "line-height:1.5" }, `The Hive will switch to manual at ${Number(s.floor).toFixed(0)}° (the safety net) and the boiler will follow ${S.state && S.state.source_name || "the chosen thermometer"} and the schedule here. Set it back to Watch or Off at any time and the Hive returns to its own schedule.`),
      h("div", { class: "btns" },
        h("button", { class: "btn primary", onclick: () => { scrim.remove(); saveSettings({ mode: "control" }, "The app is now running the heating"); } }, "Yes, take over"),
        h("button", { class: "btn", onclick: () => scrim.remove() }, "Not yet"))));
    document.body.append(scrim);
  }

  // ---------------------------------------------------------------- render
  function render() {
    const view = { now: viewNow, rooms: viewRooms, schedule: viewSchedule, settings: viewSettings }[S.tab]();
    $app.replaceChildren(header(), tabs(), view);
  }

  (async () => {
    $app.append(h("div", { class: "card" }, "Loading the heating…"));
    await load();
    render();
    setInterval(async () => { if (document.querySelector(".scrim")) return; await load(["state", "therm", "hist", "events"]); render(); }, 30000);
  })();
})();
