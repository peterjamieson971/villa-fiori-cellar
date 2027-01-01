/* Villa Fiori Heating — one page, six tabs: Home, Rooms, Plan, Energy, Claude, Settings. */
(() => {
  "use strict";
  const $app = document.getElementById("app");
  const params = new URLSearchParams(location.search);
  // Back only works when the dashboard around us is on the same site (the tablet); on a Nest Hub (cast) it isn't.
  const sameTop = (() => { try { return top === self || !!top.location.href; } catch (_) { return false; } })();
  const TABLET = sameTop && (params.get("tablet") || "").startsWith("/") ? params.get("tablet") : "";
  if (TABLET) document.documentElement.classList.add("tab");
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const S = { tab: "home", state: null, therm: [], rads: [], pend: {}, sched: null, settings: null, hist: [], events: [], energy: null, claude: null, ask: "" };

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
  const WORDS = ["no", "one", "two", "three", "four", "five", "six"];
  const nw = n => WORDS[Number(n)] || String(n);
  const deg = v => v == null ? "–" : `${Number(v).toFixed(1)}°`;
  const hhmm = ts => new Date(ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  function ago(min) { if (min == null) return "never"; if (min < 1) return "just now"; if (min < 60) return `${min} min ago`; const hrs = Math.round(min / 60); return hrs < 48 ? `${hrs} h ago` : `${Math.round(hrs / 24)} days ago`; }
  const P = {
    back: '<path d="M19 12H5M12 19l-7-7 7-7"/>',
    radiator: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 6v12M11 6v12M15 6v12M19 18v2M5 18v2"/>',
    thermo: '<path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z"/><path d="M12 9v7"/>',
    rooms: '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/><path d="M10 20v-5h4v5"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    cog: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    power: '<path d="M12 3v9"/><path d="M6.3 7.3a8 8 0 1 0 11.4 0"/>',
    flame: '<path d="M12 22a6 6 0 0 0 6-6c0-4-3-6.5-4-10-1.5 2-2 3.5-2 5.5C10.5 10 10 8.5 10 7c-2.5 2-4 5-4 9a6 6 0 0 0 6 6z"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    up: '<path d="M12 19V5M5 12l7-7 7 7"/>',
    down: '<path d="M12 5v14M19 12l-7 7-7-7"/>',
    check: '<circle cx="12" cy="12" r="10" fill="#4caf50" stroke="none"/><path d="M7 12.5l3.2 3.2L17 9" stroke="#fff"/>',
    undo: '<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
    star: '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
    lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    unlock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/>',
    spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
    chat: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.4A8 8 0 1 1 21 12z"/>',
    eyeoff: '<path d="M3 3l18 18"/><path d="M10.6 5.1A10.6 10.6 0 0 1 12 5c6.5 0 10 7 10 7a17.7 17.7 0 0 1-3.2 4.2M6.6 6.6C3.8 8.4 2 12 2 12s3.5 7 10 7a9.7 9.7 0 0 0 4.4-1"/>',
  };
  const ic = (name, size = 24, color = "currentColor", width = 2) =>
    `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round">${P[name]}</svg>`;
  const icEl = (name, size, color, width) => { const s = document.createElement("span"); s.className = "ic"; s.innerHTML = ic(name, size, color, width); return s; };

  function goHome() {
    try {
      top.history.pushState(null, "", TABLET);
      top.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    } catch (_) { top.location.href = TABLET; }
  }

  // ---------------------------------------------------------------- data
  async function load(what = ["state", "therm", "rads", "sched", "settings", "hist", "events", "energy", "claude"]) {
    const jobs = {
      state: () => api("api/state").then(r => S.state = r),
      therm: () => api("api/thermometers").then(r => S.therm = r.thermometers),
      rads: () => api("api/radiators").then(r => S.rads = r.rooms),
      sched: () => api("api/schedule").then(r => S.sched = r),
      settings: () => api("api/settings").then(r => S.settings = r),
      hist: () => api("api/history?hours=24").then(r => S.hist = r.samples),
      events: () => api("api/events?limit=40").then(r => S.events = r.events),
      energy: () => api("api/energy?days=14").then(r => S.energy = r),
      claude: () => api("api/claude").then(r => S.claude = r),
    };
    await Promise.all(what.map(w => jobs[w]().catch(e => console.warn(w, e))));
  }

  // ---------------------------------------------------------------- page
  function statusWords(st) {
    if (!st) return ["Starting…", "pill"];
    if (!st.using_rooms && st.temp == null) return ["No reading", "pill"];
    if (st.mode === "off") return ["Hive in charge", "pill"];
    return st.demand ? [st.mode === "control" ? "Heating" : "Would heat", "pill heat"] : ["Warm enough", "pill ok"];
  }
  const MODE = { off: ["Off", "power", "#90a4ae"], watch: ["Watching", "eye", "#ffb74d"], control: ["In control", "radiator", "#81c784"] };

  function header() {
    const st = S.state;
    const [word] = statusWords(st);
    const mode = st ? st.mode : "watch";
    const [mword, micon, mcol] = MODE[mode] || MODE.watch;
    const kids = [];
    if (TABLET) kids.push(h("button", { class: "hcard tile", onclick: goHome }, icEl("back", 26, "#fff", 2.4), h("span", {}, "Back")));
    kids.push(h("div", { class: "hcard title" }, icEl("radiator", 30, "#ff8a3d", 1.8),
      h("div", {}, h("b", {}, "Heating"), h("small", {}, st && st.using_rooms ? `Rooms deciding · ${(st.rooms_wanting || []).length} of ${st.rooms_counted} want heat · ${word}`
        : st && st.temp != null ? `${st.source_name} ${deg(st.temp)} · ${word}` : word))));
    kids.push(h("button", { class: "hcard tile", onclick: () => { S.tab = "settings"; render(); } }, icEl(micon, 26, mcol, 2.2), h("span", {}, mword)));
    const head = h("div", { class: "head" }, kids);
    if (!TABLET) head.style.gridTemplateColumns = "1fr 150px";
    return head;
  }

  function tabs() {
    const t = [["home", "Home", "rooms"], ["rooms", "Rooms", "radiator"], ["plan", "Plan", "calendar"], ["energy", "Energy", "flame"], ["claude", "Claude", "spark"], ["settings", "Settings", "cog"]];
    return h("div", { class: "nav" }, t.map(([k, label, icon]) => h("button", { class: "navtile" + (S.tab === k ? " on" : ""), onclick: () => { S.tab = k; render(); } },
      S.tab === k ? icEl("check", 24, "none", 2.4) : icEl(icon, 22, "#cfe3ff", 2), h("span", {}, label))));
  }

  // ---------------------------------------------------------------- Now
  function viewNow() {
    const st = S.state || {};
    const [word, cls] = statusWords(st);
    const b = st.boiler || {};
    const watching = st.mode === "watch";
    const hero = st.using_rooms ? roomsHero(st, word, cls, b, watching) : h("div", { class: "card hero" },
      h("div", { class: "hero-top" },
        h("div", {},
          h("div", { class: "sec" }, st.source_name || "No thermometer"),
          h("div", { class: "big" }, st.temp == null ? "–" : Number(st.temp).toFixed(1), h("small", {}, "°"))),
        h("div", { class: "hero-side" },
          h("span", { class: cls }, st.demand ? icEl("flame", 16, "currentColor", 2.4) : null, word),
          watching ? h("div", { class: "muted", style: "font-size:13px;margin-top:6px" }, "Watching only: the Hive is unchanged") : null)),
      h("div", { class: "facts" },
        fact("thermo", "#64b5f6", "Target", deg(st.target), st.target_why === "Schedule" ? (st.target_until ? `until ${hhmm(st.target_until)}` : "schedule") : (st.target_why || "")),
        fact("flame", b.firing ? "#ff8a3d" : "#90a4ae", "Boiler", b.firing ? "Firing" : "Idle", b.preset === "boost" ? "Hive boosting" : (b.state ? `Hive ${b.state} · ${deg(b.setpoint)}` : "")),
        fact("rooms", "#cfd8dc", "Hall (Hive)", deg(b.hall), "old thermostat")),
      st.note ? h("div", { class: "note" }, st.note) : null,
      st.reason ? h("div", { class: "muted", style: "margin-top:10px;font-size:14px" }, st.reason) : null);

    const ov = st.override && st.override.until * 1000 > Date.now() ? st.override : null;
    if (st.using_rooms) return h("div", { class: "grid2" }, h("div", {}, hero, radsCard(st), guestCard()), h("div", {}, todayCard(), claudeHomeCard(), eventsCard(6)));
    const t = st.target || 20, warm = Math.max(21, Math.round(t));
    const boost = h("div", { class: "card" },
      h("div", { class: "sec" }, ov ? `${ov.label} · until ${hhmm(ov.until)}` : "Quick changes"),
      h("div", { class: "tiles4" },
        bigTile("flame", "#ff8a3d", `${warm}° for 1 hour`, "Boost", () => doBoost(warm, 60)),
        bigTile("clock", "#ff8a3d", `${warm}° for 2 hours`, "Boost", () => doBoost(warm, 120)),
        bigTile("up", "#64b5f6", `${(Math.round((t + 1) * 2) / 2).toFixed(1)}°`, "Warmer till next change", () => doBoost(Math.round((t + 1) * 2) / 2, null)),
        bigTile("down", "#4dd0e1", `${Math.max(10, Math.round((t - 2) * 2) / 2).toFixed(1)}°`, "Cooler till next change", () => doBoost(Math.max(10, Math.round((t - 2) * 2) / 2), null))),
      ov ? h("button", { class: "btn primary", style: "width:100%;margin-top:10px", onclick: cancelBoost }, icEl("undo", 20, "#fff"), "Back to the schedule") : null);

    return h("div", { class: "grid2" }, h("div", {}, hero, radsCard(st), boost, roomsCard(st.rooms || [])), h("div", {}, chartCard(), eventsCard(6)));
  }
  function roomsHero(st, word, cls, b, watching) {
    const want = st.rooms_wanting || [];
    const shut = (st.radiators || []).filter(r => r.stuck);
    return h("div", { class: "card hero" },
      ...shut.map(r => h("button", { class: "valvewarn", onclick: () => { S.tab = "rooms"; render(); } }, icEl("radiator", 20, "#ffb74d", 2),
        h("span", {}, h("b", {}, `Check the ${r.name} radiator valve`), h("small", {}, r.stuck_why + ". The boiler isn't running for it.")))),
      h("div", { class: "hero-top" },
        h("div", {},
          h("div", { class: "sec" }, "Rooms deciding"),
          h("div", { class: "big" }, String(want.length), h("small", { style: "font-size:22px" }, ` of ${st.rooms_counted} rooms want heat`))),
        h("div", { class: "hero-side" },
          h("span", { class: cls }, st.demand ? icEl("flame", 16, "currentColor", 2.4) : null, word),
          watching ? h("div", { class: "muted", style: "font-size:13px;margin-top:6px" }, "Watching only: the Hive is unchanged") : null)),
      h("div", { class: "facts" },
        fact("rooms", "#ff8a3d", "Main rooms", st.main_wanting.length ? st.main_wanting.join(", ") : "None cold", "any one turns the boiler on"),
        fact("thermo", "#64b5f6", "Smaller rooms", st.minor_wanting.length ? st.minor_wanting.join(", ") : "None cold", (st.floor_wanting || []).length ? `${st.floor_wanting.join(", ")} cold, not counted` : `boiler waits until ${nw(st.min_minor_rooms)} of these are cold${st.minor_floor ? `, or one drops below ${st.minor_floor}°` : ""}`),
        fact("flame", b.firing ? "#ff8a3d" : "#90a4ae", "Boiler", b.firing ? "Firing" : "Idle", b.preset === "boost" ? "Hive boosting" : (b.state ? `Hive ${b.state} · hall ${deg(b.hall)}` : ""))),
      st.note ? h("div", { class: "note" }, st.note) : null,
      st.reason ? h("div", { class: "muted", style: "margin-top:10px;font-size:14px" }, st.reason) : null);
  }
  function radsCard(st) {
    const rads = (S.rads && S.rads.length ? S.rads : st.radiators || []).filter(r => r.has_valve || r.counted || r.off);
    if (!rads.length) return null;
    const asking = rads.filter(r => r.wants_heat).map(r => r.name);
    const offN = rads.filter(r => r.off).length;
    return h("div", { class: "card" },
      h("div", { class: "sec" }, asking.length ? `Asking for heat: ${asking.join(", ")}` : "No room is asking for heat"),
      h("div", { class: "rtiles" }, ...rads.map(r => h("button", { class: "rtile" + (r.wants_heat ? " heat" : "") + (r.off ? " off" : "") + (r.manual ? " manual" : "") + (r.low_battery.length || r.stuck ? " low" : ""), onclick: () => { S.tab = "rooms"; render(); } },
        h("b", {}, r.name, r.kind === "main" ? h("span", { class: "dot", title: "Main room" }) : null),
        h("small", {}, r.off ? `${deg(r.temp)} · heating off` : r.manual ? `${deg(r.temp)} · held at ${deg(r.target)}` : r.occupied === false ? `${deg(r.temp)} · not in use` : !r.has_valve ? `${deg(r.temp)} · plan ${deg(r.plan)}${r.wants_heat ? " · wants heat" : ""}` : r.valve_ok ? `${deg(r.temp)} · set ${deg(r.target)}${r.stuck ? " · valve shut" : r.wants_heat ? " · wants heat" : r.heating ? " · valve open" : ""}` : "Valve not answering")))),
      h("div", { class: "muted", style: "font-size:12px;margin-top:8px" }, st.using_rooms
        ? `A cold main room (dotted) turns the boiler on by itself. Smaller rooms only turn it on once ${nw(st.min_minor_rooms)} of them are cold${st.minor_floor ? `, or if one drops below ${st.minor_floor}°` : ""}.${offN ? ` ${offN === 1 ? "One room has" : nw(offN).replace(/^./, c => c.toUpperCase()) + " rooms have"} heating off.` : ""} Tap a room to change it.`
        : `Each valve looks after its own room. The boiler follows ${st.source_name || "the chosen thermometer"}.`));
  }
  function roomsCard(rooms) {
    if (!rooms.length) return null;
    return h("div", { class: "card" },
      h("div", { class: "sec" }, "Rooms in use · watching only"),
      h("div", { class: "rtiles" }, ...rooms.map(r => h("div", { class: "rtile" + (r.in_use ? " on" : "") + (r.set_back ? " back" : "") },
        h("b", {}, r.room),
        h("small", {}, r.in_use ? `In use · ${r.on[0] || ""}` : r.set_back ? `Empty ${r.idle_min} min · would turn down` : `Nothing on${r.idle_min ? " · " + r.idle_min + " min" : ""}`)))));
  }
  function guestCard() {
    const rooms = S.rads.filter(r => r.occupied_entity);
    if (!rooms.length) return null;
    return h("div", { class: "card" }, h("div", { class: "sec" }, "Guest rooms"),
      h("div", { class: "btns" }, rooms.map(r => h("button", { class: "btn" + (r.occupied ? " primary" : ""), onclick: () => setOccupied(r, !r.occupied) },
        icEl(r.occupied ? "check" : "power", 20, r.occupied ? "none" : "#90a4ae", 2.2), `${r.name}: ${r.occupied ? "in use" : "empty"}`))),
      h("div", { class: "muted", style: "font-size:12px;margin-top:8px" }, `An empty guest room sits at ${deg((S.settings || {}).guest_empty)}. Tap to change.`));
  }
  function todayCard() {
    const e = S.energy, t = e && e.today;
    const days = e ? e.days.filter(d => !d.partial && d.gas_kwh != null) : [];
    const avg = days.length ? days.slice(-7).reduce((a, d) => a + d.gas_kwh, 0) / Math.min(7, days.length) : null;
    const b = (S.state || {}).boiler || {};
    return h("div", { class: "card" }, h("div", { class: "sec" }, "Today so far"),
      h("div", { class: "facts" },
        fact("flame", "#ff8a3d", "Gas", t && t.gas_kwh != null ? `${Math.round(t.gas_kwh)} kWh` : "–", avg != null ? `daily average ${Math.round(avg)} kWh` : ""),
        fact("clock", "#64b5f6", "Boiler on", t && t.boiler_h != null ? `${t.boiler_h.toFixed(1)} h` : "–", b.firing ? "firing now" : "idle now"),
        fact("thermo", "#4dd0e1", "Outside", t && t.outside != null ? deg(t.outside) : "–", "average today")),
      h("button", { class: "btn small", style: "width:100%;margin-top:10px", onclick: () => { S.tab = "energy"; render(); } }, "See the last two weeks"));
  }
  async function setOccupied(r, on) {
    try { await api(`api/radiators/${r.slug}/occupied`, { method: "POST", body: { on } }); toast(`${r.name}: ${on ? "in use" : "empty, set back"}`); await load(["rads", "state", "events"]); render(); }
    catch (e) { toast(e.message); }
  }
  async function setEnabled(r, on) {
    try { await api(`api/radiators/${r.slug}/enabled`, { method: "POST", body: { on } }); toast(on ? `${r.name}: heating on` : `${r.name}: heating off, held at ${deg((S.settings || {}).room_off_temp || 16)}`); await load(["rads", "state", "settings", "events"]); render(); }
    catch (e) { toast(e.message); }
  }
  async function setManual(r, on) {
    try { await api(`api/radiators/${r.slug}/manual`, { method: "POST", body: { on } }); toast(on ? `${r.name}: held manually` : `${r.name}: back to the plan (${deg(r.plan)})`); await load(["rads", "state", "settings", "events"]); render(); }
    catch (e) { toast(e.message); }
  }
  async function setLock(r, on) {
    try { await api(`api/radiators/${r.slug}/lock`, { method: "POST", body: { on } }); toast(`${r.name}: dial ${on ? "locked" : "unlocked"}`); setTimeout(async () => { await load(["rads", "events"]); render(); }, 1500); }
    catch (e) { toast(e.message); }
  }
  async function setAllLocks(on) {
    try { const r = await api("api/locks", { method: "POST", body: { on } }); toast(`${r.count} valve dials ${on ? "locked" : "unlocked"}`); setTimeout(async () => { await load(["rads", "events"]); render(); }, 2000); }
    catch (e) { toast(e.message); }
  }
  async function setSensor(r, entity_id) {
    try { await api(`api/radiators/${r.slug}/sensor`, { method: "POST", body: { entity_id: entity_id || null } }); toast(`${r.name}: thermometer changed`); await load(["rads", "state", "settings", "events"]); render(); }
    catch (e) { toast(e.message); }
  }
  function fact(icon, col, label, value, sub) {
    return h("div", { class: "fact" }, h("div", { class: "row", style: "gap:8px" }, icEl(icon, 18, col, 2.2), h("span", {}, label)), h("b", {}, value), h("small", {}, sub || ""));
  }
  function bigTile(icon, col, title, sub, fn) {
    return h("button", { class: "btile", onclick: fn }, icEl(icon, 26, col, 2.2), h("b", {}, title), h("small", {}, sub));
  }
  async function doBoost(temp, minutes) {
    try { S.state = await api("api/boost", { method: "POST", body: { temp, minutes } }); toast(minutes ? `${temp}° for ${minutes / 60} h` : `${temp}° until the next change`); await load(["events", "hist"]); render(); }
    catch (e) { toast(e.message); }
  }
  async function cancelBoost() { S.state = await api("api/boost", { method: "DELETE" }); await load(["events"]); render(); }

  function chartCard() {
    const rows = S.hist.filter(r => r.temp != null || r.target != null);
    const card = h("div", { class: "card chart" });
    if (rows.length < 3) { card.append(h("div", { class: "sec" }, "Temperature"), h("div", { class: "empty" }, icEl("thermo", 28, "#64b5f6"), h("div", {}, "The chart fills in as readings come in, one a minute."))); return card; }
    const now = Date.now() / 1000;
    const span = Math.min(24 * 3600, Math.max(2 * 3600, now - rows[0].ts));
    card.append(h("div", { class: "sec" }, span >= 23 * 3600 ? "Last 24 hours" : `Since ${hhmm(now - span)}`));
    const W = 600, H = 190, Pd = 30;
    const t0 = now - span, t1 = now;
    const vis = rows.filter(r => r.ts >= t0);
    const vals = vis.flatMap(r => [r.temp, r.target]).filter(v => v != null);
    let lo = Math.floor(Math.min(...vals) - 0.5), hi = Math.ceil(Math.max(...vals) + 0.5);
    if (hi - lo < 4) { const m = (hi + lo) / 2; lo = Math.floor(m - 2); hi = Math.ceil(m + 2); }
    const x = ts => Pd + (ts - t0) / (t1 - t0) * (W - Pd - 6);
    const y = v => 8 + (hi - v) / (hi - lo) * (H - 30);
    let bands = "", tempPath = "", tgtPath = "", start = null, prev = null;
    vis.forEach((r, i) => {
      if (r.demand && start == null) start = r.ts;
      if ((!r.demand || i === vis.length - 1) && start != null) { bands += `<rect x="${x(start)}" y="8" width="${Math.max(1.5, x(r.ts) - x(start))}" height="${H - 30}" fill="rgba(255,138,61,0.18)"/>`; start = null; }
      if (r.temp != null) tempPath += `${tempPath ? "L" : "M"}${x(r.ts).toFixed(1)},${y(r.temp).toFixed(1)}`;
      if (r.target != null) { tgtPath += prev == null ? `M${x(r.ts).toFixed(1)},${y(r.target).toFixed(1)}` : `L${x(r.ts).toFixed(1)},${y(prev).toFixed(1)}L${x(r.ts).toFixed(1)},${y(r.target).toFixed(1)}`; prev = r.target; }
    });
    let grid = "";
    const stepV = hi - lo > 8 ? 2 : 1;
    for (let v = lo; v <= hi; v += stepV) grid += `<line x1="${Pd}" x2="${W - 6}" y1="${y(v)}" y2="${y(v)}" stroke="rgba(255,255,255,0.07)"/><text x="${Pd - 6}" y="${y(v) + 4}" fill="#8796a8" font-size="11" text-anchor="end">${v}°</text>`;
    const stepH = span > 12 * 3600 ? 6 : span > 6 * 3600 ? 3 : 1;
    const first = Math.ceil(t0 / (stepH * 3600)) * stepH * 3600;
    for (let ts = first; ts <= t1; ts += stepH * 3600) grid += `<text x="${x(ts)}" y="${H - 6}" fill="#8796a8" font-size="11" text-anchor="middle">${hhmm(ts)}</text>`;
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

  // ---------------------------------------------------------------- Rooms (radiators)
  function viewRads() {
    const st = S.state || {};
    const head = h("div", { class: "card", style: "margin-bottom:12px" },
      h("div", { class: "row" }, icEl("radiator", 22, "#ff8a3d"),
        h("div", { class: "grow muted", style: "font-size:14px" }, st.strategy === "rooms"
          ? `Each room asks for heat when it drops below its target. Switch a room off and it is held at ${deg((S.settings || {}).room_off_temp || 16)} and never turns the boiler on. ${st.mode === "control" ? "" : "Watching only for now: the Hive is unchanged. "}New valves and thermostats appear here by themselves.`
          : `Each radiator valve keeps its room at the temperature set here. The boiler runs from ${st.source_name || "the chosen thermometer"}, so a radiator only warms up while the boiler is on.`)));
    const lockable = S.rads.filter(r => r.locked != null), nLocked = lockable.filter(r => r.locked).length;
    if (lockable.length) head.append(h("div", { class: "row", style: "margin-top:12px;padding-top:12px;border-top:1px solid var(--line)" },
      icEl(nLocked === lockable.length ? "lock" : "unlock", 20, nLocked ? "#81c784" : "#90a4ae", 2),
      h("div", { class: "grow" }, h("div", { style: "font-weight:600" }, `Valve dials: ${nLocked === lockable.length ? "all locked" : nLocked === 0 ? "all unlocked" : `${nLocked} of ${lockable.length} locked`}`),
        h("div", { class: "muted", style: "font-size:13px;margin-top:2px" }, "A locked valve ignores its own dial and buttons. The app and the screens can still change it.")),
      h("button", { class: "btn small" + (nLocked < lockable.length ? " primary" : ""), disabled: nLocked === lockable.length, onclick: () => setAllLocks(true) }, icEl("lock", 16), "Lock all"),
      h("button", { class: "btn small", disabled: nLocked === 0, onclick: () => setAllLocks(false) }, icEl("unlock", 16), "Unlock all")));
    if (!S.rads.length) return h("div", {}, head, h("div", { class: "card" }, "No radiator valves or room thermostats yet."));
    return h("div", {}, head, h("div", { class: "tgrid" }, S.rads.map(radTile)));
  }
  function radTile(r) {
    const tag = r.off ? h("span", { class: "tag" }, "Heating off") : r.manual && !r.wants_heat ? h("span", { class: "tag manual" }, "Held manually") : !r.has_valve ? (r.wants_heat ? h("span", { class: "tag heat" }, "Wants heat") : h("span", { class: "tag" }, "No valve yet"))
      : !r.valve_ok ? h("span", { class: "tag stale" }, "Valve not answering")
      : r.stuck ? h("span", { class: "tag stale" }, "Cold, valve shut")
      : r.wants_heat ? h("span", { class: "tag heat" }, "Wants heat") : r.heating ? h("span", { class: "tag heat" }, "Valve open") : h("span", { class: "tag" }, "Warm enough");
    const borrowedName = r.borrowed ? ((S.therm.find(t => t.entity_id === r.borrowed) || {}).name || r.borrowed) : "";
    const where = r.where === "thermostat" ? (r.borrowed ? `Using ${borrowedName}` : `Room thermostat${r.humidity != null ? ` · ${Math.round(r.humidity)}% humidity` : ""}`)
      : r.where === "radiator" ? (r.has_thermostat ? "Thermostat quiet, reading at the radiator" : "Read at the radiator (no room thermostat)")
      : "No reading";
    const kids = [
      h("div", { class: "row" }, icEl("radiator", 22, r.heating ? "#ff8a3d" : "#cfd8dc", 2), h("div", { class: "grow" }, h("div", { class: "t" }, r.name)), tag,
        h("button", { class: "switch" + (r.off ? "" : " on"), title: r.off ? "Turn heating on" : "Turn heating off", onclick: () => setEnabled(r, !!r.off) }, h("i", {}))),
      h("div", { class: "ttemp" }, r.temp == null ? "–" : Number(r.temp).toFixed(1), h("small", {}, "°")),
      h("div", { class: "s" }, where)];
    if (r.stuck) kids.push(h("div", { class: "s bad", style: "margin-top:6px" }, r.stuck_why + ". The boiler isn't running for it."));
    if (r.occupied_entity) kids.push(h("div", { class: "rad-kind" },
      h("span", { class: "s" }, r.occupied ? "Room in use: follows the plan" : `Room empty: held at ${deg((S.settings || {}).guest_empty)}`),
      h("button", { class: "btn small" + (r.occupied ? " primary" : ""), onclick: () => setOccupied(r, !r.occupied) }, r.occupied ? "In use" : "Empty")));
    if (r.has_valve && r.valve_ok && !r.off) {
      const val = S.pend[r.slug] != null ? S.pend[r.slug] : r.target;
      const out = h("output", {}, deg(val));
      const bump = d => {
        const cur = S.pend[r.slug] != null ? S.pend[r.slug] : (r.target != null ? r.target : 19);
        S.pend[r.slug] = Math.max(5, Math.min(30, Math.round((cur + d) * 2) / 2));
        out.textContent = deg(S.pend[r.slug]);
        clearTimeout(r._t); r._t = setTimeout(() => sendTarget(r), 1200);
      };
      kids.push(h("div", { class: "rad-set" }, h("span", { class: "s" }, "Radiator set to"),
        h("div", { class: "stepper" }, h("button", { onclick: () => bump(-0.5) }, "−"), out, h("button", { onclick: () => bump(0.5) }, "+"))));
      if (r.has_thermostat && !r.linked) kids.push(h("div", { class: "s" }, "Not yet using the room thermostat"));
      if (r.plan != null) kids.push(h("div", { class: "s", style: "margin-top:6px" }, r.manual
        ? `Held manually at ${deg(r.target)} · the plan would be ${deg(r.plan)} (${r.plan_label})`
        : r.override
        ? `Changed by hand · the plan (${deg(r.plan)}) takes over${r.plan_until ? " at " + hhmm(r.plan_until) : " later"}`
        : `Plan ${deg(r.plan)} · ${r.plan_label}${r.plan_until ? " until " + hhmm(r.plan_until) : ""}`));
      kids.push(h("div", { class: "rad-kind" },
        h("span", { class: "s" }, r.manual ? "Manual: stays as you set it until you hand it back" : "Plan: a change by hand lasts until the next plan change"),
        h("button", { class: "btn small" + (r.manual ? " manual" : ""), onclick: () => setManual(r, !r.manual) }, r.manual ? "Back to plan" : "Hold manually")));
      const PROF = { main: "Main room plan", standard: "Standard plan", guest: "Guest room plan", primary: "Primary suite plan" };
      kids.push(h("div", { class: "rad-kind" }, h("span", { class: "s" }, PROF[r.profile] || "Plan"),
        h("select", { class: "sel", onchange: e => setProfile(r, e.target.value) }, Object.entries(PROF).map(([k, v]) => { const o = h("option", { value: k }, v.replace(" plan", "")); if (k === r.profile) o.selected = true; return o; }))));
      kids.push(h("div", { class: "rad-kind" },
        h("span", { class: "s" }, r.kind === "main" ? "Turns the boiler on by itself when cold" : r.kind === "floor" ? `Only turns the boiler on below ${deg((S.settings || {}).minor_floor)} by day, ${deg((S.settings || {}).minor_floor_night ?? (S.settings || {}).minor_floor)} at night. Warms up when the boiler is on for other rooms` : "The boiler waits until other smaller rooms are cold too"),
        h("select", { class: "sel", onchange: e => setKind(r, e.target.value) }, Object.entries(KINDS).map(([k, v]) => { const o = h("option", { value: k }, v); if (k === r.kind) o.selected = true; return o; }))));
    }
    if (r.off && r.plan != null) kids.push(h("div", { class: "s", style: "margin-top:8px" }, `Held at ${deg(r.plan)} and never turns the boiler on. Switch on to go back to its plan.`));
    const opts = [h("option", { value: "" }, r.has_thermostat && !r.borrowed ? "Its own thermostat" : r.has_valve ? "Its own (valve reading)" : "Its own")]
      .concat(S.therm.filter(t => t.entity_id !== r.thermostat || r.borrowed).map(t => { const o = h("option", { value: t.entity_id }, `${t.name} ${deg(t.temp)}`); if (t.entity_id === r.borrowed) o.selected = true; return o; }));
    if (r.locked != null) kids.push(h("div", { class: "rad-kind" },
      h("span", { class: "s" }, r.locked ? "Dial on the valve: locked" : "Dial on the valve: unlocked, anyone can turn it"),
      h("button", { class: "btn small" + (r.locked ? " locked" : ""), onclick: () => setLock(r, !r.locked) }, icEl(r.locked ? "lock" : "unlock", 16), r.locked ? "Locked" : "Lock")));
    if (r.has_valve) kids.push(h("div", { class: "rad-kind" }, h("span", { class: "s" }, "Judged by"),
      h("select", { class: "sel", onchange: e => setSensor(r, e.target.value) }, opts)));
    if (!r.has_valve && r.sensor_only && !r.off && r.plan != null) kids.push(h("div", { class: "s", style: "margin-top:10px" },
      `No valve yet, so its radiator is always open. Asks for heat against its plan: ${deg(r.plan)} · ${r.plan_label}${r.plan_until ? " until " + hhmm(r.plan_until) : ""}`));
    if (r.low_battery.length) kids.push(h("div", { class: "s bad", style: "margin-top:6px" }, `Battery low: ${r.low_battery.map(k => k === "valve" ? "valve" : "thermostat").join(" and ")}`));
    else if (Object.keys(r.battery).length) kids.push(h("div", { class: "s", style: "margin-top:6px" }, "Battery " + Object.entries(r.battery).map(([k, b]) => `${k === "valve" ? "valve" : "thermostat"} ${Math.round(b)}%`).join(" · ")));
    return h("div", { class: "ttile" + (r.heating ? " heating" : "") + (r.off ? " off" : "") }, kids);
  }
  async function setProfile(r, prof) {
    const p = { ...(S.settings.room_profiles || {}) };
    p[r.slug] = prof;
    await saveSettings({ room_profiles: p }, `${r.name} now follows the ${prof} plan`);
    await load(["rads"]); render();
  }
  const KINDS = { main: "Main room", minor: "Smaller room", floor: "Only when very cold" };
  async function setKind(r, kind) {
    const kinds = { ...(S.settings.room_kinds || {}) };
    kinds[r.slug] = kind;
    await saveSettings({ room_kinds: kinds }, `${r.name}: ${KINDS[kind].toLowerCase()}`);
    await load(["rads"]); render();
  }
  async function sendTarget(r) {
    const temp = S.pend[r.slug];
    if (temp == null) return;
    try {
      await api(`api/radiators/${r.slug}/target`, { method: "POST", body: { temp } });
      toast(`${r.name} radiator set to ${temp.toFixed(1)}°`);
      setTimeout(async () => { delete S.pend[r.slug]; await load(["rads", "events"]); render(); }, 4000);
    } catch (e) { delete S.pend[r.slug]; toast(e.message); render(); }
  }

  // ---------------------------------------------------------------- Thermometers
  function viewRoomsThermo() {
    const shown = S.therm.filter(t => t.shown || t.primary || t.fallback);
    const hidden = S.therm.filter(t => !(t.shown || t.primary || t.fallback));
    const tile = t => h("div", { class: "ttile" + (t.primary ? " primary" : "") },
      h("div", { class: "row" },
        icEl("thermo", 22, t.primary ? "#64b5f6" : "#cfd8dc", 2),
        h("div", { class: "grow" }, h("div", { class: "t" }, t.name)),
        t.primary ? h("span", { class: "tag primary" }, "Runs the heating") : t.fallback ? h("span", { class: "tag fallback" }, "Backup") : null),
      h("div", { class: "ttemp" }, t.temp == null ? "–" : Number(t.temp).toFixed(1), h("small", {}, "°")),
      h("div", { class: "s" }, t.fresh ? `Reported ${ago(t.age_min)}` : h("span", { class: "bad" }, `Not reporting · ${ago(t.age_min)}`)),
      t.primary ? h("div", { class: "s", style: "margin-top:10px" }, "The heating follows this one.") :
      h("div", { class: "tacts" },
        h("button", { class: "btn small primary", disabled: t.temp == null, onclick: () => saveSettings({ primary: t.entity_id }, `${t.name} now runs the heating`) }, icEl("star", 16, "#fff"), "Use"),
        t.fallback ? null : h("button", { class: "btn small", onclick: () => saveSettings({ fallback: t.entity_id }, `${t.name} is the backup`) }, icEl("shield", 16), "Backup"),
        t.fallback ? null : h("button", { class: "btn small", onclick: () => toggleShown(t, false) }, icEl("eyeoff", 16), "Hide")));
    const head = h("div", { class: "card", style: "margin-bottom:12px" },
      h("div", { class: "row" }, icEl("thermo", 22, "#64b5f6"),
        h("div", { class: "grow muted", style: "font-size:14px" }, (S.settings && S.settings.strategy === "rooms") ? "The rooms decide when the boiler runs. The thermometer chosen here is only used if no room is reporting, with its own backup behind it." : "Choose the thermometer that runs the heating, and a backup in case it goes quiet. New Zigbee thermometers appear here by themselves.")));
    const grid = h("div", { class: "tgrid" }, shown.map(tile));
    const extra = hidden.length ? h("div", { class: "card", style: "margin-top:12px" }, h("div", { class: "sec" }, `Hidden (${hidden.length})`),
      h("div", { class: "chips" }, hidden.map(t => h("button", { class: "chip btnchip", onclick: () => toggleShown(t, true) }, `${t.name} ${deg(t.temp)} · Show`)))) : null;
    return h("div", {}, head, grid, extra);
  }
  async function toggleShown(t, show) {
    let hidden = [...(S.settings.hidden || [])];
    hidden = show ? hidden.filter(e => e !== t.entity_id) : [...new Set([...hidden, t.entity_id])];
    await saveSettings({ hidden }, show ? `${t.name} shown` : `${t.name} hidden`);
  }
  async function saveSettings(body, msg) {
    try { S.settings = await api("api/settings", { method: "POST", body }); await load(["state", "therm", "events"]); render(); if (msg) toast(msg); }
    catch (e) { toast(e.message); }
  }

  // ---------------------------------------------------------------- Schedule
  const COLD = 14, HOT = 23;
  function tempColour(t) { const f = Math.max(0, Math.min(1, (t - COLD) / (HOT - COLD))); const r = Math.round(60 + f * 195), g = Math.round(130 + (1 - Math.abs(f - .5) * 2) * 40 - f * 40), b = Math.round(230 - f * 190); return `rgb(${r},${g},${b})`; }
  function planCard() {
    const s = S.settings || {}, st = S.state || {};
    const save = (body, msg) => saveSettings(body, msg).then(() => load(["rads"]).then(render));
    const tstep = (key, delta) => { let m = +s[key].slice(0, 2) * 60 + +s[key].slice(3) + delta; m = (m + 1440) % 1440;
      save({ [key]: `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}` }); };
    const trow = (key, label, sub) => h("div", { class: "set" }, h("div", {}, h("div", { style: "font-weight:600" }, label), h("div", { class: "s" }, sub)),
      h("div", { class: "stepper" }, h("button", { onclick: () => tstep(key, -15) }, "−"), h("output", {}, s[key]), h("button", { onclick: () => tstep(key, 15) }, "+")));
    const crow = (key, label, sub, min = 7, max = 25) => h("div", { class: "set" }, h("div", {}, h("div", { style: "font-weight:600" }, label), h("div", { class: "s" }, sub)),
      h("div", { class: "stepper" }, h("button", { onclick: () => save({ [key]: Math.max(min, Number(s[key]) - 0.5) }) }, "−"),
        h("output", { style: `color:${tempColour(Number(s[key]))}` }, `${Number(s[key]).toFixed(1)}°`),
        h("button", { onclick: () => save({ [key]: Math.min(max, Number(s[key]) + 0.5) }) }, "+")));
    return h("div", { class: "card", style: "margin-bottom:12px" },
      h("div", { class: "row", style: "justify-content:space-between" }, h("div", { class: "sec", style: "margin:0" }, "Comfort plan"),
        h("button", { class: "btn small", onclick: () => save({ plan_on: !s.plan_on }, s.plan_on ? "Comfort plan off: radiators left as set" : "Comfort plan on") }, s.plan_on ? "On · turn off" : "Off · turn on")),
      h("div", { class: "muted", style: "font-size:13px;margin:6px 0 4px" }, st.mode === "control"
        ? "The app sets every radiator to its room's plan. A change made by hand, or by a guest, holds until the next change in the plan."
        : "Watching: rooms are judged against this plan, but the radiators are left as they are until the app is in control."),
      h("div", { class: "grid2", style: "gap:16px" },
        h("div", { class: "list" },
          trow("day_from", "Day starts", "Comfortable from"), trow("night_from", "Night starts", "Allowed to cool from"),
          crow("main_day", "Main rooms, day", "Majlis, office, snug, dining"), crow("main_night", "Main rooms, night", "Overnight"),
          crow("other_day", "Other rooms, day", "Kitchen, hall, utility, bar and the rest"), crow("other_night", "Other rooms, night", "Overnight")),
        h("div", { class: "list" },
          crow("guest_empty", "Guest room, empty", "A guest room switched to empty (on Home or Rooms)", 7, 20),
          crow("room_off_temp", "Room with heating off", "Held here, and never turns the boiler on", 7, 20),
          trow("primary_morning_from", "Primary suite warm-up from", "Morning"), trow("primary_morning_to", "Primary suite warm-up until", "Morning"),
          crow("primary_morning", "Primary suite, warm-up", "Morning"), crow("primary_day", "Primary suite, rest of day", "Kept cool"), crow("primary_night", "Primary suite, night", "Overnight"))),
      h("div", { class: "sec", style: "margin-top:14px" }, "Frost floors for smaller rooms"),
      h("div", { class: "list" },
        crow("minor_floor", "Day", "A smaller room colder than this turns the boiler on by itself", 0, 18),
        crow("minor_floor_night", "Night", "The same overnight. Lower saves gas", 0, 18)));
  }
  function viewSchedule() {
    const sc = S.sched;
    if (!sc) return h("div", { class: "card" }, "Loading…");
    const today = (new Date().getDay() + 6) % 7;
    const nowMin = new Date().getHours() * 60 + new Date().getMinutes();
    const mins = a => +a.slice(0, 2) * 60 + +a.slice(3);
    const card = h("div", { class: "card" },
      h("div", { class: "day scalerow" }, h("div", { class: "sec", style: "margin:0" }, (S.state && S.state.using_rooms) ? "Backup thermometer schedule" : "Weekly schedule"),
        h("div", { class: "scale" }, ["00:00", "06:00", "12:00", "18:00", "24:00"].map((t, i) => h("span", { style: `left:${i * 25}%` }, t))), h("div", {})));
    const list = h("div", { class: "list" });
    sc.days.forEach(d => {
      const bar = h("div", { class: "tbar" });
      const prevDay = sc.days[(d.day + 6) % 7].points;
      let lastT = prevDay.length ? prevDay[prevDay.length - 1].temp : 16, lastM = 0;
      const seg = (from, to, t) => { if (to <= from) return; const w = (to - from) / 14.4; bar.append(h("span", { style: `width:${w}%;background:${tempColour(t)}` }, w > 6 ? `${t.toFixed(t % 1 ? 1 : 0)}°` : "")); };
      d.points.forEach(p => { const m = mins(p.at); seg(lastM, m, lastT); lastM = m; lastT = p.temp; });
      seg(lastM, 1440, lastT);
      if (d.day === today) bar.append(h("i", { class: "nowmark", style: `left:${nowMin / 14.4}%` }));
      list.append(h("button", { class: "day" + (d.day === today ? " today" : ""), onclick: () => editDay(d) },
        h("div", {}, h("b", {}, d.name), h("div", { class: "s" }, d.points.length ? d.points.map(p => p.at).join(" · ") : "Carries on from the day before")),
        bar,
        icEl("cog", 20, "#8796a8", 2)));
    });
    card.append(list, h("div", { class: "muted", style: "font-size:13px;margin-top:8px" }, (S.state && S.state.using_rooms) ? "Only used if the rooms stop reporting. Each change holds until the next one. Tap a day to change it." : "Each change holds until the next one, overnight included. Tap a day to change it."));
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

  // ---------------------------------------------------------------- Energy
  function viewEnergy() {
    const e = S.energy;
    if (!e) return h("div", { class: "card" }, "Loading…");
    if (!e.gas_entity) return h("div", { class: "card" }, "No gas meter found in Home Assistant.");
    const d = e.days;
    const W = 640, H = 230, L = 34, R = 34, T = 10, B = 34;
    const maxG = Math.max(40, ...d.map(x => x.gas_kwh || 0)) * 1.1;
    const temps = d.map(x => x.outside).filter(v => v != null);
    const tlo = Math.floor(Math.min(0, ...temps)), thi = Math.ceil(Math.max(12, ...temps));
    const bw = (W - L - R) / d.length;
    const yG = v => T + (1 - v / maxG) * (H - T - B), yT = v => T + (thi - v) / (thi - tlo) * (H - T - B);
    let svg = "";
    for (let g = 0; g <= maxG; g += maxG > 150 ? 50 : 25) svg += `<line x1="${L}" x2="${W - R}" y1="${yG(g)}" y2="${yG(g)}" stroke="rgba(255,255,255,.07)"/><text x="${L - 5}" y="${yG(g) + 4}" fill="#8796a8" font-size="11" text-anchor="end">${g}</text>`;
    for (let t = tlo; t <= thi; t += 4) svg += `<text x="${W - R + 5}" y="${yT(t) + 4}" fill="#4dd0e1" font-size="11">${t}°</text>`;
    let line = "";
    d.forEach((x, i) => {
      const cx = L + i * bw + bw / 2;
      if (x.gas_kwh != null) svg += `<rect x="${(L + i * bw + bw * .15).toFixed(1)}" y="${yG(x.gas_kwh).toFixed(1)}" width="${(bw * .7).toFixed(1)}" height="${(H - B - yG(x.gas_kwh)).toFixed(1)}" rx="3" fill="${x.partial ? "rgba(255,138,61,.4)" : "#ff8a3d"}"/>`;
      if (x.outside != null) line += `${line ? "L" : "M"}${cx.toFixed(1)},${yT(x.outside).toFixed(1)}`;
      if (i % 2 === (d.length - 1) % 2) svg += `<text x="${cx}" y="${H - 14}" fill="#8796a8" font-size="11" text-anchor="middle">${x.label.slice(0, 3)}</text><text x="${cx}" y="${H - 2}" fill="#8796a8" font-size="10" text-anchor="middle">${x.label.slice(4)}</text>`;
    });
    svg += `<path d="${line}" fill="none" stroke="#4dd0e1" stroke-width="2.2"/>`;
    const full = d.filter(x => !x.partial && x.gas_kwh != null);
    const wk = full.slice(-7), prev = full.slice(-14, -7);
    const sum = (a, k) => a.reduce((s, x) => s + (x[k] || 0), 0);
    const per = a => { const hd = sum(a, "hdd"); return hd >= 5 ? sum(a, "gas_kwh") / hd : null; };
    const pw = per(wk), pp = prev.length >= 6 ? per(prev) : null;
    const change = pw != null && pp != null ? Math.round((pw / pp - 1) * 100) : null;
    const chart = h("div", { class: "card chart" }, h("div", { class: "sec" }, "Gas each day against outside temperature"),
      h("div", { html: `<svg viewBox="0 0 ${W} ${H}" style="height:240px">${svg}</svg>` }),
      h("div", { class: "legend" }, h("span", {}, h("i", { style: "background:#ff8a3d;height:10px" }), "Gas, kWh"), h("span", {}, h("i", { style: "background:#4dd0e1" }), "Outside, average"),
        h("span", {}, h("i", { style: "background:rgba(255,138,61,.4);height:10px" }), "Today so far")));
    const summary = h("div", { class: "card" }, h("div", { class: "sec" }, "Is it saving gas?"),
      h("div", { class: "facts" },
        fact("flame", "#ff8a3d", "Last 7 days", wk.length ? `${Math.round(sum(wk, "gas_kwh"))} kWh` : "–", wk.length ? `${Math.round(sum(wk, "gas_kwh") / wk.length)} kWh a day` : ""),
        fact("thermo", "#4dd0e1", "Per cold degree", pw != null ? `${pw.toFixed(1)} kWh` : "–", "gas for each degree below 15.5° outside"),
        fact("clock", change == null ? "#90a4ae" : change <= 0 ? "#81c784" : "#ef9a9a", "Against the week before", change == null ? "–" : `${change > 0 ? "+" : ""}${change}%`, change == null ? `needs two full weeks (${full.length} days so far)` : change === 0 ? "about the same for the weather" : change < 0 ? "less gas for the weather" : "more gas for the weather")),
      h("div", { class: "muted", style: "font-size:13px;margin-top:10px" }, "Colder days always use more gas, so the fair comparison is gas per cold degree: it takes the weather out of it."));
    const rows = h("div", { class: "list" }, d.slice().reverse().map(x => h("div", { class: "ev" },
      h("time", { style: "min-width:96px" }, x.label), h("span", { class: "grow" }, x.gas_kwh != null ? `${Math.round(x.gas_kwh)} kWh` : "–"),
      h("span", { class: "muted", style: "min-width:90px" }, x.boiler_h != null ? `boiler ${x.boiler_h.toFixed(1)} h` : ""),
      h("span", { class: "muted", style: "min-width:60px;text-align:right" }, x.outside != null ? deg(x.outside) : ""))));
    return h("div", { class: "grid2" }, h("div", {}, chart, summary), h("div", {}, h("div", { class: "card" }, h("div", { class: "sec" }, "Day by day"), rows)));
  }

  // ---------------------------------------------------------------- Claude
  const OPEN = ["open", "acknowledged"];
  const when = ts => new Date(ts * 1000).toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" });
  function claudeHomeCard() {
    const c = S.claude; if (!c) return null;
    const open = c.items.filter(i => OPEN.includes(i.status));
    const last = c.reviews.find(r => r.ok);
    return h("div", { class: "card claude-home", onclick: () => { S.tab = "claude"; render(); } },
      h("div", { class: "row" }, icEl("spark", 22, "#b39ddb", 2), h("div", { class: "sec grow", style: "margin:0" }, "Claude"),
        open.length ? h("span", { class: "tag manual" }, `${open.length} for you`) : h("span", { class: "tag" }, "Nothing for you")),
      h("div", { style: "margin-top:8px;font-size:15px" }, c.running ? "Thinking about the heating now…" : last ? last.headline : "No review yet."),
      last ? h("div", { class: "muted", style: "font-size:12px;margin-top:4px" }, `Last review ${when(last.ts)}`) : null);
  }
  function nextReview(c) {
    if (!c.on || !c.hours.length) return "Scheduled reviews are off";
    const now = new Date(); const hrs = [...c.hours].sort((a, b) => a - b);
    const nh = hrs.find(x => x > now.getHours() || (x === now.getHours() && now.getMinutes() < 5));
    return nh != null ? `next at ${String(nh).padStart(2, "0")}:05` : `next tomorrow at ${String(hrs[0]).padStart(2, "0")}:05`;
  }
  async function askClaude(q) {
    try { await api("api/claude/review", { method: "POST", body: { question: q || null } }); S.ask = ""; await load(["claude"]); render(); pollClaude(); }
    catch (e) { toast(e.message); }
  }
  let polling = false;
  async function pollClaude() {
    if (polling) return; polling = true;
    for (let i = 0; i < 80; i++) { await new Promise(r => setTimeout(r, 3000)); await load(["claude"]); if (!S.claude.running) break; if (S.tab === "claude") render(); }
    polling = false; await load(["claude", "events", "settings", "rads", "state"]); render();
  }
  async function setItem(it, status, reason) {
    try { await api(`api/claude/items/${it.id}`, { method: "POST", body: { status, reason } });
      toast({ applied: "Applied", done: "Marked done", dismissed: "Dismissed, Claude will know why", acknowledged: "On your list" }[status] || "Saved");
      await load(["claude", "settings", "rads", "state", "events"]); render(); }
    catch (e) { toast(e.message); }
  }
  function dismissSheet(it) {
    let reason = "";
    const scrim = h("div", { class: "scrim", onclick: e => { if (e.target === scrim) scrim.remove(); } });
    const input = h("input", { class: "txt", placeholder: "Or say why in your own words", oninput: e => { reason = e.target.value; } });
    const quick = ["Not worth it", "Already sorted", "Comfort matters more here", "The data is misleading", "Not now, maybe later"];
    scrim.append(h("div", { class: "sheet" },
      h("h2", {}, "Dismiss"), h("div", { class: "muted", style: "margin-bottom:12px" }, it.title),
      h("div", { class: "chips", style: "margin-bottom:12px" }, quick.map(q => h("button", { class: "chip btnchip", onclick: () => { input.value = q; reason = q; } }, q))),
      input,
      h("div", { class: "muted", style: "font-size:12px;margin:8px 0 14px" }, "Claude sees this reason at its next review, so it won't raise the same thing again."),
      h("div", { class: "btns" },
        h("button", { class: "btn primary", onclick: () => { if (!reason.trim()) return toast("Say why first"); scrim.remove(); setItem(it, "dismissed", reason.trim()); } }, "Dismiss"),
        h("button", { class: "btn", onclick: () => scrim.remove() }, "Cancel"))));
    document.body.append(scrim); input.focus();
  }
  function itemCard(it) {
    const isTodo = it.kind === "todo";
    const acts = [];
    if (!isTodo && it.change) acts.push(h("button", { class: "btn small primary", onclick: () => setItem(it, "applied") }, "Apply"));
    if (isTodo && it.status === "open") acts.push(h("button", { class: "btn small", onclick: () => setItem(it, "acknowledged") }, "Got it"));
    if (isTodo || !it.change) acts.push(h("button", { class: "btn small" + (isTodo && it.status === "acknowledged" ? " primary" : ""), onclick: () => setItem(it, "done") }, "Done"));
    acts.push(h("button", { class: "btn small", onclick: () => dismissSheet(it) }, "Dismiss"));
    return h("div", { class: "citem" + (it.priority === "high" ? " high" : "") },
      h("div", { class: "row", style: "gap:8px" },
        h("span", { class: "tag" + (isTodo ? " todo" : " manual") }, isTodo ? "Job for you" : "Suggestion"),
        it.priority === "high" ? h("span", { class: "tag stale" }, "Important") : null,
        it.status === "acknowledged" ? h("span", { class: "tag primary" }, "On your list") : null,
        h("span", { class: "grow" }), h("span", { class: "muted", style: "font-size:12px" }, when(it.ts))),
      h("div", { class: "t", style: "margin-top:8px" }, it.title),
      it.why ? h("div", { class: "s", style: "margin-top:4px" }, it.why) : null,
      it.change_text ? h("div", { class: "chg" }, icEl("cog", 14, "#b39ddb", 2), ` Will change: ${it.change_text}`) : (!isTodo ? h("div", { class: "s", style: "margin-top:6px;font-style:italic" }, "Advice only: the app can't do this itself") : null),
      h("div", { class: "cacts" }, acts));
  }
  const DONE = { applied: ["You applied", "#81c784"], done: ["You did", "#81c784"], dismissed: ["You dismissed", "#ef9a9a"], resolved: ["Claude closed", "#b39ddb"] };
  function viewClaude() {
    const c = S.claude;
    if (!c) return h("div", { class: "card" }, "Loading…");
    const open = c.items.filter(i => OPEN.includes(i.status)).sort((a, b) => (b.priority === "high") - (a.priority === "high") || b.ts - a.ts);
    const closed = c.items.filter(i => !OPEN.includes(i.status));
    const last = c.reviews.find(r => r.ok);
    const q = h("input", { class: "txt grow", placeholder: "Ask Claude about the heating, e.g. why is the utility so cold?", value: S.ask,
      oninput: e => { S.ask = e.target.value; }, onkeydown: e => { if (e.key === "Enter" && !c.running) askClaude(S.ask.trim()); } });
    const top = h("div", { class: "card", style: "margin-bottom:12px" },
      h("div", { class: "row" }, icEl("spark", 26, "#b39ddb", 2),
        h("div", { class: "grow" }, h("div", { style: "font-weight:600;font-size:17px" }, c.running ? "Claude is thinking about the heating…" : last ? last.headline : "Claude hasn't reviewed the heating yet"),
          h("div", { class: "s" }, `${last ? "Last review " + when(last.ts) + " · " : ""}${nextReview(c)}. Claude suggests; nothing changes until you apply it.`)),
        h("button", { class: "btn small primary", disabled: c.running, onclick: () => askClaude(null) }, c.running ? "Thinking…" : "Review now")),
      h("div", { class: "row", style: "margin-top:12px" }, q, h("button", { class: "btn small", disabled: c.running, onclick: () => S.ask.trim() ? askClaude(S.ask.trim()) : toast("Type a question first") }, icEl("chat", 16), "Ask")));
    const forYou = h("div", { class: "card" }, h("div", { class: "sec" }, open.length ? `For you · ${open.length}` : "For you"),
      open.length ? h("div", { class: "clist" }, open.map(itemCard)) : h("div", { class: "empty" }, icEl("check", 26, "none"), h("div", {}, "Nothing to do. Claude will add jobs and suggestions here.")));
    // timeline: reviews and how each item was handled, newest first
    const tl = [];
    c.reviews.forEach(r => tl.push({ ts: r.ts, kind: "review", r }));
    closed.forEach(i => tl.push({ ts: i.resolved_ts || i.ts, kind: "item", i }));
    tl.sort((a, b) => b.ts - a.ts);
    const raised = {}; c.items.forEach(i => { (raised[i.review_id] = raised[i.review_id] || []).push(i); });
    const TRIG = { scheduled: "Scheduled review", "on request": "Review on request", asked: "You asked" };
    const entries = tl.slice(0, 40).map(e => {
      if (e.kind === "item") {
        const [verb, col] = DONE[e.i.status] || ["Updated", "#cfd8dc"];
        return h("div", { class: "tl small" }, h("i", { class: "dot2", style: `background:${col}` }),
          h("div", {}, h("div", { class: "s" }, when(e.ts)), h("div", {}, h("b", {}, `${verb}: `), e.i.title),
            e.i.reason ? h("div", { class: "s" }, e.i.status === "resolved" ? e.i.reason.replace(/^Claude: /, "") : `Reason: ${e.i.reason}`) : null));
      }
      const r = e.r;
      if (!r.ok) return h("div", { class: "tl" }, h("i", { class: "dot2", style: "background:#ef5350" }),
        h("div", {}, h("div", { class: "s" }, `${when(r.ts)} · ${TRIG[r.trigger] || r.trigger}`), h("div", {}, "The review didn't work: ", h("span", { class: "muted" }, r.error || "no reply"))));
      const lk = r.looked_at || {};
      return h("div", { class: "tl" }, h("i", { class: "dot2", style: "background:#b39ddb" }),
        h("div", { class: "grow" },
          h("div", { class: "s" }, `${when(r.ts)} · ${TRIG[r.trigger] || r.trigger}${r.question ? ": “" + r.question + "”" : ""}`),
          h("div", { class: "t", style: "margin:4px 0" }, r.headline),
          r.answer ? h("div", { class: "answer" }, r.answer) : null,
          (r.thinking || []).length ? h("ul", { class: "think" }, r.thinking.map(t => h("li", {}, t))) : null,
          r.decision ? h("div", { class: "s", style: "margin-top:6px" }, h("b", { style: "color:#e1bee7" }, "Decision: "), r.decision) : null,
          (raised[r.id] || []).length ? h("div", { class: "chips", style: "margin-top:8px" }, raised[r.id].map(i => h("span", { class: "chip" }, (i.kind === "todo" ? "Job: " : "Suggested: ") + i.title))) : null,
          h("div", { class: "s", style: "margin-top:6px;font-size:11px" }, `Looked at ${lk.rooms || 0} rooms, ${lk.gas_days || 0} days of gas, ${lk.events || 0} recent events and ${lk.past_answers || 0} of your earlier answers · ${Math.round((r.ms || 0) / 100) / 10} s`)));
    });
    if (c.running) entries.unshift(h("div", { class: "tl" }, h("i", { class: "dot2 pulse", style: "background:#b39ddb" }), h("div", {}, h("div", { class: "s" }, "Now"), h("div", {}, "Reading the rooms, the boiler, two weeks of gas and your earlier answers…"))));
    const thinking = h("div", { class: "card" }, h("div", { class: "sec" }, "Claude's thinking"),
      entries.length ? h("div", { class: "tlist" }, entries) : h("div", { class: "empty" }, icEl("spark", 26, "#b39ddb"), h("div", {}, "Tap Review now for Claude's first look at the heating.")));
    if (c.running) pollClaude();
    return h("div", {}, top, h("div", { class: "grid2" }, h("div", {}, forYou), h("div", {}, thinking)));
  }

  // ---------------------------------------------------------------- Settings
  function viewSettings() {
    const s = S.settings || {};
    const modes = [["off", "Off", "The Hive runs on its own", "power", "#90a4ae"], ["watch", "Watch", "Works it out, changes nothing", "eye", "#ffb74d"], ["control", "In control", "Runs the boiler", "radiator", "#81c784"]];
    const modeCard = h("div", { class: "card" }, h("div", { class: "sec" }, "Who's in charge"),
      h("div", { class: "seg" }, modes.map(([k, label, sub, icon, col]) => h("button", { class: s.mode === k ? "on" : "", onclick: () => setMode(k) },
        s.mode === k ? icEl("check", 26, "none") : icEl(icon, 26, col, 2.2), label, h("small", {}, sub)))),
      h("div", { class: "muted", style: "font-size:14px;margin-top:12px;line-height:1.5" },
        s.mode === "control"
          ? `The Hive is held at ${Number(s.floor).toFixed(0)}° as a safety net. When ${s.strategy === "rooms" ? "the rooms need" : "the chosen room needs"} heat, the app asks the Hive for a 30-minute boost and keeps renewing it; when the room is warm it cancels the boost. If the app ever stops, the boost runs out and the house sits at ${Number(s.floor).toFixed(0)}°.`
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
      num("hysteresis", "Comes on (backup)", "Backup thermometer: how far below target before the heat comes on", 0.1, "°", 0.1, 2),
      num("overshoot", "Goes off (backup)", "Backup thermometer: how far above target before it goes off", 0.1, "°", 0, 2),
      num("min_on", "Shortest run", "Once the boiler starts, keep it on at least this long", 1, " min", 2, 30),
      num("min_off", "Shortest rest", "Once it stops, keep it off at least this long", 1, " min", 2, 30),
      num("stale_minutes", "Thermometer timeout", "Ignore a thermometer that hasn't reported for this long", 15, " min", 15, 240)));
    const strat = h("div", { class: "card" }, h("div", { class: "sec" }, "What decides when the boiler runs"),
      h("div", { class: "seg", style: "grid-template-columns:1fr 1fr" }, [["rooms", "The rooms", "Each room asks for heat", "radiator", "#ff8a3d"], ["thermometer", "One thermometer", "The old way, as a backup", "thermo", "#64b5f6"]].map(([k, label, sub, icon, col]) =>
        h("button", { class: (s.strategy || "rooms") === k ? "on" : "", onclick: () => saveSettings({ strategy: k }, k === "rooms" ? "Rooms now decide" : "One thermometer now decides") },
          (s.strategy || "rooms") === k ? icEl("check", 26, "none") : icEl(icon, 26, col, 2.2), label, h("small", {}, sub)))),
      h("div", { class: "list", style: "margin-top:10px" },
        num("min_minor_rooms", "Smaller rooms needed", "How many smaller rooms must be cold before the boiler comes on for them (when no main room needs heat)", 1, "", 1, 6),
        num("room_hysteresis", "Room comes on", "How far below its target a room is before it asks for heat", 0.1, "°", 0.1, 2),
        num("room_overshoot", "Room goes off", "How far above its target a room is before it stops asking", 0.1, "°", 0, 2)));
    const claudeCard = h("div", { class: "card" }, h("div", { class: "sec" }, "Claude's reviews"),
      h("div", { class: "set" }, h("div", {}, h("div", { style: "font-weight:600" }, s.review_on === false ? "Off" : `On at ${(s.review_hours || []).map(x => String(x).padStart(2, "0") + ":05").join(", ")}`),
        h("div", { class: "s" }, "Claude looks over the heating and suggests changes. It never changes anything itself.")),
        h("button", { class: "btn small", onclick: () => saveSettings({ review_on: s.review_on === false }, s.review_on === false ? "Claude's reviews on" : "Claude's reviews off") }, s.review_on === false ? "Turn on" : "Turn off")));
    return h("div", {},
      h("div", { class: "grid2" }, h("div", {}, modeCard, strat), h("div", {}, tuning, claudeCard)),
      h("div", { class: "sec", style: "margin:18px 0 0" }, "Backup: one thermometer and a weekly schedule"),
      h("div", { style: "margin-top:12px" }, viewRoomsThermo()),
      h("div", { style: "margin-top:12px" }, viewSchedule()),
      h("div", { class: "muted", style: "margin-top:10px;font-size:12px;text-align:right" }, `Version ${S.state ? S.state.version : ""}`));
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
    const view = { home: viewNow, rooms: viewRads, plan: () => h("div", {}, planCard()), energy: viewEnergy, claude: viewClaude, settings: viewSettings }[S.tab]();
    $app.replaceChildren(header(), tabs(), view);
  }

  (async () => {
    $app.append(h("div", { class: "card" }, "Loading the heating…"));
    await load();
    render();
    setInterval(async () => { if (document.querySelector(".scrim")) return; if (S.tab === "claude" && document.activeElement && document.activeElement.classList.contains("txt")) return; if (Object.keys(S.pend).length) return; await load(["state", "therm", "rads", "hist", "events"]); if (S.tab === "energy" || S.tab === "home") await load(["energy"]); if (S.tab === "claude" || S.tab === "home") await load(["claude"]); render(); }, 30000);
  })();
})();
