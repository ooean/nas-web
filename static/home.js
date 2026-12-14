"use strict";
/* pi5 NAS — Home, Network, Apps and the everyday tools: Clipboard, Reading, Downloads, Page watch.
   Loaded before app.js. Nothing here runs at load time except plain definitions, so app.js's helpers
   (h, api, state, render, icon, ...) exist by the time any of it is called. */

const ICONS2 = {
  home: '<path d="M3 11 12 4l9 7"/><path d="M5 10v10h5v-6h4v6h5V10"/>',
  wifi: '<path d="M12 20h.01M8.5 16.4a5 5 0 0 1 7 0M5 12.9a10 10 0 0 1 14 0M1.5 9.4a15 15 0 0 1 21 0"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  apps: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  cube: '<path d="m12 2 9 5v10l-9 5-9-5V7z"/><path d="m3 7 9 5 9-5M12 12v10"/>',
  clipboard: '<rect x="6" y="4" width="12" height="17" rx="2"/><path d="M9 4V3h6v1M9 10h6M9 14h6M9 18h3"/>',
  book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19V5M19 19v2H6"/>',
  watch: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/><path d="M19 3l2 2"/>',
  router: '<rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 16.5h.01M11 16.5h.01M8 13l-2-7M16 13l2-7"/>',
  tv: '<rect x="2" y="5" width="20" height="13" rx="2"/><path d="M8 21h8"/>',
  printer: '<path d="M7 9V3h10v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M7 14h10v7H7z"/>',
  speaker: '<rect x="5" y="2" width="14" height="20" rx="3"/><circle cx="12" cy="14" r="4"/><path d="M12 6h.01"/>',
  gamepad: '<rect x="2" y="7" width="20" height="11" rx="5"/><path d="M7 11v3M5.5 12.5h3M15 11h.01M18 13h.01"/>',
  plug: '<path d="M9 2v5M15 2v5M6 7h12v4a6 6 0 0 1-12 0zM12 17v5"/>',
  monitor: '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
  tablet: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M11 18h2"/>',
  pi: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 9h4v4H7zM15 9h2M15 13h2M7 16h10"/>',
  star: '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z"/>',
  bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
  pin: '<path d="M9 4h6l-1 6 4 3H6l4-3zM12 13v8"/>',
  send: '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5h13L22 12v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z"/>',
  paperclip: '<path d="m21 11-8.5 8.5a5 5 0 0 1-7-7L14 4a3.5 3.5 0 0 1 5 5l-8.5 8.5a2 2 0 0 1-3-3L15 7"/>',
  ext: '<path d="M14 3h7v7M21 3l-9 9M19 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h5"/>',
  type: '<path d="M4 7V5h16v2M9 19h6M12 5v14"/>',
  device: '<rect x="4" y="4" width="16" height="16" rx="3"/><circle cx="12" cy="12" r="2"/>',
  magnet: '<path d="M6 3v8a6 6 0 0 0 12 0V3h-4v8a2 2 0 0 1-4 0V3z"/><path d="M6 7h4M14 7h4"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>',
};
const KIND_ICON = { phone: "phone", tablet: "tablet", computer: "monitor", tv: "tv", speaker: "speaker", console: "gamepad", printer: "printer",
  pi: "pi", iot: "plug", router: "router", device: "device" };

// ------------------------------------------------------------ shared bits
const toolTimers = {};
function every(key, ms, fn, now = true) { clearInterval(toolTimers[key]); if (now) fn(); toolTimers[key] = setInterval(() => { if (!document.hidden) fn(); }, ms); }
function stopEvery(key) { clearInterval(toolTimers[key]); delete toolTimers[key]; }
function toolsLeave() { for (const k of Object.keys(toolTimers)) if (k !== "counts") stopEvery(k); clipStop(); }
function rerender(view) { if (state.view === view) render(); }
const isAdmin = () => state.me?.role === "admin";
const fmtMbps = (v) => v == null ? "—" : v >= 100 ? v.toFixed(0) : v.toFixed(1);
const fmtMs = (v) => v == null ? "—" : v < 10 ? v.toFixed(1) : v.toFixed(0);
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const hostOf = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; } };
function fmtDur(s) { s = Math.max(0, Math.round(s)); if (s < 90) return `${s} s`; if (s < 5400) return `${Math.round(s / 60)} min`; if (s < 2 * 86400) return `${(s / 3600).toFixed(s < 36000 ? 1 : 0)} h`; return `${Math.round(s / 86400)} days`; }
function fmtClock(t) { return new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); }
function fmtWhen(t) { const d = new Date(t * 1000), now = new Date(); return d.toDateString() === now.toDateString() ? fmtClock(t) : d.toLocaleDateString([], { month: "short", day: "numeric" }) + " " + fmtClock(t); }
function spinner() { return h("span", { class: "hm-spin", "aria-label": "Working" }); }
function toolHead(title, sub, ...actions) {
  return h("div", { class: "head" }, h("div", {}, h("h2", {}, title), sub ? h("div", { class: "small muted" }, sub) : null), actions.length ? h("div", { class: "hm-acts" }, actions) : null);
}
function sparkline(pts, { w = 220, hh = 44, max, color = "var(--series-1)", fill = true } = {}) {
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${hh}`); svg.setAttribute("class", "hm-spark"); svg.setAttribute("preserveAspectRatio", "none");
  const vals = pts.filter((p) => p[1] != null);
  if (vals.length < 2) return svg;
  const t0 = vals[0][0], t1 = vals[vals.length - 1][0], hi = max ?? (Math.max(...vals.map((p) => p[1])) * 1.15 || 1);
  const x = (t) => ((t - t0) / Math.max(1, t1 - t0)) * w, y = (v) => hh - 2 - (Math.min(v, hi) / hi) * (hh - 4);
  const d = vals.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
  svg.innerHTML = (fill ? `<path d="${d}L${w},${hh}L0,${hh}Z" fill="${color}" opacity=".12"/>` : "") + `<path d="${d}" fill="none" stroke="${color}" stroke-width="1.6" vector-effect="non-scaling-stroke"/>`;
  return svg;
}
function bars(vals, { w = 220, hh = 44, color = "var(--series-1)", hi } = {}) {
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${hh}`); svg.setAttribute("class", "hm-spark"); svg.setAttribute("preserveAspectRatio", "none");
  if (!vals.length) return svg;
  const m = hi || Math.max(1, ...vals), bw = w / vals.length;
  svg.innerHTML = vals.map((v, i) => { const bh = Math.max(v ? 2 : 0, (v / m) * (hh - 2)); return `<rect x="${(i * bw + 1).toFixed(1)}" y="${(hh - bh).toFixed(1)}" width="${Math.max(1, bw - 2).toFixed(1)}" height="${bh.toFixed(1)}" rx="1.5" fill="${color}"/>`; }).join("");
  return svg;
}
function progress(done, total, cls = "") {
  const pct = total ? Math.min(100, (done / total) * 100) : 0;
  return h("div", { class: "bar " + cls + (total ? "" : " indet") }, h("i", { style: `width:${total ? pct : 30}%` }));
}
async function act(fn, okMsg) { try { const r = await fn(); if (okMsg) toast(okMsg); return r; } catch (e) { if (e.message !== "Cancelled") toast(e.message); return null; } }
// a modal for choosing a folder (on drives this user can write to)
async function pickFolder(share, path, title = "Choose a folder") {
  const shares = state.shares.filter((s) => s.mounted && s.access === "rw");
  let sh = shares.some((s) => s.id === share) ? share : shares[0]?.id, cur = path || "";
  const where = h("div", { class: "small", style: "font-weight:600" });
  const listEl = h("div", { class: "list", style: "max-height:260px;overflow:auto" });
  const shareSel = h("select", { class: "input", onchange: (e) => { sh = e.target.value; cur = ""; load(); } }, shares.map((s) => h("option", { value: s.id, selected: s.id === sh }, s.name)));
  const load = async () => {
    where.textContent = `${shareName(sh)} › /${cur}`;
    listEl.replaceChildren(h("div", { class: "muted" }, "Loading…"));
    try {
      const d = await api(`list?share=${sh}&path=${encodeURIComponent(cur)}`);
      const dirs = d.entries.filter((e) => e.dir).sort((a, b) => a.name.localeCompare(b.name));
      listEl.replaceChildren(...[
        cur ? h("div", { style: "cursor:pointer", onclick: () => { cur = cur.split("/").slice(0, -1).join("/"); load(); } }, icon("folder"), "..") : null,
        ...dirs.map((e) => h("div", { style: "cursor:pointer", onclick: () => { cur = join(cur, e.name); load(); } }, icon("folder"), h("span", { class: "grow" }, e.name))),
        !dirs.length ? h("div", { class: "muted" }, "No folders inside") : null].filter(Boolean));
    } catch (e) {
      listEl.replaceChildren(h("div", { class: "muted" }, e.status === 404 ? "This folder doesn't exist yet. It will be made." : e.message));
    }
  };
  load();
  const r = await modal({ title, confirm: "Choose this folder", body: h("div", { class: "grid", style: "gap:10px" },
    shares.length > 1 ? shareSel : null, where, listEl) });
  return r == null ? null : { share: sh, path: cur };
}

// ------------------------------------------------------------ counts for the sidebar badges
let toolCounts = {};
async function loadCounts() {
  if (!state.me || boxed()) return;
  try { homeData = await api("home"); applyCounts(); if (state.view === "home") render(); } catch {}
}
function applyCounts() {
  const d = homeData; if (!d) return;
  const prev = JSON.stringify(toolCounts);
  toolCounts = { unread: d.reading?.unread || 0, downloads: d.downloads?.active?.filter((j) => j.status === "running" || j.status === "moving").length || 0,
    newDevices: d.devices?.new?.length || 0, watchErr: d.watch?.errors || 0, inetDown: !!d.internet?.outage };
  if (JSON.stringify(toolCounts) !== prev && state.view !== "home") render();
}
function startCounts() { if (!toolTimers.counts) every("counts", 60000, loadCounts, !homeData); }

