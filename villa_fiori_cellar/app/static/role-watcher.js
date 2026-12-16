/* Cellar role watcher — loaded on Home Assistant dashboards as a Lovelace resource.
 *
 * When a display (for example the bar iPad) is given a dashboard role such as
 * Kitchen or Guest room, the Cellar launcher sends it to that dashboard with
 * ?cellar_display=<key>. This script remembers the key on that device and checks
 * the Cellar app every few seconds. When the admin gives the display another role,
 * it moves the browser there. Browsers that were never a display do nothing.
 */
(() => {
  const PARAM = "cellar_display";
  const STORE = "cellar_display_key";
  const url = new URL(location.href);
  let key = url.searchParams.get(PARAM);
  if (key) localStorage.setItem(STORE, key);
  else key = localStorage.getItem(STORE);
  if (!key || window.__cellarWatcher) return;
  window.__cellarWatcher = true;

  // The folder this script came from: http://host:8765 directly, or https://home.apj.me/cellar through the proxy.
  const app = new URL(".", import.meta.url).href.replace(/\/$/, "");

  function onDashboard(target) {
    // Same dashboard (first path segment) counts as "there", so people can use its tabs.
    const want = new URL(target.url).pathname.split("/").filter(Boolean)[0] || "";
    const here = location.pathname.split("/").filter(Boolean)[0] || "";
    return want === here;
  }

  // Only act when the role changes, so people can still move around Home Assistant
  // (another dashboard, a camera page) without being pulled back every few seconds.
  const ROLE = "cellar_display_role";

  async function check() {
    try {
      const r = await fetch(`${app}/api/watch?k=${encodeURIComponent(key)}`, { cache: "no-store" });
      if (!r.ok) return;
      const t = await r.json();
      if (!t.role) return;                       // display removed or not set up
      const last = localStorage.getItem(ROLE);
      if (last === null && t.kind === "dashboard" && onDashboard(t)) {
        localStorage.setItem(ROLE, t.role);      // first visit: we're where we should be
        return;
      }
      if (t.role === last) return;
      localStorage.setItem(ROLE, t.role);
      if (t.kind === "dashboard" && onDashboard(t)) return;
      location.href = t.url;                     // another dashboard, or back to the launcher
    } catch (_) { /* Cellar restarting; try again next time */ }
  }
  if (url.searchParams.get(PARAM)) localStorage.removeItem(ROLE);  // fresh hand-over from the launcher

  setInterval(check, 4000);
  check();
})();
