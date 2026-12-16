/* A guest's own phone on the Stagger Inn Wi-Fi: get a session, show the menu, follow live updates. */
"use strict";
(function () {
  const { C, h } = window.Cellar;
  C.phone = true;
  const app = document.getElementById("app");

  async function session() {
    const known = localStorage.getItem("stagger_phone") || "";
    const r = await fetch("api/phone/hello", { method: "POST", headers: known ? { "X-Display-Key": known } : {} });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Can't reach the bar");
    const { key, name } = await r.json();
    localStorage.setItem("stagger_phone", key);
    C.key = key;
    // The name is kept on the phone; a new session (after a day away) is told it again.
    const mine = localStorage.getItem("stagger_name") || "";
    if (name && !mine) localStorage.setItem("stagger_name", name);
    else if (mine && name !== mine) window.Cellar.stagger && window.Cellar.stagger.saveName(mine);
  }

  let es = null;
  function listen() {
    if (es) es.close();
    es = new EventSource("api/displays/me/events?k=" + encodeURIComponent(C.key));
    es.onmessage = ev => {
      let msg; try { msg = JSON.parse(ev.data); } catch (_) { return; }
      if (msg.type === "role") window.Cellar.renderMenu();          // the bar opened or closed
      else if (msg.type === "menu" || msg.type === "order-status") window.Cellar.menuEvent(msg);
    };
    es.onerror = () => { es.close(); setTimeout(listen, 5000); };
  }

  async function start() {
    try { await session(); }
    catch (e) {
      app.innerHTML = "";
      app.append(h("div", { class: "sg" }, h("div", { class: "sg-full dim" }, h("img", { src: "static/bar.jpg", alt: "" }),
        h("div", { class: "sg-card-float g-sheet" }, h("div", { class: "sg-eyebrow" }, "The Stagger Inn"),
          h("h1", { class: "sg-big" }, "Just a moment"), h("div", { class: "sg-p" }, e.message)))));
      setTimeout(start, 15000);
      return;
    }
    await window.Cellar.renderMenu();
    listen();
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && C.key) window.Cellar.menuEvent({ type: "order-status" }); });
  start();
})();