// ------------------------------------------------------------ Home
let homeData = null;
function homeView() {
  const d = homeData, now = new Date(), hr = now.getHours();
  const hello = hr < 5 ? "Good night" : hr < 12 ? "Good morning" : hr < 18 ? "Good afternoon" : "Good evening";
  const head = h("div", { class: "head" }, h("div", {}, h("h2", {}, `${hello}, ${state.me.user}`),
    h("div", { class: "small muted" }, now.toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" }), d?.server ? ` · ${state.me.host || "pi5"} up ${fmtUptime(d.server.uptime)}` : "")));
  if (!d) return h("div", {}, head, skelCards());
  if (d.error) return h("div", {}, head, emptyState("alert", "Couldn't load", d.error));
  return h("div", { class: "hm-home" }, head, d.admin ? homeGlance(d) : null,
    d.admin ? h("div", { class: "hm-grid" }, homeInternet(d), homeDevices(d), homeAdblock(d), homeServer(d), homeApps(d), homeTools(d))
      : h("div", { class: "hm-grid" }, homeTools(d)));
}
function homeGlance(d) {
  const i = d.internet, now = Date.now() / 1000;
  const gl = (ic, label, val, lvl, to) => h("button", { class: "gl " + lvl, onclick: () => (typeof to === "function" ? to() : go(to)) }, h("span", { class: "gl-ic" }, icon(ic)),
    h("span", { class: "gl-t" }, h("small", {}, label), h("b", {}, val)));
  const inet = i.outage ? ["crit", `down ${fmtDur(now - i.outage.start)}`] : !i.now ? ["mute", "checking…"] : i.now.up ? ["good", `${fmtMs(i.now.ms)} ms`] : ["warn", "unstable"];
  const ag = d.adguard;
  const alerts = d.server.alerts.length;
  return h("div", { class: "glance" },
    gl("globe", "Internet", inet[1], inet[0], "network/internet"),
    gl("wifi", "Devices", `${d.devices.online} online` + (d.devices.new.length ? ` · ${d.devices.new.length} new` : ""), d.devices.new.length ? "warn" : "good", "network/devices"),
    gl("shield", "Ads blocked", ag ? `${ag.blocked.toLocaleString()} (${ag.pct.toFixed(0)}%)` : "not reachable", ag ? (ag.enabled ? "good" : "warn") : "mute", () => ag?.url ? open(ag.url, "_blank") : null),
    gl("backup", "Backup", d.backup.last_ok ? fmtAgo(d.backup.last_ok) : "never ran", !d.backup.last_ok || now - d.backup.last_ok > 2 * 86400 ? "warn" : "good", "admin/backups"),
    gl("bell", "Alerts", alerts ? `${alerts} open` : "all clear", d.server.alerts.some((a) => a.level === "crit") ? "crit" : alerts ? "warn" : "good", "admin"));
}
function homeCard(ic, title, to, ...kids) {
  return h("div", { class: "card panel hm-card" + (to ? " link" : ""), onclick: to ? (e) => { if (!e.target.closest("button, a, input")) go(to); } : null },
    h("h4", {}, icon(ic), title, to ? h("span", { class: "r muted" }, icon("right")) : null), kids);
}
function stat(label, val, unit, sub) { return h("div", { class: "hm-stat" }, h("small", {}, label), h("b", {}, val, unit ? h("i", {}, unit) : null), sub ? h("span", { class: "small muted" }, sub) : null); }
function homeInternet(d) {
  const i = d.internet, s = i.last_ok, now = Date.now() / 1000;
  const up = i.uptime["24h"];
  return homeCard("globe", "Internet", "network/internet",
    i.outage ? h("div", { class: "notice crit" }, icon("octagon"), h("div", {}, h("b", {}, "The internet is down"), h("div", { class: "small" }, `Since ${fmtClock(i.outage.start)}. Looks like ${i.outage.cause === "router" ? "the router" : i.outage.cause === "pi" ? "the Pi's own connection" : "the internet line (the router is fine)"}.`))) : null,
    h("div", { class: "hm-stats" }, stat("Download", s ? fmtMbps(s.down) : "—", "Mbit/s"), stat("Upload", s ? fmtMbps(s.up) : "—", "Mbit/s"), stat("Ping", s ? fmtMs(s.ping) : "—", "ms")),
    h("div", { class: "small muted" }, s ? `Speed measured ${fmtAgo(s.t)}` : i.speed_running ? "Measuring the speed…" : "No speed test yet",
      up != null ? ` · ${up >= 99.995 ? "100" : up.toFixed(2)}% online today` : "", i.week.count ? ` · ${plural(i.week.count, "outage")} this week (${fmtDur(i.week.secs)})` : " · no outages this week"),
    i.spark.length > 2 ? h("div", { class: "hm-sparkwrap", title: "Latency, last 24 hours" }, sparkline(i.spark), h("span", { class: "small muted" }, "latency, 24 h")) : null);
}
function homeDevices(d) {
  const v = d.devices;
  return homeCard("wifi", "On the network", "network/devices",
    v.new.length ? h("div", { class: "notice warn" }, icon("alert"), h("div", { class: "grow" }, h("b", {}, `${plural(v.new.length, "new device")}`),
      h("div", { class: "small" }, v.new.map((x) => x.label).join(", "))), h("button", { class: "btn sm", onclick: () => go("network/devices") }, "Review")) : null,
    h("div", { class: "hm-stats" }, stat("Online now", v.online), stat("Known", v.total)),
    h("div", { class: "hm-chips" }, v.list.map((x) => h("span", { class: "hm-chip" + (x.self ? " self" : ""), title: `${x.ip} · ${x.mac}` }, icon(KIND_ICON[x.kind] || "device"), x.label))));
}
function homeAdblock(d) {
  const a = d.adguard;
  if (!a) return homeCard("shield", "Ad blocker", null, emptyState("alert", "AdGuard isn't answering", "It may be restarting. Ads aren't being blocked while it's down."));
  const per = a.blocked_per_unit.slice(-24);
  return homeCard("shield", "Ad blocker", null,
    !a.enabled ? h("div", { class: "notice warn" }, icon("alert"), h("div", {}, "Protection is paused in AdGuard.")) : null,
    h("div", { class: "hm-stats" }, stat("Lookups", a.queries.toLocaleString(), null, a.hours ? "last 24 h" : "recently"), stat("Blocked", a.blocked.toLocaleString(), null, `${a.pct.toFixed(1)}%`), stat("Speed", a.avg_ms.toFixed(1), "ms")),
    per.length ? h("div", { class: "hm-sparkwrap", title: "Blocked per hour" }, bars(per, { color: "var(--series-2)" }), h("span", { class: "small muted" }, "blocked per hour")) : null,
    a.top_blocked.length ? h("div", { class: "hm-top" }, h("small", { class: "muted" }, "Blocked most"), a.top_blocked.slice(0, 4).map(([dom, n]) => h("div", {}, h("span", { class: "grow ellip" }, dom), h("span", { class: "muted" }, n.toLocaleString())))) : null,
    a.url ? h("a", { class: "btn sm", href: a.url, target: "_blank", rel: "noopener" }, "Open AdGuard", icon("ext")) : null);
}
function homeServer(d) {
  const s = d.server;
  const lv = (v, w, c) => v >= c ? "crit" : v >= w ? "warn" : "good";
  return homeCard("pi", "Server", "admin",
    h("div", { class: "hm-stats" }, stat("CPU", s.cpu != null ? s.cpu.toFixed(0) : "—", "%"), stat("Temp", s.temp != null ? s.temp.toFixed(0) : "—", "°C"), stat("Memory", s.mem.toFixed(0), "%"), stat("NAS free", s.nas_free != null ? fmtBytes(s.nas_free, 0) : "—")),
    s.spark.length > 2 ? h("div", { class: "hm-sparkwrap" }, sparkline(s.spark, { max: 100 }), h("span", { class: "small muted" }, "CPU, last 2 min")) : null,
    s.alerts.length ? h("div", { class: "hm-alerts" }, s.alerts.slice(0, 3).map((a) => h("div", { class: "small" }, status(a.level === "crit" ? "crit" : "warn", a.level === "crit" ? "Critical" : "Warning"), " ", a.title)))
      : h("div", { class: "small muted" }, status(lv(s.temp || 0, 70, 80), "Healthy"), " No open alerts"));
}
function appState(a) {
  return a.state === "running" ? status("good", "Running") : a.state === "missing" ? status("mute", "Not installed") : a.state === "restarting" ? status("warn", "Restarting") : status("crit", a.state === "exited" ? "Stopped" : a.state);
}
function homeApps(d) {
  return homeCard("apps", "Apps", "apps",
    d.apps.length ? h("div", { class: "hm-apps" }, d.apps.map((a) => h("div", { class: "hm-app" },
      h("span", { class: "hm-app-ic" }, icon(a.icon)), h("div", { class: "grow" }, h("b", { style: "display:flex;align-items:center;gap:7px" }, a.name,
          h("span", { class: "hm-dot " + (a.state === "running" ? "good" : a.state === "restarting" ? "warn" : "crit"), title: a.status || a.state })),
        h("div", { class: "small muted ellip" }, a.state !== "running" ? (a.state === "exited" ? "Stopped" : a.state) : a.mc?.up ? `${a.mc.online} of ${a.mc.max} playing` + (a.mc.names?.length ? ` · ${a.mc.names.join(", ")}` : "") : a.what.split(" · ")[0])),
      a.url && a.state === "running" ? h("a", { class: "btn sm", href: a.url, target: "_blank", rel: "noopener" }, "Open") : null)))
      : emptyState("apps", "No apps", "Apps live in /srv/apps."));
}
function homeTools(d) {
  const c = d.clip, r = d.reading, dl = d.downloads, w = d.watch;
  const row = (ic, label, sub, to, extra) => h("button", { class: "hm-tool", onclick: () => go(to) }, h("span", { class: "hm-app-ic" }, icon(ic)),
    h("div", { class: "grow" }, h("b", {}, label), h("div", { class: "small muted ellip" }, sub)), extra || icon("right"));
  return homeCard("sparkle", "Tools", null, h("div", { class: "hm-tools" },
    row("clipboard", "Clipboard", c.last ? (c.last.text ? c.last.text.slice(0, 90) : `📎 ${c.last.name}`) + ` · ${fmtAgo(c.last.t)}` : "Paste on one device, copy on another", "clip"),
    row("book", "Reading", r.unread ? `${r.unread} unread` + (r.latest[0] ? ` · ${r.latest[0].title}` : "") : "Save articles to read later, offline", "reading",
      r.unread ? h("span", { class: "meta badge" }, r.unread) : null),
    row("download", "Downloads", dl.active.length ? dl.active.map((j) => `${j.title || j.name || hostOf(j.url)} ${j.total ? Math.floor(100 * j.done / j.total) + "%" : ""}`).join(" · ") : dl.done24 ? `${dl.done24} finished today` : "Paste a link, the Pi fetches it", "downloads"),
    row("watch", "Page watch", w.recent.length ? `Changed: ${w.recent.map((x) => x.name).join(", ")}` : w.count ? `Watching ${plural(w.count, "page")}` + (w.errors ? ` · ${w.errors} failing` : "") : "Get an alert when a page changes", "watch")));
}

// ------------------------------------------------------------ Network
let netData = null, netHist = null, netRange = "24h";
async function loadNet() { try { netData = await api("network"); } catch (e) { netData = netData || { error: e.message }; } rerender("network"); }
async function loadNetHist() { try { netHist = await api("network/history?range=" + netRange); } catch {} rerender("network"); }
function networkView() {
  const tab = state.sub === "internet" ? "internet" : "devices";
  const d = netData;
  return h("div", {},
    toolHead("Network", d && !d.error ? `${d.devices.filter((x) => x.online).length} online · ${d.iface || ""}${d.gateway ? " · router " + d.gateway : ""}` : "Loading…"),
    h("div", { class: "tabs", role: "tablist" }, [["devices", "Devices"], ["internet", "Internet"]].map(([k, l]) =>
      h("button", { role: "tab", class: tab === k ? "on" : "", "aria-selected": tab === k, onclick: () => go("network/" + k) }, l))),
    !d ? skelCards() : d.error ? emptyState("alert", "Couldn't load", d.error) : tab === "internet" ? internetTab(d) : devicesTab(d));
}
async function netOp(body, msg) { const r = await act(() => api("network", { json: body }), msg); if (r?.devices) netData.devices = r.devices; loadNet(); return r; }
function devicesTab(d) {
  const on = d.devices.filter((x) => x.online), off = d.devices.filter((x) => !x.online), fresh = d.devices.filter((x) => x.new);
  const row = (x) => h("div", { class: "hm-dev" + (x.online ? "" : " off") },
    h("span", { class: "hm-app-ic" + (x.new ? " new" : "") }, icon(KIND_ICON[x.kind] || "device")),
    h("div", { class: "grow" }, h("b", {}, x.label, x.new ? h("span", { class: "hm-new" }, "new") : null),
      h("div", { class: "small muted" }, [x.label !== x.ip ? x.ip : null, x.vendor && x.vendor !== x.label ? x.vendor : null, x.mac].filter(Boolean).join(" · "))),
    h("div", { class: "small muted hide-sm", style: "text-align:right;white-space:nowrap" },
      x.online ? (x.today ? `${fmtDur(x.today)} today` : "just now") : `seen ${fmtAgo(x.last)}`,
      h("div", {}, `first seen ${fmtDate(x.first).replace(/^Today/, "today")}`)),
    x.wol && !x.online ? h("button", { class: "btn sm", title: "Send a Wake-on-LAN packet", onclick: () => netOp({ op: "wake", mac: x.mac }, `Wake-up sent to ${x.label}`) }, icon("power"), "Wake") : null,
    h("button", { class: "btn ghost icon sm", "aria-label": "More", onclick: (e) => { const r = e.currentTarget.getBoundingClientRect(); devMenu(r.left, r.bottom + 4, x); } }, icon("more")));
  return h("div", { class: "grid" },
    fresh.length ? h("div", { class: "notice warn" }, icon("alert"), h("div", { class: "grow" }, h("b", {}, `${plural(fresh.length, "new device")} this week`),
      h("div", { class: "small" }, "If you don't recognise one, change your Wi-Fi password. Otherwise mark them as known (and give them a name).")),
      h("button", { class: "btn", onclick: () => netOp({ op: "known_all" }, "All marked as known") }, "They're all mine")) : null,
    h("div", { class: "card panel" },
      h("h4", {}, `Online now · ${on.length}`, h("span", { class: "r" },
        h("button", { class: "btn sm", disabled: d.scanning, onclick: () => { netOp({ op: "scan" }); setTimeout(loadNet, 12000); } }, d.scanning ? spinner() : icon("refresh"), d.scanning ? "Scanning…" : "Scan now"))),
      h("div", { class: "small muted", style: "margin:-4px 0 8px" }, d.scan_t ? `Last scan ${fmtAgo(d.scan_t)} · every 5 minutes` : "The first scan runs shortly"),
      on.length ? on.map(row) : emptyState("wifi", "Nothing yet", "The first scan runs a minute after the server starts.")),
    off.length ? h("div", { class: "card panel" }, h("h4", {}, `Not online · ${off.length}`), off.map(row)) : null,
    netSettingsCard(d));
}
function devMenu(x, y, dv) {
  popMenu(x, y, [
    { icon: "edit", label: "Rename…", fn: async () => { const n = await modal({ title: "Name this device", input: dv.name || dv.auto || "", confirm: "Save" }); if (n != null) netOp({ op: "rename", mac: dv.mac, name: n }, "Renamed"); } },
    dv.new || !dv.known ? { icon: "check", label: "Mark as known", fn: () => netOp({ op: "known", mac: dv.mac, known: true }, "Marked as known") }
      : { icon: "alert", label: "Mark as unknown", fn: () => netOp({ op: "known", mac: dv.mac, known: false }) },
    { icon: "power", label: "Wake (Wake-on-LAN)", fn: () => netOp({ op: "wake", mac: dv.mac }, "Wake-up sent. It only works if the device has Wake-on-LAN turned on.") },
    { icon: "copy", label: "Copy IP address", fn: () => copyText(dv.ip) },
    { icon: "copy", label: "Copy MAC address", fn: () => copyText(dv.mac) },
    ...(!dv.online ? [{ icon: "trash", label: "Forget", danger: true, fn: () => netOp({ op: "forget", mac: dv.mac }, "Forgotten") }] : []),
  ]);
}
function netSettingsCard(d) {
  const c = d.settings;
  const set = (k, v) => act(async () => { await api("admin/network", { json: { [k]: v } }); await loadNet(); }, "Saved");
  const row = (ic, title, desc, ctl) => h("div", { class: "set-row" }, h("span", { class: "set-ic" }, icon(ic)), h("div", { class: "grow" }, h("b", {}, title), h("div", { class: "small muted" }, desc)), h("div", { class: "set-ctrl" }, ctl));
  const sw = (k) => h("input", { type: "checkbox", class: "switch", checked: c[k], onchange: (e) => set(k, e.target.checked) });
  return h("div", { class: "card panel" }, h("h4", {}, "Settings"),
    row("wifi", "Look for devices", "Every 5 minutes. Nothing is installed on your devices; the Pi just asks who's there.", sw("scan")),
    row("bell", "Alert me about new devices", "A phone alert the first time an unknown device joins your network.", sw("alert_new")),
    row("globe", "Alert me after an outage", "When the internet comes back, how long it was down and whether the router or the line was at fault.", sw("outage_alert")),
    row("bolt", "Speed test", "About 130 MB each time.", h("select", { class: "input", onchange: (e) => set("speed_hours", +e.target.value) },
      [[0, "Off"], [1, "Every hour"], [3, "Every 3 hours"], [6, "Every 6 hours"], [12, "Twice a day"], [24, "Once a day"]].map(([v, l]) => h("option", { value: v, selected: v === c.speed_hours }, l)))));
}
function internetTab(d) {
  const i = d.internet, s = i.last_ok, now = Date.now() / 1000;
  const n = i.now;
  const banner = i.outage ? h("div", { class: "notice crit" }, icon("octagon"), h("div", {}, h("b", {}, `Down since ${fmtClock(i.outage.start)}`), h("div", { class: "small" }, `Probably ${i.outage.cause === "router" ? "the router" : i.outage.cause === "pi" ? "the Pi's own cable or Wi-Fi" : "the internet line; the router answers fine"}.`)))
    : n ? h("div", { class: "notice " + (n.up ? "good" : "warn") }, icon(n.up ? "check2" : "alert"), h("div", {}, h("b", {}, n.up ? "Online" : "Having trouble"),
      h("div", { class: "small" }, n.up ? `${fmtMs(n.ms)} ms to the internet · router ${n.gw ? "OK" : "not answering"} · checked every 30 s` : "The last check didn't get through."))) : null;
  const ranges = [["24h", "24 h"], ["7d", "7 days"], ["30d", "30 days"], ["90d", "90 days"]];
  const hist = netHist?.range === netRange ? netHist : null;
  const tile = (ic, lbl, val, unit, sub) => h("div", { class: "card tile" }, h("div", { class: "lbl" }, icon(ic), lbl), h("div", { class: "val" }, val, unit ? h("small", {}, unit) : null), h("div", { class: "sub" }, sub));
  const pct = (v) => v == null ? "—" : v >= 99.995 ? "100" : v.toFixed(2);
  return h("div", { class: "grid" },
    banner,
    h("div", { class: "grid g4" },
      tile("download", "Download", s ? fmtMbps(s.down) : "—", "Mbit/s", i.avg7 ? `7-day average ${fmtMbps(i.avg7.down)}` : ""),
      tile("upload", "Upload", s ? fmtMbps(s.up) : "—", "Mbit/s", i.avg7 ? `7-day average ${fmtMbps(i.avg7.up)}` : ""),
      tile("bolt", "Ping", s ? fmtMs(s.ping) : "—", "ms", s ? `jitter ${fmtMs(s.jitter)} ms${s.colo ? " · server " + s.colo : ""}` : ""),
      h("div", { class: "card tile" }, h("div", { class: "lbl" }, icon("refresh"), "Speed test"),
        h("div", { class: "sub" }, i.speed_running ? "Running now…" : s ? `Last ${fmtAgo(s.t)}` : "Never ran"),
        h("button", { class: "btn primary", style: "margin-top:8px", disabled: i.speed_running, onclick: async () => { await netOp({ op: "speedtest" }); netData.internet.speed_running = true; render(); setTimeout(() => { loadNet(); loadNetHist(); }, 9000); } },
          i.speed_running ? spinner() : icon("play"), i.speed_running ? "Testing…" : "Run a test now"))),
    h("div", { class: "grid g3" },
      tile("check2", "Online, last 24 h", pct(i.uptime["24h"]), "%", ""),
      tile("check2", "Last 7 days", pct(i.uptime["7d"]), "%", i.week.count ? `${plural(i.week.count, "outage")}, ${fmtDur(i.week.secs)} in all` : "no outages"),
      tile("check2", "Last 30 days", pct(i.uptime["30d"]), "%", `${plural(i.outages.length, "outage")}`)),
    h("div", { class: "range-bar" }, h("span", { class: "small muted" }, "Charts"),
      h("div", { class: "seg", role: "group" }, ranges.map(([k, l]) => h("button", { class: netRange === k ? "on" : "", onclick: () => { netRange = k; loadNetHist(); render(); } }, l)))),
    hist ? h("div", { class: "grid g2" },
      hist.speed.length > 1 ? chartPanel("Speed", hist.speed, [{ key: "down", name: "Download", color: "var(--series-1)" }, { key: "up", name: "Upload", color: "var(--series-2)" }], { floor: 10, fmt: (v) => fmtMbps(v) + " Mbit/s", tickFmt: (v) => String(+v.toFixed(0)) })
        : h("div", { class: "card panel" }, h("h4", {}, "Speed"), emptyState("bolt", "Not enough tests yet", "A chart appears after two speed tests.")),
      hist.checks.length > 1 ? chartPanel("Latency", hist.checks, [{ key: "ms", name: "To the internet", color: "var(--series-1)" }], { floor: 5, fmt: (v) => fmtMs(v) + " ms", tickFmt: (v) => String(+v.toFixed(0)) })
        : h("div", { class: "card panel" }, h("h4", {}, "Latency"), emptyState("globe", "Collecting", "Checks run every 30 seconds; the chart fills in over the next minutes."))) : skel(2, "lines"),
    h("div", { class: "card panel" }, h("h4", {}, "Outages, last 30 days"),
      i.outages.length ? h("div", { class: "scroll" }, h("table", { class: "tbl" }, h("tr", {}, h("th", {}, "When"), h("th", {}, "How long"), h("th", {}, "Cause")),
        i.outages.map((o) => h("tr", {}, h("td", {}, fmtWhen(o.start)), h("td", {}, o.end ? fmtDur(o.end - o.start) : h("b", { style: "color:var(--crit)" }, "still down")),
          h("td", {}, { router: "Router not answering", pi: "Pi's own connection", internet: "Internet line (router OK)" }[o.cause] || o.cause)))))
        : emptyState("check2", "No outages", "Checks run every 30 seconds. A drop of a minute or more is listed here.")),
    netSettingsCard(d));
}

// ------------------------------------------------------------ Apps
let appsData = null;
async function loadApps() { try { appsData = await api("admin/apps"); if (appsData.mc_unlocked != null) mcCon.unlocked = appsData.mc_unlocked; } catch (e) { appsData = appsData || { error: e.message }; } rerender("apps"); }
async function appOp(body, msg) { const r = await act(() => api("admin/apps", { json: body }), msg); if (r) { appsData = r; render(); } return r; }
function appsView() {
  const d = appsData;
  return h("div", {}, toolHead("Apps", "Each app runs in its own container on the Pi. Only your Tailscale devices can reach them."),
    !d ? skelCards() : d.error && !d.apps ? emptyState("alert", "Couldn't reach Docker", d.error) : h("div", { class: "grid" },
      d.error ? h("div", { class: "notice warn" }, icon("alert"), h("div", {}, "Docker didn't answer: " + d.error)) : null,
      d.apps.map(appCard), appBackupsCard(d)));
}
function appCtl(a) {
  const run = a.state === "running";
  return h("div", { class: "hm-appctl" },
    h("span", { class: "small muted" }, run && a.cpu != null ? `CPU ${a.cpu.toFixed(1)}%` + (a.mem && !/^0\s*B$/.test(a.mem) ? ` · ${a.mem}` : "") + ` · ${a.status}` : a.status || ""),
    run ? h("button", { class: "btn sm", onclick: () => appOp({ op: "restart", app: a.id }, `${a.name} restarted`) }, icon("refresh"), "Restart") : null,
    run ? h("button", { class: "btn sm danger", onclick: async () => { if ((await modal({ title: `Stop ${a.name}?`, body: a.always_on ? "It stays stopped until you start it again. This also turns off Always on." : "It stays stopped until you start it again (or the Pi restarts).", confirm: "Stop", danger: true })) != null) appOp({ op: "stop", app: a.id }, "Stopped"); } }, icon("pause"), "Stop")
      : h("button", { class: "btn sm primary", onclick: () => appOp({ op: "start", app: a.id }, `${a.name} started`) }, icon("play"), "Start"));
}
function urlRow(label, url) {
  return h("div", { class: "hm-url" }, h("small", { class: "muted" }, label), h("code", {}, url), h("button", { class: "btn ghost icon sm", "aria-label": "Copy", onclick: () => copyText(url) }, icon("copy")));
}
function appCard(a) {
  const head = h("h4", {}, icon(a.icon), a.name, h("span", { class: "muted small", style: "font-weight:400" }, " · " + a.what), h("span", { class: "r" }, appState(a)));
  const bk = a.backup ? h("div", { class: "small muted" }, a.backup.ok ? `Backed up ${fmtAgo(a.backup.t)} · ${fmtBytes(a.backup.size)}` : h("span", { style: "color:var(--crit)" }, `Last backup failed: ${a.backup.msg}`)) : null;
  let body = [];
  if (a.id === "vaultwarden") {
    body = [
      a.url ? h("div", { class: "hm-row" }, urlRow("Address", a.url), h("a", { class: "btn primary", href: a.url, target: "_blank", rel: "noopener" }, "Open", icon("ext"))) : null,
      h("ol", { class: "hm-steps small" },
        h("li", {}, "Open it and ", h("b", {}, "create your account"), ". The master password can't be recovered, so write it down somewhere safe."),
        h("li", {}, "In the Bitwarden app or browser extension, choose ", h("b", {}, "Self-hosted"), " and enter the address above."),
        h("li", {}, "Turn off new accounts below, so nobody else can sign up.")),
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!a.signups, onchange: (e) => appOp({ op: "signups", app: a.id, on: e.target.checked }, e.target.checked ? "New accounts allowed" : "New accounts turned off") }),
        "Allow new accounts", a.signups ? h("span", { class: "small", style: "color:var(--warn)" }, " — turn off once you've made yours") : null)];
  } else if (a.id === "homeassistant") {
    body = [
      a.url ? h("div", { class: "hm-row" }, urlRow("Over Tailscale", a.url), h("a", { class: "btn primary", href: a.url, target: "_blank", rel: "noopener" }, "Open", icon("ext"))) : null,
      a.lan ? urlRow("At home", a.lan) : null,
      h("p", { class: "small muted", style: "margin:0" }, "The first visit asks you to create the owner account. Smart devices on your Wi-Fi are discovered automatically; the Home Assistant phone app works with the address above.")];
  } else if (a.id === "minecraft") {
    body = [mcTop(a), a.hub ? mcWorlds(a) : h("p", { class: "small muted", style: "margin:0" }, "The worlds show up here once the server and its Hub plugin are running."), mcConsoleBlock(a)];
  }
  return h("div", { class: "card panel hm-appcard" }, head, h("div", { class: "grid", style: "gap:12px" }, body), h("div", { class: "hm-foot" }, bk, appCtl(a)));
}
// ---------------------------------------------------------------- Minecraft: server strip, world tiles, arena
const MCW = {
  lobby: { glyph: "✦", sub: "Where everyone arrives · gates to every world" },
  survival: { glyph: "🌲", sub: "The main world, with its nether and end" },
  arena: { glyph: "⚔️", sub: "Last one standing · kits · three maps" },
  custom: { glyph: "✨", sub: "" },
};
const MC_TYPE_NAMES = { normal: "Normal", flat: "Superflat", large_biomes: "Large biomes", amplified: "Amplified", void: "Void (empty)" };
const MC_MODE_NAMES = { survival: "Survival", creative: "Creative", adventure: "Adventure" };
function mcHead(hub, name, uuid, size = 22) {
  const u = uuid || ((hub && hub.uuids) || {})[name];
  const hue = [...(name || "?")].reduce((s, c) => s + c.charCodeAt(0), 0) * 47 % 360;
  const fb = h("span", { class: "mc-head mc-head-fb", style: `width:${size}px;height:${size}px;font-size:${Math.round(size * .55)}px;background:hsl(${hue} 42% 44%)` },
    (name || "?").replace(/^\./, "").charAt(0).toUpperCase());
  if (!u) return fb;
  const img = h("img", { class: "mc-head", src: `/api/admin/mc/head?u=${u}`, width: size, height: size, alt: "", loading: "lazy" });
  img.onerror = () => img.replaceWith(fb);
  return img;
}
function mcTop(a) {
  const mc = a.mc || {}, hub = a.hub || {}, ws = hub.worlds || [];
  const wof = (n) => ws.find((w) => w.name === n) || { title: n, kind: "custom" };
  const tps = hub.tps;
  return h("div", { class: "grid", style: "gap:10px" },
    h("div", { class: "mc-online" },
      h("div", { class: "mc-online-n" }, h("b", {}, mc.up ? `${mc.online}` : "—"), h("small", { class: "muted" }, mc.up ? ` / ${mc.max} online` : " offline")),
      h("div", { class: "mc-faces" }, (hub.players || []).length ? hub.players.map((p) => h("span", { class: "mc-face-chip k-" + wof(p.world).kind, title: `${p.name} · ${wof(p.world).title} · ❤ ${(p.health || 0) / 2}` },
        mcHead(hub, p.name, p.uuid, 22), h("span", {}, p.name), h("i", {}, wof(p.world).title)))
        : h("span", { class: "small muted" }, mc.up ? "Nobody's on right now" : "")),
      h("span", { class: "grow" }),
      tps != null ? h("span", { class: "mc-tps " + (tps >= 19 ? "ok" : tps >= 15 ? "meh" : "bad"), title: `Server ticks per second (20 is perfect) · ${hub.mspt} ms of work per tick` }, h("i"), `${tps.toFixed(1)} TPS`) : null,
      mc.version ? h("span", { class: "mc-ver" }, mc.version) : null),
    h("div", { class: "grid g2 tight" }, a.address ? urlRow("Join over Tailscale", a.address) : null, a.lan_address ? urlRow("Join at home", a.lan_address) : null),
    a.map ? h("div", { class: "hm-row" }, urlRow("World map", a.map), h("a", { class: "btn", href: a.map, target: "_blank", rel: "noopener" }, "Open map", icon("ext"))) : null,
    a.mc_alerts ? mcAlerts(a) : null);
}
// Phone alerts from the server: someone joins, arena highlights (rank-ups, records, duels).
function mcAlerts(a) {
  const c = a.mc_alerts, ig = c.ignore || [];
  const set = (patch, msg) => appOp(Object.assign({ op: "mc_alerts", app: "minecraft" }, patch), msg);
  const inp = h("input", { class: "input sm", placeholder: "Player", maxlength: 17, style: "width:120px" });
  const add = () => { const n = inp.value.trim(); if (n && !ig.includes(n)) set({ ignore: [...ig, n] }, `No join alerts for ${n}`); };
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter") add(); });
  return h("div", { class: "mc-alerts" }, h("span", { class: "mc-alerts-h" }, icon("bell"), "Phone alerts"),
    h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!c.joins, onchange: (e) => set({ joins: e.target.checked }, e.target.checked ? "You'll hear when someone joins" : "No join alerts") }), "Someone joins"),
    h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!c.highlights, onchange: (e) => set({ highlights: e.target.checked }, e.target.checked ? "Arena highlights on" : "Arena highlights off") }),
      h("span", { title: "Rank-ups, a new leader, kill-streak and parkour records, duel results" }, "Arena highlights")),
    c.joins ? h("span", { class: "mc-alerts-ig" }, h("small", { class: "muted" }, "not for"), ig.map((n) => h("span", { class: "hm-chip mc-pchip" }, mcHead(a.hub, n, null, 14), n,
      h("button", { class: "x", "aria-label": `Alert for ${n} again`, onclick: () => set({ ignore: ig.filter((x) => x !== n) }, `Join alerts for ${n} again`) }, icon("x")))), inp,
      h("button", { class: "btn sm ghost", onclick: add }, icon("plus"))) : null);
}
// The tile's banner is that world's sky right now: day, dusk, night or dawn, the sun or moon on
// its arc, rain when it's raining.
function mcSky(w, kids) {
  const t = (((w.time ?? 6000) % 24000) + 24000) % 24000;
  let top = "#4f9fe8", bot = "#bfe3ff", night = false;
  if (t >= 11600 && t < 13300) { top = "#3e4590"; bot = "#ff9f63"; }
  else if (t >= 13300 && t < 22300) { top = "#060a22"; bot = "#1d2858"; night = true; }
  else if (t >= 22300 && t < 23400) { top = "#5e67b8"; bot = "#ffb0a0"; }
  const sun = !night && !(t >= 12900 && t < 23000);
  const f = sun ? ((t + 700) % 24000) / 13400 : (t - 12900) / 10100;
  const k = Math.min(1, Math.max(0, f));
  const hrs = Math.floor((t / 1000 + 6) % 24), mins = Math.floor((t % 1000) * .06);
  const clock = `${sun ? "☀" : "☾"} ${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}${w.thunder ? " ⛈" : w.storm ? " 🌧" : ""}`;
  return h("div", { class: "mcw-sky" + (night ? " night" : "") + (w.storm ? " storm" : "") + (w.thunder ? " thunder" : ""), style: `background:linear-gradient(170deg, ${top}, ${bot})` },
    h("span", { class: sun ? "mcw-sun" : "mcw-moon", style: `left:${6 + k * 82}%;top:${62 - Math.sin(k * Math.PI) * 50}%` }),
    h("span", { class: "mcw-clock", title: "Time and weather in this world right now" }, clock), kids);
}
function mcWorlds(a) {
  const hub = a.hub;
  return h("div", {},
    h("div", { class: "hm-row", style: "margin-bottom:8px" }, h("b", { class: "small" }, "Worlds"),
      h("span", { class: "small muted" }, " · everyone arrives in the lobby; each world keeps its own inventories, ender chests and XP")),
    h("div", { class: "mcw-grid" }, hub.worlds.map((w) => mcWorldTile(a, w)),
      h("button", { class: "mcw mcw-new", onclick: () => mcNewWorld(a) }, h("span", { class: "mcw-plus" }, icon("plus")), h("b", {}, "New world"),
        h("small", {}, "Creative, superflat, void, a fresh survival… it gets its own gate in the lobby menu"))));
}
function mcChip(ic, text, title) { return text == null ? null : h("span", { class: "mcw-chip", title: title || "" }, icon(ic), text); }
function mcWorldTile(a, w) {
  const hub = a.hub, meta = MCW[w.kind] || MCW.custom, here = w.players || [];
  const sub = w.kind === "custom" ? [MC_MODE_NAMES[w.mode] || w.mode, w.hardcore ? "hardcore" : null, (MC_TYPE_NAMES[w.type] || w.type).toLowerCase(), w.seed ? `seed ${w.seed}` : null].filter(Boolean).join(" · ") : meta.sub;
  const rename = w.kind === "lobby" ? null : h("button", { class: "mcw-edit", "aria-label": `Rename ${w.title}`, onclick: async () => {
    const v = await modal({ title: `Rename ${w.title}`, body: "The name players see on the gates, the menu and their sidebar.", input: w.title, confirm: "Rename" });
    if (v && v !== w.title) appOp({ op: "world_title", app: "minecraft", name: w.name, title: v }, `Renamed to ${v}`);
  } }, icon("edit"));
  const sky = mcSky(w, [
    h("div", { class: "mcw-title" }, h("span", { class: "mcw-glyph" }, meta.glyph),
      h("div", {}, h("div", { class: "hm-row", style: "gap:6px;flex-wrap:nowrap" }, h("b", {}, w.title), rename), h("small", {}, sub))),
    h("div", { class: "mcw-who" }, here.length ? [h("span", { class: "mcw-heads" }, here.slice(0, 8).map((n) => mcHead(hub, n, null, 24))), h("small", {}, `${here.length} here`)]
      : h("small", {}, w.loaded === false ? "not loaded" : "nobody here")),
  ]);
  const chips = h("div", { class: "mcw-chips" }, mcChip("drive", w.size != null ? fmtBytes(w.size) : null, "Space on disk"),
    mcChip("grid", w.chunks != null ? `${w.chunks} chunks` : null, "Chunks loaded right now"), mcChip("body", w.entities != null ? `${w.entities} entities` : null, "Mobs, items and other entities loaded"),
    w.difficulty ? mcChip("gauge", w.difficulty, "Difficulty") : null, w.created && w.kind === "custom" ? mcChip("sparkle", `made ${fmtAgo(w.created)}`) : null);
  return h("div", { class: `mcw k-${w.kind}` }, sky, h("div", { class: "mcw-body" }, chips,
    w.kind === "arena" ? mcArena(a, w) : null, w.kind === "lobby" ? mcParkour(a) : null, mcAccess(a, w), mcAlways(w),
    w.kind === "custom" ? h("div", { class: "hm-row", style: "justify-content:flex-end" }, h("button", { class: "btn sm danger", onclick: () => mcDeleteWorld(w) }, icon("trash"), "Delete world")) : null));
}
function mcAccess(a, w) {
  const lobby = w.kind === "lobby";
  const invite = lobby ? a.whitelist_on !== false : !!w.restricted;
  const list = lobby ? (a.whitelist || []) : (w.allowed || []);
  const set = async (inv) => {
    if (inv === invite) return;
    if (lobby) {
      if (!inv && (await modal({ title: "Let anyone join the server?", body: "Anyone who can reach it (your home Wi-Fi or your Tailscale network) can join, not only listed players. Takes effect right away.", confirm: "Open it", danger: true })) == null) return;
      appOp({ op: "whitelist", app: "minecraft", on: inv }, inv ? "Only listed players can join the server" : "Anyone on your network can join");
    } else appOp({ op: "world_access", app: "minecraft", name: w.name, invite: inv }, inv ? `${w.title} is invite-only` : `${w.title} is open to everyone`);
  };
  const seg = h("div", { class: "mc-seg", role: "group", "aria-label": "Who can enter" },
    h("button", { class: invite ? "" : "on", "aria-pressed": String(!invite), onclick: () => set(false) }, lobby ? "Anyone" : "Everyone"),
    h("button", { class: invite ? "on" : "", "aria-pressed": String(invite), onclick: () => set(true) }, icon("lock"), lobby ? "Whitelist" : "Invite-only"));
  const inp = h("input", { class: "input sm", placeholder: lobby ? "Add a player to the whitelist" : "Invite a player", maxlength: 17 });
  const add = () => {
    const n = inp.value.trim();
    if (!n) return;
    (lobby ? appOp({ op: "whitelist_add", app: "minecraft", name: n }, `${n} can join the server`)
      : appOp({ op: "world_allow", app: "minecraft", name: w.name, player: n }, `${n} can enter ${w.title}`)).then(() => { inp.value = ""; });
  };
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter") add(); });
  const remove = (n) => lobby ? appOp({ op: "whitelist_remove", app: "minecraft", name: n }, `${n} removed`)
    : appOp({ op: "world_disallow", app: "minecraft", name: w.name, player: n }, `${n} can't enter ${w.title} now`);
  const note = lobby ? (invite ? "Only these players can connect at all. Friends also need your Tailscale network." : "Anyone who can reach the server can join, then pick a world.")
    : (invite ? "Only these players (and server ops) can go in; everyone else sees a lock on the gate." : "Anyone on the server can walk in from the lobby.");
  return h("div", { class: "mcw-sec" },
    h("div", { class: "mcw-sec-h" }, h("span", {}, lobby ? "Who can join the server" : "Who can enter"), seg),
    invite ? h("div", { class: "mcw-list" },
      h("div", { class: "hm-chips" }, list.length ? list.map((n) => h("span", { class: "hm-chip mc-pchip" }, mcHead(a.hub, n, null, 16), n,
        h("button", { class: "x", "aria-label": `Remove ${n}`, onclick: () => remove(n) }, icon("x")))) : h("span", { class: "small muted" }, lobby ? "Nobody yet: add yourself first." : "Nobody invited yet.")),
      h("div", { class: "hm-row" }, inp, h("button", { class: "btn sm", onclick: add }, icon("plus"), "Add"))) : null,
    h("small", { class: "muted" }, note));
}
function mcAlways(w) {
  if (w.kind === "lobby") return h("div", { class: "mcw-sec mcw-always" }, h("input", { type: "checkbox", class: "mc-toggle", checked: true, disabled: true, "aria-label": "Always loaded" }),
    h("div", {}, h("b", {}, "Always loaded"), h("small", { class: "muted" }, "It's where everyone arrives, so it never sleeps.")));
  const desc = { survival: "The chunks around spawn keep running with nobody online, so farms keep working. Also keeps the server running.",
    arena: "Keeps the arena loaded between rounds.", custom: "The chunks around spawn keep running with nobody online." }[w.kind];
  return h("label", { class: "mcw-sec mcw-always" },
    h("input", { type: "checkbox", class: "mc-toggle", checked: !!w.alwaysOn, onchange: (e) => appOp({ op: "world_alwayson", app: "minecraft", name: w.name, on: e.target.checked },
      e.target.checked ? `${w.title} stays on` : `${w.title} sleeps when it's empty`) }),
    h("div", {}, h("b", {}, "Always on"), h("small", { class: "muted" }, w.alwaysOn ? desc : "Sleeps when nobody's in it.")));
}
function mcArena(a, w) {
  const ar = a.hub.arena || {}, lv = ar.live, maps = a.hub.maps || [];
  const phases = { waiting: ["Waiting for players", "idle"], building: ["Building the next map", "busy"], countdown: ["Picking kits", "busy"],
    fight: [lv && lv.sudden ? "Sudden death" : "Fighting", lv && lv.sudden ? "sudden" : "live"], ending: ["Round over", "idle"] };
  const ph = lv ? phases[lv.phase] || [lv.phase, "idle"] : ["Arena offline", "idle"];
  const cur = lv ? (maps.find((m) => m.title === lv.map) || {}).id : null;
  const pill = h("div", { class: "mc-pill " + ph[1] }, h("i"), h("b", {}, ph[0]),
    lv && lv.phase !== "waiting" ? h("span", {}, ` · round ${lv.round} · ${lv.map}`) : null,
    lv && (lv.phase === "fight" || lv.phase === "countdown") ? h("span", {}, ` · ${lv.alive.length} alive: ${lv.alive.join(", ")}`) : null);
  const strip = maps.length ? h("div", { class: "mc-maps" }, maps.map((m) => h("button", { class: "mc-map" + (m.id === cur ? " cur" : ""), title: `${m.tagline || m.title} · click to play it next`,
    onclick: () => appOp({ op: "arena_map", app: "minecraft", map: m.id }, `${m.title} is up next`) },
    h("img", { src: `/api/admin/mc/mapimg?id=${m.id}`, alt: "", loading: "lazy" }), h("span", {}, m.title),
    m.id === cur ? h("em", {}, "now") : m.crumble ? h("em", { class: "crumble" }, "crumbles") : null))) : null;
  const top = ar.top || [];
  const podium = top.length ? h("div", { class: "mc-podium" }, [1, 0, 2].map((i) => top[i]
    ? h("div", { class: `mc-pod p${i + 1}` }, mcHead(a.hub, top[i].name, null, i === 0 ? 44 : 34), h("b", {}, top[i].name), mcRank(top[i].rank || "Unranked"), h("small", {}, `${top[i].wins} win${top[i].wins === 1 ? "" : "s"}`), h("div", { class: "mc-step" }, `${i + 1}`))
    : h("div", { class: `mc-pod p${i + 1} empty` }, h("div", { class: "mc-step" }, `${i + 1}`)))) : null;
  const kdOf = (p) => p.deaths ? p.kills / p.deaths : p.kills;
  const maxkd = Math.max(1, ...top.map(kdOf));
  const table = top.length ? h("div", { class: "scroll" }, h("table", { class: "tbl mc-lb" },
    h("tr", {}, ["", "Player", "Rank", "Wins", "Losses", "K/D", "Kills", "Deaths", "Streak", "Duels"].map((t) => h("th", {}, t))),
    top.map((p, i) => h("tr", {}, h("td", { class: "muted" }, `${i + 1}`),
      h("td", {}, h("span", { class: "hm-row", style: "gap:6px;flex-wrap:nowrap" }, mcHead(a.hub, p.name, null, 18), h("b", {}, p.name))),
      h("td", {}, mcRank(p.rank || "Unranked")), h("td", {}, `${p.wins}`), h("td", {}, `${p.losses}`),
      h("td", {}, h("div", { class: "mc-kd" }, h("i", { style: `width:${Math.round(kdOf(p) / maxkd * 100)}%` }), h("span", {}, kdOf(p).toFixed(2)))),
      h("td", {}, `${p.kills}`), h("td", {}, `${p.deaths}`), h("td", {}, p.streak ? `🔥 ${p.streak}` : "0", h("small", { class: "muted" }, ` best ${p.best}`)),
      h("td", {}, `${p.duelWins || 0}–${p.duelLosses || 0}`))))) : h("p", { class: "small muted", style: "margin:0" }, "No rounds played yet.");
  const duel = ar.duel ? h("div", { class: "mc-pill duel" }, h("i"), h("b", {}, "Duel"), h("span", {}, ` · ${(ar.duel.duelists || []).join(" vs ")} · ${ar.duel.map} · ${ar.duel.phase === "fight" ? "fighting" : ar.duel.phase}`)) : null;
  return h("div", { class: "mcw-sec mc-arena" }, pill, duel,
    strip ? h("div", { class: "mcw-sec-h" }, h("span", {}, "Maps"), h("small", { class: "muted" }, "click one to play it next")) : null, strip,
    h("div", { class: "mcw-sec-h" }, h("span", {}, "Leaderboard"), h("small", { class: "muted" }, `${plural(ar.rounds || 0, "round")} played`)), podium, table,
    mcKits(ar.kits || {}));
}
const MC_RANK_COLORS = { Unranked: "#8a8a8a", Bronze: "#cd7f32", Silver: "#a9b3bd", Gold: "#d4a106", Platinum: "#4fc3c3", Diamond: "#29b6d8", Netherite: "#7d5b78" };
function mcRank(rank) { return h("span", { class: "mc-rank", style: `--rc:${MC_RANK_COLORS[rank] || "#888"}`, title: rank }, rank === "Unranked" ? "◇" : "◆", h("small", {}, rank)); }
const MC_KITS = [["knight", "Knight", "#d4a106"], ["archer", "Archer", "#3fa34d"], ["tank", "Tank", "#29a3c4"], ["mace", "Mace", "#c060c0"], ["crystal", "Crystal", "#7a3fb0"]];
// Which kit wins: win rate (of the rounds it was played in) and K/D, to spot one that needs a nerf.
function mcKits(kits) {
  const rows = MC_KITS.map(([id, name, col]) => [name, col, kits[id] || { rounds: 0, wins: 0, kills: 0, deaths: 0 }]).filter((r) => r[2].rounds > 0);
  if (!rows.length) return null;
  return h("div", { class: "mc-kits" }, h("div", { class: "mcw-sec-h" }, h("span", {}, "Kits"), h("small", { class: "muted" }, "win rate per round played · K/D")),
    rows.map(([name, col, k]) => {
      const wr = k.rounds ? k.wins / k.rounds : 0, kd = k.deaths ? k.kills / k.deaths : k.kills;
      return h("div", { class: "mc-kit" }, h("b", { style: `color:${col}` }, name),
        h("div", { class: "mc-kit-bar", title: `${k.wins} wins in ${k.rounds} rounds` }, h("i", { style: `width:${Math.round(wr * 100)}%;background:${col}` }), h("span", {}, `${Math.round(wr * 100)}%`)),
        h("small", { class: "muted" }, `K/D ${kd.toFixed(2)} · ${plural(k.rounds, "round")}`));
    }));
}
function mcParkour(a) {
  const pk = ((a.hub.arena || {}).parkour) || [];
  return h("div", { class: "mcw-sec" }, h("div", { class: "mcw-sec-h" }, h("span", {}, "Parkour"), h("small", { class: "muted" }, "best times · the gold plate by the plaza")),
    pk.length ? h("div", { class: "mc-pk" }, pk.map((p, i) => h("div", { class: "mc-pk-row" }, h("span", { class: "muted" }, `${i + 1}`), mcHead(a.hub, p.name, null, 18), h("b", {}, p.name),
      h("span", { class: "grow" }), h("span", { class: "mc-pk-t" }, `${(p.ms / 1000).toFixed(2)} s`))))
      : h("p", { class: "small muted", style: "margin:0" }, "Nobody's finished the course yet."));
}
async function mcNewWorld(a) {
  const name = h("input", { class: "input", placeholder: "e.g. creative", maxlength: 32 });
  const title = h("input", { class: "input", placeholder: "e.g. Creative Plots", maxlength: 32 });
  const seed = h("input", { class: "input", placeholder: "Random", maxlength: 64 });
  const type = h("select", { class: "input" }, (a.world_types || Object.keys(MC_TYPE_NAMES)).map((k) => h("option", { value: k }, MC_TYPE_NAMES[k] || k)));
  const mode = h("select", { class: "input" }, Object.entries(MC_MODE_NAMES).map(([k, l]) => h("option", { value: k }, l)));
  const hard = h("input", { type: "checkbox" });
  const f = (l, el, hint) => h("label", { style: "display:grid;gap:4px" }, h("small", { class: "muted" }, l), el, hint ? h("small", { class: "muted" }, hint) : null);
  const body = h("div", { class: "grid", style: "gap:10px" },
    h("p", { class: "small muted", style: "margin:0" }, "It's made right away, alongside the others: nobody gets kicked. Players reach it from the lobby's world menu, with a fresh inventory of its own."),
    h("div", { class: "grid g2 tight" }, f("Name", name, "Letters, digits, - and _"), f("Shown as", title, "Optional")),
    h("div", { class: "grid g2 tight" }, f("Type", type), f("Game mode", mode)),
    f("Seed", seed, "Optional: a number or any text"),
    h("label", { class: "check" }, hard, h("b", {}, "Hardcore"), " — one life, hard difficulty"));
  setTimeout(() => name.focus(), 50);
  const ok = await modal({ title: "New world", body, confirm: "Create", onOk: () => {
    const n = name.value.trim();
    if (!/^[A-Za-z0-9_-]{1,32}$/.test(n)) throw new Error("Pick a name: letters, digits, - or _");
    if ((a.hub.worlds || []).some((w) => w.name.toLowerCase() === n.toLowerCase())) throw new Error(`There's already a world called ${n}`);
  } });
  if (ok == null) return;
  appOp({ op: "world_create", app: "minecraft", name: name.value.trim(), title: title.value.trim(), seed: seed.value.trim(), type: type.value, mode: mode.value, hardcore: hard.checked },
    `${title.value.trim() || name.value.trim()} is ready`);
}
async function mcDeleteWorld(w) {
  const v = await modal({ title: `Delete ${w.title}?`, body: `Anyone in it goes to the lobby, a copy goes to Backups › Apps › minecraft › deleted-worlds, then it's removed. Type ${w.name} to confirm.`,
    input: "", confirm: "Delete", danger: true, onOk: (v) => { if (v !== w.name) throw new Error(`Type ${w.name} to confirm`); } });
  if (v != null) appOp({ op: "world_delete", app: "minecraft", name: w.name }, `${w.title} deleted (copy kept)`);
}
// Minecraft console: one long-lived panel (kept across renders so the log's scroll and the
// command box's focus survive the page's 15 s refresh), polled every 2 s while open.
const mcCon = { open: false, lines: [], mine: [], hist: [], hi: -1, sig: "", el: null, log: null, inp: null, sug: null, stick: true, top: 0, busy: false,
  comp: null, cyc: -1, compT: 0, compSeq: 0 };
