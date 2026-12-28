/* Villa Fiori floor plan: the house in 3D (or flat), each room coloured by heat, lights or TV & music. Live data
   from /api/house every 20 s; lights switch from here, room targets change via the heating app's room API. */
(() => {
  "use strict";
  const params = new URLSearchParams(location.search);
  // Back only works when the dashboard around us is on the same site (the tablet); on a Nest Hub (cast) it isn't.
  const sameTop = (() => { try { return top === self || !!top.location.href; } catch (_) { return false; } })();
  const TABLET = sameTop && (params.get("tablet") || "").startsWith("/") ? params.get("tablet") : "";
  if (TABLET) document.documentElement.classList.add("tab");
  const $ = id => document.getElementById(id);
  const S = { data: null, floor: "ground", layer: params.get("layer") || "heat", view: "3d", angle: 0, sel: "snug", busy: {}, pend: {} };
  const SCALE = { ground: { d3: 0.84, flat: 0.78 }, first: { d3: 1.12, flat: 1.08 } };
  const WALL = 26;
  const TAN = Math.tan(28 * Math.PI / 180), COS = Math.cos(28 * Math.PI / 180);

  async function api(path, body) {
    const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
    if (!r.ok) { let d = r.statusText; try { d = (await r.json()).detail || d; } catch (_) {} throw new Error(d); }
    return r.json();
  }
  function toast(m) { const t = document.createElement("div"); t.className = "toast"; t.textContent = m; document.body.append(t); setTimeout(() => t.remove(), 2600); }
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const hhmm = ts => new Date(ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const cap = s => s ? s[0].toUpperCase() + s.slice(1) : "";
  const deg = v => v == null ? "–" : Number(v).toFixed(1) + "°";
  const on = d => d.state === "on";
  const playing = d => ["on", "playing", "idle", "paused"].includes(d.state) && !(d.state === "idle" && /speaker|sonos|jukebox/i.test(d.name)) && d.state !== "paused";
  const coverOpen = d => d.state === "open" || d.state === "opening" || (d.position || 0) > 0;

  const ICON = {
    flame: '<path d="M12 3c1 4 5 5.5 5 10a5 5 0 0 1-10 0c0-2.5 1.5-4 2.5-5 .3 2 1.3 3 2.5 3 0-3-1-5.5 0-8z"/>',
    bulb: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.8.8 1 1.5 1 2.5h6c0-1 .2-1.7 1-2.5A6 6 0 0 0 12 3z"/>',
    tv: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8"/>',
    music: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
    win: '<rect x="4" y="3" width="16" height="18" rx="1"/><path d="M4 12h16M12 3v18"/>',
    door: '<path d="M3 21V9l9-6 9 6v12"/><path d="M7 21v-8h10v8M7 16h10"/>',
  };
  const svg = (k, size, color, fill) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="${fill || "none"}" stroke="${color || "currentColor"}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[k]}</svg>`;

  // ------------------------------------------------------------------ room logic
  function info(r) {
    const hv = r.heat || null;
    const lightOn = r.lights.some(on);
    const mediaOn = r.media.some(playing);
    const winOpen = r.covers.some(d => d.id.includes("roof") && coverOpen(d));
    const doorOpen = r.covers.some(d => !d.id.includes("roof") && coverOpen(d));
    const target = hv ? (S.pend[hv.slug] ?? hv.judged_against ?? hv.target ?? hv.plan) : null;
    return { hv, lightOn, mediaOn, winOpen, doorOpen, target, wants: !!(hv && hv.wants_heat), valveOpen: !!(hv && hv.heating) };
  }
  function fill(r, i) {
    if (r.outdoor) return "var(--f-out)";
    if (S.layer === "lights") return i.lightOn ? "var(--f-light)" : "var(--f-idle)";
    if (S.layer === "media") return i.mediaOn ? "var(--f-media)" : "var(--f-idle)";
    if (!i.hv) return r.rad ? "var(--f-novalve)" : "var(--f-off)";
    if (i.wants) return "var(--f-heat)";
    if (r.temp != null && i.target != null && r.temp >= i.target + 0.6) return "var(--f-above)";
    return "var(--f-ok)";
  }
  function status(r, i) {
    if (r.outdoor) return ["Outside", ""];
    if (!i.hv) {
      if (!r.rad) return [r.id === "pod" ? "Electric heater, not on the boiler" : "Not heated", ""];
      return ["Heats whenever the boiler runs", ""];
    }
    if (i.winOpen) return ["Velux open", "open"];
    if (i.wants) return [i.hv.has_valve ? "Asking for heat · valve open" : "Asking for heat", "warm"];
    if (i.valveOpen) return ["Valve open, nearly there", "warm"];
    return [i.hv.has_valve ? "Warm enough · valve closed" : "Warm enough", "ok"];
  }

  // ------------------------------------------------------------------ plan
  function floor() { return S.data.floors.find(f => f.id === S.floor) || S.data.floors[0]; }
  function allRooms() { return S.data.floors.flatMap(f => f.rooms.map(r => ({ ...r, floorName: f.name, floorId: f.id }))); }
  function angZ() { return -36 + S.angle * 90; }
  function lblT(z) { return S.view === "3d" ? `translateZ(${z}px) rotateZ(${-angZ()}deg) rotateX(-57deg)` : "none"; }

  function fitScale(fl) {
    const st = $("stage"), base = SCALE[fl.id] || SCALE.ground;
    const k = Math.min(st.clientWidth / 888, st.clientHeight / 600);
    return (S.view === "3d" ? base.d3 : base.flat) * Math.max(0.5, Math.min(k, 1.6));
  }
  function placePlane() {
    const fl = floor(), p = $("plane"), sc = fitScale(fl);
    p.style.width = fl.w + "px"; p.style.height = fl.h + "px";
    p.style.transform = S.view === "3d" ? `translateY(-6px) scale(${sc}) rotateX(57deg) rotateZ(${angZ()}deg)` : `scale(${sc})`;
    p.classList.toggle("flat", S.view !== "3d");
  }

  function roomHtml(r) {
    const i = info(r), sel = S.sel === r.id, small = r.w < 70 || r.h < 60, d3 = S.view === "3d";
    let walls = "";
    if (d3) {
      walls = `<span class="w wn" style="height:${WALL}px"></span><span class="w ws" style="height:${WALL}px"></span>` +
        `<span class="w ww" style="width:${WALL}px"></span><span class="w we" style="width:${WALL}px"></span>`;
      const vel = r.covers.filter(d => d.id.includes("roof"));
      const vAng = d => coverOpen(d) ? Math.min(34, 8 + (d.position || 50) * 0.3) : 0;
      if (r.roof === "glass" || r.roof === "tile") {
        const roofW = Math.round((r.w / 2) / COS), rise = Math.round((r.w / 2) * TAN), cls = r.roof === "tile" ? " tile" : "";
        const pane = (d, top, sign) => d ? `<span class="velux${coverOpen(d) ? " open" : ""}" style="left:28%;top:${top};width:44%;height:22%;transform:rotateY(${sign * vAng(d)}deg)"></span>` : "";
        walls += `<span class="gable${cls}" style="top:0;height:${rise}px;transform:translateZ(${WALL}px) rotateX(90deg)"></span>` +
          `<span class="gable${cls}" style="top:100%;height:${rise}px;transform:translateZ(${WALL}px) rotateX(90deg)"></span>` +
          `<span class="roof${cls}" style="left:0;width:${roofW}px;transform-origin:0 50%;transform:translateZ(${WALL}px) rotateY(-28deg)">${pane(vel[0], "30%", 1)}</span>` +
          `<span class="roof${cls}" style="right:0;width:${roofW}px;transform-origin:100% 50%;transform:translateZ(${WALL}px) rotateY(28deg)">${pane(vel[1], "48%", -1)}</span>`;
      } else if (r.roof === "flat") {
        const v = vel[0];
        walls += `<span class="roof flat" style="transform:translateZ(${WALL}px)">${v ? `<span class="velux${coverOpen(v) ? " open" : ""}" style="left:36%;top:26%;width:28%;height:34%;transform:rotateX(${vAng(v)}deg)"></span>` : ""}</span>`;
      }
      if (r.id === "garage") walls += `<span class="gdoor" style="transform:translateY(-2px) translateZ(21px) rotateX(${i.doorOpen ? 0 : -90}deg)"></span>`;
    }
    const lift = r.roof === "glass" || r.roof === "tile" ? 26 + Math.round((r.w / 2) * TAN) + 24 : (r.roof === "flat" ? 46 : 30);
    const label = small ? (r.short || r.name) : (r.short && r.w < 130 ? r.short : r.name);
    const hot = S.layer === "heat" && i.wants;
    const icons = (hot ? svg("flame", 12, "#e8a12f") : "") + (i.lightOn && !small ? svg("bulb", 12, "#e9b93f") : "") + (i.mediaOn && !small ? svg("tv", 12, "#9a8cf0") : "");
    const tag = i.winOpen ? "Velux open" : (i.doorOpen ? "Door open" : (i.hv && i.hv.override ? "Changed by hand" : ""));
    const aria = `${r.name}, ${r.temp == null ? "no reading" : r.temp.toFixed(1) + " degrees"}${i.wants ? ", asking for heat" : ""}`;
    return `<button class="room${sel ? " sel" : ""}${small ? " small" : ""}" data-id="${r.id}" aria-pressed="${sel}" aria-label="${esc(aria)}"
      style="left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;background-color:${fill(r, i)};box-shadow:inset 0 0 0 ${sel ? "3px #fff" : "1px rgba(255,255,255,.16)"};transform:${sel && d3 ? "translateZ(8px)" : "none"}">
      ${walls}<span class="lbl" style="transform:${lblT(lift)}"><span class="chip"><span class="n">${esc(label)}</span>
      <span class="t${hot ? " hot" : ""}">${icons}<span>${r.temp == null ? "–" : r.temp.toFixed(1) + "°"}</span></span>${tag ? `<span class="tag">${esc(tag)}</span>` : ""}</span></span></button>`;
  }

  function drawPlan() {
    const fl = floor();
    let html = `<div class="slab" style="left:-14px;top:-14px;width:${fl.slabW}px;height:${fl.slabH}px"></div>`;
    if (fl.garden) html += `<div class="garden"><span>Garden</span></div>`;
    if (fl.void) html += `<div class="void"></div>`;
    html += fl.rooms.map(roomHtml).join("");
    if (fl.void) html += `<span class="lbl" style="left:234px;top:190px;transform:${lblT(20)}"><span class="chip"><span class="n" style="font-size:10px">Open to hall</span></span></span>`;
    $("plane").innerHTML = html;
    placePlane();
  }

  // ------------------------------------------------------------------ panel
  function devRow(d, kind) {
    const missing = d.state === "missing" || d.state === "unavailable";
    if (kind === "light") {
      const busy = S.busy[d.id];
      return `<div class="dev"><span class="ico${on(d) ? " on" : ""}">${svg("bulb", 18)}</span><div class="tx"><b>${esc(d.name)}</b><small>${missing ? "Not responding" : on(d) ? "On" : "Off"}</small></div>
        <button class="sw" data-toggle="${d.id}" aria-pressed="${on(d)}" aria-label="${esc(d.name)}, ${on(d) ? "on" : "off"}"${missing || busy ? " disabled" : ""}><span></span></button></div>`;
    }
    if (kind === "media") {
      const isTv = /tv/i.test(d.name), act = playing(d);
      const txt = missing ? "Not responding" : d.state === "off" ? "Off" : d.state === "playing" ? ("Playing" + (d.title ? " · " + d.title : "")) : d.state === "paused" ? "Paused" : d.state === "idle" ? (isTv ? "On" : "Idle") : d.state === "on" ? ("On" + (d.title ? " · " + d.title : "")) : d.state;
      return `<div class="dev"><span class="ico${act ? " media" : ""}">${svg(isTv ? "tv" : "music", 18)}</span><div class="tx"><b>${esc(d.name)}</b><small>${esc(txt)}</small></div></div>`;
    }
    const isDoor = !d.id.includes("roof"), open = coverOpen(d);
    const txt = missing ? "Not responding" : open ? (d.position != null && d.position < 100 && d.position > 0 ? `Open ${d.position}%` : "Open") : "Closed";
    return `<div class="dev"><span class="ico${open ? " open" : ""}">${svg(isDoor ? "door" : "win", 18)}</span><div class="tx"><b>${esc(d.name)}</b><small>${esc(txt)}</small></div></div>`;
  }

  function drawPanel() {
    const rooms = allRooms(), r = rooms.find(x => x.id === S.sel) || rooms[0], i = info(r), [st, cls] = status(r, i);
    let h = `<div><div class="p-floor">${esc(r.floorName)}</div><h2 class="p-name">${esc(r.name)}</h2>${r.note ? `<div class="p-note">${esc(r.note)}</div>` : ""}</div>
      <div class="p-now"><div><small>Now</small><div class="p-temp">${r.temp == null ? "–" : r.temp.toFixed(1) + "°"}</div></div><div class="p-status ${cls}">${esc(st)}</div></div>`;
    if (i.hv) {
      const hv = i.hv;
      const plan = hv.override ? `Changed by hand · the plan (${deg(hv.plan)}) takes over${hv.plan_until ? " at " + hhmm(hv.plan_until) : " later"}`
        : (hv.plan_label ? `Plan ${deg(hv.plan)} · ${hv.plan_label}${hv.plan_until ? " until " + hhmm(hv.plan_until) : ""}` : "");
      const src = hv.borrowed ? "Reading from the Velux sensor" : (!hv.has_thermostat && hv.has_valve ? "Reading from the valve itself" : "");
      if (hv.has_valve && hv.valve_ok) {
        h += `<div class="card"><div class="tgt"><div><small>Target</small><b>${deg(i.target)}</b></div><div class="step">
          <button data-step="-0.5" aria-label="Lower the target by half a degree">−</button><button data-step="0.5" aria-label="Raise the target by half a degree">+</button></div></div>
          ${plan ? `<div class="planline">${esc(plan)}</div>` : ""}${src ? `<div class="planline">${esc(src)}</div>` : ""}</div>`;
      } else {
        h += `<div class="card"><div class="tgt"><div><small>Plan</small><b>${deg(i.target)}</b></div></div>
          <div class="planline">No radiator valve yet, so this room just tells the boiler when it's cold.</div>${plan ? `<div class="planline">${esc(plan)}` : "<div>"}</div>${src ? `<div class="planline">${esc(src)}</div>` : ""}</div>`;
      }
      if (hv.low_battery && hv.low_battery.length) h += `<div class="card" style="color:var(--warm)">Battery low: ${esc(hv.low_battery.join(", "))}</div>`;
    } else if (!r.outdoor) {
      h += `<div class="card">${r.rad ? "This radiator has no smart valve yet, so it heats whenever the boiler runs." : (r.id === "pod" ? "The pod has its own electric heater, separate from the boiler." : "No radiator here, so there's nothing to heat.")}</div>`;
    }
    const devs = [...r.lights.map(d => devRow(d, "light")), ...r.media.map(d => devRow(d, "media")), ...r.covers.map(d => devRow(d, "cover"))];
    h += `<div style="display:flex;flex-direction:column;gap:8px"><div class="sec">In this room</div>${devs.length ? devs.join("") : '<div class="planline">Nothing else to control here yet.</div>'}</div>`;
    $("panel").innerHTML = h;
  }

  function drawChrome() {
    const d = S.data;
    $("floors").innerHTML = [["ground", "Ground floor"], ["first", "First floor"]].map(([k, l]) => `<button data-floor="${k}" aria-pressed="${S.floor === k}">${l}</button>`).join("");
    $("layers").innerHTML = [["heat", "Heat"], ["lights", "Lights"], ["media", "TV & music"]].map(([k, l]) => `<button data-layer="${k}" aria-pressed="${S.layer === k}">${l}</button>`).join("");
    const wanting = d.rooms_wanting || [];
    const mode = { control: "In control", watch: "Watching only", off: "Off" }[d.mode] || "";
    $("sub").textContent = `Heating app ${mode.toLowerCase()} · ${wanting.length ? wanting.join(", ") + (wanting.length === 1 ? " wants" : " want") + " heat" : "every room warm enough"}`;
    $("facts").innerHTML = `<div><small>Outside</small><b>${deg(d.outside)}</b></div>
      <div><small>Boiler</small><b style="color:${d.firing ? "var(--warm)" : "inherit"}">${d.firing ? "Firing" : "Idle"}</b></div>
      <div><small>Rooms asking for heat</small><b>${wanting.length}</b></div>
      <div><small>Guests staying</small><b>${d.guests ? "Yes" : "No"}</b></div>`;
    $("view").textContent = S.view === "3d" ? "Flat plan" : "3D view";
    $("turn").hidden = S.view !== "3d";
    const L = {
      heat: [["--f-heat", "Asking for heat"], ["--f-ok", "Warm enough"], ["--f-above", "Above target"], ["--f-novalve", "No smart valve yet"], ["--f-off", "Not heated"]],
      lights: [["--f-light", "Lights on"], ["--f-idle", "Lights off"]],
      media: [["--f-media", "TV or music on"], ["--f-idle", "Nothing playing"]],
    }[S.layer];
    $("legend").innerHTML = L.map(([c, l]) => `<span><i style="background:var(${c})"></i>${l}</span>`).join("");
  }

  function render() { if (!S.data) return; drawChrome(); drawPlan(); drawPanel(); }

  // ------------------------------------------------------------------ data + actions
  async function load() {
    try { S.data = await api("api/house"); render(); }
    catch (e) { $("sub").textContent = "Can't reach the heating app: " + e.message; }
  }
  let stepTimer = null;
  function step(delta) {
    const r = allRooms().find(x => x.id === S.sel), i = info(r);
    if (!i.hv) return;
    const slug = i.hv.slug, next = Math.max(5, Math.min(30, Math.round(((i.target ?? 19) + delta) * 2) / 2));
    S.pend[slug] = next; drawPanel(); drawPlan();
    clearTimeout(stepTimer);
    stepTimer = setTimeout(async () => {
      try { await api(`api/radiators/${slug}/target`, { temp: next }); toast(`${r.name} set to ${next.toFixed(1)}°`); }
      catch (e) { toast("Couldn't change it: " + e.message); }
      setTimeout(async () => { delete S.pend[slug]; await load(); }, 2500);
    }, 1200);
  }
  async function toggle(eid) {
    S.busy[eid] = true; drawPanel();
    try { await api("api/house/toggle", { entity_id: eid }); } catch (e) { toast("Couldn't switch it: " + e.message); }
    setTimeout(async () => { delete S.busy[eid]; await load(); }, 900);
  }

  document.addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.id) { S.sel = b.dataset.id; drawPlan(); drawPanel(); }
    else if (b.dataset.floor) {
      S.floor = b.dataset.floor;
      if (!floor().rooms.some(r => r.id === S.sel)) S.sel = S.floor === "first" ? "guest1" : "snug";
      render();
    }
    else if (b.dataset.layer) { S.layer = b.dataset.layer; render(); }
    else if (b.dataset.step) step(parseFloat(b.dataset.step));
    else if (b.dataset.toggle) toggle(b.dataset.toggle);
    else if (b.id === "view") { S.view = S.view === "3d" ? "flat" : "3d"; render(); }
    else if (b.id === "turn") { S.angle = (S.angle + 1) % 4; drawPlan(); }
    else if (b.id === "back") {
      try { top.history.pushState(null, "", TABLET); top.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } })); }
      catch (_) { top.location.href = TABLET; }
    }
  });
  if (TABLET) $("back").hidden = false;
  window.addEventListener("resize", () => S.data && placePlane());
  load();
  setInterval(() => { if (!document.hidden && !Object.keys(S.pend).length) load(); }, 20000);
})();