function mcConEl() {
  if (mcCon.el) return mcCon.el;
  const log = mcCon.log = h("pre", { class: "term mc-log", "aria-live": "polite" });
  log.addEventListener("scroll", () => { mcCon.top = log.scrollTop; mcCon.stick = log.scrollHeight - log.scrollTop - log.clientHeight < 30; });
  const inp = mcCon.inp = h("input", { class: "input mc-cmd", placeholder: "Command, e.g. say hi  ·  ↑ for earlier ones", maxlength: 256, autocomplete: "off", spellcheck: "false", autocapitalize: "off" });
  inp.addEventListener("input", () => { mcCon.cyc = -1; mcCompleteSoon(); });
  inp.addEventListener("keydown", (e) => {
    if (e.key === "Tab") { if (inp.value.trim()) { e.preventDefault(); mcTab(e.shiftKey ? -1 : 1); } return; }
    if (e.key === "Escape") { mcCon.comp = null; mcSugPaint(); return; }
    if (e.key === "Enter") { e.preventDefault(); mcSend(inp.value); }
    else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
      if (!mcCon.hist.length) return;
      e.preventDefault();
      mcCon.hi = e.key === "ArrowUp" ? Math.min(mcCon.hist.length - 1, mcCon.hi + 1) : Math.max(-1, mcCon.hi - 1);
      inp.value = mcCon.hi < 0 ? "" : mcCon.hist[mcCon.hi];
    }
  });
  const quick = [["list", "Who's on"], ["save-all", "Save world"], ["time set day", "Make it day"], ["weather clear", "Clear weather"]];
  mcCon.sug = h("div", { class: "mc-sug" });
  mcCon.el = h("div", { class: "mc-con" },
    log,
    h("div", { class: "hm-row" }, h("span", { class: "mc-prompt", "aria-hidden": "true" }, ">"), inp, h("button", { class: "btn primary", onclick: () => mcSend(inp.value) }, "Send")),
    mcCon.sug,
    h("div", { class: "hm-row" }, quick.map(([c, l]) => h("button", { class: "btn sm ghost", title: c, onclick: () => mcSend(c) }, l)),
      h("button", { class: "btn sm ghost", title: "Copy the whole log", onclick: () => copyText(mcCon.log.innerText) }, icon("copy"), "Copy log"),
      h("span", { class: "small muted", style: "margin-left:auto" }, "Tab completes. No slash needed. ", h("code", {}, "stop"), " shuts the server down.")));
  mcCon.el.__keep = true;
  return mcCon.el;
}
function mcPaint() {
  if (!mcCon.log) return;
  const all = [...mcCon.lines.map(([t, x]) => ({ t, x })), ...mcCon.mine].sort((a, b) => a.t - b.t);
  const sig = `${mcCon.lines.length}:${mcCon.lines.at(-1)?.[0]}:${mcCon.lines.at(-1)?.[1]}:${mcCon.mine.length}`;
  if (sig === mcCon.sig) return;
  // don't redraw under a selection the user is making or about to copy; the next poll catches up
  const sel = document.getSelection();
  if (sel && !sel.isCollapsed && mcCon.log.contains(sel.anchorNode)) return;
  mcCon.sig = sig;
  mcCon.log.replaceChildren(...(all.length ? all.map((l) => h("div", { class: l.cls || mcLineCls(l.x) }, l.x)) : [h("div", { class: "muted" }, "Nothing logged yet.")]));
  if (mcCon.stick) mcCon.log.scrollTop = mcCon.log.scrollHeight;
}
function mcLineCls(x) { return /\b(ERROR|SEVERE)\b/.test(x) ? "e" : /\bWARN\b/.test(x) ? "w" : /joined the game|left the game/.test(x) ? "j" : /<[\w]{3,16}> /.test(x) ? "c" : ""; }
async function mcPoll() {
  if (!mcCon.open) return;
  try { const r = await apiOnce("admin/mc-console?tail=400"); mcCon.lines = r.lines; mcCon.state = r.state; }
  catch (e) {
    if (e.data?.mc_locked) { mcCon.unlocked = false; mcToggle(false); toast("The console locked (signed in again?). Unlock it with your passkey."); return; }
    mcCon.lines = [[Date.now() / 1000, "Couldn't read the log: " + e.message]];
  }
  mcPaint();
}
// Tab completion: suggestions come from the server (the commands' usage + player names)
function mcCompleteSoon() { clearTimeout(mcCon.compT); mcCon.compT = setTimeout(mcComplete, 180); }
async function mcComplete() {
  const line = mcCon.inp.value, seq = ++mcCon.compSeq;
  if (!line.trim()) { mcCon.comp = null; mcSugPaint(); return null; }
  try {
    const r = await apiOnce("admin/mc-complete?line=" + encodeURIComponent(line.replace(/^\//, "")));
    if (seq !== mcCon.compSeq) return null;
    mcCon.comp = { ...r, line: line.replace(/^\//, ""), base: line.replace(/^\//, "").slice(0, r.from) };
  } catch { mcCon.comp = null; }
  mcSugPaint();
  return mcCon.comp;
}
function mcApply(word, space) {
  const c = mcCon.comp; if (!c) return;
  mcCon.inp.value = c.base + word + (space ? " " : "");
  mcCon.inp.focus();
}
async function mcTab(dir) {
  let c = mcCon.comp;
  if (!c || c.line !== mcCon.inp.value.replace(/^\//, "") && mcCon.cyc < 0) { clearTimeout(mcCon.compT); c = await mcComplete(); }
  if (!c || !c.suggestions.length) return;
  const s = c.suggestions;
  if (s.length === 1) { mcApply(s[0], true); mcCon.cyc = -1; mcCompleteSoon(); return; }
  if (mcCon.cyc < 0) {   // first Tab: fill in what all suggestions share
    const part = c.line.slice(c.from);
    let pre = s[0];
    for (const x of s) while (!x.toLowerCase().startsWith(pre.toLowerCase())) pre = pre.slice(0, -1);
    if (pre.length > part.length) { mcApply(pre); mcCon.comp = { ...c, line: c.base + pre }; return; }
  }
  mcCon.cyc = (mcCon.cyc + dir + s.length + (mcCon.cyc < 0 && dir < 0 ? 1 : 0)) % s.length;
  mcApply(s[mcCon.cyc]);
  mcSugPaint();
}
function mcSugPaint() {
  const el = mcCon.sug; if (!el) return;
  const c = mcCon.comp;
  if (!c || (!c.suggestions.length && !c.hints.length)) { el.replaceChildren(); return; }
  el.replaceChildren(
    ...c.hints.slice(0, 3).map((u) => h("div", { class: "mc-hint" }, u)),
    c.suggestions.length ? h("div", { class: "mc-chips" }, c.suggestions.slice(0, 24).map((x, i) =>
      h("button", { class: "mc-chip" + (i === mcCon.cyc ? " on" : ""), onmousedown: (e) => e.preventDefault(), onclick: () => { mcApply(x, true); mcCon.cyc = -1; mcCompleteSoon(); } }, x)),
      c.suggestions.length > 24 ? h("span", { class: "small muted" }, `+${c.suggestions.length - 24} more`) : null) : null);
}
async function mcSend(cmd) {
  cmd = cmd.trim().replace(/^\//, "").trim();
  if (!cmd || mcCon.busy) return;
  if (/^(stop|end)\b/i.test(cmd) && (await modal({ title: "Stop the Minecraft server?", body: "Everyone is kicked and the server stays off until you press Start.", confirm: "Stop", danger: true })) == null) return;
  if (mcCon.hist[0] !== cmd) mcCon.hist.unshift(cmd);
  mcCon.hist.length = Math.min(mcCon.hist.length, 50); mcCon.hi = -1;
  mcCon.inp.value = ""; mcCon.busy = true; mcCon.stick = true; mcCon.comp = null; mcCon.cyc = -1; mcSugPaint();
  const t = Date.now() / 1000;
  mcCon.mine.push({ t, x: "> " + cmd, cls: "me" });
  mcPaint();
  try {
    const r = await apiOnce("admin/mc-console", { json: { cmd } });
    const reply = (r.reply || "").trim();
    mcCon.mine.push({ t: t + 0.001, x: reply || "(done, no reply)", cls: reply ? "re" : "re muted" });
  } catch (e) { mcCon.mine.push({ t: t + 0.001, x: e.message, cls: "e" }); }
  mcCon.mine = mcCon.mine.slice(-200); mcCon.busy = false;
  mcPaint(); mcCon.inp.focus();
  setTimeout(mcPoll, 600);
}
// Unlocking takes a passkey once; the server then keeps the console open for the rest of this sign-in session.
async function mcOpen() {
  if (!mcCon.unlocked) {
    try { await api("admin/mc-unlock", { json: {} }); }
    catch (e) { if (e.message !== "Cancelled") toast(e.message); return; }
    mcCon.unlocked = true;
  }
  mcToggle(true);
}
function mcToggle(on) {
  mcCon.open = on;
  if (on) { mcConEl(); mcCon.stick = true; mcCon.sig = ""; every("mccon", 2000, mcPoll); setTimeout(() => mcCon.inp?.focus(), 50); }
  else stopEvery("mccon");
  render();
}
function mcConsoleBlock(a) {
  if (a.state !== "running") return mcCon.open ? (mcToggle(false), null) : null;
  if (!mcCon.open) return h("div", {}, h("div", { class: "hm-row" }, h("button", { class: "btn", onclick: mcOpen }, icon(mcCon.unlocked ? "term" : "lock"), mcCon.unlocked ? "Open console" : "Unlock console"),
    mcCon.unlocked ? null : h("span", { class: "small muted" }, "Needs your passkey once; it stays unlocked until you sign out.")));
  const el = mcConEl(), focused = document.activeElement === mcCon.inp;
  if (!toolTimers.mccon) every("mccon", 2000, mcPoll);   // came back to the page with it open
  requestAnimationFrame(() => { if (mcCon.stick) mcCon.log.scrollTop = mcCon.log.scrollHeight; else mcCon.log.scrollTop = mcCon.top; if (focused) mcCon.inp.focus(); });
  return h("div", { class: "grid", style: "gap:8px" },
    h("div", { class: "hm-row" }, h("b", { class: "small" }, "Server console"), h("span", { class: "small muted" }, "live · updates every 2 s"),
      h("button", { class: "btn sm ghost", style: "margin-left:auto", onclick: () => mcToggle(false) }, icon("x"), "Close")),
    el);
}
function appBackupsCard(d) {
  const c = d.settings;
  return h("div", { class: "card panel" }, h("h4", {}, icon("backup"), "App backups", h("span", { class: "r" }, status(c.backup ? "good" : "mute", c.backup ? "Daily" : "Off"))),
    h("p", { class: "small muted", style: "margin:0 0 10px" }, `Every night at ${String(c.hour).padStart(2, "0")}:00 each app's data is packed into ${d.backup_dir}, so the nightly NAS backup to the USB drive takes it along. The last ${c.keep} days are kept.`),
    h("div", { class: "hm-row" },
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: c.backup, onchange: (e) => appOp({ op: "settings", backup: e.target.checked }, "Saved") }), "Back up apps every day"),
      h("button", { class: "btn", disabled: d.backup_running, onclick: () => { appOp({ op: "backup" }, "Backing up the apps…"); setTimeout(loadApps, 15000); } }, d.backup_running ? spinner() : icon("backup"), d.backup_running ? "Backing up…" : "Back up now")));
}

// ------------------------------------------------------------ Clipboard
let clipData = null, clipCtl = null, clipNoteT = 0, clipNoteDirty = false;
const CLIENT_ID = Math.random().toString(36).slice(2);
function clipStart() {
  clipStop();
  const ctl = clipCtl = new AbortController();
  (async () => {
    let fails = 0;
    while (clipCtl === ctl && state.view === "clip") {
      try {
        const ver = clipData?.ver ?? -1;
        const d = await apiOnce(`clip?since=${ver}&wait=${ver >= 0 ? 1 : 0}`, { signal: ctl.signal });
        fails = 0;
        if (clipCtl !== ctl) return;
        clipData = d; render();
      } catch (e) {
        if (ctl.signal.aborted) return;
        await sleep(Math.min(15000, 1000 * 2 ** fails++));
      }
    }
  })();
}
function clipStop() { if (clipCtl) { clipCtl.abort(); clipCtl = null; } }
async function clipAdd(text) { if (!text.trim()) return false; return !!(await act(() => api("clip", { json: { op: "add", text } }))); }
async function clipUpload(files) {
  for (const f of files) {
    if (f.size > 50 * 1024 * 1024) { toast(`${f.name} is over 50 MB; use Files for big ones`); continue; }
    const name = f.name && f.name !== "image.png" ? f.name : `Pasted ${new Date().toLocaleString().replace(/[/:]/g, "-")}.${(f.type.split("/")[1] || "png").replace("jpeg", "jpg")}`;
    toast(`Sending ${name}…`);
    try {
      const r = await fetch("/api/clip/upload?name=" + encodeURIComponent(name), { method: "POST", body: f, headers: { "X-Requested-With": "nas-web", "Content-Type": f.type || "application/octet-stream" } });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
    } catch (e) { toast(e.message); }
  }
}
function linkify(text) {
  const out = []; let last = 0;
  for (const m of text.matchAll(/https?:\/\/[^\s<>"')\]]+/g)) {
    out.push(text.slice(last, m.index), h("a", { href: m[0], target: "_blank", rel: "noopener noreferrer" }, m[0])); last = m.index + m[0].length;
  }
  out.push(text.slice(last));
  return out;
}
async function copyImage(it) {
  try {
    const blob = await (await fetch(`/api/clip/file?id=${it.id}&inline=1`)).blob();
    const png = blob.type === "image/png" ? blob : await new Promise((res) => { const img = new Image(); img.onload = () => { const c = document.createElement("canvas"); c.width = img.naturalWidth; c.height = img.naturalHeight; c.getContext("2d").drawImage(img, 0, 0); c.toBlob(res, "image/png"); }; img.src = URL.createObjectURL(blob); });
    await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);
    toast("Image copied");
  } catch { toast("This browser can't copy images; use Download"); }
}
function clipItem(it) {
  const isImg = it.file && it.mime?.startsWith("image/") && it.mime !== "image/svg+xml";
  const long = it.text && (it.text.length > 400 || it.text.split("\n").length > 8);
  const body = it.text ? h("div", { class: "hm-cliptext" + (long ? " clamp" : ""), onclick: (e) => { if (long && !e.target.closest("a")) e.currentTarget.classList.toggle("clamp"); } }, linkify(it.text))
    : isImg ? h("a", { href: `/api/clip/file?id=${it.id}&inline=1`, target: "_blank" }, h("img", { class: "hm-clipimg", src: `/api/clip/file?id=${it.id}&inline=1`, alt: it.name, loading: "lazy" }))
    : h("div", { class: "hm-clipfile" }, icon(kind(it.name)), h("b", {}, it.name), h("span", { class: "small muted" }, fmtBytes(it.size)));
  return h("div", { class: "hm-clip" + (it.pin ? " pinned" : ""), "data-id": it.id },
    body,
    h("div", { class: "hm-clipmeta" },
      h("span", { class: "small muted grow" }, it.pin ? [icon("pin", "i xs"), " "] : null, `${it.dev} · ${fmtAgo(it.t)}`),
      it.text ? h("button", { class: "btn sm", onclick: () => copyText(it.text) }, icon("copy"), "Copy") : null,
      isImg && window.ClipboardItem ? h("button", { class: "btn sm", onclick: () => copyImage(it) }, icon("copy"), "Copy") : null,
      it.file ? h("a", { class: "btn sm", href: `/api/clip/file?id=${it.id}`, download: it.name }, icon("download"), "Save") : null,
      h("button", { class: "btn ghost icon sm", "aria-label": "More", onclick: (e) => { const r = e.currentTarget.getBoundingClientRect(); popMenu(r.left, r.bottom + 4, [
        { icon: "pin", label: it.pin ? "Unpin" : "Pin (keep it)", fn: () => act(() => api("clip", { json: { op: "pin", id: it.id, pin: !it.pin } })) },
        ...(it.text ? [{ icon: "book", label: "Save link to Reading", fn: () => { const u = it.text.match(/https?:\/\/\S+/); if (u) readAdd(u[0]); else toast("No link in this one"); } },
          { icon: "download", label: "Download link", fn: () => { const u = it.text.match(/(https?|magnet):\S+/); if (u) { dlPrefill = u[0]; go("downloads"); } else toast("No link in this one"); } }] : []),
        { icon: "trash", label: "Delete", danger: true, fn: () => act(() => api("clip", { json: { op: "delete", id: it.id } })) }]); } }, icon("more"))));
}
function clipView() {
  const d = clipData;
  const ta = h("textarea", { class: "input hm-compose", id: "clip-compose", rows: 3, placeholder: PHONE ? "Paste or type here…" : "Paste or type here — ⌘/Ctrl + Enter sends it to your other devices",
    onkeydown: async (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send(); } },
    onpaste: (e) => { const files = [...(e.clipboardData?.files || [])]; if (files.length) { e.preventDefault(); clipUpload(files); } } });
  const send = async () => { const el = $("#clip-compose"); if (await clipAdd(el.value)) { el.value = ""; el.focus(); } };
  const fileIn = h("input", { type: "file", multiple: true, hidden: true, onchange: (e) => { clipUpload([...e.target.files]); e.target.value = ""; } });
  const note = d?.note || { text: "" };
  const noteEl = h("textarea", { class: "input hm-note", id: "clip-note", value: note.text, placeholder: "A scratch pad shared by all your devices. It saves as you type.",
    oninput: (e) => { clipNoteDirty = true; clearTimeout(clipNoteT); const v = e.target.value; clipNoteT = setTimeout(async () => { await act(() => api("clip", { json: { op: "note", text: v, client: CLIENT_ID } })); clipNoteDirty = false; }, 700); } });
  noteEl.value = note.text;
  const items = d?.items || [];
  return h("div", { class: "hm-clippage" },
    toolHead("Clipboard", d ? `${plural(items.length, "item")} · you're on ${d.me}` : "Loading…",
      items.some((i) => !i.pin) ? h("button", { class: "btn ghost", onclick: async () => { if ((await modal({ title: "Clear the clipboard?", body: "Everything except pinned items is removed from all your devices.", confirm: "Clear", danger: true })) != null) act(() => api("clip", { json: { op: "clear" } })); } }, "Clear") : null),
    h("div", { class: "hm-clipcols" },
      h("div", { class: "card panel hm-clipcard", ondragover: (e) => { if (e.dataTransfer?.types?.includes("Files")) { e.preventDefault(); e.currentTarget.classList.add("over"); } },
        ondragleave: (e) => e.currentTarget.classList.remove("over"), ondrop: (e) => { e.preventDefault(); e.currentTarget.classList.remove("over"); clipUpload([...e.dataTransfer.files]); } },
        h("div", { class: "hm-composer" }, ta,
          h("div", { class: "hm-row" }, fileIn,
            h("button", { class: "btn ghost", onclick: () => fileIn.click() }, icon("paperclip"), "File or photo"),
            navigator.clipboard?.readText ? h("button", { class: "btn ghost", onclick: async () => { try { const t = await navigator.clipboard.readText(); if (t) clipAdd(t); else toast("Your clipboard is empty"); } catch { toast("The browser didn't allow reading the clipboard; paste into the box instead"); } } }, icon("clipboard"), "Paste mine") : null,
            h("button", { class: "btn primary", style: "margin-left:auto", onclick: send }, icon("send"), "Send"))),
        !d ? skel(3) : items.length ? h("div", { class: "hm-clips" }, items.map(clipItem))
          : emptyState("clipboard", "Nothing here yet", "Paste text, a link or a screenshot. It appears on every device signed in to the NAS, right away.")),
      h("div", { class: "card panel hm-notecard" }, h("h4", {}, icon("edit"), "Notepad", h("span", { class: "r small muted", style: "font-weight:400" },
        clipNoteDirty ? "Saving…" : note.t ? `Saved · ${note.dev} · ${fmtAgo(note.t)}` : "")), noteEl)));
}

// ------------------------------------------------------------ Reading
let readData = null, readFilter = (() => { try { return localStorage.getItem("readFilter"); } catch { return null; } })() || "unread", readQ = "", readItem = null, readSearchT = 0;
const readPrefs = () => { try { return { theme: "auto", size: 19, font: "serif", ...JSON.parse(localGet("readerPrefs") || "{}") }; } catch { return { theme: "auto", size: 19, font: "serif" }; } };
async function loadReading() {
  try { readData = await api(`reading?filter=${readFilter}&q=${encodeURIComponent(readQ)}`); } catch (e) { readData = readData || { error: e.message }; }
  rerender("reading");
  if (readData?.items?.some((x) => x.saving)) setTimeout(() => { if (state.view === "reading") loadReading(); }, 3000);
}
async function readAdd(url, title) {
  const r = await act(() => api("reading", { json: { op: "add", url, title } }));
  if (r) { toast(r.existing ? "Already saved — moved to the top" : "Saving it for later…"); if (state.view === "reading") loadReading(); }
  return r;
}
async function readOp(body, msg) { await act(() => api("reading", { json: body }), msg); if (state.view === "reading") loadReading(); }
function readingView() {
  if (state.sub) return readerView(state.sub);
  const d = readData, c = d?.counts || {};
  const urlIn = h("input", { class: "input grow", id: "read-url", type: "url", placeholder: "Paste a link to save it for later", onkeydown: (e) => { if (e.key === "Enter") save(); } });
  const save = async () => { const el = $("#read-url"); const v = el.value.trim(); if (!v) return; if (await readAdd(/^https?:/i.test(v) ? v : "https://" + v)) el.value = ""; };
  const search = h("input", { class: "input", type: "search", placeholder: "Search everything you saved", value: readQ, style: "max-width:320px",
    oninput: (e) => { readQ = e.target.value; clearTimeout(readSearchT); readSearchT = setTimeout(loadReading, 250); } });
  const filters = [["unread", "Unread", c.unread], ["starred", "Starred", c.starred], ["all", "All", c.all]];
  const items = d?.items || [];
  return h("div", {},
    toolHead("Reading", d?.counts ? `${c.unread || 0} unread · ${c.all || 0} saved · kept on the Pi with a PDF copy` : "Loading…"),
    h("div", { class: "card panel" }, h("div", { class: "hm-row" }, urlIn, h("button", { class: "btn primary", onclick: save }, icon("plus"), "Save"))),
    h("div", { class: "hm-row", style: "margin:14px 0" }, search,
      h("div", { class: "seg", role: "group" }, filters.map(([k, l, n]) => h("button", { class: readFilter === k && !readQ ? "on" : "", onclick: () => { readFilter = k; readQ = ""; localSet("readFilter", k); loadReading(); render(); } }, l, n ? h("span", { class: "muted" }, ` ${n}`) : null)))),
    !d ? skel(4) : d.error ? emptyState("alert", "Couldn't load", d.error)
      : items.length ? h("div", { class: "hm-reads" }, items.map(readCard))
      : readQ ? emptyState("search", "Nothing found", `No saved article mentions “${readQ}”.`)
      : emptyState("book", readFilter === "unread" ? "All caught up" : "Nothing saved yet", "Paste a link above, use the bookmarklet below, or share a page to the NAS app on your phone."),
    saveAnywhereCard());
}
function readCard(it) {
  const mins = Math.max(1, Math.round((it.words || 0) / 220));
  return h("div", { class: "card hm-read" + (it.read_at ? " done" : ""), onclick: (e) => { if (!e.target.closest("button, a") && it.status === "ok") go("reading/" + it.id); } },
    it.image ? h("img", { class: "hm-readimg", src: `/api/reading/asset?id=${it.id}&f=${it.image}`, alt: "", loading: "lazy" }) : h("div", { class: "hm-readimg ph" }, (it.site || "?")[0].toUpperCase()),
    h("div", { class: "grow", style: "min-width:0" },
      h("b", { class: "hm-readtitle" }, it.title || it.url),
      h("div", { class: "small muted" }, [it.site, it.status === "ok" ? `${mins} min` : null, `saved ${fmtAgo(it.added)}`].filter(Boolean).join(" · ")),
      it.saving ? h("div", { class: "small", style: "margin-top:4px" }, spinner(), " Saving the page and its pictures…")
        : it.status === "error" ? h("div", { class: "small", style: "color:var(--crit);margin-top:4px" }, it.error, " ", h("button", { class: "btn sm", onclick: () => readOp({ op: "retry", id: it.id }) }, "Try again"))
        : it.snip ? h("div", { class: "small hm-snip", html: escapeHtml(it.snip).replace(/\[\[/g, "<mark>").replace(/\]\]/g, "</mark>") })
        : it.excerpt ? h("div", { class: "small muted hm-excerpt" }, it.excerpt) : null),
    h("div", { class: "hm-readacts" },
      h("button", { class: "btn ghost icon sm" + (it.starred ? " on" : ""), "aria-label": it.starred ? "Unstar" : "Star", title: it.starred ? "Unstar" : "Star", onclick: () => readOp({ op: "star", id: it.id, star: !it.starred }) }, icon("star")),
      h("button", { class: "btn ghost icon sm", "aria-label": "More", onclick: (e) => { const r = e.currentTarget.getBoundingClientRect(); popMenu(r.left - 120, r.bottom + 4, [
        { icon: it.read_at ? "restore" : "check", label: it.read_at ? "Mark as unread" : "Mark as read", fn: () => readOp({ op: "read", id: it.id, read: !it.read_at }) },
        { icon: "ext", label: "Open the original", fn: () => open(it.url, "_blank", "noopener") },
        ...(it.pdf ? [{ icon: "doc", label: "Open the PDF copy", fn: () => open(`/api/reading/asset?id=${it.id}&f=page.pdf`, "_blank") }] : []),
        { icon: "copy", label: "Copy link", fn: () => copyText(it.url) },
        { icon: "trash", label: "Delete", danger: true, fn: () => readOp({ op: "delete", id: it.id }, "Deleted") }]); } }, icon("more"))));
}
function escapeHtml(s) { return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function saveAnywhereCard() {
  const origin = state.me.public_url || location.origin;
  const bm = `javascript:(()=>{open('${origin}/share-target?url='+encodeURIComponent(location.href)+'&title='+encodeURIComponent(document.title),'_blank')})()`;
  const a = h("a", { class: "btn", href: "#", onclick: (e) => { e.preventDefault(); toast("Drag this button to your bookmarks bar"); } }, icon("book"), "Save to NAS");
  a.setAttribute("href", bm);
  return h("details", { class: "card panel hm-anywhere" }, h("summary", {}, icon("sparkle"), "Save from anywhere"),
    h("div", { class: "grid g2", style: "margin-top:10px" },
      h("div", {}, h("b", { class: "small" }, "On a computer"), h("p", { class: "small muted" }, "Drag this button to your bookmarks bar. On any page, click it to save that page here."), a),
      h("div", {}, h("b", { class: "small" }, "On a phone"), h("p", { class: "small muted" },
        "Android: add the NAS to your home screen, then pick it in any app's Share menu. iPhone: in the Shortcuts app, make a share-sheet shortcut that opens ",
        h("code", {}, `${origin}/share-target?url=`), " followed by the shared URL."))));
}
function readerView(id) {
  const it = readItem?.id === id ? readItem : null;
  if (!it) { api("reading/item?id=" + id).then((x) => { readItem = x; rerender("reading"); if (!x.read_at) api("reading", { json: { op: "read", id, read: true } }).catch(() => {}); }).catch((e) => { toast(e.message); go("reading"); }); return skel(6, "lines"); }
  const p = readPrefs();
  const dark = p.theme === "auto" ? (document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches) : p.theme === "dark";
  const theme = p.theme === "sepia" ? "sepia" : dark ? "dark" : "light";
  const setP = (k, v) => { localSet("readerPrefs", JSON.stringify({ ...p, [k]: v })); render(); };
  const src = `/api/reading/view?id=${id}&theme=${theme}&size=${p.size}&font=${p.font}`;
  return h("div", { class: "hm-reader" },
    h("div", { class: "hm-readbar" },
      h("button", { class: "btn ghost", onclick: () => { readItem = null; go("reading"); } }, icon("left"), h("span", { class: "hide-sm" }, "Reading")),
      h("b", { class: "grow ellip" }, it.title),
      h("button", { class: "btn ghost icon" + (it.starred ? " on" : ""), title: "Star", onclick: async () => { await readOp({ op: "star", id, star: !it.starred }); readItem = { ...it, starred: it.starred ? 0 : 1 }; render(); } }, icon("star")),
      h("button", { class: "btn ghost icon", title: "Text", onclick: (e) => { const r = e.currentTarget.getBoundingClientRect(); popMenu(r.left - 150, r.bottom + 4, [
        { icon: "sun", label: "Light", fn: () => setP("theme", "light") }, { icon: "book", label: "Sepia", fn: () => setP("theme", "sepia") },
        { icon: "moon", label: "Dark", fn: () => setP("theme", "dark") }, { icon: "gear", label: "Match the app", fn: () => setP("theme", "auto") },
        { icon: "plus", label: "Bigger text", fn: () => setP("size", Math.min(28, p.size + 1)) }, { icon: "x", label: "Smaller text", fn: () => setP("size", Math.max(14, p.size - 1)) },
        { icon: "type", label: p.font === "sans" ? "Serif font" : "Sans-serif font", fn: () => setP("font", p.font === "sans" ? "serif" : "sans") }]); } }, icon("type")),
      it.pdf ? h("a", { class: "btn ghost icon", title: "PDF copy of the whole page", href: `/api/reading/asset?id=${id}&f=page.pdf`, target: "_blank" }, icon("doc")) : null,
      h("a", { class: "btn ghost icon", title: "Open the original", href: it.url, target: "_blank", rel: "noopener noreferrer" }, icon("ext")),
      h("button", { class: "btn ghost icon", title: "Delete", onclick: async () => { if ((await modal({ title: "Delete this article?", body: "The saved copy and its PDF are removed.", confirm: "Delete", danger: true })) != null) { await readOp({ op: "delete", id }, "Deleted"); readItem = null; go("reading"); } } }, icon("trash"))),
    h("iframe", { class: "hm-readframe", src, title: it.title, sandbox: "allow-same-origin allow-popups allow-popups-to-escape-sandbox", referrerpolicy: "no-referrer" }));
}
// pages shared to the NAS (Android share sheet, the bookmarklet, an iPhone shortcut)
async function handleShareTarget() {
  if (location.pathname !== "/share-target") return false;
  const q = new URLSearchParams(location.search);
  const text = [q.get("url"), q.get("text")].filter(Boolean).join(" ");
  const url = (text.match(/(https?:\/\/|magnet:)\S+/) || [])[0];
  history.replaceState(null, "", "/#home");
  if (!url && !text) return false;
  const choice = await new Promise((res) => {
    const pick = (v) => { leave(bg, 200); res(v); };
    const opt = (ic, label, sub, v) => h("button", { class: "hm-tool", onclick: () => pick(v) }, h("span", { class: "hm-app-ic" }, icon(ic)), h("div", { class: "grow" }, h("b", {}, label), h("div", { class: "small muted" }, sub)));
    const bg = h("div", { class: "modal-bg", onmousedown: (e) => e.target === bg && pick(null) }, h("div", { class: "modal", role: "dialog" },
      h("h3", {}, "Save to the NAS"), h("p", { class: "small muted ellip" }, q.get("title") || url || text),
      h("div", { class: "hm-tools" },
        url && !url.startsWith("magnet:") ? opt("book", "Read later", "Keep a clean copy of the article", "reading") : null,
        opt("clipboard", "Clipboard", "Send it to your other devices", "clip"),
        url ? opt("download", "Download it", "The Pi fetches the file into the NAS", "downloads") : null,
        url && !url.startsWith("magnet:") ? opt("watch", "Watch for changes", "Get an alert when the page changes", "watch") : null),
      h("div", { class: "acts" }, h("button", { class: "btn", onclick: () => pick(null) }, "Cancel"))));
    document.body.append(bg);
  });
  if (choice === "reading") { await readAdd(url, q.get("title")); go("reading"); }
  else if (choice === "clip") { await clipAdd(text); go("clip"); }
  else if (choice === "downloads") { dlPrefill = url; go("downloads"); }
  else if (choice === "watch") { go("watch"); setTimeout(() => editWatch({ url, name: q.get("title") || "" }), 300); }
  return true;
}

// ------------------------------------------------------------ Downloads
let dlData = null, dlDest = null, dlPrefill = "";
async function loadDownloads() {
  try { dlData = await api("downloads"); } catch (e) { dlData = dlData || { error: e.message }; }
  rerender("downloads");
  const busy = dlData?.jobs?.some((j) => j.status === "running" || j.status === "moving" || (j.status === "queued" && !j.night));
  every("downloads", busy ? 1500 : 10000, loadDownloads, false);
}
async function dlOp(body, msg) { const r = await act(() => api("downloads", { json: body }), msg); if (r) { dlData = r; render(); loadDownloads(); } return r; }
function dlLabel(j) {
  if (j.title || j.name) return j.title || j.name;
  if (j.url.startsWith("magnet:")) { const m = j.url.match(/[?&]dn=([^&]+)/); return m ? decodeURIComponent(m[1].replace(/\+/g, " ")) : "Torrent (magnet link)"; }
  try { const u = new URL(j.url); return decodeURIComponent(u.pathname.split("/").filter(Boolean).pop() || u.hostname); } catch { return j.url; }
}
function dlRow(j) {
  const left = j.speed && j.total ? (j.total - j.done) / j.speed : null;
  const st = { running: j.total ? `${fmtBytes(j.done)} of ${fmtBytes(j.total)} · ${fmtRate(j.speed)}${left != null ? ` · ${fmtDur(left)} left` : ""}` : j.url.startsWith("magnet:") ? `Finding the torrent… ${j.conns ? plural(j.conns, "connection") : ""}` : "Starting…",
    queued: "Waiting for its turn", night: `Waits for the night (${String(dlData.night_start).padStart(2, "0")}:00–${String(dlData.night_end).padStart(2, "0")}:00)`, paused: `Paused${j.total ? ` at ${fmtBytes(j.done)} of ${fmtBytes(j.total)}` : ""}`,
    moving: "Moving it into place…", done: `${fmtBytes(j.total)} · finished ${fmtAgo(j.finished)}`, failed: j.error || "Failed", canceled: "Canceled" }[j.status];
  const where = `${shareName(j.share)} › /${j.path}`;
  return h("div", { class: "hm-dl " + j.status },
    h("span", { class: "hm-app-ic" }, icon(j.url.startsWith("magnet:") ? "magnet" : j.status === "done" ? "check2" : j.status === "failed" ? "alert" : "download")),
    h("div", { class: "grow", style: "min-width:0" },
      h("b", { class: "ellip", title: j.url }, dlLabel(j)),
      ["running", "paused", "moving"].includes(j.status) ? progress(j.done, j.total, j.status === "paused" ? "mute" : "") : null,
      h("div", { class: "small muted ellip" }, st, j.status === "done" || j.status === "queued" || j.status === "night" ? ` · → ${where}` : "")),
    h("div", { class: "hm-dlacts" },
      j.status === "running" || j.status === "queued" ? h("button", { class: "btn ghost icon sm", title: "Pause", onclick: () => dlOp({ op: "pause", id: j.id }) }, icon("pause")) : null,
      j.status === "night" ? h("button", { class: "btn sm", onclick: () => dlOp({ op: "now", id: j.id }) }, "Start now") : null,
      j.status === "paused" || j.status === "failed" ? h("button", { class: "btn sm", onclick: () => dlOp({ op: "resume", id: j.id }) }, icon(j.status === "failed" ? "refresh" : "play"), j.status === "failed" ? "Retry" : "Resume") : null,
      j.status === "done" ? h("button", { class: "btn sm", onclick: () => { state.pendingCursor = j.files?.[0]; go(j.share + "/" + j.path); } }, icon("folder"), "Show") : null,
      h("button", { class: "btn ghost icon sm", title: j.status === "done" ? "Remove from the list" : "Cancel", onclick: async () => {
        if (["running", "paused", "queued", "night"].includes(j.status) && (await modal({ title: "Cancel this download?", body: "What's been downloaded so far is deleted.", confirm: "Cancel download", danger: true })) == null) return;
        dlOp({ op: "remove", id: j.id });
      } }, icon("x"))));
}
function downloadsView() {
  const d = dlData;
  dlDest = dlDest || { share: "nas", path: "Downloads" };
  const ta = h("textarea", { class: "input", id: "dl-urls", rows: 2, placeholder: "Paste links, one per line — web pages to files, FTP, or magnet links" });
  if (dlPrefill) { ta.value = dlPrefill; ta.setAttribute("value", dlPrefill); }
  const night = h("input", { type: "checkbox", id: "dl-night" });
  const add = async () => {
    const el = $("#dl-urls"); if (!el.value.trim()) return toast("Paste a link first");
    const r = await dlOp({ op: "add", url: el.value, share: dlDest.share, path: dlDest.path, night: $("#dl-night").checked }, "Added to the queue");
    if (r) { el.value = ""; dlPrefill = ""; }
  };
  const jobs = d?.jobs || [];
  const live = jobs.filter((j) => !["done", "canceled"].includes(j.status)), done = jobs.filter((j) => ["done", "canceled"].includes(j.status));
  return h("div", {},
    toolHead("Downloads", "The Pi downloads it, even with this page closed, and tells your phone when it's done."),
    h("div", { class: "card panel grid", style: "gap:10px" }, ta,
      h("div", { class: "hm-row" },
        h("button", { class: "btn ghost", title: "Where it's saved", onclick: async () => { const r = await pickFolder(dlDest.share, dlDest.path, "Save downloads in"); if (r) { dlDest = r; render(); } } }, icon("folder"), `${shareName(dlDest.share)} › /${dlDest.path}`),
        h("label", { class: "check" }, night, `Only at night${d ? ` (${String(d.night_start).padStart(2, "0")}–${String(d.night_end).padStart(2, "0")} h)` : ""}`),
        h("button", { class: "btn primary", style: "margin-left:auto", onclick: add }, icon("download"), "Download"))),
    !d ? skel(3) : d.error ? emptyState("alert", "Couldn't load", d.error) : h("div", { class: "grid", style: "margin-top:16px" },
      live.length ? h("div", { class: "card panel" }, h("h4", {}, "In progress"), live.map(dlRow)) : null,
      done.length ? h("div", { class: "card panel" }, h("h4", {}, "Finished", h("span", { class: "r" }, h("button", { class: "btn ghost sm", onclick: () => dlOp({ op: "clear" }) }, "Clear list"))), done.map(dlRow)) : null,
      !jobs.length ? emptyState("download", "No downloads", "Paste a link above. Big files are fine; downloads continue if the Pi restarts.") : null));
}

// ------------------------------------------------------------ Page watch
let watchData = null;
async function loadWatch() { try { watchData = await api("watch"); } catch (e) { watchData = watchData || { error: e.message }; } rerender("watch"); }
async function watchOp(body, msg) { const r = await act(() => api("watch", { json: body }), msg); loadWatch(); return r; }
const EVERY = [[15, "15 minutes"], [30, "30 minutes"], [60, "hour"], [180, "3 hours"], [360, "6 hours"], [720, "12 hours"], [1440, "day"]];
const everyLabel = (m) => (EVERY.find(([v]) => v === m) || [m, `${m} min`])[1];
function watchMode(w) {
  return w.mode === "appears" ? `Alert when “${w.text}” appears` : w.mode === "gone" ? `Alert when “${w.text}” disappears` : "Alert on any change";
}
function watchCard(w) {
  const last = w.history?.[0];
  const st = w.paused ? status("mute", "Paused") : w.status === "error" ? status("crit", "Failing") : w.status === "new" ? status("mute", "First check…")
    : w.mode === "appears" ? (w.present ? status("good", "It's there!") : status("mute", "Not there yet"))
    : w.mode === "gone" ? (w.present ? status("mute", "Still there") : status("good", "It's gone!"))
    : last && Date.now() / 1000 - last.t < 86400 ? status("warn", "Changed") : status("good", "Watching");
  return h("div", { class: "card panel hm-watch" + (w.paused ? " paused" : "") },
    h("h4", {}, h("span", { class: "ellip" }, w.name), h("span", { class: "r" }, st)),
    h("div", { class: "small muted ellip" }, h("a", { href: w.url, target: "_blank", rel: "noopener noreferrer" }, hostOf(w.url)), " · ", watchMode(w), w.js ? " · browser" : ""),
    h("div", { class: "small muted" }, w.last ? `Checked ${fmtAgo(w.last)}` : "Not checked yet", ` · every ${everyLabel(w.every)}`, w.changed ? ` · last change ${fmtAgo(w.changed)}` : ""),
    w.status === "error" ? h("div", { class: "small", style: "color:var(--crit)" }, w.error) : null,
    last ? h("div", { class: "hm-diff" }, last.added.slice(0, 3).map((l) => h("div", { class: "add" }, "+ " + l)), last.removed.slice(0, 2).map((l) => h("div", { class: "rem" }, "− " + l)),
      last.na + last.nr > 5 ? h("div", { class: "muted" }, `…${last.na + last.nr - Math.min(3, last.added.length) - Math.min(2, last.removed.length)} more`) : null) : null,
    h("div", { class: "hm-foot" }, h("span", {}),
      h("div", { class: "hm-row" },
        h("button", { class: "btn sm", onclick: async (e) => { const b = e.currentTarget; b.disabled = true; b.replaceChildren(spinner(), "Checking"); await watchOp({ op: "check", id: w.id }); } }, icon("refresh"), "Check now"),
        h("button", { class: "btn ghost icon sm", "aria-label": "More", onclick: (e) => { const r = e.currentTarget.getBoundingClientRect(); popMenu(r.left - 120, r.bottom + 4, [
          { icon: "edit", label: "Edit…", fn: () => editWatch(w) },
          { icon: "history", label: "Change history", fn: () => watchHistory(w) },
          { icon: w.paused ? "play" : "pause", label: w.paused ? "Resume" : "Pause", fn: () => watchOp({ op: "pause", id: w.id, paused: !w.paused }) },
          { icon: "ext", label: "Open the page", fn: () => open(w.url, "_blank", "noopener") },
          { icon: "trash", label: "Delete", danger: true, fn: () => watchOp({ op: "delete", id: w.id }, "Deleted") }]); } }, icon("more")))));
}
function watchView() {
  const d = watchData, ws = d?.watches || [];
  return h("div", {},
    toolHead("Page watch", "Checks pages for you and sends a phone alert when something changes.", h("button", { class: "btn primary", onclick: () => editWatch() }, icon("plus"), "Watch a page")),
    !d ? skelCards() : d.error ? emptyState("alert", "Couldn't load", d.error) : ws.length ? h("div", { class: "grid g2" }, ws.map(watchCard))
      : h("div", { class: "card panel" }, emptyState("watch", "Not watching anything yet", "A sold-out item, a price, a ticket page, a notice board, a job listing… add it and get an alert the moment it changes.")));
}
async function editWatch(w = {}) {
  const isNew = !w.id;
  const f = { url: h("input", { class: "input", type: "url", value: w.url || "", placeholder: "https://…" }), name: h("input", { class: "input", value: w.name || "", placeholder: "e.g. Concert tickets" }),
    mode: h("select", { class: "input" }, [["any", "Anything on it changes"], ["appears", "Some text appears"], ["gone", "Some text disappears"]].map(([v, l]) => h("option", { value: v, selected: (w.mode || "any") === v }, l))),
    text: h("input", { class: "input", value: w.text || "", placeholder: "e.g. In stock, 예매하기, Sold out" }),
    only: h("input", { class: "input", value: w.only || "", placeholder: "optional — e.g. ₩, price, 가격" }),
    ignore: h("input", { class: "input", value: w.ignore || "", placeholder: "optional — e.g. views, comments, 조회수" }),
    every: h("select", { class: "input" }, EVERY.map(([v, l]) => h("option", { value: v, selected: (w.every || 60) === v }, `Every ${l}`))),
    js: h("input", { type: "checkbox", checked: !!w.js }) };
  f.url.value = w.url || ""; f.name.value = w.name || ""; f.text.value = w.text || ""; f.only.value = w.only || ""; f.ignore.value = w.ignore || ""; f.js.checked = !!w.js;
  const textRow = h("label", { class: "field" }, "Text to look for", f.text);
  const syncMode = () => { textRow.style.display = f.mode.value === "any" ? "none" : ""; };
  f.mode.addEventListener("change", syncMode); syncMode();
  const prev = h("div", { class: "hm-preview" });
  const doPreview = async (b) => {
    if (!f.url.value.trim()) return toast("Enter the page's address first");
    b.disabled = true; prev.replaceChildren(h("div", { class: "small muted" }, spinner(), f.js.checked ? " Loading the page in a browser (about 30 s)…" : " Loading the page…"));
    try {
      const r = await api("watch", { json: { op: "preview", url: f.url.value.trim(), only: f.only.value, ignore: f.ignore.value, js: f.js.checked, text: f.text.value } });
      prev.replaceChildren(
        h("div", { class: "small muted" }, `${plural(r.total, "line")} of text found${f.only.value ? " (after your filter)" : ""}.`,
          r.found != null ? h("b", { style: `color:var(--${r.found ? "good" : "warn"})` }, r.found ? ` “${f.text.value}” is on the page now.` : ` “${f.text.value}” isn't on the page now.`) : null,
          r.total < 5 && !f.js.checked ? " Very little text — try “needs JavaScript”." : ""),
        h("pre", { class: "hm-prevtext" }, r.lines.slice(0, 80).join("\n") || "(nothing)"));
    } catch (e) { prev.replaceChildren(h("div", { class: "small", style: "color:var(--crit)" }, e.message)); }
    b.disabled = false;
  };
  const r = await modal({ title: isNew ? "Watch a page" : "Edit watch", wide: true, confirm: isNew ? "Start watching" : "Save",
    body: h("div", { class: "grid", style: "gap:10px" },
      h("label", { class: "field" }, "Page address", f.url),
      h("div", { class: "grid g2 tight" }, h("label", { class: "field" }, "Name", f.name), h("label", { class: "field" }, "How often", f.every)),
      h("label", { class: "field" }, "Alert me when", f.mode), textRow,
      h("details", {}, h("summary", { class: "small" }, "Fine-tune what's watched"),
        h("div", { class: "grid", style: "gap:10px;margin-top:8px" },
          h("label", { class: "field" }, "Only watch lines containing (comma-separated)", f.only),
          h("label", { class: "field" }, "Ignore lines containing", f.ignore),
          h("label", { class: "check" }, f.js, "The page needs JavaScript to show its content (slower, uses a hidden browser)"))),
      h("div", {}, h("button", { class: "btn sm", onclick: (e) => doPreview(e.currentTarget) }, icon("eye"), "Preview what the Pi sees"), prev)),
    onOk: async () => {
      const body = { op: isNew ? "add" : "edit", id: w.id, url: f.url.value.trim(), name: f.name.value.trim(), mode: f.mode.value, text: f.text.value.trim(),
        only: f.only.value, ignore: f.ignore.value, every: +f.every.value, js: f.js.checked };
      if (!body.url) throw new Error("Enter the page's address");
      await api("watch", { json: body });
    } });
  if (r != null) { toast(isNew ? "Watching. The first check is done; you'll hear about changes." : "Saved"); loadWatch(); }
}
async function watchHistory(w) {
  let full = w;
  try { full = await api("watch?id=" + w.id); } catch {}
  const hs = full.history || [];
  modal({ title: `Changes · ${w.name}`, wide: true, confirm: "Close", noCancel: true,
    body: hs.length ? h("div", { class: "hm-hist" }, hs.map((x) => h("div", {}, h("b", { class: "small" }, fmtWhen(x.t), h("span", { class: "muted" }, ` · +${x.na} −${x.nr}`)),
      h("div", { class: "hm-diff" }, x.added.map((l) => h("div", { class: "add" }, "+ " + l)), x.removed.map((l) => h("div", { class: "rem" }, "− " + l))))))
      : h("p", { class: "muted" }, "No changes seen yet.") });
}

// ------------------------------------------------------------ the pages, for app.js's router
const TOOLS = {
  home: { view: homeView, title: () => "Home", enter: () => every("home", 15000, loadCounts) },
  network: { admin: true, view: networkView, title: () => "Network", enter: () => { loadNet(); if (state.sub === "internet") loadNetHist(); every("network", 20000, loadNet, false); } },
  apps: { admin: true, view: appsView, title: () => "Apps", enter: () => every("apps", 15000, loadApps) },
  clip: { view: clipView, title: () => "Clipboard", enter: clipStart },
  reading: { view: readingView, title: () => (state.sub && readItem?.title) || "Reading", enter: () => { if (!state.sub) loadReading(); } },
  downloads: { view: downloadsView, title: () => "Downloads", enter: loadDownloads },
  watch: { view: watchView, title: () => "Page watch", enter: () => every("watch", 30000, loadWatch) },
};

/* Masonry for the Home grid: each card spans as many 4px grid rows as it is tall, and
   dense packing pulls later cards up into the gaps a tall neighbour leaves. When a card
   changes size (or the window does) the others glide to their new spots instead of jumping.
   The re-render patch strips the inline spans; a MutationObserver puts them back before paint. */
const MAS_ROW = 4, MAS_GAP = 16;
const masPos = new WeakMap(), masWatched = new WeakSet();
const masRO = new ResizeObserver(() => masQueue());
let masQueued = false;
// a microtask, not rAF: it must land before the next paint, or a freshly patched grid flashes with overlapping cards
function masQueue() { if (!masQueued) { masQueued = true; queueMicrotask(masLayout); } }
function masLayout() {
  masQueued = false;
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  for (const g of document.querySelectorAll(".hm-grid")) {
    const cards = [...g.children];
    for (const c of cards) {
      if (!masWatched.has(c)) { masWatched.add(c); masRO.observe(c); }
      const span = `span ${Math.max(1, Math.ceil((c.offsetHeight + MAS_GAP) / MAS_ROW))}`;
      if (c.style.gridRowEnd !== span) c.style.gridRowEnd = span;
    }
    for (const c of cards) {
      // offset* ignore transforms, so a glide in progress doesn't look like another move
      const now = { x: c.offsetLeft, y: c.offsetTop }, was = masPos.get(c);
      masPos.set(c, now);
      if (!was || still || (Math.abs(was.x - now.x) < 1 && Math.abs(was.y - now.y) < 1)) continue;
      c.__glide?.cancel();
      c.__glide = c.animate([{ transform: `translate(${was.x - now.x}px, ${was.y - now.y}px)` }, { transform: "none" }],
        { duration: 450, easing: "cubic-bezier(.2, .8, .2, 1)" });
    }
  }
}
new MutationObserver(() => { if (document.querySelector(".hm-grid")) masQueue(); })
  .observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["style"] });
