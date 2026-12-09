"use strict";
/* pi5 NAS web UI — vanilla JS, no build step. */

// ------------------------------------------------------------ utils
const $ = (s, el = document) => el.querySelector(s);
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  el.__h = true; el.__l = [];
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) { el.addEventListener(k.slice(2), v); el.__l.push([k.slice(2), v]); }
    else if (k === "html") { el.innerHTML = v; el.__html = true; }
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat(Infinity)) if (k != null && k !== false) el.append(k.nodeType ? k : String(k));
  return el;
}
/* Update the live DOM (a) to match a freshly built tree (b) instead of replacing it,
   so elements keep their identity: no flash of blurred panels, CSS transitions run,
   and animations don't replay on every refresh. */
function patch(a, b) {
  if (a === b) return a;
  // long-lived nodes (the terminal) must never be recycled into another page's content
  if (a.__keep || b.__keep) { a.replaceWith(b); return b; }
  if (a.nodeType === 3 && b.nodeType === 3) { if (a.data !== b.data) a.data = b.data; return a; }
  if (!a.__h || !b.__h || a.tagName !== b.tagName || a.__html || b.__html) { a.replaceWith(b); return b; }
  // what the app last rendered (attributes), to tell app-driven changes from the user's own edits
  const prevVal = a.getAttribute("value"), prevChecked = a.hasAttribute("checked");
  const prevSel = a.tagName === "SELECT" ? [...a.options].find((o) => o.hasAttribute("selected"))?.value : null;
  for (const { name } of [...a.attributes]) if (!b.hasAttribute(name)) a.removeAttribute(name);
  for (const { name, value } of [...b.attributes]) if (a.getAttribute(name) !== value) a.setAttribute(name, value);
  for (const [t, f] of a.__l) a.removeEventListener(t, f);
  for (const [t, f] of b.__l) a.addEventListener(t, f);
  a.__l = b.__l;
  patchChildren(a, b);
  const tag = a.tagName;
  if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") {
    if (a.type === "checkbox" || a.type === "radio") { if (prevChecked !== b.hasAttribute("checked")) a.checked = b.checked; }
    else if (tag === "SELECT") { const nextSel = [...b.options].find((o) => o.hasAttribute("selected"))?.value; if (nextSel !== prevSel) a.value = b.value; }
    else if (a.type !== "file" && document.activeElement !== a && prevVal !== b.getAttribute("value")) a.value = b.value;
    // closures from this render hold b (never attached): forward its live state to a
    for (const p of ["value", "checked", "files", "selectedIndex"]) if (p in a) Object.defineProperty(b, p, { get: () => a[p], set: (v) => { a[p] = v; }, configurable: true });
    for (const m of ["focus", "select", "click", "blur", "setSelectionRange"]) if (typeof a[m] === "function") b[m] = (...x) => a[m](...x);
  }
  return a;
}
const sig = (n) => n.nodeType === 3 ? "#text" : `${n.tagName}.${n.classList?.[0] || ""}#${n.id || ""}`;
function patchChildren(a, b) {
  // match children in order; a lone insertion or removal (e.g. the selection bar
  // appearing) shifts the rest instead of rebuilding everything after it
  const nb = [...b.childNodes], na = [...a.childNodes].filter((n) => !n.__ind);   // sliding indicators live outside the app's tree
  let i = 0;
  for (let k = 0; k < nb.length; k++) {
    const c = nb[k], cur = na[i];
    if (!cur) { a.appendChild(c); continue; }
    if (sig(cur) !== sig(c)) {
      const later = na.findIndex((n, j) => j > i && sig(n) === sig(c));
      const curLater = nb.some((n, j) => j > k && sig(n) === sig(cur));
      if (curLater) { a.insertBefore(c, cur); continue; }                 // c was inserted
      if (later > i) { for (; i < later; i++) na[i].remove(); }           // old nodes were removed
    }
    patch(na[i], c); i++;
  }
  for (; i < na.length; i++) na[i].remove();
}

const ICONS = {
  power: '<path d="M12 3v8"/><path d="M6.4 6.6a8 8 0 1 0 11.2 0"/>',
  bulb: '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>',
  drive: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  usb: '<path d="M10 2h4v5h-4zM8 7h8v9a4 4 0 0 1-8 0z"/><path d="M12 20v2"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
  img: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 21"/>',
  vid: '<rect x="2" y="5" width="15" height="14" rx="2"/><path d="m17 10 5-3v10l-5-3"/>',
  aud: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  zip: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M11 6h1M11 9h1M11 12h1M10 15h3v3h-3z"/>',
  doc: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
  upload: '<path d="M12 15V3M7 8l5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
  download: '<path d="M12 3v12M7 10l5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  newfolder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 10v6M9 13h6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  more: '<circle cx="12" cy="5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="19" r="1"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M5 7l1 12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
  move: '<path d="M5 9 2 12l3 3M9 5l3-3 3 3M15 19l-3 3-3-3M19 9l3 3-3 3M2 12h20M12 2v20"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  gauge: '<path d="M12 14l4-4"/><path d="M3.3 19a10 10 0 1 1 17.4 0"/>',
  logout: '<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3"/>',
  menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
  sdcard: '<path d="M7 3h8l4 4v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M10 7v3M13 7v3M16 8v2"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  keyboard: '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M6 13h.01M18 13h.01M9 15.5h6"/>',
  selall: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="m8 12 3 3 5-6"/>',
  alert: '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
  octagon: '<path d="M7.9 2h8.2L22 7.9v8.2L16.1 22H7.9L2 16.1V7.9z"/><path d="M12 8v4M12 16h.01"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
  mem: '<rect x="2" y="7" width="20" height="10" rx="2"/><path d="M6 11v2M10 11v2M14 11v2M18 11v2"/>',
  fan: '<circle cx="12" cy="12" r="2"/><path d="M12 10c0-4 1-7 4-7 2.5 0 3 3 1 5l-3 2.5M14 12c4 0 7 1 7 4 0 2.5-3 3-5 1l-2.5-3M12 14c0 4-1 7-4 7-2.5 0-3-3-1-5l3-2.5M10 12c-4 0-7-1-7-4 0-2.5 3-3 5-1l2.5 3"/>',
  temp: '<path d="M14 14.8V4a2 2 0 0 0-4 0v10.8a4 4 0 1 0 4 0z"/>',
  net: '<path d="M12 20h.01M8.5 16.4a5 5 0 0 1 7 0M5 12.9a10 10 0 0 1 14 0M1.5 9.4a15 15 0 0 1 21 0"/>',
  users: '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0M16 3.1a4 4 0 0 1 0 7.8M22 21a7 7 0 0 0-5-6.7"/>',
  key: '<circle cx="8" cy="15" r="5"/><path d="m11.5 11.5 9-9M17 6l3 3"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  term: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m6 9 3 3-3 3M12 15h5"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
  chevron: '<path d="m7 15 5-5 5 5"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  restore: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"/>',
  sort: '<path d="M7 4v16M4 17l3 3 3-3M14 6h7M14 12h5M14 18h3"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  pause: '<path d="M8 5v14M16 5v14"/>',
  play: '<path d="m7 4 13 8-13 8z"/>',
  left: '<path d="m15 18-6-6 6-6"/>',
  right: '<path d="m9 18 6-6-6-6"/>',
  shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
  "bell-off": '<path d="M8.7 3.7A6 6 0 0 1 18 8c0 2.7.4 4.6 1 6M17 17H3s3-2 3-9c0-.5 0-.9.1-1.3M10.3 21a1.94 1.94 0 0 0 3.4 0M3 3l18 18"/>',
  backup: '<path d="M12 3v12M8 11l4 4 4-4"/><rect x="3" y="15" width="18" height="6" rx="2"/><path d="M7 18h.01"/>',
  eject: '<path d="m12 4 8 10H4z"/><path d="M4 19h16"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  sparkle: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  phone: '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M11 18h2"/>',
  archive: '<rect x="3" y="4" width="18" height="5" rx="1.5"/><path d="M5 9v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9M10 13h4"/>',
  album: '<rect x="3" y="3" width="14" height="14" rx="2"/><path d="M7 21h12a2 2 0 0 0 2-2V7"/><path d="m3 13 4-4 4 4 2-2 4 4"/>',
  treemap: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M12 3v18M12 12h9M3 14h9"/>',
  check2: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  cmd: '<path d="M9 6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3z"/>',
};
const icon = (n, cls = "i") => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", cls); s.innerHTML = ICONS[n] || ICONS2[n] || ICONS.file; return s; };

const fmtBytes = (b, d = 1) => {
  if (b == null) return "—";
  const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return `${b.toFixed(i === 0 ? 0 : b < 10 ? d : 0)} ${u[i]}`;
};
const fmtRate = (b) => fmtBytes(b) + "/s";
const fmtTickRate = (b) => { if (!b) return "0"; const u = ["B", "KB", "MB", "GB"]; let i = 0; while (b >= 1024 && i < 3) { b /= 1024; i++; } return `${+b.toFixed(1)} ${u[i]}/s`; };
const fmtDate = (t) => {
  const d = new Date(t * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return "Today " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return d.toLocaleDateString([], { year: d.getFullYear() === now.getFullYear() ? undefined : "numeric", month: "short", day: "numeric" });
};
const fmtAgo = (t) => {
  const s = Date.now() / 1000 - t;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return fmtDate(t);
};
const fmtSpan = (s) => s < 5400 ? `${Math.max(1, Math.round(s / 60))} min` : s < 2 * 86400 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} days`;
const fmtUptime = (s) => { const d = Math.floor(s / 86400), hh = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return d ? `${d}d ${hh}h` : hh ? `${hh}h ${m}m` : `${m}m`; };
const join = (...p) => p.filter(Boolean).join("/").replace(/\/+/g, "/").replace(/^\//, "");
const ext = (n) => (n.includes(".") ? n.split(".").pop().toLowerCase() : "");
const KIND = {
  img: "jpg jpeg png gif webp bmp heic avif svg", vid: "mp4 mkv mov webm avi m4v", aud: "mp3 wav flac m4a ogg opus aac",
  zip: "zip rar 7z tar gz xz bz2 iso", doc: "pdf doc docx txt md hwp xls xlsx ppt pptx csv json log",
};
const kind = (n) => { const e = ext(n); for (const [k, v] of Object.entries(KIND)) if (v.split(" ").includes(e)) return k; return "file"; };
let selShown = false;   // selection bar was already on screen (so it doesn't slide in again)
const TEXT_EXT = "txt md log json csv py js sh conf cfg ini yaml yml xml toml c h cpp java rs go html css".split(" ");

async function api(path, opts = {}) {
  try { return await apiOnce(path, opts); }
  catch (e) {
    // sensitive changes need a recent passkey or password check: ask, then try again once
    if (!e.data?.reauth || opts._retried) throw e;
    if (!(await confirmIdentity(e.data))) throw new Error("Cancelled");
    return apiOnce(path, { ...opts, _retried: true });
  }
}
function confirmPassword() {
  const pw = h("input", { class: "input", type: "password", autocomplete: "current-password" });
  const p = modal({ title: "Confirm it's you", confirm: "Continue",
    body: h("div", { class: "grid", style: "gap:10px" },
      h("p", {}, "Enter your password to make this change."), h("label", { class: "field" }, "Password", pw)),
    onOk: () => apiOnce("reauth", { json: { password: pw.value } }) });
  setTimeout(() => pw.focus(), 0);
  return p;
}
// d = the server's 403 {reauth, passkey, password}: which ways of confirming are allowed here.
// The passkey prompt has to start from a tap (Safari), so it always goes through the dialog's button.
function confirmIdentity(d = {}) {
  const canPk = !!d.passkey && passkeysUsable(), canPw = d.password !== false;
  if (!canPk && canPw) return confirmPassword();
  if (!canPk) {
    toast(d.passkey ? "This needs a passkey: open the secure https address" : "This needs a passkey. Add one at home or over Tailscale first.");
    return Promise.resolve(null);
  }
  const pw = canPw ? h("input", { class: "input", type: "password", autocomplete: "current-password",
    oninput: () => { okBtn().textContent = pw.value ? "Continue" : "Use passkey"; } }) : null;
  const okBtn = () => pw.closest(".modal").querySelector(".acts .primary");
  const prep = passkeyPrep("passkey/reauth");
  return modal({ title: "Confirm it's you", confirm: "Use passkey",
    body: h("div", { class: "grid", style: "gap:10px" },
      h("p", {}, canPw ? "Use your passkey (Face ID, fingerprint or device PIN), or type your password." : "Use your passkey (Face ID, fingerprint or device PIN)."),
      pw ? h("label", { class: "field" }, "Password (optional)", pw) : null),
    onOk: async () => {
      if (pw && pw.value) return apiOnce("reauth", { json: { password: pw.value } });
      const t0 = Date.now();
      try { await passkeyAssert("passkey/reauth", prep); }
      catch (x) {
        if (x.name !== "NotAllowedError" && x.name !== "AbortError") throw x;
        // refused within a moment = the browser never showed the sheet (Safari does this when it doesn't count the click as a tap)
        throw new Error(Date.now() - t0 < 1200 ? "Safari didn't open the passkey prompt. Tap \u201cUse passkey\u201d with your finger and try again." : "The passkey prompt was cancelled. Try again.");
      }
    } }).finally(prep.stop);
}
// Safari (iPad/iPhone/Mac) only shows the passkey sheet when navigator.credentials.get() runs straight from
// the tap. Awaiting a network request first loses the tap and Safari silently refuses (NotAllowedError).
// So the challenge is fetched ahead of time (passkeyPrep) and get() is called with nothing awaited before it.
function passkeyPrep(path) {
  const st = { o: null, timer: 0 };
  st.load = () => {   // challenges expire after 5 minutes on the server: keep a fresh one while the prompt is up
    st.o = null; clearTimeout(st.timer); st.timer = setTimeout(st.load, 4 * 60000);
    apiOnce(path, { json: { op: "begin" } }).then((o) => { st.o = o; }).catch(() => {});
  };
  st.stop = () => { clearTimeout(st.timer); st.timer = 0; };
  st.load();
  return st;
}
async function passkeyAssert(path, prep) {
  let o = prep?.o;
  if (prep?.timer) prep.load();   // a fresh challenge for the next try (each one can be used once)
  if (!o) o = await apiOnce(path, { json: { op: "begin" } });   // not ready yet: works in Chrome; Safari may need a second tap
  const pk = { ...o, challenge: unb64u(o.challenge) };
  if (o.allowCredentials) pk.allowCredentials = o.allowCredentials.map((c) => ({ ...c, id: unb64u(c.id) }));
  const a = await navigator.credentials.get({ publicKey: pk });
  await apiOnce(path, { json: { op: "finish", response: { id: a.id, clientDataJSON: b64u(a.response.clientDataJSON),
    authenticatorData: b64u(a.response.authenticatorData), signature: b64u(a.response.signature) } } });
}
async function apiOnce(path, opts = {}) {
  const { _retried, ...rest } = opts;
  const o = { headers: { "X-Requested-With": "nas-web" }, ...rest };
  if (o.json !== undefined) { o.method = "POST"; o.body = JSON.stringify(o.json); o.headers["Content-Type"] = "application/json"; }
  const r = await fetch("/api/" + path, o);
  let data = null; try { data = await r.json(); } catch {}
  if (r.status === 401 && path !== "login" && path !== "guest/redeem" && !path.startsWith("passkey/login") && !(data && data.need_code)) { signedOut(); throw new Error("Please sign in again"); }
  if (!r.ok) throw Object.assign(new Error((data && data.error) || r.statusText), { status: r.status, data });
  return data;
}
function toast(msg) {
  document.querySelectorAll(".toast").forEach((t) => t.remove());
  const t = h("div", { class: "toast", role: "status" }, msg);
  document.body.append(t); setTimeout(() => t.remove(), 3200);
}
function modal({ title, body, input, confirm = "OK", danger, onOk, noCancel, wide }) {
  return new Promise((resolve) => {
    const inp = input != null ? h("input", { class: "input", value: input }) : null;
    const err = h("div", { class: "error" });
    const close = (v) => { leave(bg, 200); resolve(v); };
    const ok = async () => {
      try { const v = inp ? inp.value.trim() : true; if (onOk) await onOk(v); close(v); }
      catch (e) { err.textContent = e.message; }
    };
    const bg = h("div", { class: "modal-bg", onmousedown: (e) => e.target === bg && close(null) },
      h("div", { class: "modal" + (wide ? " wide" : ""), role: "dialog", "aria-modal": "true" },
        h("h3", {}, title), body ? (typeof body === "string" ? h("p", {}, body) : body) : null, inp, err,
        h("div", { class: "acts" },
          noCancel ? null : h("button", { class: "btn", onclick: () => close(null) }, "Cancel"),
          h("button", { class: "btn " + (danger ? "primary danger-fill" : "primary"), style: danger ? "background:var(--crit);border-color:var(--crit)" : null, onclick: ok }, confirm))));
    bg.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName !== "TEXTAREA" && e.target.tagName !== "BUTTON") ok(); if (e.key === "Escape") close(null); });
    document.body.append(bg);
    if (inp) { inp.focus(); const dot = inp.value.lastIndexOf("."); inp.setSelectionRange(0, dot > 0 ? dot : inp.value.length); }
    else $(".acts .primary", bg).focus();
  });
}
// play the element's exit animation, then remove it (instantly if motion is reduced)
function leave(el, ms = 160) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return el.remove();
  el.classList.add("out"); el.style.pointerEvents = "none";
  setTimeout(() => el.remove(), ms);
}
function popMenu(x, y, items) {
  closeMenu();
  const m = h("div", { class: "menu", role: "menu" }, items.map((it) =>
    h("button", { class: it.danger ? "danger" : "", role: "menuitem", onclick: () => { closeMenu(); it.fn(); } }, icon(it.icon), it.label)));
  document.body.append(m);
  const r = m.getBoundingClientRect();
  const left = Math.min(x, innerWidth - r.width - 8), top = Math.min(y, innerHeight - r.height - 8);
  m.style.left = left + "px"; m.style.top = top + "px";
  m.style.transformOrigin = `${Math.max(0, Math.min(r.width, x - left))}px ${Math.max(0, Math.min(r.height, y - top))}px`;
  // pointerdown in the capture phase: the file list cancels its own presses (box select), so mousedown never arrives there
  setTimeout(() => { document.addEventListener("pointerdown", onDocDown, true); addEventListener("keydown", onMenuKey); addEventListener("resize", closeMenu); }, 0);
}
function onDocDown(e) { if (!e.target.closest(".menu")) closeMenu(); }
function onMenuKey(e) { if (e.key === "Escape") closeMenu(); }
function closeMenu() {
  document.querySelectorAll(".menu:not(.out)").forEach((m) => leave(m));
  document.removeEventListener("pointerdown", onDocDown, true); removeEventListener("keydown", onMenuKey); removeEventListener("resize", closeMenu);
}

// ------------------------------------------------------------ theme
function applyTheme() {
  const t = localGet("theme");
  if (t) document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme;
  document.documentElement.dataset.ui = "fluid";
}
function localGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function localSet(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch {} }
// Default sort is a setting (Settings → Appearance); clicking a column header only
// changes it until the next reload.
const SORTS = { newest: ["mtime", true], oldest: ["mtime", false], name: ["name", false], size: ["size", true] };
function sortDefault() { const [sort, desc] = SORTS[localGet("sortDefault")] || SORTS.newest; return { sort, desc }; }
function toggleTheme() {
  const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  localSet("theme", dark ? "light" : "dark"); applyTheme(); render();
}
applyTheme();

// ------------------------------------------------------------ state & routing
const state = {
  me: undefined, shares: [], view: "files", share: "nas", path: "", entries: [], sel: new Set(),
  ...sortDefault(), q: "", searchResults: null, loading: false, error: null,
  tab: "overview", uploads: [], navOpen: false, layout: localGet("layout") || "list",
  trash: null, links: null, range: "live",
};
// Phones (not iPads): a tap opens things, press-and-hold selects, and a tab bar sits at the
// bottom. Decided by the device's shorter side, so it doesn't flip when the phone is turned.
const PHONE = matchMedia("(pointer: coarse)").matches && Math.min(screen.width, screen.height) < 600;
document.documentElement.classList.toggle("phone", PHONE);
const isGuest = () => state.me?.role === "guest";
const guestBase = () => state.me?.guest?.path || "";
// Regular (non-admin) users only have the one folder an admin gave them, like a guest key that
// can also change things. "boxed": limited to one folder (a guest or a regular user).
const isLimited = () => state.me?.role === "user";
const boxed = () => isGuest() || isLimited();
const boxBase = () => isGuest() ? guestBase() : state.me?.folder?.path || "";
const boxName = () => boxBase().split("/").pop() || (state.shares.find((s) => s.id === state.share) || {}).name || "Files";
// a share-relative path as a boxed person sees it (their folder is the top)
const shownPath = (p) => { const b = boxed() ? boxBase() : ""; return b && (p === b || p.startsWith(b + "/")) ? p.slice(b.length).replace(/^\//, "") : p; };
function parseHash() {
  const raw = decodeURIComponent(location.hash.slice(1));
  if (isGuest()) {   // guests only see the folder their key is for
    const g = state.me.guest, [, ...rest] = raw.split("/"), p = rest.join("/");
    state.view = "files"; state.share = g.share;
    state.path = !g.path || p === g.path || p.startsWith(g.path + "/") ? p : g.path;
    return;
  }
  if (isLimited()) {   // their folder, its trash and photos, and their own settings; nothing else
    const f = state.me.folder, w = raw.split("/")[0];
    if (w === "settings") { state.view = "settings"; return; }
    if (!f) { state.view = "nofolder"; return; }
    state.share = f.share;
    if (w === "trash" && f.mode === "rw") { state.view = "trash"; return; }
    if (w === "photos") { state.view = "photos"; return; }
    const [, ...rest] = raw.split("/"), p = rest.join("/");
    state.view = "files";
    state.path = w === f.share && (p === f.path || p.startsWith(f.path + "/")) ? p : f.path;
    return;
  }
  if (!raw && state.me?.role === "admin") { state.view = "home"; state.sub = null; return; }   // admins land on Home
  const tv = raw.split("/")[0];
  if (TOOLS[tv] && (!TOOLS[tv].admin || state.me?.role === "admin")) { state.view = tv; state.sub = raw.split("/").slice(1).join("/") || null; return; }
  if (raw === "guests") { state.view = "guests"; return; }
  if (raw === "terminal") { state.view = state.me?.role === "admin" ? "terminal" : "files"; if (state.view === "terminal") return; }
  if (raw.startsWith("admin")) { state.view = state.me?.role === "admin" ? "admin" : "files"; state.tab = raw.split("/")[1] || "overview"; state.sub = raw.split("/")[2] || null;
    if (state.tab === "users" || state.tab === "activity") { state.sub = state.tab === "activity" ? "activity" : null; state.tab = "people"; } if (state.view === "admin") return; }
  if (raw.startsWith("trash")) { state.view = "trash"; const sh = raw.split("/")[1]; state.share = state.shares.some((s) => s.id === sh) ? sh : (state.shares[0]?.id || "nas"); return; }
  if (raw === "links") { state.view = "links"; return; }
  if (raw.startsWith("photos")) { state.view = "photos"; const sh = raw.split("/")[1]; state.share = state.shares.some((s) => s.id === sh) ? sh : (state.shares.find((s) => s.id === "nas") || state.shares[0] || { id: "nas" }).id; return; }
  if (raw === "settings") { state.view = "settings"; return; }
  state.view = "files";
  const [share, ...rest] = raw.split("/");
  state.share = state.shares.some((s) => s.id === share) ? share : (state.shares[0]?.id || "nas");
  state.path = rest.join("/");
}
function go(hash) { if (location.hash.slice(1) !== hash) location.hash = hash; else onRoute(); }
// Changing pages: the old page dissolves (fade + soft blur) while the new one rises in with its
// own entrance animation. Only the content area takes part; the sidebar's highlight still glides.
const viewOfHash = (raw) => { const w = decodeURIComponent(raw).split("/")[0]; return ["admin", "terminal", "trash", "links", "photos", "settings", "guests", ...Object.keys(TOOLS)].includes(w) ? w : "files"; };
addEventListener("hashchange", (e) => {
  // only between sections: tabs and folders inside a section keep their own (gliding / rising) motion
  const changes = viewOfHash(new URL(e.oldURL).hash.slice(1)) !== viewOfHash(location.hash.slice(1));
  const vt = changes && document.startViewTransition && state.me && !reduceMotion() && !document.querySelector(".preview, .modal-bg, .palette-bg");
  if (!vt) return onRoute();
  document.documentElement.classList.add("vt");
  const t = document.startViewTransition(() => { onRoute(); });   // the first render is synchronous; data arrives after
  t.finished.finally(() => document.documentElement.classList.remove("vt"));
});
async function onRoute() {
  parseHash(); state.navOpen = false; stopAdmin(); toolsLeave();
  state.enterUntil = performance.now() + 600; // fluid UI: animate content in after a page change only
  const m = $(".main"); if (m) m.scrollTop = 0;
  if (state.view === "files") {
    state.sel.clear(); state.selecting = false; state.cursor = state.anchor = state.pendingCursor || null; state.pendingCursor = null;
    if (state.cursor && !PHONE) state.sel.add(state.cursor);
    state.lastFiles = location.hash.slice(1);
    state.q = ""; state.searchResults = null; rememberDir(); await loadDir();
    if (state.cursor) document.querySelector(`.files [data-path="${CSS.escape(state.cursor)}"]`)?.scrollIntoView({ block: "nearest" });
  }
  else if (state.view === "terminal") { render(); openTerminal(); }
  else if (state.view === "trash") { state.trash = null; render(); loadTrash(); }
  else if (state.view === "links") { state.links = null; render(); loadLinks(); }
  else if (state.view === "photos") { if (state.photos?.share !== state.share) state.photos = null; render(); loadPhotos(); }
  else if (state.view === "guests") { state.guests = null; render(); loadGuests(); }
  else if (state.view === "settings") { render(); loadPasskeys(); if (!isLimited()) loadDav(); if (state.me.role === "admin") loadImports(); }
  else if (state.view === "nofolder") render();
  else if (TOOLS[state.view]) { render(); TOOLS[state.view].enter?.(); }
  else {
    render(); startAdmin();
    if (state.tab === "people" && state.sub === "activity") setTimeout(() => $("#activity")?.scrollIntoView({ behavior: "smooth", block: "start" }), 700);
  }
}

// back to the sign-in page: ask the server first whether this connection is passkey-only (internet)
// or allows passwords (home / Tailscale), so the right form shows
async function signedOut() {
  state.me = null;
  try { state.hello = await apiOnce("hello"); } catch {}
  render();
}
async function boot() {
  if (location.pathname.startsWith("/g/")) {   // a guest-key link: /g/ABCD-EFGH-JKLM
    const code = decodeURIComponent(location.pathname.slice(3));
    try { const r = await api("guest/redeem", { json: { code } }); history.replaceState(null, "", "/#" + join(r.share, r.path)); }
    catch (e) { state.guestError = e.message; state.guestCode = code; history.replaceState(null, "", "/"); }
  }
  try { state.me = await api("me"); } catch { state.me = null; }
  if (state.me && loginPrep) { loginPrep.stop(); loginPrep = null; }   // signed in: stop refreshing the sign-in challenge
  if (!state.me) { try { state.hello = await api("hello"); } catch {} return render(); }
  await loadShares();
  if (!boxed() && await handleShareTarget()) return;
  await onRoute();
  if (!isGuest()) pollTransfers();
  if (!boxed()) startCounts();
}
// recently opened folders, for the command palette
function rememberDir() {
  if (boxed()) return;
  const k = state.share + "/" + state.path;
  let r = []; try { r = JSON.parse(localGet("recentDirs") || "[]"); } catch {}
  localSet("recentDirs", JSON.stringify([k, ...r.filter((x) => x !== k)].slice(0, 8)));
}
async function loadShares() { try { state.shares = await api("shares"); } catch (e) { toast(e.message); } }
async function loadDir() {
  const key = state.share + "/" + state.path;
  if (state.loadedKey !== key) { state.entries = []; state.loadedKey = key; }
  state.loading = true; state.error = null; render();
  try {
    const d = await api(`list?share=${state.share}&path=${encodeURIComponent(state.path)}`);
    state.entries = d.entries;
  } catch (e) { state.entries = []; state.error = e.message; }
  state.loading = false; render();
}

// ------------------------------------------------------------ render root
function render() {
  document.body.classList.toggle("has-selbar", (state.view === "files" && (state.sel.size > 0 || !!state.selecting)) || (state.view === "photos" && !!state.photoSelecting));
  const app = $("#app");
  if (state.me === false || state.me === null) {
    // The sign-in form is built once and kept as is: its handlers change elements directly
    // (error text, the code field, the button), so a rebuilt copy would update invisible nodes.
    // It is rebuilt once when /api/hello answers (at page load), since that decides its fields.
    if (!render._login || render._loginHello !== state.hello) { render._login = loginView(); render._loginHello = state.hello; }
    if (app.firstChild !== render._login) app.replaceChildren(render._login);
  } else {
    render._login = null;   // signed in: the next sign-out gets a fresh form
    const next = state.me === undefined ? h("div") : shell();
    const cur = app.firstChild;
    if (cur && !cur.classList?.contains("login-wrap")) patch(cur, next); else app.replaceChildren(next);
  }
  syncIndicators();
  document.title = pageTitle();
  if (state.view === "photos") requestAnimationFrame(scrubLayout);
  // the page-enter animation is only for navigation; drop the class so later updates don't replay it
  const m = $(".main.enter");
  if (m) { clearTimeout(render._t); render._t = setTimeout(() => $(".main")?.classList.remove("enter"), Math.max(0, state.enterUntil - performance.now()) + 400); }
}
// One highlight per group (sidebar, tabs, segmented controls) that glides to the active item
// instead of each item lighting up on its own.
const IND_GROUPS = [[".side", ":scope > .nav.on"], [".tabs", ":scope > button.on"], [".seg", ":scope > button.on"], [".tabbar", ":scope > button.on"]];
function syncIndicators() {
  // the page updater can recycle a group's element into something else; drop highlights left behind
  const groupSel = IND_GROUPS.map((g) => g[0]).join(",");
  document.querySelectorAll("i.ind").forEach((ind) => { if (!ind.parentElement?.matches(groupSel)) ind.remove(); });
  for (const [sel, onSel] of IND_GROUPS) document.querySelectorAll(sel).forEach((g) => {
    let ind = [...g.children].find((n) => n.__ind);
    const on = g.querySelector(onSel);
    if (!on || !on.offsetWidth) { if (ind) ind.style.opacity = "0"; return; }
    const fresh = !ind;
    if (fresh) { ind = document.createElement("i"); ind.className = "ind"; ind.__ind = true; ind.setAttribute("aria-hidden", "true"); g.prepend(ind); }
    const was = ind.style.opacity === "0";
    if (fresh || was) ind.style.transition = "none";
    Object.assign(ind.style, { opacity: "1", width: on.offsetWidth + "px", height: on.offsetHeight + "px",
      transform: `translate(${on.offsetLeft}px, ${on.offsetTop}px)` });
    if (fresh || was) { ind.offsetWidth; ind.style.transition = ""; }
    // a row of tabs wider than the phone: keep the chosen one in view and fade the edge that
    // has more behind it. Re-checked on every render (the updater can move the row, which resets
    // its scroll), but never after the person has scrolled it by hand, until the choice changes.
    if (g.scrollWidth > g.clientWidth + 1) {
      if (g.__on !== on) { g.__on = on; g.__byHand = false; }
      const l = on.offsetLeft, r = l + on.offsetWidth;
      if (!g.__byHand && (l < g.scrollLeft || r > g.scrollLeft + g.clientWidth)) g.scrollLeft = l - (g.clientWidth - on.offsetWidth) / 2;
      scrollEdges(g);
    } else g.classList.remove("more-l", "more-r");
  });
}
function scrollEdges(g) {
  g.classList.toggle("more-l", g.scrollLeft > 2);
  g.classList.toggle("more-r", g.scrollLeft + g.clientWidth < g.scrollWidth - 2);
}
addEventListener("scroll", (e) => { if (e.target.matches?.(".tabs, .seg")) scrollEdges(e.target); }, true);
for (const t of ["pointerdown", "wheel"]) addEventListener(t, (e) => { const g = e.target.closest?.(".tabs, .seg"); if (g) g.__byHand = true; }, { capture: true, passive: true });
addEventListener("resize", () => requestAnimationFrame(syncIndicators));
document.fonts?.ready.then(() => syncIndicators());
function pageTitle() {
  const host = state.me?.host || "pi5";
  if (!state.me) return `Sign in · ${host} NAS`;
  const shareName = (id) => (state.shares.find((s) => s.id === id) || {}).name || id;
  let t;
  if (state.view === "admin") {
    const tabs = { overview: "Overview", storage: "Storage", backups: "Backups", system: "System", people: "People", settings: "Alerts & security" };
    t = `${tabs[state.tab] || "Dashboard"} · Dashboard`;
  } else if (state.view === "terminal") t = "Terminal";
  else if (state.view === "trash") t = `Trash · ${shareName(state.share)}`;
  else if (state.view === "links") t = "Shared links";
  else if (state.view === "guests") t = "Guest keys";
  else if (state.view === "settings") t = "Settings";
  else if (state.view === "photos") t = `Photos · ${shareName(state.share)}`;
  else if (TOOLS[state.view]) t = TOOLS[state.view].title();
  else t = state.path ? `${state.path.split("/").pop()} · ${shareName(state.share)}` : shareName(state.share);
  const n = alertCount();
  return `${n ? `(${n}) ` : ""}${t} · ${host} NAS`;
}

function loginView() {
  const pkOnly = !!state.hello?.passkey_only;
  const err = h("div", { class: "error" });
  const u = h("input", { class: "input", id: "lu", autocomplete: "username", required: true });
  const p = h("input", { class: "input", id: "lp", type: "password", autocomplete: "current-password", required: true });
  const code = h("input", { class: "input", id: "lc", inputmode: "numeric", autocomplete: "one-time-code", placeholder: "123456" });
  const remember = h("input", { type: "checkbox", checked: localGet("remember") !== "0", onchange: (e) => localSet("remember", e.target.checked ? "1" : "0") });
  const codeField = h("div", { class: "grid", style: "gap:10px", hidden: true },
    h("label", { class: "field" }, "Code from your authenticator app", code,
      h("small", { class: "muted" }, "Lost your phone? Enter one of your recovery codes instead.")),
    h("label", { class: "check" }, remember, "Remember this device for 30 days"));
  const btn = h("button", { class: "btn primary", type: "submit", style: "height:40px;justify-content:center" }, "Sign in");
  const f = h("form", { class: "login", onsubmit: async (e) => {
    e.preventDefault(); btn.disabled = true; err.textContent = "";
    try { await api("login", { json: { username: u.value, password: p.value, code: code.value, remember: !codeField.hidden && remember.checked } }); await boot(); }
    catch (x) {
      btn.disabled = false;
      if (x.data?.need_code) {
        const first = codeField.hidden; codeField.hidden = false;
        err.textContent = first ? "" : x.message; code.value = ""; code.focus();
      } else { err.textContent = x.message; p.select(); }
    }
  } },
    h("div", { class: "brand" }, h("span", { class: "logo" }, h("img", { src: "/icon.svg", alt: "" })), "pi5 NAS"),
    // From the internet only admins are passkey-only; regular users (one folder) sign in with
    // their password, so the password form is always there.
    h("div", {}, h("h1", {}, "Welcome back"), h("p", {}, "Sign in to browse your files.")),
    [h("label", { class: "field" }, "Username", u), h("label", { class: "field" }, "Password", p), codeField, err, btn,
      pkOnly ? h("p", { class: "small muted", style: "margin:0;text-align:center" }, "From the internet, admins sign in with a passkey.") : null],
    passkeysUsable() && state.hello?.passkeys !== false ? [h("div", { class: "or" }, "or"), (loginPrep ??= passkeyPrep("passkey/login")) && null,
      h("button", { class: "btn passkey-btn", type: "button", onclick: async (e) => {
        const b = e.currentTarget; b.disabled = true; err.textContent = "";
        try { await passkeyLogin(); await boot(); }
        catch (x) { if (x.name !== "NotAllowedError" && x.name !== "AbortError") err.textContent = x.message; b.disabled = false; }
      } }, icon("key"), "Sign in with a passkey")]
    : publicUrlHint());
  // friends with a guest key
  const gIn = h("input", { class: "input mono", placeholder: "XXXX-XXXX-XXXX", autocomplete: "off", autocapitalize: "characters", spellcheck: "false",
    value: state.guestCode || "", onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); useKey(); } } });
  const gErr = h("div", { class: "error" }, state.guestError || "");
  const gBtn = h("button", { class: "btn", type: "button", onclick: () => useKey() }, "Open");
  const useKey = async () => {
    gBtn.disabled = true; gErr.textContent = "";
    try { const r = await api("guest/redeem", { json: { code: gIn.value } }); state.guestError = null; history.replaceState(null, "", "/#" + join(r.share, r.path)); await boot(); }
    catch (x) { gErr.textContent = x.message; gBtn.disabled = false; }
  };
  const gBox = h("div", { class: "grid guest-entry", style: "gap:8px", hidden: !state.guestError },
    h("label", { class: "field" }, "Guest key", h("div", { style: "display:flex;gap:8px" }, gIn, gBtn)), gErr);
  const gToggle = h("button", { class: "linkish", type: "button", hidden: !!state.guestError, onclick: () => { gBox.hidden = false; gToggle.hidden = true; gIn.focus(); } }, icon("key"), "Got a guest key from a friend?");
  f.append(gToggle, gBox);
  // focus only when the sign-in form first appears; later redraws (the page updater keeps the
  // same inputs) must not yank the cursor back to Username while someone types the password
  setTimeout(() => { if (!document.activeElement?.closest?.(".login-wrap")) (state.guestError ? gIn : u).focus(); }, 0);
  return h("div", { class: "login-wrap" }, f);
}

function guestSide() {
  const g = state.me.guest, sh = state.shares.find((s) => s.id === g.share) || { name: g.share };
  return h("aside", { class: "side" + (state.navOpen ? " open" : "") },
    h("div", { class: "brand" }, h("span", { class: "logo" }, h("img", { src: "/icon.svg", alt: "" })), state.me.host || "pi5", h("span", { class: "muted", style: "font-weight:400" }, "NAS")),
    h("div", { class: "sec" }, "Shared with you"),
    h("button", { class: "nav on", onclick: () => go(join(g.share, g.path)) }, icon("folder"), g.path ? g.path.split("/").pop() : sh.name),
    h("div", { class: "guest-note small muted" }, icon("lock", "i xs"), ` Read-only · from ${g.by}`, h("br"), `Access ends ${fmtLeft(g.exp, true)}`),
    h("div", { class: "foot" },
      h("button", { class: "account", "aria-haspopup": "menu", "aria-label": "Guest menu", onclick: (e) => accountMenu(e.currentTarget) },
        h("div", { class: "avatar" }, (state.me.user[0] || "G").toUpperCase()),
        h("div", { class: "who" }, state.me.user, h("small", {}, "Guest")), icon("chevron"))));
}
// regular users: their folder, its photos and trash, and settings
function userSide() {
  const f = state.me.folder;
  const lim = f?.limit ? h("div", { class: "guest-note small muted" },
    h("div", { class: "bar" + (f.used / f.limit > .9 ? " crit" : f.used / f.limit > .8 ? " warn" : ""), title: `${fmtBytes(f.used || 0)} of ${fmtBytes(f.limit)}` }, h("i", { style: `width:${Math.min(100, (f.used || 0) / f.limit * 100)}%` })),
    `${fmtBytes(f.used || 0)} of ${fmtBytes(f.limit)} used`) : null;
  return h("aside", { class: "side" + (state.navOpen ? " open" : "") },
    h("div", { class: "brand" }, h("span", { class: "logo" }, h("img", { src: "/icon.svg", alt: "" })), state.me.host || "pi5", h("span", { class: "muted", style: "font-weight:400" }, "NAS")),
    f ? [h("div", { class: "sec" }, "Your folder"),
      h("button", { class: "nav" + (state.view === "files" ? " on" : ""), onclick: () => go(join(f.share, f.path)) }, icon("folder"), boxName()),
      h("button", { class: "nav" + (state.view === "photos" ? " on" : ""), onclick: () => go("photos") }, icon("img"), "Photos"),
      f.mode === "rw" ? h("button", { class: "nav" + (state.view === "trash" ? " on" : ""), onclick: () => go("trash") }, icon("trash"), "Trash") : null,
      f.mode === "ro" ? h("div", { class: "guest-note small muted" }, icon("lock", "i xs"), " View and download only") : null, lim] : null,
    h("div", { class: "sec" }, "Account"),
    h("button", { class: "nav" + (state.view === "settings" ? " on" : ""), onclick: () => go("settings") }, icon("gear"), "Settings"),
    h("div", { class: "foot" },
      h("button", { class: "account", "aria-haspopup": "menu", "aria-label": "Account", onclick: (e) => accountMenu(e.currentTarget) },
        h("div", { class: "avatar" }, state.me.user[0].toUpperCase()),
        h("div", { class: "who" }, state.me.user, h("small", {}, "User")), icon("chevron"))));
}
function noFolderView() {
  return h("div", {}, h("div", { class: "head" }, h("div", {}, h("h2", {}, "Welcome, " + state.me.user))),
    h("div", { class: "card" }, emptyState("folder", "No folder yet", "An admin hasn't given your account a folder yet. Ask them to pick one for you in People.")));
}
function shell() {
  const isDark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  const side = isGuest() ? guestSide() : isLimited() ? userSide() : h("aside", { class: "side" + (state.navOpen ? " open" : "") },
    h("div", { class: "brand" }, h("span", { class: "logo" }, h("img", { src: "/icon.svg", alt: "" })), state.me.host || "pi5", h("span", { class: "muted", style: "font-weight:400" }, "NAS"),
      h("button", { class: "btn ghost icon sm cmdk", title: `Go to… (${/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl"} K)`, "aria-label": "Go to a page, folder or action", onclick: openPalette }, icon("search"))),
    state.me.role === "admin" ? [h("div", { class: "sec" }, "Admin"),   // pinned at the top for admins
      h("button", { class: "nav" + (state.view === "admin" ? " on" : ""), onclick: () => go("admin") }, icon("gauge"), "Dashboard",
        alertCount() ? h("span", { class: "meta badge", title: "Active alerts" }, alertCount()) : null),
      h("button", { class: "nav" + (state.view === "terminal" ? " on" : ""), onclick: () => go("terminal") }, icon("term"), "Terminal",
        term.ws && term.ws.readyState === 1 ? h("span", { class: "meta live", title: "Session open" }, "● live") : null)] : null,
    h("div", { class: "sec" }, "Home"),
    navItem("home", "home", "Home"),
    state.me.role === "admin" ? [navItem("network", "wifi", "Network", toolCounts.inetDown ? h("span", { class: "meta badge", title: "The internet is down" }, "!") : toolCounts.newDevices ? h("span", { class: "meta badge", title: "New devices" }, toolCounts.newDevices) : null),
      navItem("apps", "apps", "Apps")] : null,
    h("div", { class: "sec" }, "Storage"),
    state.shares.map((s) => {
      const pct = s.total ? (s.on_system_disk ? (s.content ?? 0) : s.used) / s.total : 0;
      const dropOk = state.view === "files" && s.id !== state.share && s.mounted && s.access === "rw";
      return h("button", { class: "nav nav-share" + (state.view === "files" && state.share === s.id ? " on" : ""), onclick: () => go(s.id),
        ...(dropOk ? { "data-drop": "", "data-drop-share": s.id, title: `Drop here to move to ${s.name}` } : {}) },
        h("div", { style: "display:flex;gap:10px;align-items:center" }, icon(s.id === "usb" ? "usb" : s.id === "sd" ? "sdcard" : "drive"), s.name,
          h("span", { class: "meta" }, s.mounted ? `${Math.round(pct * 100)}%` : "offline")),
        s.mounted ? h("div", { class: "bar" + (pct > .9 ? " crit" : pct > .8 ? " warn" : ""), title: s.on_system_disk ? `${fmtBytes(s.content ?? 0)} of files · ${fmtBytes(s.free)} free on the system disk` : `${fmtBytes(s.used)} of ${fmtBytes(s.total)} used` }, h("i", { style: `width:${pct * 100}%` })) : null);
    }),
    h("button", { class: "nav" + (state.view === "trash" ? " on" : ""), onclick: () => go("trash/" + (state.shares.some((s) => s.id === state.share) ? state.share : "")) }, icon("trash"), "Trash"),
    h("div", { class: "sec" }, "Library"),
    h("button", { class: "nav" + (state.view === "photos" ? " on" : ""), onclick: () => go("photos/" + (state.shares.some((s) => s.id === state.share) ? state.share : "nas")) }, icon("img"), "Photos"),
    h("div", { class: "sec" }, "Tools"),
    navItem("clip", "clipboard", "Clipboard"),
    navItem("reading", "book", "Reading", toolCounts.unread ? h("span", { class: "meta" }, toolCounts.unread) : null),
    navItem("downloads", "download", "Downloads", toolCounts.downloads ? h("span", { class: "meta live" }, `${toolCounts.downloads} active`) : null),
    navItem("watch", "watch", "Page watch", toolCounts.watchErr ? h("span", { class: "meta", title: "A watch is failing", style: "color:var(--warn)" }, "●") : null),
    h("div", { class: "sec" }, "Sharing"),
    h("button", { class: "nav" + (state.view === "links" ? " on" : ""), onclick: () => go("links") }, icon("link"), "Shared links"),
    h("button", { class: "nav" + (state.view === "guests" ? " on" : ""), onclick: () => go("guests") }, icon("key"), "Guest keys"),
    h("div", { class: "sec" }, "Account"),
    h("button", { class: "nav" + (state.view === "settings" ? " on" : ""), onclick: () => go("settings") }, icon("gear"), "Settings",
      state.me.role === "admin" && !state.me.totp && !state.me.passkeys ? h("span", { class: "meta", title: "Sign-in isn't protected by 2FA or a passkey", style: "color:var(--warn)" }, "●") : null),
    h("div", { class: "foot" },
      h("button", { class: "account", "aria-haspopup": "menu", "aria-label": "Account and device info", onclick: (e) => accountMenu(e.currentTarget) },
        h("div", { class: "avatar" }, state.me.user[0].toUpperCase()),
        h("div", { class: "who" }, state.me.user, h("small", {}, primaryIp() || state.me.role)),
        icon("chevron"))));
  const top = h("div", { class: "topbar" }, h("button", { class: "btn ghost icon", "aria-label": "Menu", onclick: () => { state.navOpen = !state.navOpen; render(); } }, icon("menu")),
    h("div", { class: "brand" }, h("span", { class: "logo", style: "width:26px;height:26px" }, h("img", { src: "/icon.svg", alt: "" })), "pi5 NAS"),
    boxed() ? null : h("button", { class: "btn ghost icon", style: "margin-left:auto", "aria-label": "Go to a page, folder or action", onclick: openPalette }, icon("search")));
  const scrim = state.navOpen ? h("div", { class: "scrim", onclick: () => { state.navOpen = false; render(); } }) : null;
  const bar = PHONE && !boxed() ? tabBar() : null;
  return h("div", { class: "shell" + (bar ? " has-tabbar" : "") }, side, scrim, bar, h("div", { class: "content" }, top, h("main", { class: "main" + (performance.now() < (state.enterUntil || 0) ? " enter" : "") }, state.view === "admin" ? adminView() : state.view === "terminal" ? terminalView() : state.view === "trash" ? trashView() : state.view === "links" ? linksView() : state.view === "photos" ? photosView() : state.view === "guests" ? guestsView() : state.view === "settings" ? settingsView() : state.view === "nofolder" ? noFolderView() : TOOLS[state.view] ? TOOLS[state.view].view() : filesView())), uploadsPanel());
}
function navItem(view, ic, label, extra) {
  return h("button", { class: "nav" + (state.view === view ? " on" : ""), onclick: () => go(view) }, icon(ic), label, extra);
}
// phones: the main places under the thumb; "More" opens the full menu (the sidebar)
function tabBar() {
  const v = state.view, admin = state.me.role === "admin", nav = state.navOpen;
  const filesHash = () => state.lastFiles != null ? state.lastFiles : (state.shares.some((s) => s.id === state.share) ? state.share : state.shares[0]?.id || "nas");
  const tab = (on, ic, label, fn, extra) => h("button", { class: on ? "on" : "", "aria-current": on ? "page" : null, onclick: fn }, icon(ic), h("span", {}, label), extra);
  const shown = ["files", "trash", "photos", "home"];
  return h("nav", { class: "tabbar", "aria-label": "Sections" },
    // tapping Files again while in Files goes back to the top of the drive
    tab(!nav && (v === "files" || v === "trash"), "drive", "Files", () => go(v === "files" ? state.share : filesHash())),
    tab(!nav && v === "photos", "img", "Photos", () => go("photos/" + (state.shares.some((s) => s.id === state.share) ? state.share : "nas"))),
    tab(!nav && v === "home", "home", "Home", () => go("home"), admin && (alertCount() || toolCounts.newDevices) ? h("i", { class: "tb-badge" }, alertCount() + toolCounts.newDevices) : null),
    tab(false, "search", "Search", openPalette),
    tab(nav || !shown.includes(v), "menu", "More", () => { state.navOpen = !nav; render(); }));
}
// minor alerts can be dismissed; they come back if they resolve and happen again (new id)
const dismissed = () => { try { return JSON.parse(localGet("dismissedAlerts") || "[]"); } catch { return []; } };
function dismissAlert(id) {
  const live = new Set([...(statsData?.alerts || []).map((a) => a.id), ...(state.me?.alert_ids || []), id]);
  localSet("dismissedAlerts", JSON.stringify(dismissed().filter((x) => live.has(x) || x.startsWith("backup:") || x === "notify-nudge").concat(id)));
  render();
}
const isDismissed = (id) => dismissed().includes(id);
const alertCount = () => (statsData ? statsData.alerts.filter((a) => !isDismissed(a.id)).length
  : state.me?.alert_ids ? state.me.alert_ids.filter((id) => !isDismissed(id)).length : state.me?.alerts) || 0;

// ------------------------------------------------------------ account menu
function primaryIp() { const ips = state.me?.ips || []; return (ips.find((i) => i.ip === location.hostname) || ips.find((i) => i.iface.startsWith("eth")) || ips[0])?.ip; }
function copyText(text) {
  const done = () => toast("Copied: " + text);
  if (navigator.clipboard && isSecureContext) return navigator.clipboard.writeText(text).then(done);
  // plain-HTTP fallback (the Clipboard API needs HTTPS)
  const ta = h("textarea", { style: "position:fixed;opacity:0;top:0;left:0" }); ta.value = text;
  document.body.append(ta); ta.select(); ta.setSelectionRange(0, text.length);
  try { document.execCommand("copy"); done(); } catch { toast(text); }
  ta.remove();
}
function accountMenu(anchor) {
  closeMenu();
  if (isGuest()) return guestMenu(anchor);
  const me = state.me, isDark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  const sshCmd = `ssh ${me.ssh_user}@${primaryIp()}`;
  const item = (ic, label, fn, cls) => h("button", { class: cls || "", role: "menuitem", onclick: () => { closeMenu(); fn(); } }, icon(ic), label);
  const copyRow = (label, value, sub) => h("div", { class: "acc-row" },
    h("div", { class: "grow" }, h("div", { class: "small muted" }, label), h("code", {}, value), sub ? h("div", { class: "small muted" }, sub) : null),
    h("button", { class: "btn ghost icon", "aria-label": "Copy " + label, title: "Copy", onclick: () => copyText(value) }, icon("copy")));
  const m = h("div", { class: "menu acc-menu", role: "menu" },
    h("div", { class: "acc-head" }, h("div", { class: "avatar" }, me.user[0].toUpperCase()),
      h("div", {}, h("b", {}, me.user), h("div", { class: "small muted" }, me.role === "admin" ? "Administrator" : "User"))),
    isLimited() ? null : h("div", { class: "acc-sec" }, h("div", { class: "acc-title" }, "This Pi · ", me.host),
      me.ips.map((i) => copyRow(i.iface.startsWith("wl") ? "Wi-Fi" : i.iface.startsWith("eth") ? "Ethernet" : i.iface, i.ip, i.iface === "wlan0" || i.iface === "eth0" ? `smb://${i.ip}` : null)),
      copyRow("SSH", sshCmd)),
    h("div", { class: "acc-sec" },
      me.role === "admin" ? item("term", "Open terminal", () => go("terminal")) : null,
      item(isDark ? "sun" : "moon", isDark ? "Light mode" : "Dark mode", toggleTheme),
      item("gear", "Settings", () => go("settings")),
      item("logout", "Sign out", async () => { closeTerminal(); await api("logout", { json: {} }); signedOut(); }, "danger")));
  document.body.append(m);
  const r = anchor.getBoundingClientRect(), mr = m.getBoundingClientRect();
  m.style.left = Math.max(8, Math.min(r.left, innerWidth - mr.width - 8)) + "px";
  m.style.bottom = Math.max(8, innerHeight - r.top + 6) + "px";
  m.style.maxHeight = (r.top - 14) + "px"; m.style.overflowY = "auto";
  setTimeout(() => document.addEventListener("mousedown", onDocDown), 0);
  $("button", m)?.focus();
  m.addEventListener("keydown", (e) => e.key === "Escape" && closeMenu());
}

function guestMenu(anchor) {
  const g = state.me.guest, isDark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  const item = (ic, label, fn, cls) => h("button", { class: cls || "", role: "menuitem", onclick: () => { closeMenu(); fn(); } }, icon(ic), label);
  const m = h("div", { class: "menu acc-menu", role: "menu" },
    h("div", { class: "acc-head" }, h("div", { class: "avatar" }, (state.me.user[0] || "G").toUpperCase()),
      h("div", {}, h("b", {}, state.me.user), h("div", { class: "small muted" }, `Guest of ${g.by} · read-only`))),
    h("div", { class: "acc-sec small muted", style: "padding:8px 12px" }, `Your access ends ${fmtLeft(g.exp, true)} (${new Date(g.exp * 1000).toLocaleString()}).`),
    h("div", { class: "acc-sec" },
      item(isDark ? "sun" : "moon", isDark ? "Light mode" : "Dark mode", toggleTheme),
      item("logout", "Leave", async () => { await api("logout", { json: {} }); history.replaceState(null, "", "/"); signedOut(); }, "danger")));
  document.body.append(m);
  const r = anchor.getBoundingClientRect(), mr = m.getBoundingClientRect();
  m.style.left = Math.max(8, Math.min(r.left, innerWidth - mr.width - 8)) + "px";
  m.style.bottom = Math.max(8, innerHeight - r.top + 6) + "px";
  setTimeout(() => document.addEventListener("mousedown", onDocDown), 0);
  m.addEventListener("keydown", (e) => e.key === "Escape" && closeMenu());
}
// "in 5 h" / "5 h ago"-style relative time for a future moment
function fmtLeft(t, prefix) {
  const s = t - Date.now() / 1000;
  if (s <= 0) return "now";
  const v = s < 3600 ? `${Math.max(1, Math.round(s / 60))} min` : s < 48 * 3600 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} days`;
  return prefix ? "in " + v : v;
}

// ------------------------------------------------------------ command palette (⌘K / Ctrl+K)
// One box to jump anywhere: pages, dashboard sections, shares, recent folders, actions, and
// (after two letters) files and folders found on the current share.
function paletteItems() {
  const out = [], admin = state.me?.role === "admin";
  const add = (ic, label, sub, fn, kw = "") => out.push({ ic, label, sub, fn, kw: `${label} ${sub || ""} ${kw}`.toLowerCase() });
  const shareName = (id) => (state.shares.find((s) => s.id === id) || {}).name || id;
  if (isLimited()) {
    if (state.view === "files" && shareRw()) {
      add("newfolder", "New folder", "in this folder", newFolder, "create make");
      add("upload", "Upload files", "into this folder", () => $(".toolbar input[type=file]:not([webkitdirectory])")?.click(), "add send");
    }
    if (state.me.folder) {
      add("folder", boxName(), "Your folder", () => go(join(state.me.folder.share, state.me.folder.path)), "home files");
      add("img", "Photos", "Photos and videos in your folder", () => go("photos"), "pictures timeline gallery");
      if (state.me.folder.mode === "rw") add("trash", "Trash", "Deleted files", () => go("trash"), "deleted restore bin");
    }
    add("gear", "Settings", "Password, passkeys, appearance", () => go("settings"), "account passkey theme");
    return out;
  }
  if (state.view === "files" && shareRw() && !isGuest()) {
    add("newfolder", "New folder", `in ${shareName(state.share)}${state.path ? " › " + state.path : ""}`, newFolder, "create make");
    add("upload", "Upload files", "into this folder", () => $(".toolbar input[type=file]:not([webkitdirectory])")?.click(), "add send");
  }
  state.shares.forEach((s) => add(s.id === "usb" ? "usb" : s.id === "sd" ? "sdcard" : "drive", s.name, s.mounted ? `${fmtBytes(s.free)} free` : "not connected", () => go(s.id), "share drive"));
  if (!isGuest()) {
    let recent = []; try { recent = JSON.parse(localGet("recentDirs") || "[]"); } catch {}
    recent.filter((k) => k.includes("/") && k.split("/").slice(1).join("/")).forEach((k) => {
      const [sh, ...rest] = k.split("/"); add("folder", rest.at(-1), `${shareName(sh)} › ${rest.join(" › ")} · recent`, () => go(k), "recent folder");
    });
    add("img", "Photos", "Every photo and video by date", () => go("photos/nas"), "pictures timeline gallery");
    add("home", "Home", "Everything at a glance", () => go("home"), "overview start");
    add("clipboard", "Clipboard", "Send text and screenshots between your devices", () => go("clip"), "paste copy notepad note");
    add("book", "Reading", "Articles saved for later", () => go("reading"), "read later articles bookmarks pocket");
    add("download", "Downloads", "Let the Pi download something", () => go("downloads"), "torrent magnet fetch url");
    add("watch", "Page watch", "Alerts when web pages change", () => go("watch"), "monitor price stock change alert");
    add("trash", "Trash", "Deleted files", () => go("trash/" + (state.shares.some((s) => s.id === state.share) ? state.share : "nas")), "deleted restore bin");
    add("link", "Shared links", "Links and albums you've shared", () => go("links"), "share album");
    add("key", "Guest keys", "Temporary access for friends", () => go("guests"), "guest friend");
    add("gear", "Settings", "Password, passkeys, network drive, appearance", () => go("settings"), "account passkey webdav theme");
  }
  if (admin) {
    add("gauge", "Dashboard", "Overview, live charts", () => go("admin"), "overview cpu temperature stats");
    add("wifi", "Devices on the network", "Who's on the Wi-Fi, wake a computer", () => go("network/devices"), "wifi devices lan wake wol phones");
    add("globe", "Internet health", "Speed tests and outages", () => go("network/internet"), "speed test outage ping isp");
    add("apps", "Apps", "Passwords, Home Assistant, Minecraft", () => go("apps"), "vaultwarden bitwarden home assistant minecraft docker");
    add("treemap", "What's using space", "Storage map", () => go("admin/storage/space"), "storage usage treemap size");
    add("drive", "Drive health", "SMART, USB and SD card", () => go("admin/storage/drives"), "smart nvme usb sd eject mount");
    add("archive", "Archive suggestions & duplicates", "Free up the NAS", () => go("admin/storage/cleanup"), "cold old duplicates cleanup");
    add("vid", "Video copies & search index", "Media processing", () => go("admin/storage/media"), "stream ffmpeg index");
    add("backup", "Backups", "Backup health, restore test, offsite", () => go("admin/backups"), "usb restore check");
    add("power", "System", "Pi controls, services, updates", () => go("admin/system"), "reboot services hostname update");
    add("users", "People", "Accounts, share access and who did what", () => go("admin/people"), "users accounts activity log history");
    add("doc", "Activity", "Who did what, recently", () => go("admin/people/activity"), "log history events");
    add("bell", "Alerts & security", "Phone alerts, weekly summary", () => go("admin/settings"), "ntfy email notifications summary fail2ban");
    add("phone", "Phone photo import", "Settings › Phone import", () => { go("settings"); setTimeout(() => $("#imports")?.scrollIntoView({ behavior: "smooth" }), 400); }, "photosync upload camera");
    add("term", "Terminal", null, () => go("terminal"), "shell ssh");
    add("backup", "Back up now", "Copy the NAS to the USB drive", async () => { try { await api("admin/backup", { json: { op: "run" } }); toast("Backup started"); } catch (e) { toast(e.message); } }, "run");
  }
  const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  add(dark ? "sun" : "moon", dark ? "Light theme" : "Dark theme", "Switch the look", toggleTheme, "theme appearance mode");
  return out;
}
function openPalette() {
  if ($(".palette-bg") || !state.me) return;
  closeMenu();
  const items = paletteItems();
  let shown = items, sel = 0, found = [], seq = 0;
  const inp = h("input", { class: "pal-in", placeholder: "Go to a page, folder or action…", autocomplete: "off", spellcheck: "false", "aria-label": "Search" });
  const list = h("div", { class: "pal-list", role: "listbox" });
  const score = (kw, q) => { const ws = q.split(/\s+/).filter(Boolean); if (!ws.every((w) => kw.includes(w))) return 0; return 1 + (kw.startsWith(q) ? 3 : 0) + ws.filter((w) => kw.includes(" " + w) || kw.startsWith(w)).length; };
  const all = () => shown.concat(found);
  // draw(true) rebuilds the list with its rise-in animation (new search); moving the highlight
  // (hover, arrow keys) only moves the highlight, so nothing replays or flickers
  const setSel = (i) => {
    const rows = list.querySelectorAll(".pal-it");
    if (!rows.length) return;
    sel = Math.max(0, Math.min(i, rows.length - 1));
    rows.forEach((r, j) => { r.classList.toggle("on", j === sel); r.setAttribute("aria-selected", j === sel); });
    list.querySelector(".pal-it kbd")?.remove();
    rows[sel].append(h("kbd", {}, "↵"));
    rows[sel].scrollIntoView({ block: "nearest" });
  };
  const draw = (animate = true) => {
    const xs = all();
    list.classList.toggle("still", !animate);
    list.replaceChildren(...xs.slice(0, 60).flatMap((x, i) => [x.head ? h("div", { class: "pal-sec" }, x.head) : null,
      h("button", { class: "pal-it", role: "option", style: `--i:${Math.min(i, 10)}`,
        onpointermove: () => { if (sel !== i) setSel(i); }, onclick: () => run(x) },
        h("span", { class: "pal-ic" }, icon(x.ic)), h("span", { class: "grow" }, h("span", { class: "pal-l" }, x.label), x.sub ? h("small", {}, x.sub) : null))]).filter(Boolean));
    if (!xs.length) list.append(h("div", { class: "pal-empty" }, inp.value.trim().length > 1 ? "Searching…" : "Nothing matches"));
    setSel(sel);
  };
  const lookup = async (q) => {   // files and folders on the share you're in
    const me = ++seq, sh = state.shares.some((s) => s.id === state.share && s.mounted) ? state.share : "nas";
    try {
      const r = await api(`search?share=${sh}&q=${encodeURIComponent(q)}`);
      if (me !== seq) return;
      found = r.slice(0, 12).map((x, i) => ({ head: i ? null : `On ${(state.shares.find((s) => s.id === sh) || {}).name || sh}`, ic: x.dir ? "folder" : kind(x.name),
        label: x.name, sub: "/" + x.path, fn: () => x.dir ? go(join(sh, x.path)) : (state.pendingCursor = x.path, go(join(sh, x.path.split("/").slice(0, -1).join("/")))) }));
      draw(false);   // the search results join the list without replaying it
    } catch {}
  };
  const filter = () => {
    const q = inp.value.trim().toLowerCase();
    shown = q ? items.map((x) => [x, score(x.kw, q)]).filter(([, v]) => v).sort((a, b) => b[1] - a[1]).map(([x]) => x) : items;
    found = []; sel = 0; draw();
    clearTimeout(filter._t);
    if (q.length > 1 && !boxed()) filter._t = setTimeout(() => lookup(q), 220); else seq++;
  };
  const close = () => { seq++; leave(bg, 180); removeEventListener("keydown", keys, true); };
  const run = (x) => { close(); x.fn(); };
  const keys = (e) => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const n = list.querySelectorAll(".pal-it").length; if (n) setSel((sel + (e.key === "ArrowDown" ? 1 : -1) + n) % n); }
    else if (e.key === "Enter") { e.preventDefault(); const x = all()[sel]; if (x) run(x); }
  };
  inp.addEventListener("input", filter);
  addEventListener("keydown", keys, true);
  const bg = h("div", { class: "palette-bg", onmousedown: (e) => e.target === bg && close() },
    h("div", { class: "palette", role: "dialog", "aria-label": "Go to" }, h("div", { class: "pal-head" }, icon("search"), inp, h("kbd", {}, "esc")), list));
  document.body.append(bg);
  draw(); inp.focus();
}
addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && !e.altKey && (e.key === "k" || e.key === "K") && state.me) { e.preventDefault(); $(".palette-bg") ? null : openPalette(); }
});

// ------------------------------------------------------------ terminal (admin)
const term = { xt: null, fit: null, ws: null, host: null, status: "idle", user: null };
function loadAsset(tag, attrs) {
  return new Promise((res, rej) => { const el = h(tag, { ...attrs, onload: res, onerror: rej }); document.head.append(el); });
}
let xtermLoaded = null;
function loadXterm() {
  return (xtermLoaded ||= Promise.all([loadAsset("link", { rel: "stylesheet", href: "/vendor/xterm.css" }), loadAsset("script", { src: "/vendor/xterm.js" })])
    .then(() => loadAsset("script", { src: "/vendor/addon-fit.js" })));
}
function terminalView() {
  const st = { idle: ["mute", "Not connected"], connecting: ["warn", "Connecting…"], open: ["good", "Connected"], closed: ["mute", "Disconnected"] }[term.status];
  if (!term.host) { term.host = h("div", { class: "term-host" }); term.host.__keep = true; }
  return h("div", { class: "term-page" },
    h("div", { class: "head" },
      h("div", {}, h("h2", {}, "Terminal"), h("div", { class: "small muted" }, `SSH to ${term.user || state.me.ssh_user}@${state.me.host} · sign in with the Pi's Linux password`)),
      h("div", { class: "grow" }), status(st[0], st[1]),
      term.status === "open" || term.status === "connecting"
        ? h("button", { class: "btn", onclick: () => { closeTerminal(); render(); } }, icon("x"), "Disconnect")
        : h("button", { class: "btn primary", onclick: () => openTerminal(true) }, icon("refresh"), term.status === "idle" ? "Connect" : "Reconnect")),
    h("div", { class: "term-wrap" }, term.host));
}
async function openTerminal(force) {
  if (term.ws && term.ws.readyState <= 1 && !force) { requestAnimationFrame(fitTerminal); return term.xt?.focus(); }
  // a shell is the most powerful thing here: the server wants a fresh passkey check first
  try { await api("admin/terminal-check"); }
  catch (e) { if (e.message !== "Cancelled") toast(e.message); term.status = term.xt ? "closed" : "idle"; render(); return; }
  closeTerminal();
  try { await loadXterm(); } catch { return toast("Couldn't load the terminal component"); }
  if (!term.xt) {
    term.xt = new Terminal({ cursorBlink: true, fontSize: 13, fontFamily: 'ui-monospace, "SF Mono", Menlo, "JetBrains Mono", "DejaVu Sans Mono", monospace',
      theme: { background: "#131112", foreground: "#ebe7e8", cursor: "#cc5c84", selectionBackground: "#cc5c8455" }, scrollback: 5000, allowProposedApi: false });
    term.fit = new FitAddon.FitAddon(); term.xt.loadAddon(term.fit);
    term.xt.open(term.host);
    term.xt.onData((d) => term.ws?.readyState === 1 && term.ws.send(JSON.stringify({ t: "i", d })));
    term.xt.onResize(({ cols, rows }) => term.ws?.readyState === 1 && term.ws.send(JSON.stringify({ t: "r", c: cols, r: rows })));
    new ResizeObserver(() => fitTerminal()).observe(term.host);
  } else term.xt.reset();
  term.user = state.me.ssh_user;
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/admin/terminal?user=${encodeURIComponent(term.user)}`);
  ws.binaryType = "arraybuffer"; term.ws = ws; term.status = "connecting"; render();
  ws.onopen = () => { term.status = "open"; render(); fitTerminal(); ws.send(JSON.stringify({ t: "r", c: term.xt.cols, r: term.xt.rows })); term.xt.focus(); };
  ws.onmessage = (e) => term.xt.write(new Uint8Array(e.data));
  ws.onclose = () => { if (term.ws !== ws) return; term.status = "closed"; term.xt.write("\r\n\x1b[90m[session closed]\x1b[0m\r\n"); render(); };
}
function fitTerminal() { if (term.fit && term.host?.isConnected && term.host.clientWidth) try { term.fit.fit(); } catch {} }
function closeTerminal() { const ws = term.ws; term.ws = null; if (ws) ws.close(); term.status = term.xt ? "closed" : "idle"; }

async function changePassword() {
  const cur = h("input", { class: "input", type: "password", autocomplete: "current-password" });
  const nw = h("input", { class: "input", type: "password", autocomplete: "new-password" });
  const forget = h("input", { type: "checkbox" });
  await modal({ title: "Change password", confirm: "Save",
    body: h("div", { class: "grid", style: "gap:10px" }, h("label", { class: "field" }, "Current password", cur), h("label", { class: "field" }, "New password (8+ characters)", nw),
      h("label", { class: "check" }, forget, "Also remove all my passkeys and WebDAV app passwords"),
      h("small", { class: "muted" }, "Every other browser signed in as you gets signed out. Tick the box too if you think someone else got in.")),
    onOk: async () => {
      const r = await api("password", { json: { current: cur.value, new: nw.value, forget_keys: forget.checked } });
      toast(r.signed_out ? `Password changed · signed out ${r.signed_out} other session${r.signed_out > 1 ? "s" : ""}` : "Password changed");
      if (forget.checked) { loadPasskeys(); loadDav(); refreshMe(); }
    } });
}

// ------------------------------------------------------------ files view
function sorted(list) {
  const k = state.sort, m = state.desc ? -1 : 1;
  return [...list].sort((a, b) => (b.dir - a.dir) || m * (k === "size" ? (a.size || 0) - (b.size || 0) : k === "mtime" ? a.mtime - b.mtime : a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" })));
}
function filesView() {
  const share = state.shares.find((s) => s.id === state.share) || { name: state.share };
  // guests: the folder their key opens is the top; nothing above it is shown
  const base = boxed() ? boxBase() : "", baseParts = base ? base.split("/") : [];
  const rootName = base ? baseParts.at(-1) : share.name;
  const parts = (state.path ? state.path.split("/") : []).slice(baseParts.length);
  const crumbs = h("nav", { class: "crumbs", "aria-label": "Path" },
    h("button", { onclick: () => go(join(state.share, base)), ...dropTarget(base) }, rootName),
    parts.map((p, i) => [h("span", { class: "sep" }, "/"), h("button", { onclick: () => go(join(state.share, base, ...parts.slice(0, i + 1))), ...dropTarget(join(base, ...parts.slice(0, i + 1))) }, p)]));

  const searchInput = h("input", { class: "input", id: "search", placeholder: "Search in this folder…", value: state.q,
    oninput: (e) => { state.q = e.target.value; clearTimeout(searchInput._t); searchInput._t = setTimeout(doSearch, 300); } });
  const fileInput = h("input", { type: "file", multiple: true, hidden: true, onchange: (e) => queueUploads([...e.target.files].map((f) => ({ file: f, rel: f.name }))) });
  const dirInput = h("input", { type: "file", multiple: true, hidden: true, webkitdirectory: true, onchange: (e) => queueUploads([...e.target.files].map((f) => ({ file: f, rel: f.webkitRelativePath || f.name }))) });

  const canWrite = share.mounted && share.access === "rw";
  const grid = state.layout === "grid";
  const toolbar = h("div", { class: "toolbar files-toolbar" },
    h("div", { class: "search" }, icon("search"), searchInput),
    h("div", { style: "flex:1" }),
    h("button", { class: "btn ghost icon", "aria-label": grid ? "List view" : "Grid view", title: grid ? "List view" : "Grid view",
      onclick: () => { state.layout = grid ? "list" : "grid"; localSet("layout", state.layout); render(); } }, icon(grid ? "list" : "grid")),
    (state.share === "sd" || state.share === "usb") && share.mounted && state.me.role === "admin"
      ? h("button", { class: "btn ghost", title: `Eject ${share.name} safely`, onclick: () => ejectDrive(state.share) }, icon("eject"), h("span", { class: "hide-sm" }, "Eject")) : null,
    h("button", { class: "btn ghost icon kbd-only", "aria-label": "Keyboard shortcuts", title: "Keyboard shortcuts (?)", onclick: showShortcuts }, icon("keyboard")),
    share.access === "ro" ? h("span", { class: "pill mute", title: "You can view and download, but not change files here" }, icon("lock"), "Read-only")
    : PHONE ? [h("button", { class: "btn primary icon add-btn", "aria-label": "Add or select", "aria-haspopup": "menu", onclick: (ev) => {
        const r = ev.currentTarget.getBoundingClientRect();
        popMenu(r.right, r.bottom + 6, [
          canWrite && { icon: "upload", label: "Upload files", fn: () => fileInput.click() },
          canWrite && { icon: "folder", label: "Upload a folder", fn: () => dirInput.click() },
          canWrite && { icon: "newfolder", label: "New folder", fn: newFolder },
          fileList().length && { icon: "selall", label: "Select", fn: () => { state.selecting = true; render(); } },
        ].filter(Boolean));
      } }, icon("plus")), fileInput, dirInput] : [
      h("button", { class: "btn", onclick: newFolder, disabled: !canWrite }, icon("newfolder"), h("span", {}, "New folder")),
      h("button", { class: "btn", onclick: () => dirInput.click(), disabled: !canWrite, title: "Upload a whole folder" }, icon("folder"), "Folder"),
      h("button", { class: "btn primary", onclick: () => fileInput.click(), disabled: !canWrite }, icon("upload"), "Upload"), fileInput, dirInput]);

  const n = state.sel.size, picking = n > 0 || !!state.selecting;
  // floats over the bottom of the list instead of pushing it down; slides in only when it first appears
  const selbar = picking ? h("div", { class: "selbar float" + (selShown ? "" : " enter"), role: "toolbar", "aria-label": "Selection" }, h("b", {}, n ? `${n} selected` : "Tap to select"),
    !n ? null : [n < fileList().length ? h("button", { class: "btn ghost", title: "Select all (Ctrl+A)", "aria-label": "Select all", onclick: selectAll }, icon("selall"), h("span", {}, "Select all")) : null,
    n === 1 && PHONE ? null : h("button", { class: "btn", title: "Download", "aria-label": "Download", onclick: () => downloadSel() }, icon("download"), h("span", {}, "Download")),   // one item on a phone: in ⋯
    !boxed() ? h("button", { class: "btn", title: n > 1 ? "Share as an album" : "Share link", "aria-label": "Share", onclick: () => {
      const ps = [...state.sel];
      if (ps.length === 1) { const e = entryFor(ps[0]) || { name: ps[0].split("/").pop(), dir: false }; shareLink(ps[0], e); }
      else shareAlbum(state.share, ps, `${ps.length} files`);
    } }, icon(n > 1 ? "album" : "link"), h("span", {}, "Share")) : null,
    canWrite ? h("button", { class: "btn", title: "Move", "aria-label": "Move", onclick: () => moveItems([...state.sel]) }, icon("move"), h("span", {}, "Move")) : null,
    canWrite ? h("button", { class: "btn danger", title: "Delete", "aria-label": "Delete", onclick: () => deleteItems([...state.sel]) }, icon("trash"), h("span", {}, "Delete")) : null,
    n === 1 && PHONE ? h("button", { class: "btn ghost icon", "aria-label": "More actions", onclick: (ev) => {
      const p = [...state.sel][0], e = entryFor(p) || { name: p.split("/").pop(), dir: false }, r = ev.currentTarget.getBoundingClientRect();
      rowMenu(r.right - 170, r.top, e, p);
      const m = $(".menu:not(.out)");   // opens upwards, above the bar
      if (m) { m.style.top = Math.max(8, r.top - 8 - m.offsetHeight) + "px"; m.style.transformOrigin = "bottom right"; }
    } }, icon("more")) : null],
    h("button", { class: "btn ghost icon", "aria-label": n ? "Clear selection" : "Done selecting", onclick: () => { state.sel.clear(); state.selecting = false; render(); } }, icon("x"))) : null;
  selShown = picking;

  let body;
  if (!share.mounted) body = emptyState("usb", "This drive isn't connected", "Plug in the USB drive. If it's plugged in, an admin can mount it from the dashboard.");
  else if (state.error) body = emptyState("alert", "Couldn't open this folder", state.error);
  else if (state.searchResults) body = fileTable(state.searchResults, true);
  else if (state.loading && !state.entries.length) body = skel(grid ? 12 : 7, grid ? "tiles" : "rows");
  else if (!state.loading && !state.entries.length) body = emptyState("folder", "This folder is empty", canWrite ? "Drop files here or use Upload." : "");
  else body = grid ? fileGrid(sorted(state.entries)) : fileTable(sorted(state.entries), false);

  return h("div", {},
    h("div", { class: "head" }, h("div", {}, h("h2", {}, rootName), isGuest()
      ? h("div", { class: "small muted" }, `Shared by ${state.me.guest.by} · view and download · access ends ${fmtLeft(state.me.guest.exp, true)}`)
      : isLimited() ? h("div", { class: "small muted" }, [state.me.folder?.mode === "ro" ? "View and download only" : "Your folder",
          state.me.folder?.limit ? `${fmtBytes(Math.max(0, state.me.folder.limit - (state.me.folder.used || 0)))} left of ${fmtBytes(state.me.folder.limit)}` : share.free != null ? `${fmtBytes(share.free)} free on the drive` : null].filter(Boolean).join(" · "))
      : share.total ? h("div", { class: "small muted" }, `${fmtBytes(share.free)} free of ${fmtBytes(share.total)} · ${share.desc}`) : null)),
    parts.length ? [crumbs, h("div", { style: "height:12px" })] : null, toolbar, selbar, h("div", { class: "card files" + (picking ? " selecting" : ""), onpointerdown: marqueeStart }, body));
}
// placeholders that pulse while something loads (instead of "Loading…")
function skel(n = 6, kind = "rows") { return h("div", { class: "skel " + kind, "aria-busy": "true", "aria-label": "Loading" }, Array.from({ length: n }, (_, i) => h("i", { style: `--i:${i}` }))); }
const skelCards = () => h("div", { class: "grid" }, h("div", { class: "grid g2" }, h("div", { class: "card panel" }, skel(4, "lines")), h("div", { class: "card panel" }, skel(4, "lines"))), h("div", { class: "card panel" }, skel(3, "lines")));
function emptyState(ic, title, sub) { return h("div", { class: "empty" }, icon(ic), h("div", { style: "font-weight:600;color:var(--text)" }, title), h("div", {}, sub)); }

function fileTable(list, isSearch) {
  const all = list.length && list.every((e) => state.sel.has(e.path ?? join(state.path, e.name)));
  const sortBtn = (k, label) => h("button", { onclick: () => { state.desc = state.sort === k ? !state.desc : k !== "name"; state.sort = k; render(); } },
    label, state.sort === k ? (state.desc ? " ↓" : " ↑") : "");
  return h("div", { role: "table" },
    h("div", { class: "frow hd", role: "row" },
      h("div", {}, h("input", { type: "checkbox", "aria-label": "Select all", checked: all, onchange: (e) => { list.forEach((x) => { const p = x.path ?? join(state.path, x.name); e.target.checked ? state.sel.add(p) : state.sel.delete(p); }); render(); } })),
      h("div", {}, sortBtn("name", "Name")), h("div", { class: "sz" }, sortBtn("size", "Size")), h("div", { class: "dt" }, sortBtn("mtime", "Modified")), h("div")),
    list.map((e, i) => fileRow(e, isSearch, i)));
}
function fileRow(e, isSearch, i = 0) {
  const p = e.path ?? join(state.path, e.name);
  const k = e.dir ? "dir" : kind(e.name);
  const open = () => e.dir ? go(join(state.share, p)) : preview(p, e.name, isSearch ? state.searchResults : null);
  return h("div", { class: "frow" + (state.sel.has(p) ? " sel" : "") + (state.cursor === p ? " cur" : ""), role: "row", style: `--i:${Math.min(i, 14)}`, ...dragSource(p, e), ...(e.dir ? dropTarget(p) : {}),
    oncontextmenu: (ev) => { ev.preventDefault(); rowMenu(ev.clientX, ev.clientY, e, p); } },
    h("div", {}, h("input", { type: "checkbox", "aria-label": "Select " + e.name, checked: state.sel.has(p), onchange: (ev) => { ev.target.checked ? state.sel.add(p) : state.sel.delete(p); render(); } })),
    h("div", { class: "nm", onclick: (ev) => twoClick(ev, p, open) },
      h("span", { class: "ficon " + k }, icon(k === "dir" ? "folder" : k)),
      h("div", { style: "min-width:0" }, h("span", { style: "display:block" }, e.name),
        isSearch ? [h("small", {}, "/" + p), e.snippet ? snippet(e.snippet) : null] : h("small", { class: "m" }, e.dir ? fmtDate(e.mtime) : `${fmtBytes(e.size)} · ${fmtDate(e.mtime)}`))),
    h("div", { class: "sz" }, e.dir ? "—" : fmtBytes(e.size)),
    h("div", { class: "dt" }, fmtDate(e.mtime)),
    h("div", {}, h("button", { class: "btn ghost icon", "aria-label": "More actions for " + e.name, onclick: (ev) => { const r = ev.currentTarget.getBoundingClientRect(); rowMenu(r.right - 170, r.bottom + 4, e, p); } }, icon("more"))));
}
// first click/tap selects an item, a second one on the same item opens it.
// (own timing instead of dblclick: iPad Safari doesn't send dblclick for taps)
let lastClick = { p: null, t: 0 };
function twoClick(ev, p, open) {
  if (PHONE) {   // phones: a tap opens; while selecting, a tap ticks / unticks
    if (!state.selecting) return open();
    state.sel.has(p) ? state.sel.delete(p) : state.sel.add(p);
    return render();
  }
  const now = Date.now(), again = lastClick.p === p && now - lastClick.t < 600;
  lastClick = again ? { p: null, t: 0 } : { p, t: now };
  if (again) { open(); return; }
  if (ev.shiftKey && state.anchor) { rangeSelect(state.anchor, p, ev.metaKey || ev.ctrlKey); state.cursor = p; render(); return; }
  if (ev.shiftKey || ev.metaKey || ev.ctrlKey) state.sel.has(p) ? state.sel.delete(p) : state.sel.add(p);
  else { state.sel.clear(); state.sel.add(p); }
  state.cursor = state.anchor = p;
  render();
}

// ------------------------------------------------------------ selection + keyboard
// items in the order they're on screen
function fileList() {
  if (state.searchResults) return state.searchResults.map((e) => ({ e, p: e.path }));
  return sorted(state.entries).map((e) => ({ e, p: join(state.path, e.name) }));
}
function selectAll() { fileList().forEach((x) => state.sel.add(x.p)); render(); }
function rangeSelect(a, b, add) {
  const ps = fileList().map((x) => x.p);
  let i = ps.indexOf(a); const j = ps.indexOf(b);
  if (j < 0) return;
  if (i < 0) i = j;
  if (!add) state.sel.clear();
  ps.slice(Math.min(i, j), Math.max(i, j) + 1).forEach((p) => state.sel.add(p));
}
function openItem({ e, p }) {
  if (e.dir) go(join(state.share, p)); else preview(p, e.name, state.searchResults || null);
}
function showShortcuts() {
  const mac = /Mac|iPhone|iPad/.test(navigator.platform), M = mac ? "⌘" : "Ctrl";
  const rows = [["↑ ↓ ← →", "Move between files"], ["Shift + arrows", "Extend the selection"], [M + " + arrows", "Move without selecting"],
    ["Space", "Select / unselect"], [M + " + A", "Select all"], ["Esc", "Clear selection"], ["Enter", "Open"],
    ["Backspace", "Up one folder"], ["Delete", "Move selected to trash"], ["F2", "Rename"], ["/", "Search"], ["a–z", "Jump to a name"],
    ["Shift + click", "Select a range"]];
  modal({ title: "Keyboard shortcuts", noCancel: true, confirm: "Done",
    body: h("div", { class: "kv" }, rows.map(([k, d]) => [h("kbd", {}, k), h("span", {}, d)])) });
}
if (PHONE) addEventListener("contextmenu", (e) => { if (e.target.closest?.(".files")) { e.preventDefault(); e.stopPropagation(); } }, true);
let typeAhead = { s: "", t: 0 };
addEventListener("pointerdown", () => document.body.classList.remove("kbd"), true);
addEventListener("keydown", (ev) => {
  if (state.view !== "files" || !state.me || ev.defaultPrevented || ev.isComposing) return;
  if (document.querySelector(".modal-bg, .preview, .menu, .palette-bg")) return;
  const t = ev.target;
  if (t.closest?.("input:not([type=checkbox]), textarea, select, [contenteditable]")) {
    if (ev.key === "Escape" && t.id === "search") t.blur();
    return;
  }
  if (t.closest?.(".xterm")) return;
  const mod = ev.metaKey || ev.ctrlKey, k = ev.key, list = fileList();
  const idx = list.findIndex((x) => x.p === state.cursor), cur = list[idx];
  const done = (scroll = true) => {
    ev.preventDefault(); document.body.classList.add("kbd"); render();
    if (scroll && state.cursor) document.querySelector(`.files [data-path="${CSS.escape(state.cursor)}"]`)?.scrollIntoView({ block: "nearest" });
  };
  const moveTo = (j, plain) => {
    if (!list.length) return;
    j = Math.max(0, Math.min(list.length - 1, j));
    const p = list[j].p;
    if (plain) { state.sel.clear(); state.sel.add(p); state.anchor = p; }
    else if (ev.shiftKey) { state.anchor ||= state.cursor || p; rangeSelect(state.anchor, p, mod); }
    else if (!mod) { state.sel.clear(); state.sel.add(p); state.anchor = p; }
    state.cursor = p; done();
  };
  const g = document.querySelector(".files .fgrid");
  const cols = g ? getComputedStyle(g).gridTemplateColumns.split(" ").length : 1;
  const step = { ArrowDown: cols, ArrowUp: -cols, PageDown: cols * 10, PageUp: -cols * 10 };
  if (g) Object.assign(step, { ArrowRight: 1, ArrowLeft: -1 });

  if (k === "ArrowUp" && ev.altKey) k2up();
  else if (mod && (k === "a" || k === "A")) { selectAll(); done(false); }
  else if (k === "Escape") { if (state.sel.size) { state.sel.clear(); done(false); } }
  else if (k in step && !ev.altKey) moveTo(idx < 0 ? (step[k] > 0 ? 0 : list.length - 1) : idx + step[k]);
  else if (k === "Home" || k === "End") moveTo(k === "Home" ? 0 : list.length - 1);
  else if (k === " " && t.type !== "checkbox" && (t.tagName !== "BUTTON" || t.classList.contains("gthumb"))) {
    if (!cur) return moveTo(0);
    state.sel.has(cur.p) ? state.sel.delete(cur.p) : state.sel.add(cur.p); state.anchor = cur.p; done();
  }
  else if (k === "Enter" && (t.tagName !== "BUTTON" || t.classList.contains("gthumb")) && !mod) { const it = cur || (state.sel.size === 1 && list.find((x) => state.sel.has(x.p))); if (it) { ev.preventDefault(); openItem(it); } }
  else if (k === "Backspace" && !mod) k2up();
  else if ((k === "Delete" || (k === "Backspace" && ev.metaKey)) && state.sel.size && shareRw() && !isGuest()) { ev.preventDefault(); deleteItems([...state.sel]); }
  else if (k === "F2" && shareRw() && !isGuest()) {
    const it = state.sel.size === 1 ? list.find((x) => state.sel.has(x.p)) : cur;
    if (it) { ev.preventDefault(); renameItem(it.p, it.e.name); }
  }
  else if (k === "/" && !mod) { ev.preventDefault(); $("#search")?.focus(); }
  else if (k === "?") { ev.preventDefault(); showShortcuts(); }
  else if (k.length === 1 && !mod && !ev.altKey && /\S/.test(k) && list.length) {
    const now = Date.now();
    typeAhead = { s: now - typeAhead.t < 800 ? typeAhead.s + k.toLowerCase() : k.toLowerCase(), t: now };
    const s = typeAhead.s, start = s.length === 1 ? idx + 1 : Math.max(idx, 0);
    for (let n = 0; n < list.length; n++) {
      const j = (start + n) % list.length;
      if (list[j].e.name.toLowerCase().startsWith(s)) { moveTo(j, true); return; }
    }
  }
  function k2up() {
    if (state.searchResults) return;
    const base = boxed() ? boxBase() : "";
    if (!state.path || state.path === base) return;
    ev.preventDefault();
    const parent = state.path.split("/").slice(0, -1).join("/"), from = state.path;
    go(join(state.share, parent));
    state.pendingCursor = from;   // highlight the folder we came out of
  }
});
function rowMenu(x, y, e, p) {
  const rw = state.shares.find((s) => s.id === state.share)?.access === "rw";
  popMenu(x, y, [
    !e.dir && { icon: "eye", label: "Open", fn: () => preview(p, e.name) },
    { icon: "download", label: e.dir ? "Download as ZIP" : "Download", fn: () => download(p) },
    !boxed() && { icon: "link", label: "Share link…", fn: () => shareLink(p, e) },
    !boxed() && e.dir && { icon: "key", label: "Guest key…", fn: () => createGuestKey(state.share, p) },
    canVersions() && { icon: "restore", label: "Previous versions…", fn: () => showVersions(p, e) },
    backupOrigin(p) && nasRw() && { icon: "restore", label: "Restore to NAS…", fn: () => restoreFromBackup(p, e) },
    rw && { icon: "edit", label: "Rename", fn: () => renameItem(p, e.name) },
    rw && { icon: "move", label: "Move to…", fn: () => moveItems([p]) },
    rw && { icon: "trash", label: "Delete", danger: true, fn: () => deleteItems([p]) },
  ].filter(Boolean));
}


// ------------------------------------------------------------ search snippets (words found inside documents)
function snippet(t) {
  const out = h("small", { class: "snip" });
  t.split("\x01").forEach((part, i) => {
    if (i === 0) return out.append(part);
    const [hit, rest = ""] = part.split("\x02");
    out.append(h("mark", {}, hit), rest);
  });
  return out;
}

// ------------------------------------------------------------ restore from the USB backup
const nasRw = () => state.shares.find((s) => s.id === "nas")?.access === "rw";
const canVersions = () => !boxed() && state.share === "nas" && nasRw() && state.shares.some((s) => s.id === "usb" && s.access !== "none");
function backupOrigin(p) {   // a path inside usb/nas-backup -> its place on the NAS
  if (state.share !== "usb") return null;
  const m = p.match(/^nas-backup\/(?:current|versions\/[^/]+)\/(.+)$/);
  return m ? m[1] : null;
}
async function restoreFromBackup(p, e) {
  const to = backupOrigin(p);
  const body = h("p", {}, `Copies it back to `, h("b", {}, "NAS › " + to), `. If something is already there, the restored copy gets “(restored)” in its name.`);
  if ((await modal({ title: `Restore “${e.name}”?`, body, confirm: "Restore",
    onOk: async () => { const r = await api("restore", { json: { path: p } }); toast("Restored to NAS › " + r.path); } })) == null) return;
}
async function showVersions(p, e) {
  const list = h("div", { class: "versions" }, h("div", { class: "muted" }, "Looking in the backup…"));
  const close = modal({ title: `Previous versions of “${e.name}”`, body: list, confirm: "Close", noCancel: true, wide: true });
  try {
    const d = await api(`versions?path=${encodeURIComponent(p)}`);
    if (!d.copies.length) { list.replaceChildren(h("div", { class: "muted" }, d.last_backup ? "The backup has no copy of this yet. It's picked up at the next backup." : "No backup has run yet.")); return close; }
    const usbUrl = (up) => `/api/file?share=usb&path=${encodeURIComponent(up)}`;
    const same = (c) => d.live && !c.dir && c.size === d.live.size && Math.abs(c.mtime - d.live.mtime) < 2;
    const restore = async (c, mode, btn) => {
      btn.disabled = true;
      try { const r = await api("restore", { json: { path: c.usb_path, mode } }); toast(mode === "replace" ? "Restored. The version you had is in the Trash." : "Restored as " + r.path.split("/").pop()); loadDir(); $(".modal-bg .acts .primary")?.click(); }
      catch (x) { toast(x.message); btn.disabled = false; }
    };
    list.replaceChildren(h("table", { class: "tbl" },
      h("tr", {}, h("th", {}, "Version"), h("th", {}, "Changed"), h("th", {}, "Size"), h("th")),
      d.copies.map((c) => h("tr", {},
        h("td", {}, c.stamp ? "Replaced in the backup of " + c.stamp.replace(/_(\d\d)(\d\d)\d\d$/, " $1:$2") : "Latest backup", same(c) ? h("span", { class: "pill mute", style: "margin-left:6px" }, "same as now") : null),
        h("td", { class: "muted", style: "white-space:nowrap" }, fmtDate(c.mtime)),
        h("td", { class: "muted", style: "white-space:nowrap" }, c.dir ? "folder" : fmtBytes(c.size)),
        h("td", { style: "white-space:nowrap;text-align:right" },
          !c.dir ? h("a", { class: "btn ghost sm", href: usbUrl(c.usb_path), download: "" }, icon("download")) : null,
          h("button", { class: "btn sm", disabled: same(c), title: d.live ? "Puts this version back; the current one goes to the Trash" : "Puts it back where it was",
            onclick: (ev) => restore(c, "replace", ev.currentTarget) }, d.live ? "Restore" : "Put back"),
          d.live ? h("button", { class: "btn ghost sm", title: "Keep both: adds “(restored)” to the name", onclick: (ev) => restore(c, "copy", ev.currentTarget) }, "Keep both") : null)))),
      h("p", { class: "small muted" }, `Older versions are kept for the number of days set in Dashboard → Backups.`));
  } catch (x) { list.replaceChildren(h("div", { class: "muted" }, x.message)); }
  return close;
}

// ------------------------------------------------------------ photos timeline
async function loadPhotos() {
  const share = state.share;
  try {
    const d = await api(`timeline?share=${share}` + (boxed() && boxBase() ? `&path=${encodeURIComponent(boxBase())}` : ""));
    const items = d.items.map((x) => ({ ...x, name: x.path.split("/").pop(), dir: false, mtime: x.taken }));
    state.photos = { share, items, indexing: d.indexing, last: d.last };
  } catch (e) { state.photos = { share, items: [], error: e.message }; }
  if (state.view === "photos") render();
  clearTimeout(loadPhotos._t);
  if (state.photos.indexing || !state.photos.last) loadPhotos._t = setTimeout(() => state.view === "photos" && loadPhotos(), 5000);
}
function photosView() {
  const d = state.photos;
  const share = state.shares.find((s) => s.id === state.share) || { name: state.share };
  const filter = state.photoKind || "all";
  const items = d ? d.items.filter((x) => filter === "all" || x.kind === filter) : [];
  const sel = state.photoSel ||= new Set(), selecting = !!state.photoSelecting;
  const months = [];
  for (const it of items) {
    const dt = new Date(it.taken * 1000), key = dt.getFullYear() * 100 + dt.getMonth();
    if (!months.length || months.at(-1).key !== key) months.push({ key, label: dt.toLocaleDateString([], { year: "numeric", month: "long" }), items: [] });
    months.at(-1).items.push(it);
  }
  const counts = d ? { image: d.items.filter((x) => x.kind === "image").length, video: d.items.filter((x) => x.kind === "video").length } : {};
  const toggle = (p) => { sel.has(p) ? sel.delete(p) : sel.add(p); render(); };
  const tile = (it) => {
    const fallback = h("span", { class: "ficon big " + (it.kind === "video" ? "vid" : "img") }, icon(it.kind === "video" ? "vid" : "img"));
    const on = sel.has(it.path);
    return h("button", { class: "ptile" + (on ? " sel" : ""), title: `${it.path}\n${new Date(it.taken * 1000).toLocaleString()}${it.exif ? "" : " (file date)"}`, "aria-pressed": selecting ? on : null,
      onclick: (ev) => { if (selecting || ev.shiftKey || ev.metaKey || ev.ctrlKey) { if (!selecting) state.photoSelecting = true; return toggle(it.path); }
        state.searchResults = null; preview(it.path, it.name, items, ev.currentTarget.querySelector("img")); },
      oncontextmenu: (ev) => { ev.preventDefault(); popMenu(ev.clientX, ev.clientY, [
        { icon: "folder", label: "Show in folder", fn: () => { state.pendingCursor = it.path; go(join(state.share, it.path.split("/").slice(0, -1).join("/"))); } },
        { icon: "download", label: "Download", fn: () => download(it.path) },
        { icon: "album", label: "Share…", fn: () => shareAlbum(state.share, [it.path], it.name) },
        { icon: "selall", label: "Select", fn: () => { state.photoSelecting = true; toggle(it.path); } }]); } },
      state.me.thumbs ? h("img", { src: thumbUrl(it.path), alt: "", loading: "lazy", decoding: "async", "data-thumb": it.path, onerror: (ev) => ev.target.replaceWith(fallback) }) : fallback,
      it.kind === "video" ? h("span", { class: "pbadge" }, icon("play")) : null,
      selecting ? h("span", { class: "pcheck" }, icon("check")) : null);
  };
  const n = sel.size;
  const titleFor = () => {
    const picked = items.filter((x) => sel.has(x.path)), ms = new Set(picked.map((x) => new Date(x.taken * 1000).toLocaleDateString([], { year: "numeric", month: "long" })));
    return ms.size === 1 ? [...ms][0] : `${picked.length} photos`;
  };
  const selbar = selecting ? h("div", { class: "selbar float" + (state.photoBarShown ? "" : " enter"), role: "toolbar", "aria-label": "Selection" },
    h("b", {}, n ? `${n} selected` : "Tap photos to select"),
    n ? h("button", { class: "btn primary", onclick: () => shareAlbum(state.share, [...sel], titleFor()) }, icon("album"), h("span", {}, "Share album")) : null,
    n ? h("button", { class: "btn", "aria-label": "Download", title: "Download", onclick: () => [...sel].forEach((p, i) => setTimeout(() => download(p), i * 400)) }, icon("download"), h("span", {}, "Download")) : null,
    h("button", { class: "btn ghost icon", "aria-label": "Done selecting", title: "Done", onclick: () => { state.photoSelecting = false; sel.clear(); render(); } }, icon("x"))) : null;
  state.photoBarShown = selecting;
  return h("div", {},
    h("div", { class: "head" }, h("div", {}, h("h2", {}, "Photos & videos"),
      h("div", { class: "small muted" }, !d ? "Loading…" : d.error ? d.error :
        `${counts.image} photo${counts.image === 1 ? "" : "s"} · ${counts.video} video${counts.video === 1 ? "" : "s"} on ${share.name}, by the date they were taken` + (d.indexing ? " · still looking through files…" : "")))),
    h("div", { class: "toolbar" },
      state.shares.length > 1 ? h("div", { class: "seg", role: "group" }, state.shares.filter((s) => s.mounted).map((s) => h("button", { class: s.id === state.share ? "on" : "", onclick: () => { sel.clear(); go("photos/" + s.id); } }, s.name))) : null,
      h("div", { style: "flex:1" }),
      h("div", { class: "seg", role: "group", "aria-label": "Show" }, [["all", "All"], ["image", "Photos"], ["video", "Videos"]].map(([k, l]) =>
        h("button", { class: filter === k ? "on" : "", onclick: () => { state.photoKind = k; render(); } }, l))),
      items.length && !boxed() ? h("button", { class: "btn" + (selecting ? " primary" : ""), onclick: () => { state.photoSelecting = !selecting; if (selecting) sel.clear(); render(); } }, icon("selall"), selecting ? "Done" : "Select") : null),
    selbar,
    !d ? h("div", { class: "card files" }, skel(18, "tiles")) 
      : !items.length ? h("div", { class: "card files" }, emptyState("img", d.indexing || !d.last ? "Looking for photos and videos…" : "No photos or videos here yet",
          d.indexing || !d.last ? "The Pi is reading the dates they were taken. This page updates by itself." : "Upload some from Files."))
      : [months.length > 2 ? photoScrubber(months) : null,
        months.map((m) => h("section", { class: "pmonth" + (selecting ? " selecting" : ""), "data-label": m.label, "data-y": String(Math.floor(m.key / 100)) }, h("h3", {}, h("span", {}, m.label), h("span", { class: "muted small" }, ` ${m.items.length}`),
          selecting ? h("button", { class: "btn ghost sm", onclick: () => { const all = m.items.every((x) => sel.has(x.path)); m.items.forEach((x) => all ? sel.delete(x.path) : sel.add(x.path)); render(); } },
            m.items.every((x) => sel.has(x.path)) ? "Unselect" : "Select all") : null),
          h("div", { class: "pgrid" }, m.items.map(tile))))]);
}
// Photos scrubber: a rail on the right with the years. Drag it (or tap a year) to fly through
// months; a bubble shows which month you're at. It also follows normal scrolling.
function photoScrubber(months) {
  const years = [...new Set(months.map((m) => Math.floor(m.key / 100)))];
  return h("div", { class: "pscrub", "aria-label": "Jump to a date", onpointerdown: scrubStart },
    h("div", { class: "ps-track" }, h("i", { class: "ps-thumb" })),
    years.map((y) => h("span", { class: "ps-year", "data-y": String(y) }, String(y))),
    h("div", { class: "ps-bubble" }));
}
function scrubLayout() {
  const main = $(".main"), rail = $(".pscrub");
  if (!main || !rail) return;
  const max = main.scrollHeight - main.clientHeight, top0 = main.getBoundingClientRect().top - main.scrollTop;
  rail.classList.toggle("off", max < main.clientHeight * 0.6);
  const placed = [];
  rail.querySelectorAll(".ps-year").forEach((el) => {
    const sec = document.querySelector(`.pmonth[data-y="${el.dataset.y}"]`);
    if (!sec) return;
    let f = Math.min(1, Math.max(0, (sec.getBoundingClientRect().top - top0) / (main.scrollHeight || 1)));
    if (placed.some((q) => Math.abs(q - f) < 0.045)) { el.style.visibility = "hidden"; return; }   // too close to the last label
    placed.push(f); el.style.visibility = ""; el.style.top = f * 100 + "%";
  });
  scrubSync();
}
function scrubSync(showBubble) {
  const main = $(".main"), rail = $(".pscrub");
  if (!main || !rail) return;
  const max = Math.max(1, main.scrollHeight - main.clientHeight), f = main.scrollTop / max;
  rail.style.setProperty("--f", f);
  // the month at the top of the view
  const secs = [...document.querySelectorAll(".pmonth")], y0 = main.getBoundingClientRect().top + 60;
  const cur = secs.filter((s) => s.getBoundingClientRect().top <= y0).at(-1) || secs[0];
  const b = $(".ps-bubble", rail);
  if (cur && b.textContent !== cur.dataset.label) b.textContent = cur.dataset.label;
  if (showBubble) { rail.classList.add("active"); clearTimeout(scrubSync._t); scrubSync._t = setTimeout(() => rail.classList.remove("active"), 900); }
}
function scrubStart(e) {
  const rail = e.currentTarget, main = $(".main");
  if (!main) return;
  e.preventDefault();
  try { rail.setPointerCapture(e.pointerId); } catch {}
  rail.classList.add("drag");
  const move = (ev) => {
    const r = rail.getBoundingClientRect(), f = Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height));
    main.style.scrollBehavior = "auto";
    main.scrollTop = f * (main.scrollHeight - main.clientHeight);
    scrubSync(true);
  };
  const up = () => { rail.classList.remove("drag"); main.style.scrollBehavior = ""; rail.removeEventListener("pointermove", move); rail.removeEventListener("pointerup", up); rail.removeEventListener("pointercancel", up); };
  rail.addEventListener("pointermove", move); rail.addEventListener("pointerup", up); rail.addEventListener("pointercancel", up);
  move(e);
}
addEventListener("scroll", (e) => { if (state.view === "photos" && e.target.classList?.contains("main")) scrubSync(true); }, true);
addEventListener("resize", () => state.view === "photos" && scrubLayout());
// share several photos/videos as one link: a gallery page with a viewer and "download all"
async function shareAlbum(share, paths, suggested) {
  const files = paths.filter((p) => { const e = entryFor(p); return !e || !e.dir; });
  if (!files.length) return toast("Folders can't go in an album; share a folder with Share link… instead");
  const title = h("input", { class: "input", value: suggested || "", placeholder: "Album name", maxlength: 80 });
  const days = h("select", { class: "input" }, [["1", "1 day"], ["7", "7 days"], ["30", "30 days"], ["90", "90 days"], ["0", "Never"]].map(([v, l]) => h("option", { value: v, selected: v === "30" }, l)));
  const pw = h("input", { class: "input", type: "text", autocomplete: "off", placeholder: "No password" });
  let made = null;
  const r = await modal({ title: files.length === 1 ? "Share as a link" : `Share ${files.length} items as an album`, confirm: "Create link",
    body: h("div", { class: "grid", style: "gap:10px" },
      h("p", { class: "small muted", style: "margin:0" }, "People with the link get a gallery page: they can flip through, play videos and download one or all of them. No account needed."),
      h("label", { class: "field" }, "Name", title), h("div", { class: "grid g2 tight" }, h("label", { class: "field" }, "Link expires after", days), h("label", { class: "field" }, "Password (optional)", pw)),
      paths.length > files.length ? h("div", { class: "small muted" }, `${paths.length - files.length} folder(s) left out.`) : null),
    onOk: async () => { made = await api("links", { json: { op: "album", share, paths: files, title: title.value, days: +days.value, password: pw.value } }); } });
  if (r == null || !made) return;
  state.photoSelecting = false; state.photoSel?.clear(); render();
  showLink(made.token);
}

// ------------------------------------------------------------ fly-in viewer: a picture grows out of its thumbnail and shrinks back into it
const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
function ghostFly(src, from, to, r0, r1, ms = 520) {
  const g = h("img", { class: "fly-ghost", src, alt: "" });
  Object.assign(g.style, { left: from.left + "px", top: from.top + "px", width: from.width + "px", height: from.height + "px", borderRadius: r0 + "px" });
  document.body.append(g);
  const a = g.animate([{ left: from.left + "px", top: from.top + "px", width: from.width + "px", height: from.height + "px", borderRadius: r0 + "px" },
    { left: to.left + "px", top: to.top + "px", width: to.width + "px", height: to.height + "px", borderRadius: r1 + "px" }],
    { duration: ms, easing: "cubic-bezier(.22,1,.36,1)", fill: "forwards" });
  return { el: g, done: a.finished.catch(() => {}) };
}
function fitRect(box, aspect, padX = 16, padB = 16) {   // where the viewer will put a picture of this shape
  const maxW = box.width - padX * 2, maxH = Math.min(box.height - padB, innerHeight - 90);
  const w = Math.min(maxW, maxH * aspect), hh = w / aspect;
  return { left: box.left + padX + (maxW - w) / 2, top: box.top + ((box.height - padB) - hh) / 2, width: w, height: hh };
}

// ------------------------------------------------------------ grid view
const THUMB_EXT = "jpg jpeg png gif webp bmp tif tiff".split(" ");
const thumbUrl = (p) => `/api/thumb?share=${state.share}&path=${encodeURIComponent(p)}`;
function fileGrid(list) {
  return h("div", { class: "fgrid" }, list.map((e, i) => {
    const p = join(state.path, e.name), k = e.dir ? "dir" : kind(e.name);
    const open = () => e.dir ? go(join(state.share, p)) : preview(p, e.name, null, $(`.gtile img[data-thumb="${CSS.escape(p)}"]`));
    const fallback = h("span", { class: "ficon big " + k }, icon(k === "dir" ? "folder" : k));
    const thumb = !e.dir && state.me.thumbs && (THUMB_EXT.includes(ext(e.name)) || k === "vid")
      ? h("img", { src: thumbUrl(p), alt: "", loading: "lazy", "data-thumb": p, onerror: (ev) => ev.target.replaceWith(fallback) }) : fallback;
    return h("div", { class: "gtile" + (state.sel.has(p) ? " sel" : "") + (state.cursor === p ? " cur" : ""), title: e.name, style: `--i:${Math.min(i, 14)}`, ...dragSource(p, e), ...(e.dir ? dropTarget(p) : {}),
      oncontextmenu: (ev) => { ev.preventDefault(); rowMenu(ev.clientX, ev.clientY, e, p); } },
      h("input", { type: "checkbox", "aria-label": "Select " + e.name, checked: state.sel.has(p), onchange: (ev) => { ev.target.checked ? state.sel.add(p) : state.sel.delete(p); render(); } }),
      h("button", { class: "gthumb", onclick: (ev) => twoClick(ev, p, open), "aria-label": "Open " + e.name }, thumb),
      h("div", { class: "gname" }, e.name),
      h("div", { class: "gmeta" }, e.dir ? fmtDate(e.mtime) : fmtBytes(e.size)));
  }));
}

// ------------------------------------------------------------ share links
async function shareLink(p, e) {
  const days = h("select", { class: "input" }, [["1", "1 day"], ["7", "7 days"], ["30", "30 days"], ["0", "Never"]].map(([v, l]) => h("option", { value: v, selected: v === "7" }, l)));
  const pw = h("input", { class: "input", type: "text", autocomplete: "off", placeholder: "No password" });
  let made = null;
  const r = await modal({ title: `Share “${e.name}”`, confirm: "Create link",
    body: h("div", { class: "grid", style: "gap:10px" },
      h("p", { class: "small muted", style: "margin:0" }, "Anyone with the link can download " + (e.dir ? "this folder as a ZIP" : "this file") + ", without an account."),
      h("label", { class: "field" }, "Link expires after", days), h("label", { class: "field" }, "Password (optional)", pw)),
    onOk: async () => { made = await api("links", { json: { op: "create", share: state.share, path: p, days: +days.value, password: pw.value } }); } });
  if (r == null || !made) return;
  showLink(made.token);
}
function linkUrl(tok) { return (state.me.public_url || location.origin) + "/s/" + tok; }
function showLink(tok) {
  const url = linkUrl(tok);
  const local = !state.me.public_url && /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|localhost|127\.|[^.]+$|.*\.local$)/.test(location.hostname);
  const inp = h("input", { class: "input mono", readonly: true, value: url, onfocus: (e) => e.target.select() });
  modal({ title: "Link ready", confirm: "Done", noCancel: true,
    body: h("div", { class: "grid", style: "gap:10px" },
      h("div", { style: "display:flex;gap:8px" }, inp, h("button", { class: "btn", onclick: () => copyText(url) }, icon("copy"), "Copy")),
      local ? h("div", { class: "notice" }, icon("alert"), h("div", {}, "This address only works on your home network. Turn on Tailscale Funnel to share links with people outside.")) : null,
      h("p", { class: "small muted", style: "margin:0" }, "Manage or revoke it under Shared links.")) });
}
const fileUrl = (p, inline) => `/api/file?share=${state.share}&path=${encodeURIComponent(p)}${inline ? "&inline=1" : ""}`;
function download(p) { const a = h("a", { href: fileUrl(p), download: "" }); document.body.append(a); a.click(); a.remove(); }
function downloadSel() { [...state.sel].forEach((p, i) => setTimeout(() => download(p), i * 400)); }

async function doSearch() {
  if (!state.q.trim()) { state.searchResults = null; return render(); }
  try { state.searchResults = await api(`search?share=${state.share}&path=${encodeURIComponent(state.path)}&q=${encodeURIComponent(state.q)}`); }
  catch (e) { toast(e.message); }
  render();
}
async function newFolder() {
  await modal({ title: "New folder", input: "", confirm: "Create", onOk: (name) => api("mkdir", { json: { share: state.share, path: state.path, name } }) }) != null && loadDir();
}
async function renameItem(p, name) {
  const r = await modal({ title: "Rename", input: name, confirm: "Rename", onOk: (v) => api("rename", { json: { share: state.share, path: p, new_name: v } }) });
  if (r != null) { state.sel.clear(); loadDir(); }
}
async function deleteItems(paths) {
  const names = paths.map((p) => p.split("/").pop());
  const perm = h("input", { type: "checkbox" });
  const r = await modal({ title: paths.length > 1 ? `Delete ${paths.length} items?` : `Delete “${names[0]}”?`, danger: true, confirm: "Delete",
    body: h("div", { class: "grid", style: "gap:12px" },
      h("p", { style: "margin:0" }, `They go to the Trash, where you can restore them for ${state.me.trash_days || 30} days.`),
      h("label", { class: "check" }, perm, "Delete permanently instead (can't be undone)")),
    onOk: () => api("delete", { json: { share: state.share, paths, permanent: perm.checked } }) });
  if (r != null) {
    state.sel.clear(); loadDir(); loadShares();
    const msg = `${perm.checked ? "Deleted" : "Moved to Trash:"} ${paths.length} item${paths.length > 1 ? "s" : ""}`;
    perm.checked ? toast(msg) : toastAction(msg, "Undo", async () => {
      const t = await api(`trash?share=${state.share}`);
      const ids = t.items.filter((i) => i.via === "web" && paths.includes(i.orig)).slice(0, paths.length).map((i) => i.id);
      await api("trash", { json: { share: state.share, op: "restore", ids } }); toast("Restored"); loadDir();
    });
  }
}
function toastAction(msg, label, fn) {
  document.querySelectorAll(".toast").forEach((t) => t.remove());
  const t = h("div", { class: "toast", role: "status" }, msg, h("button", { class: "toast-btn", onclick: () => { t.remove(); fn().catch((e) => toast(e.message)); } }, label));
  document.body.append(t); setTimeout(() => t.remove(), 7000);
}
async function moveItems(paths) {
  // folder picker: any folder on any drive this user can write to
  const from = state.share;
  let to = from, cur = state.path;
  const drives = state.shares.filter((s) => s.mounted && s.access === "rw");
  const driveBox = h("div");
  const listEl = h("div", { class: "list", style: "max-height:280px;overflow:auto" });
  const label = h("div", { class: "small muted" });
  const note = h("div", { class: "small muted" });
  const shareName = (id) => (state.shares.find((s) => s.id === id) || {}).name || id;
  const drawDrives = () => driveBox.replaceChildren(drives.length > 1 ? h("div", { class: "seg", role: "group", "aria-label": "Drive" }, drives.map((d) =>
    h("button", { class: to === d.id ? "on" : "", style: "display:inline-flex;gap:6px;align-items:center", "aria-pressed": to === d.id, onclick: () => { if (to === d.id) return; to = d.id; cur = to === from ? state.path : ""; drawDrives(); load(); syncIndicators(); } },
      icon(d.id === "usb" ? "usb" : d.id === "sd" ? "sdcard" : "drive"), d.name))) : null);
  const load = async () => {
    label.textContent = isLimited() ? `Move to: ${boxName()}${shownPath(cur) ? " › " + shownPath(cur) : ""}` : `Move to: ${shareName(to)} › /${cur}`;
    note.textContent = to !== from ? `Copied to ${shareName(to)}, then removed from ${shareName(from)} once the copy is complete. Big folders take a while; it runs in the background.`
      + (from === "nas" ? ` Only the NAS drive is in the nightly backup, so on ${shareName(to)} these won't be backed up.` : "") : "";
    listEl.replaceChildren(h("div", { class: "muted" }, "Loading…"));
    const d = await api(`list?share=${to}&path=${encodeURIComponent(cur)}`);
    const dirs = d.entries.filter((e) => e.dir && !(to === from && paths.includes(join(cur, e.name)))).sort((a, b) => a.name.localeCompare(b.name));
    listEl.replaceChildren(...[
      cur && !(boxed() && cur === boxBase()) ? h("div", { style: "cursor:pointer", onclick: () => { cur = cur.split("/").slice(0, -1).join("/"); load(); } }, icon("folder"), "..") : null,
      ...dirs.map((e) => h("div", { style: "cursor:pointer", onclick: () => { cur = join(cur, e.name); load(); } }, icon("folder"), h("span", { class: "grow" }, e.name))),
      !dirs.length ? h("div", { class: "muted" }, "No subfolders") : null].filter(Boolean));
  };
  drawDrives(); load();
  setTimeout(syncIndicators, 0);
  const r = await modal({ title: `Move ${paths.length} item${paths.length > 1 ? "s" : ""}`, confirm: "Move here", body: h("div", { class: "grid", style: "gap:8px" }, driveBox, label, listEl, note),
    onOk: async () => {
      if (to === from) return api("move", { json: { share: from, paths, dest: cur } });
      const res = await api("move", { json: { share: from, paths, dest: cur, to_share: to } });
      addTransfer(res.job);
    } });
  if (r != null) { state.sel.clear(); if (to === from) toast("Moved"); loadDir(); }
}

// ------------------------------------------------------------ moves between drives
// The Pi copies in the background; the page polls and shows progress with the uploads.
let transferTimer = 0;
function addTransfer(job) {
  state.transfers = [...(state.transfers || []).filter((t) => t.id !== job.id), job];
  render(); clearTimeout(transferTimer); transferTimer = setTimeout(pollTransfers, 800);
}
async function pollTransfers() {
  clearTimeout(transferTimer);
  if (!state.me || isGuest()) return;   // signed out: nothing to watch
  let list;
  try { list = (await api("transfers")).transfers; } catch { transferTimer = setTimeout(pollTransfers, 5000); return; }
  const before = new Map((state.transfers || []).map((t) => [t.id, t.status]));
  const hidden = state.transfersHidden ||= new Set();
  // show running ones, and finished ones this page saw running (until closed)
  state.transfers = list.filter((t) => !hidden.has(t.id) && (t.status === "queued" || t.status === "running" || before.has(t.id)));
  let refresh = false;
  for (const t of state.transfers) {
    const was = before.get(t.id);
    if (was && was !== t.status && (t.status === "done" || t.status === "error" || t.status === "cancelled")) {
      refresh = true;
      const where = (state.shares.find((s) => s.id === t.dst_share) || {}).name || t.dst_share;
      if (t.status === "done") toast(`Moved ${t.names.length === 1 ? "“" + t.names[0] + "”" : t.names.length + " items"} to ${where}` + (t.left ? `. ${t.left} file${t.left === 1 ? " that was" : "s that were"} added or changed meanwhile stayed in the original place.` : ""));
      else if (t.status === "error") toast(`Move to ${where} stopped: ${t.error}. ${t.moved.length ? `${t.moved.length} of ${t.names.length} moved; the` : "The"} rest ${t.names.length - t.moved.length === 1 ? "is" : "are"} still in the original place.`);
    }
  }
  if (refresh) { await loadShares(); if (state.view === "files") loadDir(); }
  updateUploads();
  if (list.some((t) => t.status === "queued" || t.status === "running")) transferTimer = setTimeout(pollTransfers, 1000);
}
function transferItems() {
  return (state.transfers || []).map((t) => {
    const shareName = (id) => (state.shares.find((s) => s.id === id) || {}).name || id;
    const pct = t.total ? t.done / t.total : t.status === "done" ? 1 : 0;
    const secs = t.started ? Date.now() / 1000 - t.started : 0, rate = secs > 2 ? t.done / secs : 0;
    const what = t.names.length === 1 ? t.names[0] : `${t.names.length} items`;
    const part = t.moved.length && t.names.length > 1 ? ` · ${t.moved.length} of ${t.names.length} moved, the rest left where they were` : "";
    const kept = t.left ? ` · ${t.left} file${t.left === 1 ? "" : "s"} added or changed during the move stayed in the original place` : "";
    const label = t.status === "queued" ? "Waiting" : t.status === "done" ? "Done" + kept : t.status === "cancelled" ? "Cancelled" + part : t.status === "error" ? t.error + part
      : `${Math.round(pct * 100)}% · ${fmtBytes(t.done)} of ${fmtBytes(t.total)}${rate > 0 ? " · " + fmtRate(rate) : ""}`;
    const active = t.status === "queued" || t.status === "running";
    return h("div", { class: "uitem" },
      h("div", { class: "r" }, h("span", { title: t.current ? "Copying " + t.current : what }, `${what} → ${shareName(t.dst_share)}`),
        h("span", { class: "muted", style: t.status === "error" ? "color:var(--crit)" : "" }, label),
        active ? h("button", { class: "btn ghost icon sm", "aria-label": "Cancel move", title: "Cancel (the originals stay where they are)",
          onclick: async () => { await api("transfers/cancel", { json: { id: t.id } }).catch((e) => toast(e.message)); pollTransfers(); } }, icon("x")) : null),
      t.status === "running" ? h("div", { class: "bar" }, h("i", { style: `width:${pct * 100}%` })) : null);
  });
}

const streamUrl = (p) => `/api/stream?share=${state.share}&path=${encodeURIComponent(p)}`;
function entryFor(p) {
  return (state.searchResults || []).find((x) => x.path === p) || (state.view === "photos" && state.photos?.items.find((x) => x.path === p)) || state.entries.find((x) => join(state.path, x.name) === p);
}
// Big phone videos play from the small copy the Pi made, unless "Original" is chosen.
const useCopy = (p) => entryFor(p)?.stream === "ready" && localGet("videoQuality") !== "original";
function previewContent(p, name) {
  const e = ext(name), k = kind(name), url = fileUrl(p, true);
  if (k === "img" && e !== "svg" && e !== "heic") return h("img", { src: url, alt: name });
  if (k === "vid") return h("video", { src: useCopy(p) ? streamUrl(p) : url, controls: true, autoplay: true, playsinline: true, preload: "metadata",
    poster: entryFor(p)?.stream === "ready" ? thumbUrl(p) : null });
  if (k === "aud") return h("audio", { src: url, controls: true, autoplay: true, preload: "metadata" });
  if (DOC_EXT.includes(e)) return docView(p, name);
  if (TEXT_EXT.includes(e)) { const c = h("pre", {}, "Loading…"); fetch(url, { headers: { Range: "bytes=0-524287" } }).then((r) => r.text()).then((t) => (c.textContent = t)); return c; }
  return null;
}
// PDF, Word, Excel, PowerPoint, HWP: the Pi turns pages into pictures (or HWP into HTML)
const DOC_EXT = "pdf doc docx odt rtf xls xlsx ods ppt pptx odp pps ppsx hwp hwpx".split(" ");
const docUrl = (ep, p, extra = "") => `/api/${ep}?share=${state.share}&path=${encodeURIComponent(p)}${extra}`;
function docView(p, name) {
  const e = ext(name);
  const box = h("div", { class: "docview" }, h("div", { class: "doc-msg" },
    h("div", { class: "doc-spin" }), e === "pdf" || e.startsWith("hwp") ? "Opening…" : "Converting on the Pi… the first time takes a few seconds"));
  api(`doc?share=${state.share}&path=${encodeURIComponent(p)}`).then((d) => {
    if (d.html != null) {
      const paper = h("div", { class: "paper" });
      paper.innerHTML = d.html;
      paper.querySelectorAll("img[data-bin]").forEach((im) => { im.src = docUrl("docbin", p, "&name=" + encodeURIComponent(im.dataset.bin)); im.loading = "lazy"; });
      box.replaceChildren(paper);
      return;
    }
    const w = Math.min(2400, Math.max(400, Math.round(Math.min(1000, innerWidth) * (devicePixelRatio || 1) / 200) * 200));
    box.replaceChildren(...d.pages.map(([pw, ph], i) => h("img", { class: "page", alt: `Page ${i + 1}`, loading: i < 2 ? "eager" : "lazy", draggable: "false",
      style: `aspect-ratio:${pw} / ${ph}`, src: docUrl("docpage", p, `&page=${i + 1}&w=${w}`) })),
      h("div", { class: "doc-end" }, `${d.pages.length} page${d.pages.length === 1 ? "" : "s"}`));
  }).catch((err) => box.replaceChildren(h("div", { class: "doc-msg" }, "Can't show this file here: " + err.message,
    h("button", { class: "btn", onclick: () => download(p) }, icon("download"), "Download"))));
  return box;
}
function preview(p, name, list, fromImg) {
  // gallery: step through the other previewable files in this folder (or search results)
  const items = (list || sorted(state.entries)).filter((x) => !x.dir).map((x) => ({ p: x.path ?? join(state.path, x.name), name: x.name }))
    .filter((x) => { const k = kind(x.name), e = ext(x.name); return k === "img" || k === "vid" || k === "aud" || DOC_EXT.includes(e) || TEXT_EXT.includes(e); });
  let i = items.findIndex((x) => x.p === p);
  if (!previewContent(p, name)) return download(p);
  if (i < 0) { items.unshift({ p, name }); i = 0; }
  const title = h("b", {}), counter = h("span", { class: "muted small" }), body = h("div", { class: "pb", onclick: (ev) => ev.target === body && close() });
  const qual = h("span", { class: "qual" });
  const setQual = (it) => {
    const st = kind(it.name) === "vid" ? entryFor(it.p)?.stream : null;
    if (st === "ready") {
      const orig = localGet("videoQuality") === "original";
      qual.replaceChildren(h("div", { class: "seg dark", role: "group", "aria-label": "Video quality" },
        h("button", { class: orig ? "" : "on", title: "Small copy made by the Pi: starts fast, plays smoothly", onclick: () => switchQ(null) }, "Smooth"),
        h("button", { class: orig ? "on" : "", title: "The original file, full resolution", onclick: () => switchQ("original") }, "Original")));
    } else if (st === "pending" || st === "working") qual.replaceChildren(h("span", { class: "small", style: "opacity:.7" }, st === "working" ? "Making a smooth copy…" : "Smooth copy coming soon"));
    else qual.replaceChildren();
  };
  const switchQ = (v) => {   // keep the playback position when switching
    const vid = $("video", body), t = vid ? vid.currentTime : 0, playing = vid && !vid.paused;
    localSet("videoQuality", v); show(i);
    const nv = $("video", body);
    if (nv && t) nv.addEventListener("loadedmetadata", () => { nv.currentTime = t; if (!playing) nv.pause(); }, { once: true });
  };
  const prev = h("button", { class: "btn icon nav-arrow l", "aria-label": "Previous", onclick: () => show(i - 1) }, icon("left"));
  const next = h("button", { class: "btn icon nav-arrow r", "aria-label": "Next", onclick: () => show(i + 1) }, icon("right"));
  const show = (j) => {
    if (j < 0 || j >= items.length) return;
    if (typeof dropGhost === "function" && j !== i) dropGhost();
    i = j; const it = items[i];
    title.textContent = it.name; counter.textContent = items.length > 1 ? `${i + 1} / ${items.length}` : "";
    body.replaceChildren(previewContent(it.p, it.name), ...(items.length > 1 ? [prev, next] : []));
    vz = { z: 1, x: 0, y: 0 };
    setQual(it);
    prev.disabled = i === 0; next.disabled = i === items.length - 1;
  };
  let ghost = null;
  const dropGhost = () => { if (ghost) { ghost.el.remove(); ghost = null; } };
  const close = () => {
    removeEventListener("keydown", keys);
    // shrink back into the thumbnail if it's on screen
    const it = items[i], real = $(".pb > img", body), tile = document.querySelector(`img[data-thumb="${CSS.escape(it.p)}"]`);
    dropGhost();
    if (real && real.naturalWidth && tile && !viewerZoomed() && !reduceMotion()) {
      const tr = (tile.closest(".ptile, .gthumb") || tile).getBoundingClientRect(), rr = real.getBoundingClientRect();
      if (tr.width && tr.bottom > 0 && tr.top < innerHeight) {
        real.style.visibility = "hidden";
        const g = ghostFly(real.currentSrc || real.src, rr, tr, 16, 14, 380);
        g.el.style.objectFit = "cover";
        pv.classList.add("flying");
        g.done.then(() => g.el.remove());
      }
    }
    leave(pv, 220);
  };
  const keys = (ev) => {
    if (ev.key === "Escape") close();
    else if (ev.key === "ArrowLeft" && ev.target.tagName !== "VIDEO") show(i - 1);
    else if (ev.key === "ArrowRight" && ev.target.tagName !== "VIDEO") show(i + 1);
  };
  addEventListener("keydown", keys);
  // swipe left/right: next/previous; swipe down: the picture follows the finger, the backdrop fades,
  // and letting go far enough closes the viewer (it flies back into its thumbnail)
  let tx = null, ty = 0, axis = null;
  const content = () => $(".pb > :is(img, video, audio, pre)", body);
  body.addEventListener("touchstart", (ev) => {
    const ok = ev.touches.length === 1 && !viewerZoomed() && !ev.target.closest(".docview, pre");
    tx = ok ? ev.touches[0].clientX : null; ty = ok ? ev.touches[0].clientY : 0; axis = null;
  }, { passive: true });
  body.addEventListener("touchmove", (ev) => {
    if (tx == null || ev.touches.length !== 1) return;
    const dx = ev.touches[0].clientX - tx, dy = ev.touches[0].clientY - ty;
    if (!axis && Math.hypot(dx, dy) > 10) axis = Math.abs(dy) > Math.abs(dx) && dy > 0 ? "y" : "x";
    if (axis !== "y") return;
    ev.preventDefault();
    const el = content(), d = Math.max(0, dy), p = Math.min(1, d / 400);
    if (el) { el.style.transition = "none"; el.style.transform = `translate(${dx * 0.4}px, ${d}px) scale(${1 - p * 0.25})`; }
    pv.style.setProperty("--drag", p); pv.classList.add("pulling");
  }, { passive: false });
  body.addEventListener("touchend", (ev) => {
    if (tx == null) return;
    const dx = ev.changedTouches[0].clientX - tx, dy = ev.changedTouches[0].clientY - ty, was = axis;
    tx = null; axis = null;
    if (was === "y") {
      const el = content();
      if (dy > 110) { pv.classList.remove("pulling"); return close(); }
      if (el) { el.style.transition = "transform .45s var(--spring, ease)"; el.style.transform = ""; }
      pv.classList.remove("pulling"); pv.style.removeProperty("--drag");
      return;
    }
    if (Math.abs(dx) > 60) show(i + (dx < 0 ? 1 : -1));
  });
  const pv = h("div", { class: "preview", role: "dialog", "aria-label": name },
    h("div", { class: "ph" }, title, counter, qual,
      h("button", { class: "btn", onclick: () => download(items[i].p) }, icon("download"), "Download"),
      h("button", { class: "btn icon", "aria-label": "Close", onclick: close }, icon("x"))), body);
  document.body.append(pv);
  show(i);
  // grow the picture out of the thumbnail that was tapped (its thumbnail has the same shape)
  const real = $(".pb > img", body);
  if (fromImg && real && fromImg.naturalWidth && !reduceMotion()) {
    const from = (fromImg.closest(".ptile, .gthumb") || fromImg).getBoundingClientRect(), to = fitRect(body.getBoundingClientRect(), fromImg.naturalWidth / fromImg.naturalHeight);
    real.classList.add("flip"); real.style.opacity = "0";
    ghost = ghostFly(fromImg.currentSrc || fromImg.src, from, to, 14, 16);
    const loaded = new Promise((ok) => { if (real.complete && real.naturalWidth) ok(); else { real.addEventListener("load", ok, { once: true }); real.addEventListener("error", ok, { once: true }); setTimeout(ok, 6000); } });
    Promise.all([ghost.done, loaded]).then(() => { if (!real.isConnected) return dropGhost(); real.style.transition = "opacity .2s"; real.style.opacity = "1"; setTimeout(dropGhost, 220); });
  }
}

// ------------------------------------------------------------ zoom
// The page itself never zooms (pinch, double-tap, ⌘/ctrl+scroll, trackpad pinch all blocked).
// Inside the viewer the same gestures zoom the picture or document instead:
// pinch / ctrl+scroll to zoom, double-tap or double-click to toggle, drag to pan a zoomed picture.
let vz = { z: 1, x: 0, y: 0 };
const vzTarget = () => $(".preview:not(.out) .pb > :is(img, .docview)");
const viewerZoomed = () => vz.z > 1.01;
function viewerZoom(z, cx, cy) {
  const el = vzTarget(); if (!el) return;
  z = Math.min(5, Math.max(1, z));
  if (!isFinite(cx) || !isFinite(cy)) { const b = el.getBoundingClientRect(); cx = b.left + b.width / 2; cy = b.top + b.height / 2; }
  if (el.tagName === "IMG") {
    if (z === 1) vz = { z: 1, x: 0, y: 0 };
    else {   // keep the point under the fingers still
      const r = el.getBoundingClientRect(), ox = r.left + r.width / 2, oy = r.top + r.height / 2, k = z / vz.z;
      vz.x = (vz.x + (cx - ox)) - (cx - ox) * k; vz.y = (vz.y + (cy - oy)) - (cy - oy) * k;
      vz.z = z; clampPan(el);
    }
    el.style.transform = vz.z > 1 ? `translate(${vz.x}px, ${vz.y}px) scale(${vz.z})` : "";
    el.classList.toggle("zoomed", vz.z > 1);
  } else {   // documents: scale the pages and let the viewer scroll around them
    const r = el.getBoundingClientRect(), fx = cx - r.left + el.scrollLeft, fy = cy - r.top + el.scrollTop, k = z / vz.z;
    vz.z = z;
    el.style.setProperty("--dz", z);
    el.classList.toggle("zoomed", z > 1);
    el.scrollLeft = fx * k - (cx - r.left); el.scrollTop = fy * k - (cy - r.top);
  }
}
function clampPan(el) {
  const w = el.offsetWidth * (vz.z - 1) / 2, hh = el.offsetHeight * (vz.z - 1) / 2;
  vz.x = Math.max(-w, Math.min(w, vz.x)); vz.y = Math.max(-hh, Math.min(hh, vz.y));
}
const inViewer = (t) => !!t?.closest?.(".preview .pb");
// Safari (touch pinch and trackpad pinch on iPad/Mac)
let gz = null;
document.addEventListener("gesturestart", (e) => { e.preventDefault(); gz = inViewer(e.target) ? { z0: vz.z } : null; });
document.addEventListener("gesturechange", (e) => { e.preventDefault(); if (gz) viewerZoom(gz.z0 * e.scale, e.clientX, e.clientY); });
document.addEventListener("gestureend", (e) => { e.preventDefault(); gz = null; });
// Chrome/Edge/Firefox: trackpad pinch and ctrl+scroll arrive as ctrl+wheel
addEventListener("wheel", (e) => {
  if (!e.ctrlKey) return;
  e.preventDefault();
  if (inViewer(e.target)) viewerZoom(vz.z * Math.exp(-Math.max(-25, Math.min(25, e.deltaY)) / 100), e.clientX, e.clientY);
}, { passive: false });
// other touch browsers: never let two fingers zoom the page
document.addEventListener("touchmove", (e) => { if (e.touches.length > 1 && !gz) e.preventDefault(); }, { passive: false });
// double-tap / double-click in the viewer toggles 2.5x at that point
let lastTap = 0;
document.addEventListener("pointerup", (e) => {
  if (!inViewer(e.target) || e.target.closest("button") || !e.target.closest("img, .docview")) return;
  const now = Date.now();
  if (now - lastTap < 300) { viewerZoom(viewerZoomed() ? 1 : 2.5, e.clientX, e.clientY); lastTap = 0; } else lastTap = now;
});
// drag a zoomed picture around
document.addEventListener("pointerdown", (e) => {
  const el = e.target.closest?.(".preview .pb > img.zoomed"); if (!el) return;
  e.preventDefault();
  const x0 = e.clientX - vz.x, y0 = e.clientY - vz.y;
  const mv = (m) => { if (m.pointerId !== e.pointerId || gz) return; vz.x = m.clientX - x0; vz.y = m.clientY - y0; clampPan(el); el.style.transform = `translate(${vz.x}px, ${vz.y}px) scale(${vz.z})`; };
  const up = (u) => { if (u.pointerId !== e.pointerId) return; removeEventListener("pointermove", mv); removeEventListener("pointerup", up); removeEventListener("pointercancel", up); };
  addEventListener("pointermove", mv); addEventListener("pointerup", up); addEventListener("pointercancel", up);
});

// ------------------------------------------------------------ drag to move / drag to select
// Pointer-event based (not HTML5 drag-and-drop) so it behaves the same with a mouse,
// an iPad trackpad, or touch. Drag an item (the whole selection if it's selected) onto
// a folder or a breadcrumb to move it there; on touch, press and hold first so normal
// scrolling still works. Dragging on empty space draws a box that selects items.
// Files dropped from the computer onto a folder upload into that folder.
let dragging = null, marquee = null;
const parentOf = (p) => p.split("/").slice(0, -1).join("/");
const shareRw = () => state.shares.find((s) => s.id === state.share)?.access === "rw";
const NO_DRAG = "input,button:not(.gthumb),a,select,textarea";
// once a drag is active, stop the page from scrolling under a finger
document.addEventListener("touchmove", (ev) => { if (dragging || marquee) ev.preventDefault(); }, { passive: false });
// a drag ends with a click on whatever is under the pointer; swallow it
let swallowClick = false;
document.addEventListener("click", (ev) => { if (swallowClick) { swallowClick = false; ev.stopPropagation(); ev.preventDefault(); } }, true);
// thumbnails would otherwise start the browser's own image drag and cancel ours
document.addEventListener("dragstart", (ev) => { if (ev.target.closest?.(".files")) ev.preventDefault(); });
const swallowNextClick = () => { swallowClick = true; setTimeout(() => (swallowClick = false), 400); };

function dragSource(p, e) {
  return { "data-path": p, onpointerdown: (ev) => {
    if (ev.button !== 0 || ev.target.closest(NO_DRAG) || !shareRw()) return;
    const touch = ev.pointerType === "touch", x0 = ev.clientX, y0 = ev.clientY;
    let started = false, timer = null;
    const moveTo = (cx, cy) => {
      // pointer sits on the label's icon; with a finger, the label floats just above it so it stays visible
      dragging.ghost.style.transform = touch ? `translate(${cx - 22}px, ${cy - 64}px)` : `translate(${cx - 20}px, ${cy - 18}px)`;
      const t = document.elementFromPoint(cx, cy)?.closest("[data-drop]");
      document.querySelectorAll(".dropon").forEach((n) => n !== t && n.classList.remove("dropon"));
      if (t) t.classList.toggle("dropon", t.hasAttribute("data-drop-share") || canMoveTo(t.getAttribute("data-drop")));
      autoScroll(cy);
    };
    let hidden = false;
    const begin = (cx, cy) => {
      if (PHONE && touch) {   // the hold selects it; the drag label only shows once the finger moves
        state.selecting = true; state.sel.add(p); render();
        hidden = true;
      }
      started = true;
      dragging = state.sel.has(p) ? [...state.sel] : [p];
      dragging.forEach((x) => document.querySelectorAll(`[data-path="${CSS.escape(x)}"]`).forEach((n) => n.classList.add("dragging")));
      dragging.ghost = h("div", { class: "drag-ghost" }, icon(e.dir ? "folder" : kind(e.name)), dragging.length > 1 ? `${dragging.length} items` : e.name);
      if (hidden) dragging.ghost.style.opacity = "0";
      document.body.append(dragging.ghost);
      if (touch && navigator.vibrate) navigator.vibrate(15);
      moveTo(cx, cy);
    };
    const onMove = (m) => {
      if (m.pointerId !== ev.pointerId) return;
      if (started) {
        m.preventDefault();
        if (hidden && Math.hypot(m.clientX - x0, m.clientY - y0) > 10) { hidden = false; dragging.ghost.style.opacity = ""; }
        return hidden ? undefined : moveTo(m.clientX, m.clientY);
      }
      const far = Math.hypot(m.clientX - x0, m.clientY - y0) > (touch ? 10 : 6);
      if (touch) { if (far) cleanup(); return; }   // moved before the hold finished: it's a scroll
      if (far) begin(m.clientX, m.clientY);
    };
    const onUp = (u) => {
      if (u.pointerId !== ev.pointerId) return;
      const target = started && u.type === "pointerup" ? document.querySelector(".dropon") : null, paths = dragging;
      if (started) swallowNextClick();
      cleanup();
      if (target && paths) target.hasAttribute("data-drop-share") ? moveToDrive(paths, target.getAttribute("data-drop-share")) : moveInto(paths, target.getAttribute("data-drop"));
    };
    const cleanup = () => {
      clearTimeout(timer); stopScroll();
      removeEventListener("pointermove", onMove); removeEventListener("pointerup", onUp); removeEventListener("pointercancel", onUp);
      dragging?.ghost?.remove(); dragging = null;
      document.querySelectorAll(".dragging,.dropon").forEach((n) => n.classList.remove("dragging", "dropon"));
    };
    if (touch) timer = setTimeout(() => begin(x0, y0), 380);
    addEventListener("pointermove", onMove, { passive: false }); addEventListener("pointerup", onUp); addEventListener("pointercancel", onUp);
  } };
}
function canMoveTo(dest) {
  return dest != null && dragging && dragging.every((p) => p !== dest && !dest.startsWith(p + "/")) && dragging.some((p) => parentOf(p) !== dest);
}
// scroll the file area while dragging near its top/bottom edge
let scrollRaf = 0, scrollV = 0;
function autoScroll(cy) {
  const m = $(".main"); if (!m) return;
  const r = m.getBoundingClientRect(), edge = 60;
  scrollV = cy < r.top + edge ? -Math.ceil((r.top + edge - cy) / 4) : cy > r.bottom - edge ? Math.ceil((cy - r.bottom + edge) / 4) : 0;
  if (scrollV && !scrollRaf) { const step = () => { m.scrollBy({ top: scrollV, behavior: "instant" }); scrollRaf = scrollV ? requestAnimationFrame(step) : 0; }; scrollRaf = requestAnimationFrame(step); }
}
function stopScroll() { scrollV = 0; cancelAnimationFrame(scrollRaf); scrollRaf = 0; }

// dropped on another drive in the sidebar: goes to the top of that drive
async function moveToDrive(paths, to) {
  const name = (state.shares.find((s) => s.id === to) || {}).name || to;
  const what = paths.length === 1 ? `“${paths[0].split("/").pop()}”` : `${paths.length} items`;
  const r = await modal({ title: `Move ${what} to ${name}?`, confirm: "Move",
    body: `They're copied to the top folder of ${name}, then removed from here once the copy is complete.` + (state.share === "nas" ? ` Only the NAS drive is in the nightly backup, so on ${name} they won't be backed up.` : ""),
    onOk: async () => addTransfer((await api("move", { json: { share: state.share, paths, dest: "", to_share: to } })).job) });
  if (r != null) { state.sel.clear(); render(); }
}
async function moveInto(paths, dest) {
  paths = paths.filter((p) => parentOf(p) !== dest);
  try { await api("move", { json: { share: state.share, paths, dest } }); }
  catch (err) { toast(err.message); loadDir(); return; }
  state.sel.clear(); loadDir();
  const n = paths.length, where = dest ? dest.split("/").pop() : (state.shares.find((s) => s.id === state.share) || {}).name;
  toastAction(`Moved ${n === 1 ? "“" + paths[0].split("/").pop() + "”" : n + " items"} to ${where}`, "Undo", async () => {
    const back = {};
    for (const p of paths) (back[parentOf(p)] ||= []).push(join(dest, p.split("/").pop()));
    for (const [to, ps] of Object.entries(back)) await api("move", { json: { share: state.share, paths: ps, dest: to } });
    toast("Moved back"); loadDir();
  });
}
// folders and breadcrumbs: targets for the pointer drag above, and for files dragged in from the computer
function dropTarget(dest) {
  const ok = (ev) => shareRw() && ev.dataTransfer?.types?.includes("Files");
  return { "data-drop": dest,
    ondragover: (ev) => { if (!ok(ev)) return; ev.preventDefault(); ev.dataTransfer.dropEffect = "copy"; ev.currentTarget.classList.add("dropon"); },
    ondragleave: (ev) => { if (!ev.currentTarget.contains(ev.relatedTarget)) ev.currentTarget.classList.remove("dropon"); },
    ondrop: async (ev) => {
      ev.currentTarget.classList.remove("dropon");
      if (!ok(ev)) return;
      ev.preventDefault(); ev.stopPropagation(); dragDepth = 0; dropEl.classList.remove("on");
      queueUploads(await droppedFiles(ev), dest);
    } };
}

// box selection: press on empty space in the file list and drag (mouse / trackpad / pen).
// Shift / ⌘ / Ctrl adds to the current selection; a plain click on empty space clears it.
function marqueeStart(ev) {
  if (ev.button !== 0 || ev.pointerType === "touch" || ev.target.closest("[data-path],.hd," + NO_DRAG)) return;
  const card = ev.currentTarget, x0 = ev.clientX, y0 = ev.clientY, add = ev.shiftKey || ev.metaKey || ev.ctrlKey;
  const base = add ? new Set(state.sel) : new Set();
  const m = $(".main"), sy0 = m ? m.scrollTop : 0;
  let box = null, x = x0, y = y0;
  ev.preventDefault();   // no text selection
  const update = () => {
    const dy = (m ? m.scrollTop : 0) - sy0, top = Math.min(y0 - dy, y), bot = Math.max(y0 - dy, y), l = Math.min(x0, x), r = Math.max(x0, x);
    Object.assign(box.style, { left: l + "px", top: top + "px", width: r - l + "px", height: bot - top + "px" });
    const sel = new Set(base);
    card.querySelectorAll("[data-path]").forEach((n) => {
      const b = n.getBoundingClientRect();
      if (b.left < r && b.right > l && b.top < bot && b.bottom > top) sel.add(n.dataset.path);
      const on = sel.has(n.dataset.path);
      n.classList.toggle("sel", on); const cb = n.querySelector("input[type=checkbox]"); if (cb) cb.checked = on;
    });
    card.classList.toggle("selecting", sel.size > 0);
    marquee = sel;
  };
  const onMove = (e) => {
    if (e.pointerId !== ev.pointerId) return;
    x = e.clientX; y = e.clientY;
    if (!box) { if (Math.hypot(x - x0, y - y0) < 5) return; box = h("div", { class: "marquee" }); document.body.append(box); }
    update(); autoScroll(y);
  };
  const onScroll = () => box && update();
  const onUp = (e) => {
    if (e.pointerId !== ev.pointerId) return;
    removeEventListener("pointermove", onMove); removeEventListener("pointerup", onUp); removeEventListener("pointercancel", onUp); m?.removeEventListener("scroll", onScroll);
    stopScroll(); box?.remove();
    if (box) { state.sel = marquee; swallowNextClick(); }
    else if (!add) state.sel.clear();
    marquee = null; render();
  };
  addEventListener("pointermove", onMove); addEventListener("pointerup", onUp); addEventListener("pointercancel", onUp); m?.addEventListener("scroll", onScroll);
}

// ------------------------------------------------------------ uploads
const dropEl = h("div", { class: "drop" }, h("div", {}, "Drop to upload"));
document.body.append(dropEl);
let dragDepth = 0;
addEventListener("dragenter", (e) => { if (canDrop(e)) { dragDepth++; dropEl.classList.add("on"); } });
addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; dropEl.classList.remove("on"); } });
addEventListener("dragover", (e) => { if (canDrop(e)) e.preventDefault(); });
addEventListener("drop", async (e) => {
  if (!canDrop(e)) return;
  e.preventDefault(); dragDepth = 0; dropEl.classList.remove("on");
  queueUploads(await droppedFiles(e));
});
async function droppedFiles(e) {
  const items = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
  const out = [];
  const walk = async (entry, prefix) => {
    if (entry.isFile) await new Promise((res) => entry.file((f) => { out.push({ file: f, rel: prefix + f.name }); res(); }, res));
    else if (entry.isDirectory) {
      const reader = entry.createReader();
      let batch;
      do { batch = await new Promise((res) => reader.readEntries(res, () => res([]))); for (const c of batch) await walk(c, prefix + entry.name + "/"); } while (batch.length);
    }
  };
  if (items.length) { for (const it of items) await walk(it, ""); } else out.push(...[...e.dataTransfer.files].map((f) => ({ file: f, rel: f.name })));
  return out;
}
function canDrop(e) { return state.me && state.view === "files" && state.shares.find((s) => s.id === state.share)?.access === "rw" && e.dataTransfer?.types?.includes("Files"); }

async function queueUploads(items, dest) {
  if (!items.length) return;
  const share = state.share, path = dest ?? state.path;
  const existing = new Set((path === state.path ? state.entries : (await api(`list?share=${share}&path=${encodeURIComponent(path)}`)).entries).map((e) => e.name));
  const clashes = items.filter((i) => existing.has(i.rel.split("/")[0]) && !i.rel.includes("/"));
  let overwrite = false;
  if (clashes.length) {
    const r = await modal({ title: "Replace existing files?", confirm: "Replace",
      body: `${clashes.length} file${clashes.length > 1 ? "s" : ""} already exist${clashes.length > 1 ? "" : "s"} here (${clashes.slice(0, 3).map((c) => c.rel).join(", ")}${clashes.length > 3 ? "…" : ""}). Cancel skips them.` });
    overwrite = r != null;
    if (!overwrite) items = items.filter((i) => !clashes.includes(i));
  }
  for (const it of items) state.uploads.push({ ...it, share, path, overwrite, loaded: 0, status: "queued" });
  render(); pumpUploads();
}
// Resumable: files go up in 8 MB chunks; after a dropped connection (or re-picking the
// same file later) the upload continues from the last chunk the Pi has.
const CHUNK_SIZE = 8 * 1024 * 1024;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function cyrb53(str, seed = 0) {
  let h1 = 0xdeadbeef ^ seed, h2 = 0x41c6ce57 ^ seed;
  for (let i = 0; i < str.length; i++) { const ch = str.charCodeAt(i); h1 = Math.imul(h1 ^ ch, 2654435761); h2 = Math.imul(h2 ^ ch, 1597334677); }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return 4294967296 * (2097151 & h2) + (h1 >>> 0);
}
const uploadKey = (u) => { const k = `${u.share}|${u.path}|${u.rel}|${u.file.size}|${u.file.lastModified}`; return cyrb53(k, 1).toString(36) + cyrb53(k, 2).toString(36); };
let active = 0;
function pumpUploads() {
  while (active < 2) {
    const u = state.uploads.find((x) => x.status === "queued");
    if (!u) break;
    active++; u.status = "uploading";
    runUpload(u).catch((e) => { u.status = "error"; u.err = e.message; }).finally(() => {
      active--; u.xhr = null; updateUploads(); pumpUploads();
      if (!state.uploads.some((x) => x.status === "queued" || x.status === "uploading")) loadShares().then(() => state.view === "files" ? loadDir() : render());
    });
  }
}
async function runUpload(u) {
  u.key ||= uploadKey(u);
  const q = `share=${u.share}&path=${encodeURIComponent(u.path)}&name=${encodeURIComponent(u.rel)}&key=${u.key}`;
  const st = await api(`upload/status?${q}`);
  if (st.exists && !st.offset && !u.overwrite) throw new Error("Already exists");
  u.loaded = st.offset;
  if (st.offset > 0) u.resumed = true;
  let tries = 0;
  u.t0 = performance.now(); u.b0 = u.loaded;
  do {
    if (u.status !== "uploading") return;
    const end = Math.min(u.loaded + CHUNK_SIZE, u.file.size);
    try {
      const r = await sendChunk(u, q, u.loaded, end);
      u.loaded = r.offset; tries = 0; u.note = null;
      if (r.done) break;
    } catch (e) {
      if (u.status !== "uploading") return; // paused
      if (e.status === 409 && e.data && e.data.offset != null) { u.loaded = e.data.offset; continue; }
      if (e.status && e.status < 500 && e.status !== 408 && e.status !== 429) throw e;
      if (++tries > 8) { u.status = "error"; u.err = "Connection lost"; return; }
      u.note = `Connection lost, retrying (${tries})…`; updateUploads();
      await sleep(Math.min(30000, 1000 * 2 ** tries));
      if (u.status !== "uploading") return;
      try { u.loaded = (await api(`upload/status?${q}`)).offset; } catch {}
    }
  } while (u.loaded < u.file.size);
  u.status = "done";
}
function sendChunk(u, q, start, end) {
  return new Promise((res, rej) => {
    const xhr = new XMLHttpRequest(); u.xhr = xhr;
    xhr.open("POST", `/api/upload/chunk?${q}&offset=${start}&size=${u.file.size}&mtime=${u.file.lastModified || ""}${u.overwrite ? "&overwrite=1" : ""}`);
    xhr.setRequestHeader("X-Requested-With", "nas-web");
    let last = 0;
    xhr.upload.onprogress = (e) => { u.loaded = start + e.loaded; const now = performance.now(); if (now - last > 250) { last = now; updateUploads(); } };
    xhr.onload = () => {
      let d = null; try { d = JSON.parse(xhr.responseText); } catch {}
      if (xhr.status === 200) res(d);
      else rej(Object.assign(new Error((d && d.error) || xhr.statusText || "Upload failed"), { status: xhr.status, data: d }));
    };
    xhr.onerror = () => rej(Object.assign(new Error("Connection lost"), { status: 0 }));
    xhr.onabort = () => rej(Object.assign(new Error("Paused"), { status: 0 }));
    xhr.send(u.file.slice(start, end));
  });
}
function pauseUpload(u) { u.status = "paused"; u.note = null; u.xhr?.abort(); updateUploads(); }
function resumeUpload(u) { u.status = "queued"; u.err = null; updateUploads(); pumpUploads(); }
addEventListener("beforeunload", (e) => { if (state.uploads.some((u) => u.status === "uploading" || u.status === "queued")) { e.preventDefault(); e.returnValue = ""; } });
function uploadsPanel() {
  if (!state.uploads.length && !(state.transfers || []).length) return null;
  return h("div", { class: "card uploads", id: "uploads" }, uploadsInner());
}
function uploadsInner() {
  const tr = state.transfers || [];
  const trBusy = tr.some((t) => t.status === "queued" || t.status === "running");
  const trPart = tr.length ? [h("div", { class: "uh" }, h("span", {}, trBusy ? "Moving between drives" : "Moves finished"),
      !trBusy ? h("button", { class: "btn ghost icon", "aria-label": "Close", onclick: () => { tr.forEach((t) => (state.transfersHidden ||= new Set()).add(t.id)); state.transfers = []; render(); } }, icon("x")) : null),
    h("div", { class: "ul" }, transferItems())] : [];
  if (!state.uploads.length) return trPart;
  return [...trPart, ...uploadsInnerUploads()];
}
function uploadsInnerUploads() {
  const done = state.uploads.filter((u) => u.status === "done").length;
  const busy = state.uploads.some((u) => u.status === "queued" || u.status === "uploading");
  const stuck = state.uploads.filter((u) => u.status === "paused" || u.status === "error");
  return [h("div", { class: "uh" }, h("span", {}, busy ? `Uploading ${done} of ${state.uploads.length}` : `${done} of ${state.uploads.length} uploaded`),
    stuck.length && !busy ? h("button", { class: "btn ghost", onclick: () => stuck.forEach(resumeUpload) }, icon("refresh"), "Retry all") : null,
    !busy ? h("button", { class: "btn ghost icon", "aria-label": "Close", onclick: () => { state.uploads = []; render(); } }, icon("x")) : null),
    h("div", { class: "ul" }, state.uploads.slice(-50).map((u) => {
      const pct = u.file.size ? u.loaded / u.file.size : 1;
      const secs = u.t0 ? (performance.now() - u.t0) / 1000 : 0, rate = secs > 1 ? (u.loaded - u.b0) / secs : 0;
      const label = u.status === "done" ? "Done" : u.status === "error" ? u.err : u.status === "queued" ? "Waiting" : u.status === "paused" ? `Paused · ${Math.round(pct * 100)}%`
        : u.note || `${Math.round(pct * 100)}%${rate > 0 ? " · " + fmtRate(rate) : ""}${u.resumed ? " · resumed" : ""}`;
      const btn = u.status === "uploading" || u.status === "queued" ? h("button", { class: "btn ghost icon sm", "aria-label": "Pause", title: "Pause", onclick: () => pauseUpload(u) }, icon("pause"))
        : u.status === "paused" || u.status === "error" ? h("button", { class: "btn ghost icon sm", "aria-label": "Resume", title: "Resume", onclick: () => resumeUpload(u) }, icon(u.status === "error" ? "refresh" : "play")) : null;
      return h("div", { class: "uitem" }, h("div", { class: "r" }, h("span", {}, u.rel),
        h("span", { class: "muted", style: u.status === "error" ? "color:var(--crit)" : "" }, label), btn),
        u.status === "uploading" || u.status === "paused" ? h("div", { class: "bar" }, h("i", { style: `width:${pct * 100}%` })) : null);
    }))];
}
function updateUploads() { const el = $("#uploads"); if (el) el.replaceChildren(...uploadsInner()); else render(); }

// ------------------------------------------------------------ trash
async function loadTrash() {
  try { state.trash = await api(`trash?share=${state.share}`); } catch (e) { state.trash = { error: e.message, items: [] }; }
  state.sel.clear(); if (state.view === "trash") render();
}
function trashView() {
  const t = state.trash, share = state.shares.find((s) => s.id === state.share) || { name: state.share };
  const tabs = isLimited() ? null : h("div", { class: "tabs" }, state.shares.map((s) => h("button", { class: s.id === state.share ? "on" : "", onclick: () => go("trash/" + s.id) }, s.name)));
  const act = async (op, ids, okMsg) => {
    try { const r = await api("trash", { json: { share: state.share, op, ids } }); toast(okMsg(r)); loadTrash(); loadShares(); } catch (e) { toast(e.message); }
  };
  const ids = [...state.sel];
  let body;
  if (!t) body = h("div", { class: "muted", style: "padding:20px" }, "Loading…");
  else if (t.error) body = emptyState("alert", "Couldn't open the trash", t.error);
  else if (!t.items.length) body = emptyState("trash", "Trash is empty", `Deleted files stay here for ${t.days} days, then they're removed for good.`);
  else body = h("div", { class: "scroll" }, h("table", { class: "tbl trash-tbl" },
    h("tr", {}, h("th", { style: "width:28px" }, h("input", { type: "checkbox", "aria-label": "Select all", checked: ids.length === t.items.length,
      onchange: (e) => { t.items.forEach((i) => e.target.checked ? state.sel.add(i.id) : state.sel.delete(i.id)); render(); } })),
      h("th", {}, "Name"), h("th", { class: "hide-sm" }, "Was in"), h("th", {}, "Deleted"), h("th", { class: "num hide-sm" }, "Size"), h("th", {})),
    t.items.map((i) => {
      const left = Math.max(0, Math.ceil(t.days - (Date.now() / 1000 - i.t) / 86400));
      return h("tr", { class: state.sel.has(i.id) ? "sel" : "" },
        h("td", {}, h("input", { type: "checkbox", "aria-label": "Select " + i.name, checked: state.sel.has(i.id), onchange: (e) => { e.target.checked ? state.sel.add(i.id) : state.sel.delete(i.id); render(); } })),
        h("td", {}, h("div", { class: "nmcell" }, h("span", { class: "ficon " + (i.dir ? "dir" : kind(i.name)) }, icon(i.dir ? "folder" : kind(i.name))), h("b", {}, i.name))),
        h("td", { class: "muted hide-sm", style: "word-break:break-all" }, "/" + (shownPath(i.orig).includes("/") ? shownPath(i.orig).slice(0, shownPath(i.orig).lastIndexOf("/")) : "")),
        h("td", { style: "white-space:nowrap" }, fmtAgo(i.t), h("div", { class: "small muted" }, `${i.user ? "by " + i.user : "over Samba"} · ${left} day${left === 1 ? "" : "s"} left`),
          h("div", { class: "small muted show-sm" }, "/" + shownPath(i.orig) + (i.size != null ? " · " + fmtBytes(i.size) : ""))),
        h("td", { class: "num hide-sm" }, i.size != null ? fmtBytes(i.size) : "—"),
        h("td", { style: "text-align:right;white-space:nowrap" }, t.can_write ? [
          h("button", { class: "btn ghost", title: "Restore", onclick: () => act("restore", [i.id], (r) => `Restored to /${shownPath(r.restored[0])}`) }, icon("restore"), h("span", { class: "hide-sm" }, "Restore")),
          h("button", { class: "btn ghost danger icon", "aria-label": "Delete forever", title: "Delete forever", onclick: async () => {
            if ((await modal({ title: `Delete “${i.name}” forever?`, body: "This can't be undone.", confirm: "Delete forever", danger: true })) != null) act("delete", [i.id], () => "Deleted forever");
          } }, icon("x"))] : null));
    })));
  return h("div", {},
    h("div", { class: "head" }, h("div", {}, h("h2", {}, "Trash"), h("div", { class: "small muted" }, t && !t.error ? `${t.items.length} item${t.items.length === 1 ? "" : "s"} · ${fmtBytes(t.size)} · kept ${t.days} days` : share.name))),
    state.shares.length > 1 ? tabs : null,
    t && t.items?.length && t.can_write ? h("div", { class: ids.length ? "selbar" : "toolbar" },
      ids.length ? [h("b", {}, `${ids.length} selected`),
        h("button", { class: "btn", onclick: () => act("restore", ids, (r) => `Restored ${r.restored.length} item${r.restored.length === 1 ? "" : "s"}`) }, icon("restore"), "Restore"),
        h("button", { class: "btn danger", onclick: async () => { if ((await modal({ title: `Delete ${ids.length} items forever?`, body: "This can't be undone.", confirm: "Delete forever", danger: true })) != null) act("delete", ids, () => "Deleted forever"); } }, icon("x"), "Delete forever")]
      : [h("div", { style: "flex:1" }), h("button", { class: "btn danger", onclick: async () => {
          if ((await modal({ title: "Empty the trash?", body: `Everything in the ${isLimited() ? boxName() : share.name} trash (${fmtBytes(t.size)}) is deleted for good.`, confirm: "Empty trash", danger: true })) != null) act("empty", [], () => "Trash emptied");
        } }, icon("trash"), "Empty trash")]) : null,
    h("div", { class: "card files" }, body));
}

// ------------------------------------------------------------ shared links
async function loadLinks() {
  const [l, d] = await Promise.all([api("links").catch((e) => ({ error: e.message, links: [] })), api("drops").catch((e) => ({ error: e.message, drops: [] }))]);
  state.links = l; state.drops = d;
  if (state.view === "links") render();
}
function linksView() {
  const d = state.links;
  let body;
  if (!d) body = skel(4);
  else if (d.error) body = emptyState("alert", "Couldn't load links", d.error);
  else if (!d.links.length) body = emptyState("link", "No shared links yet", "Open a file's ⋯ menu and choose Share link…, or select photos in Photos and share them as an album.");
  else body = h("div", { class: "scroll" }, h("table", { class: "tbl" },
    h("tr", {}, h("th", {}, "Shared item"), state.me.role === "admin" ? h("th", { class: "hide-sm" }, "By") : null, h("th", { class: "hide-sm" }, "Expires"), h("th", { class: "num hide-sm" }, "Downloads"), h("th", {})),
    d.links.map((l) => h("tr", { class: l.expired || !l.exists ? "dim" : "" },
      h("td", {}, h("div", { class: "nmcell" }, h("span", { class: "ficon " + (l.album ? "img" : l.dir ? "dir" : kind(l.path)) }, icon(l.album ? "album" : l.dir ? "folder" : kind(l.path))),
        h("div", {}, h("b", {}, l.album ? l.title : l.path.split("/").pop()), h("div", { class: "small muted" },
          l.album ? `Album · ${l.album} item${l.album === 1 ? "" : "s"} on ${(state.shares.find((s) => s.id === l.share) || {}).name || l.share}` : `${(state.shares.find((s) => s.id === l.share) || {}).name || l.share} › /${l.path}`,
          l.password ? [" · ", icon("lock", "i xs"), " password"] : null, !l.exists ? (l.album ? " · drive unplugged" : " · file is gone") : null)))),
      
      state.me.role === "admin" ? h("td", { class: "hide-sm" }, l.user) : null,
      h("td", { class: "hide-sm", style: "white-space:nowrap" }, l.expired ? status("mute", "Expired") : l.exp ? fmtDate(l.exp) : "Never"),
      h("td", { class: "num hide-sm" }, l.downloads),
      h("td", { style: "text-align:right;white-space:nowrap" },
        !l.expired && l.exists ? h("button", { class: "btn ghost", title: "Copy link", onclick: () => copyText(linkUrl(l.token)) }, icon("copy"), h("span", { class: "hide-sm" }, "Copy")) : null,
        h("button", { class: "btn ghost danger", onclick: async () => {
          if ((await modal({ title: "Revoke this link?", body: "Anyone who has it won't be able to download any more.", confirm: "Revoke", danger: true })) == null) return;
          await api("links", { json: { op: "delete", token: l.token } }); toast("Link revoked"); loadLinks();
        } }, l.expired ? "Remove" : "Revoke"))))));
  return h("div", {},
    h("div", { class: "head" }, h("div", {}, h("h2", {}, "Shared links"),
      h("div", { class: "small muted" }, d?.public_url ? `Links open at ${d.public_url}` : "Links use this page's address"))),
    h("div", { class: "card files" }, body), dropsCard());
}

// ------------------------------------------------------------ drop boxes (upload-only addresses)
const dropUrl = (tok) => (state.drops?.public_url || state.me.public_url || location.origin) + "/drop/" + tok;
const dropCurl = (tok) => `curl -fsS -T FILE ${dropUrl(tok)}/`;
function dropsCard() {
  const d = state.drops;
  let body;
  if (!d) body = skel(2);
  else if (d.error) body = emptyState("alert", "Couldn't load drop boxes", d.error);
  else if (!d.drops.length) body = emptyState("upload", "No drop boxes yet", "A drop box is a secret address that can only add files to one folder. Use it to send screenshots from scripts, other computers or Claude sessions.");
  else body = h("div", { class: "scroll" }, h("table", { class: "tbl" },
    h("tr", {}, h("th", {}, "Drop box"), h("th", { class: "hide-sm" }, "Received"), h("th", { class: "hide-sm" }, "Expires"), h("th", {})),
    d.drops.map((x) => h("tr", { class: x.expired ? "dim" : "" },
      h("td", {}, h("div", { class: "nmcell" }, h("span", { class: "ficon dir" }, icon("upload")),
        h("div", {}, h("b", {}, x.name), h("div", { class: "small muted" },
          `${(state.shares.find((s) => s.id === x.share) || {}).name || x.share} › /${x.path}`, x.notify ? [" · ", icon("bell", "i xs"), " alerts"] : null,
          state.me.role === "admin" && x.user !== state.me.user ? ` · ${x.user}` : null)))),
      h("td", { class: "hide-sm", style: "white-space:nowrap" }, x.count ? `${x.count} file${x.count === 1 ? "" : "s"} · ${fmtBytes(x.bytes)}` : "Nothing yet",
        x.last ? h("div", { class: "small muted" }, fmtAgo(x.last)) : null),
      h("td", { class: "hide-sm", style: "white-space:nowrap" }, x.expired ? status("mute", "Expired") : x.exp ? fmtDate(x.exp) : "Never"),
      h("td", { style: "text-align:right;white-space:nowrap" },
        !x.expired ? h("button", { class: "btn ghost", title: "How to send files", onclick: () => showDrop(x) }, icon("copy"), h("span", { class: "hide-sm" }, "Address")) : null,
        h("button", { class: "btn ghost", title: x.notify ? "Stop phone alerts" : "Alert my phone when files arrive", onclick: async () => {
          await api("drops", { json: { op: "notify", token: x.token, on: !x.notify } }); toast(x.notify ? "Alerts off" : "You'll get an alert when files arrive"); loadLinks();
        } }, icon(x.notify ? "bell" : "bell-off")),
        h("button", { class: "btn ghost danger", onclick: async () => {
          if ((await modal({ title: `Delete drop box “${x.name}”?`, body: "Its address stops working. Files it already received stay where they are.", confirm: "Delete", danger: true })) == null) return;
          await api("drops", { json: { op: "delete", token: x.token } }); toast("Drop box deleted"); loadLinks();
        } }, "Delete"))))));
  return h("div", { style: "margin-top:22px" },
    h("div", { class: "head" }, h("div", {}, h("h2", {}, "Drop boxes"),
      h("div", { class: "small muted" }, "Upload-only addresses. They can add files but can't see, open or delete anything.")),
      h("button", { class: "btn primary", onclick: newDrop }, icon("plus"), "New drop box")),
    h("div", { class: "card files" }, body));
}
async function newDrop() {
  const shares = state.shares.filter((s) => s.access === "rw" || state.me.role === "admin");
  const name = h("input", { class: "input", value: "Claude", maxlength: 60 });
  const share = h("select", { class: "input" }, shares.map((s) => h("option", { value: s.id, selected: s.id === "nas" }, s.name)));
  const path = h("input", { class: "input mono", value: "Inbox/Claude", placeholder: "Folder inside the share" });
  const days = h("select", { class: "input" }, [["1", "1 day"], ["7", "7 days"], ["30", "30 days"], ["365", "1 year"], ["0", "Never"]].map(([v, l]) => h("option", { value: v, selected: v === "0" }, l)));
  const max = h("select", { class: "input" }, [["25", "25 MB"], ["200", "200 MB"], ["1024", "1 GB"], ["2048", "2 GB"]].map(([v, l]) => h("option", { value: v, selected: v === "200" }, l)));
  const ntf = h("input", { type: "checkbox", checked: true });
  let made = null;
  const r = await modal({ title: "New drop box", confirm: "Create",
    body: h("div", { class: "grid", style: "gap:10px" },
      h("p", { class: "small muted", style: "margin:0" }, "Anyone or anything with the address can add files to this folder, without an account. It can't list, open, overwrite or delete files. Same names get “(2)” added."),
      h("label", { class: "field" }, "Name", name), h("label", { class: "field" }, "Drive", share), h("label", { class: "field" }, "Folder (made if missing)", path),
      h("div", { style: "display:grid;grid-template-columns:1fr 1fr;gap:10px" }, h("label", { class: "field" }, "Expires after", days), h("label", { class: "field" }, "Largest file", max)),
      h("label", { style: "display:flex;gap:8px;align-items:center" }, ntf, "Alert my phone when files arrive")),
    onOk: async () => { made = await api("drops", { json: { op: "create", name: name.value, share: share.value, path: path.value, days: +days.value, max_mb: +max.value, notify: ntf.checked } }); } });
  if (r == null || !made) return;
  await loadLinks();
  showDrop(made);
}
function showDrop(x) {
  const url = dropUrl(x.token), cmd = dropCurl(x.token);
  const local = !(state.drops?.public_url || state.me.public_url);
  const rowc = (label, val) => h("label", { class: "field" }, label, h("div", { style: "display:flex;gap:8px" },
    h("input", { class: "input mono", readonly: true, value: val, onfocus: (e) => e.target.select() }), h("button", { class: "btn", onclick: () => copyText(val) }, icon("copy"), "Copy")));
  const note = `To send me a file (screenshot etc.), upload it to my NAS drop box:\n  ${cmd}\n(replace FILE with the path; it prints JSON with the saved name. Max ${x.max_mb} MB per file.)`;
  modal({ title: `Drop box “${x.name}”`, confirm: "Done", noCancel: true, wide: true,
    body: h("div", { class: "grid", style: "gap:12px" },
      rowc("Address (open it in a browser to upload by hand)", url),
      rowc("From a terminal", cmd),
      rowc("Note for a Claude session or CLAUDE.md", note.replace(/\n/g, " ")),
      local ? h("div", { class: "notice" }, icon("alert"), h("div", {}, "This address only works on your home network. Turn on Tailscale Funnel to receive files from outside.")) : null,
      h("p", { class: "small muted", style: "margin:0" }, "Keep the address secret: anyone who has it can fill the folder (up to its size limit). Delete the drop box to cut it off.")) });
}

// ------------------------------------------------------------ guest keys
async function loadGuests() {
  try { state.guests = await api("guests"); } catch (e) { state.guests = { error: e.message }; }
  if (state.view === "guests") render();
}
const guestUrl = (code) => (state.guests?.public_url || state.me.public_url || location.origin) + "/g/" + code;
const shareName = (id) => (state.shares.find((s) => s.id === id) || {}).name || id;
function guestsView() {
  const d = state.guests, now = Date.now() / 1000;
  let body;
  if (!d) body = h("div", { class: "muted", style: "padding:20px" }, "Loading…");
  else if (d.error) body = emptyState("alert", "Couldn't load guest keys", d.error);
  else if (!d.guests.length) body = emptyState("key", "No guest keys yet", "A guest key lets a friend look at and download one folder for a while, without an account. Make one with the button above, or from a folder's ⋯ menu.");
  else body = h("div", { class: "scroll" }, h("table", { class: "tbl" },
    h("tr", {}, h("th", {}, "Guest"), state.me.role === "admin" ? h("th", { class: "hide-sm" }, "By") : null, h("th", {}, "Access"), h("th", { class: "hide-sm" }, "Used"), h("th", {})),
    d.guests.map((g) => h("tr", { class: g.expired ? "dim" : "" },
      h("td", {}, h("div", { class: "nmcell" }, h("span", { class: "ficon dir" }, icon("key")),
        h("div", {}, h("b", {}, g.label, g.online && !g.expired ? h("span", { class: "live small", title: "Has the folder open" }, " ● online") : null),
          h("div", { class: "small muted" }, `${shareName(g.share)} › /${g.path}`)))),
      state.me.role === "admin" ? h("td", { class: "hide-sm" }, g.user) : null,
      h("td", { style: "white-space:nowrap" }, g.expired ? status("mute", "Expired") : h("span", { title: new Date(g.exp * 1000).toLocaleString() }, "Ends ", fmtLeft(g.exp, true))),
      h("td", { class: "hide-sm small muted" }, g.uses ? `${g.uses}× · last ${fmtAgo(g.last)}` : "Not yet"),
      h("td", { style: "text-align:right;white-space:nowrap" },
        !g.expired ? h("button", { class: "btn ghost", title: "Show key and link", onclick: () => showGuestKey(g) }, icon("eye"), h("span", { class: "hide-sm" }, "Show")) : null,
        h("button", { class: "btn ghost", title: g.expired ? "Turn it back on for a day" : "Add a day", onclick: async () => {
          try { await api("guests", { json: { op: "extend", id: g.id, hours: 24 } }); toast(g.expired ? `${g.label}'s key works again for a day` : `${g.label} gets one more day`); loadGuests(); } catch (e) { toast(e.message); }
        } }, "+1 day"),
        h("button", { class: "btn ghost danger", onclick: async () => {
          if (!g.expired && (await modal({ title: `Revoke ${g.label}'s key?`, body: "The key stops working right away, and if they have the folder open they're signed out.", confirm: "Revoke", danger: true })) == null) return;
          await api("guests", { json: { op: "revoke", id: g.id } }); toast(g.expired ? "Removed" : "Key revoked"); loadGuests();
        } }, g.expired ? "Remove" : "Revoke"))))));
  return h("div", {},
    h("div", { class: "head" }, h("div", {}, h("h2", {}, "Guest keys"),
      h("div", { class: "small muted" }, "Temporary, read-only access to one folder for friends. Keys stop working on their own when time runs out.")),
      h("button", { class: "btn primary", onclick: () => createGuestKey(state.shares[0]?.id || "nas", "") }, icon("plus"), "New guest key")),
    h("div", { class: "card files" }, body));
}
async function createGuestKey(share, path) {
  const shares = state.shares.filter((s) => s.mounted);
  let cur = path, sh = shares.some((s) => s.id === share) ? share : shares[0]?.id;
  const name = h("input", { class: "input", placeholder: "e.g. Minji", maxlength: 40 });
  const hours = h("select", { class: "input" }, [[1, "1 hour"], [3, "3 hours"], [12, "12 hours"], [24, "1 day"], [72, "3 days"], [168, "1 week"]]
    .map(([v, l]) => h("option", { value: v, selected: v === 24 }, l)));
  const where = h("div", { class: "small", style: "font-weight:600" });
  const listEl = h("div", { class: "list", style: "max-height:200px;overflow:auto" });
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
        !dirs.length ? h("div", { class: "muted" }, "No subfolders") : null].filter(Boolean));
    } catch (e) { listEl.replaceChildren(h("div", { class: "muted" }, e.message)); }
  };
  load();
  let made = null;
  const r = await modal({ title: "New guest key", confirm: "Make key",
    body: h("div", { class: "grid", style: "gap:10px" },
      h("p", { class: "small muted", style: "margin:0" }, "Your friend can open this folder (and the folders inside it), watch videos and download files. They can't change or delete anything."),
      h("label", { class: "field" }, "Who is it for?", name),
      h("label", { class: "field" }, "Folder", shares.length > 1 ? shareSel : null),
      h("div", { class: "grid", style: "gap:6px" }, where, listEl),
      h("label", { class: "field" }, "Works for", hours)),
    onOk: async () => { made = await api("guests", { json: { op: "create", share: sh, path: cur, hours: +hours.value, label: name.value } }); } });
  if (r == null || !made) return;
  if (state.view === "guests") loadGuests();
  showGuestKey({ code: made.code, label: name.value.trim() || "Guest", share: sh, path: cur, exp: Date.now() / 1000 + hours.value * 3600 });
}
function showGuestKey(g) {
  const url = guestUrl(g.code), local = !(state.guests?.public_url || state.me.public_url) && /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|localhost|127\.|[^.]+$|.*\.local$)/.test(location.hostname);
  const msg = `Here's a key to my files: ${url}\n(or go to ${url.split("/g/")[0]} and enter ${g.code}). It works until ${new Date(g.exp * 1000).toLocaleString()}.`;
  modal({ title: `Guest key for ${g.label}`, confirm: "Done", noCancel: true,
    body: h("div", { class: "grid", style: "gap:12px" },
      h("div", { class: "guest-code mono" }, g.code),
      h("div", { style: "display:flex;gap:8px" }, h("input", { class: "input mono", readonly: true, value: url, onfocus: (e) => e.target.select() }),
        h("button", { class: "btn", onclick: () => copyText(url) }, icon("copy"), "Copy link")),
      navigator.share ? h("button", { class: "btn", onclick: () => navigator.share({ title: "Guest key", text: msg }).catch(() => {}) }, icon("link"), "Send…") : null,
      local ? h("div", { class: "notice" }, icon("alert"), h("div", {}, "This address only works on your home network. Turn on Tailscale Funnel so friends can open it from anywhere.")) : null,
      h("p", { class: "small muted", style: "margin:0" }, `Opens ${shareName(g.share)} › /${g.path}, read-only, until ${new Date(g.exp * 1000).toLocaleString()}. Revoke it any time under Guest keys.`)) });
}

// ------------------------------------------------------------ passkeys (WebAuthn)
const passkeysUsable = () => !!(window.PublicKeyCredential && isSecureContext);
const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64u = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), (c) => c.charCodeAt(0));
function publicUrlHint() {
  // on the plain-http home address the browser won't offer passkeys; point to the https one
  const url = state.hello?.public_url;
  if (isSecureContext || !url || !state.hello.passkeys) return null;
  return h("p", { class: "small muted", style: "margin:0;text-align:center" }, "Passkey sign-in works at ", h("a", { href: url }, url.replace("https://", "")), ".");
}
let loginPrep = null;
const passkeyLogin = () => passkeyAssert("passkey/login", loginPrep);
function deviceName() {
  const ua = navigator.userAgent;
  const dev = /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? "Android" : /Mac OS X/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows PC" : /Linux/.test(ua) ? "Linux" : "Device";
  const br = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "";
  return br ? `${dev} · ${br}` : dev;
}
async function addPasskey() {
  const o = await api("passkey", { json: { op: "begin" } });
  const cred = await navigator.credentials.create({ publicKey: { ...o, challenge: unb64u(o.challenge), user: { ...o.user, id: unb64u(o.user.id) },
    excludeCredentials: o.excludeCredentials.map((c) => ({ ...c, id: unb64u(c.id) })) } });
  await api("passkey", { json: { op: "finish", name: deviceName(), response: { id: cred.id, clientDataJSON: b64u(cred.response.clientDataJSON),
    attestationObject: b64u(cred.response.attestationObject) } } });
}
// ------------------------------------------------------------ settings page
function securityCard(me) {
  const sw = (key, label) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!me.security[key], onchange: async (e) => {
    const on = e.target.checked;
    try { await api("admin/settings", { json: { security: { [key]: on } } }); toast(on ? "Turned on" : "Turned off"); }
    catch (x) { e.target.checked = !on; if (x.message !== "Cancelled") toast(x.message); }
    refreshMe();
  } }), label);
  const r = (ic, title, desc, ctl) => h("div", { class: "set-row" }, h("span", { class: "set-ic" }, icon(ic)),
    h("div", { class: "grow" }, h("b", {}, title), h("div", { class: "small muted" }, desc)), ctl);
  return h("div", { class: "card panel" }, h("h4", {}, "Passkey protection"),
    h("div", { class: "notice", style: "margin-bottom:6px" }, icon(me.internet ? "net" : "lock"),
      h("div", {}, me.internet ? "You're connected from the internet (the public address)." : "You're connected from home or over Tailscale.")),
    r("shield", "Passkey-only from the internet", "On the public address, sign-in and confirming changes need a passkey. Passwords keep working at home and over Tailscale, so you can't be locked out.",
      sw("passkey_only_internet", "On")),
    r("term", "Passkey for the terminal", "Opening the web terminal asks for your passkey every time, even when you're already signed in.",
      sw("terminal_passkey", "On")),
    r("power", "Passkey for Pi controls", "Rebooting, updates, services and other System changes each ask for your passkey.",
      sw("pi_passkey", "On")),
    r("users", "Passkey for admin changes", "Changing settings, users, backups, quotas and other admin options needs a passkey check (good for 10 minutes). Admins without a passkey can't make changes until they add one.",
      sw("admin_passkey", "On")),
    me.passkeys < 2 ? h("div", { class: "notice", style: "margin-top:8px" }, icon("alert"),
      h("div", {}, me.passkeys ? "You have only one passkey. Add a second one on another device, so losing one device doesn't lock you out from the internet." : "You have no passkeys yet, so you can only sign in at home or over Tailscale.")) : null);
}
async function loadPasskeys() {
  if (!state.me?.passkeys_supported) return;
  try { state.passkeys = await api("passkeys"); } catch (e) { toast(e.message); }
  if (state.view === "settings") render();
}
async function refreshMe() { state.me = await api("me"); render(); }
function settingsView() {
  const me = state.me;
  const seg = (cur, opts, set) => h("div", { class: "seg", role: "group" }, opts.map(([v, l]) => h("button", { class: cur === v ? "on" : "", "aria-pressed": cur === v, onclick: () => set(v) }, l)));
  const row = (ic, title, desc, ctrl) => h("div", { class: "set-row" }, h("span", { class: "set-ic" }, icon(ic)),
    h("div", { class: "grow" }, h("b", {}, title), desc ? h("div", { class: "small muted" }, desc) : null), ctrl ? h("div", { class: "set-ctrl" }, ctrl) : null);
  const themeNow = localGet("theme") || "system";
  const setTheme = (v) => { localSet("theme", v === "system" ? null : v); applyTheme(); render(); };
  const setLayout = (v) => { state.layout = v; localSet("layout", v); render(); };
  const sortNow = localGet("sortDefault") in SORTS ? localGet("sortDefault") : "newest";
  const setSort = (v) => { localSet("sortDefault", v); Object.assign(state, sortDefault()); render(); };

  const keys = state.passkeys;
  const pkList = !me.passkeys_supported ? null : !keys ? h("div", { class: "muted small" }, "Loading…")
    : h("div", { class: "pk-list" }, keys.length ? keys.map((k) => h("div", { class: "pk" }, icon("key"),
        h("div", { class: "grow" }, h("div", {}, k.name), h("div", { class: "small muted" }, `Added ${fmtDate(k.created)} · ${k.last ? "last used " + fmtAgo(k.last) : "not used yet"}${k.synced ? " · synced" : ""}`)),
        h("button", { class: "btn ghost icon sm", title: "Rename", "aria-label": "Rename " + k.name, onclick: async () => {
          if ((await modal({ title: "Rename passkey", input: k.name, confirm: "Save", onOk: (v) => api("passkey", { json: { op: "rename", id: k.id, name: v } }) })) != null) loadPasskeys(); } }, icon("edit")),
        h("button", { class: "btn ghost icon sm danger", title: "Remove", "aria-label": "Remove " + k.name, onclick: async () => {
          if ((await modal({ title: `Remove “${k.name}”?`, body: "You won't be able to sign in with it any more. Also delete it from your device's password manager.", confirm: "Remove", danger: true,
            onOk: () => api("passkey", { json: { op: "delete", id: k.id } }) })) != null) { await loadPasskeys(); refreshMe(); } } }, icon("trash"))))
      : h("div", { class: "muted small" }, "No passkeys yet."));
  const addPk = async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try { await addPasskey(); toast("Passkey added"); await loadPasskeys(); await refreshMe(); }
    catch (x) { if (x.name !== "NotAllowedError" && x.name !== "AbortError") toast(x.name === "InvalidStateError" ? "This device already has a passkey here" : x.message); }
    b.disabled = false;
  };
  const forget = async () => {
    if ((await modal({ title: "Forget remembered devices?", body: "Every browser will ask for the 2FA code again at the next sign-in. You stay signed in where you are now.", confirm: "Forget all" })) == null) return;
    await api("trusted", { json: { op: "forget" } }); toast("Remembered devices forgotten"); refreshMe();
  };
  const disable2fa = async () => { await twoFactor(); };

  return h("div", {},
    h("div", { class: "head" }, h("div", {}, h("h2", {}, "Settings"), h("div", { class: "small muted" }, `Signed in as ${me.user} · ${me.role === "admin" ? "Administrator" : "User"}`))),
    h("div", { class: "grid", style: "max-width:860px" },
      h("div", { class: "card panel" }, h("h4", {}, "Sign-in & security"),
        row("key", "Password", "Used together with your 2FA code. Changing it signs out remembered devices.",
          h("button", { class: "btn", onclick: changePassword }, "Change")),
        row("lock", "Two-factor sign-in", me.totp ? `Asks for a 6-digit code from your authenticator app. ${me.recovery_left} recovery code${me.recovery_left === 1 ? "" : "s"} left.` : (isLimited() ? "Optional. " : "") + "Also ask for a code from an authenticator app on your phone.",
          me.totp ? [status("good", "On"), h("button", { class: "btn ghost", onclick: disable2fa }, "Turn off")] : h("button", { class: "btn primary", onclick: twoFactor }, "Turn on")),
        me.totp ? row("check", "Remembered devices", me.trusted ? `${me.trusted} browser${me.trusted === 1 ? "" : "s"} skip the code for 30 days after signing in.` : "None. Tick “Remember this device” when you enter a code to skip it for 30 days.",
          me.trusted ? h("button", { class: "btn", onclick: forget }, "Forget all") : null) : null,
        me.passkeys_supported ? h("div", { class: "set-row top" }, h("span", { class: "set-ic" }, icon("shield")),
          h("div", { class: "grow" }, h("b", {}, "Passkeys"),
            h("div", { class: "small muted" }, "Sign in with Face ID, your fingerprint or device PIN — no password, no code."),
            pkList,
            passkeysUsable() ? h("button", { class: "btn", style: "margin-top:10px", onclick: addPk }, icon("plus"), "Add a passkey on this device")
              : h("div", { class: "notice", style: "margin-top:10px" }, icon("alert"), h("div", {}, "Passkeys only work on the secure address.",
                  me.public_url ? [" Open ", h("a", { href: me.public_url + "/#settings" }, me.public_url.replace("https://", "")), " to add one."] : null)))) : null),
      me.role === "admin" && me.security ? securityCard(me) : null,
      davCard(),
      me.role === "admin" ? importsCard() : null,
      h("div", { class: "card panel" }, h("h4", {}, "Appearance"),
        row("sun", "Theme", "System follows your device's light/dark setting.", seg(themeNow, [["system", "System"], ["light", "Light"], ["dark", "Dark"]], setTheme)),
        row("grid", "File view", "How folders open.", seg(state.layout, [["list", "List"], ["grid", "Grid"]], setLayout)),
        row("sort", "Sort files by", "How folders are ordered when they open. Folders always come first.",
          seg(sortNow, [["newest", "Newest"], ["oldest", "Oldest"], ["name", "Name"], ["size", "Largest"]], setSort)),
        h("p", { class: "small muted", style: "margin:10px 0 0" }, "Appearance is saved in this browser only.")),
      me.role === "admin" ? h("div", { class: "card panel" }, h("h4", {}, "NAS settings"),
        row("bell", "Alerts & security", "Phone and e-mail alerts, fail2ban, automatic updates, remote access.", h("button", { class: "btn", onclick: () => go("admin/settings") }, "Open")),
        row("backup", "Backups", "Nightly copy to the USB drive.", h("button", { class: "btn", onclick: () => go("admin/backups") }, "Open")),
        row("users", "Users", "Accounts, and the folder each regular user can use.", h("button", { class: "btn", onclick: () => go("admin/people") }, "Open"))) : null));
}


// ------------------------------------------------------------ WebDAV (network drive) + app passwords
async function loadDav() { try { state.dav = await api("app-passwords"); } catch { state.dav = null; } if (state.view === "settings") render(); }
function davCard() {
  const d = state.dav;
  if (!d) return null;
  const create = async () => {
    const name = await modal({ title: "New app password", body: "Name it after the device or app, so you know which one to revoke later.", input: "Mac Finder", confirm: "Create" });
    if (name == null) return;
    try {
      const r = await api("app-passwords", { json: { op: "create", name } });
      await modal({ title: "Your app password", noCancel: true, confirm: "Done", body: h("div", {},
        h("p", {}, "Use it with your user name ", h("b", {}, d.user), " in the app. It's shown only once."),
        h("div", { class: "secret", style: "font-size:20px;letter-spacing:1px;user-select:text" }, r.password),
        h("button", { class: "btn", style: "margin-top:10px", onclick: () => copyText(r.password) }, icon("copy"), "Copy")) });
      loadDav();
    } catch (e) { toast(e.message); }
  };
  const revoke = async (a) => {
    if ((await modal({ title: `Revoke “${a.name}”?`, body: "Apps using it are signed out at once.", confirm: "Revoke", danger: true,
      onOk: () => api("app-passwords", { json: { op: "revoke", id: a.id } }) })) != null) loadDav();
  };
  const urlRow = (u, note) => h("div", { class: "dav-url" }, h("code", { style: "user-select:text" }, u), h("button", { class: "btn ghost icon sm", "aria-label": "Copy address", onclick: () => copyText(u) }, icon("copy")), note ? h("span", { class: "small muted" }, note) : null);
  const lan = d.lan_url.find((u) => !u.includes("//100.")) || d.lan_url[0];
  return h("div", { class: "card panel" }, h("h4", {}, "Network drive (WebDAV)"),
    h("p", { class: "small muted", style: "margin:-4px 0 10px" }, "Open the NAS as a drive in Finder, Windows Explorer, Linux file managers or phone file apps — from anywhere, over the secure address. Sign in with your user name and an app password (not your normal password)."),
    d.url.startsWith("https") ? urlRow(d.url, "anywhere") : null, lan ? urlRow(lan, "at home") : null,
    h("details", { style: "margin:10px 0" }, h("summary", {}, "How to connect"),
      h("ul", { class: "small", style: "margin:8px 0;padding-left:18px;line-height:1.6" },
        h("li", {}, h("b", {}, "Mac: "), "Finder → Go → Connect to Server (⌘K), paste the address."),
        h("li", {}, h("b", {}, "Windows: "), "File Explorer → This PC → Map network drive → “Connect to a Web site…”, or paste the address into Map network drive."),
        h("li", {}, h("b", {}, "iPhone / iPad: "), "the Files app only connects to SMB. For WebDAV use an app such as Documents or FE File Explorer (they show up inside Files). At home, Files → Connect to Server → smb://" + (lan || "").replace(/^http:\/\/|\/dav\/$/g, "") + " works without any app."),
        h("li", {}, h("b", {}, "Android: "), "Solid Explorer, CX File Explorer or Material Files (WebDAV, port 443)."),
        h("li", {}, h("b", {}, "Linux: "), "Files → Other Locations → ", h("code", {}, (d.url.startsWith("https") ? d.url.replace("https", "davs") : (lan || "").replace("http", "dav"))), "."))),
    h("div", { class: "pk-list" }, d.items.length ? d.items.map((a) => h("div", { class: "pk" }, icon("key"),
      h("div", { class: "grow" }, h("div", {}, a.name), h("div", { class: "small muted" }, `Created ${fmtDate(a.created)} · ${a.last ? `last used ${fmtAgo(a.last)} from ${a.ip}` : "not used yet"}`)),
      h("button", { class: "btn ghost icon sm danger", title: "Revoke", "aria-label": "Revoke " + a.name, onclick: () => revoke(a) }, icon("trash"))))
      : h("div", { class: "muted small" }, "No app passwords yet.")),
    h("button", { class: "btn", style: "margin-top:10px", onclick: create }, icon("plus"), "New app password"),
    h("p", { class: "small muted", style: "margin:10px 0 0" }, "Deleting through the network drive moves things to the Trash, like the web page does. Folder size limits apply too."));
}

// ------------------------------------------------------------ phone photo import (admin)
async function loadImports() { try { state.imports = await api("admin/imports"); } catch { state.imports = null; } if (state.view === "settings") render(); }
function importsCard() {
  const d = state.imports;
  if (!d) return null;
  const folderUrl = (dv) => d.dav + "nas/" + dv.inbox.split("/").map(encodeURIComponent).join("/") + "/";
  const op = async (body, msg) => { try { state.imports = await api("admin/imports", { json: body }); if (msg) toast(msg); render(); } catch (e) { toast(e.message); } };
  const add = async () => {
    const v = await modal({ title: "Add a phone", body: "Give it a name. It gets its own inbox folder; what it uploads there is filed by the date it was taken.", input: "iPhone", confirm: "Add",
      onOk: async (name) => { state.imports = await api("admin/imports", { json: { op: "add", name } }); } });
    if (v != null) { render(); const dv = state.imports.devices.find((x) => x.name.toLowerCase() === v.toLowerCase()); if (dv) importHelp(dv); }
  };
  const editPattern = async (dv) => {
    await modal({ title: `Where ${dv.name}'s photos go`, confirm: "Save", input: dv.pattern,
      body: h("div", { class: "small" }, "A folder on the NAS. You can use ", h("code", {}, "{type}"), " (Photos / Videos / Documents), ", h("code", {}, "{yyyy}"), ", ", h("code", {}, "{mm}"), ", ", h("code", {}, "{dd}"), " and ", h("code", {}, "{device}"), ". Default: ", h("code", {}, d.default)),
      onOk: async (v) => { state.imports = await api("admin/imports", { json: { op: "update", id: dv.id, pattern: v } }); } });
    render();
  };
  const importHelp = (dv) => {
    const url = folderUrl(dv), host = url.replace(/^https?:\/\//, "").split("/")[0], path = url.slice(url.indexOf("/dav/"));
    const row = (k, v) => [h("dt", {}, k), h("dd", {}, h("code", { style: "user-select:text" }, v), h("button", { class: "btn ghost icon sm", "aria-label": "Copy", onclick: () => copyText(v) }, icon("copy")))];
    modal({ title: `Connect ${dv.name}`, noCancel: true, confirm: "Done", wide: true, body: h("div", { class: "grid", style: "gap:12px" },
      h("p", { style: "margin:0" }, "Use any app that uploads to WebDAV — PhotoSync works well on iPhone and Android and can upload new photos by itself."),
      h("dl", { class: "kv imp-kv" }, row("Server", host), row("Path", path), [h("dt", {}, "Port"), h("dd", {}, url.startsWith("https") ? "443, SSL/HTTPS on" : "80")],
        row("User", d.user), [h("dt", {}, "Password"), h("dd", {}, "an app password — make one under Network drive above")]),
      h("ol", { class: "small", style: "margin:0;padding-left:18px;line-height:1.7" },
        h("li", {}, "PhotoSync: Settings → Configure → WebDAV → add a server with the details above."),
        h("li", {}, "Pick the target folder it suggests (the path above), then turn on Autotransfer → WebDAV."),
        h("li", {}, "New photos land in ", h("b", {}, dv.inbox), " and are filed into ", h("b", {}, dv.pattern.replace("{type}", "Photos").replace("{yyyy}", "2026").replace("{mm}", "11").replace("{dd}", "26").replace("{device}", dv.name)), " within a minute or two.")),
      h("p", { class: "small muted", style: "margin:0" }, "Copying into the inbox over Samba or the web page works too. A photo that's already filed is moved to the Trash instead of being kept twice.")) });
  };
  return h("div", { class: "card panel", id: "imports" },
    h("h4", {}, "Phone photo import", h("span", { class: "r" }, d.devices.length ? status("good", `${d.devices.length} phone${d.devices.length === 1 ? "" : "s"}`) : status("mute", "None yet"))),
    h("p", { class: "small muted", style: "margin:-4px 0 10px" }, "Each phone gets an inbox folder on the NAS. Whatever it uploads there is sorted into Dump/Photos/<year>/<month> or Dump/Videos/<year>/<month> by the date it was taken, so the camera roll files itself."),
    h("div", { class: "pk-list" }, d.devices.map((dv) => h("div", { class: "pk imp" + (dv.enabled ? "" : " off") }, icon("phone"),
      h("div", { class: "grow" }, h("div", {}, h("b", {}, dv.name), dv.enabled ? null : h("span", { class: "pill mute", style: "margin-left:8px" }, "Paused")),
        h("div", { class: "small muted" }, `${dv.inbox} → ${dv.pattern}`),
        h("div", { class: "small muted" }, dv.count ? `${dv.count.toLocaleString()} filed (${fmtBytes(dv.bytes)})${dv.dups ? ` · ${dv.dups} duplicates skipped` : ""} · last ${fmtAgo(dv.last)}` : "Nothing imported yet",
          dv.waiting ? ` · ${dv.waiting} waiting` : ""),
        dv.error ? h("div", { class: "small", style: "color:var(--crit)" }, dv.error) : null),
      h("button", { class: "btn ghost sm", onclick: () => importHelp(dv) }, "Connect…"),
      h("button", { class: "btn ghost icon sm", title: "Change where photos go", "aria-label": "Change destination", onclick: () => editPattern(dv) }, icon("edit")),
      h("button", { class: "btn ghost icon sm", title: dv.enabled ? "Pause" : "Resume", "aria-label": dv.enabled ? "Pause" : "Resume", onclick: () => op({ op: "update", id: dv.id, enabled: !dv.enabled }) }, icon(dv.enabled ? "pause" : "play")),
      h("button", { class: "btn ghost icon sm danger", title: "Remove", "aria-label": "Remove " + dv.name, onclick: async () => {
        if ((await modal({ title: `Stop importing from ${dv.name}?`, body: `The inbox folder (${dv.inbox}) and everything already filed stay where they are.`, confirm: "Remove", danger: true })) != null) op({ op: "remove", id: dv.id }, "Removed");
      } }, icon("trash")))), !d.devices.length ? h("div", { class: "muted small" }, "No phones yet.") : null),
    h("button", { class: "btn", style: "margin-top:10px", onclick: add }, icon("plus"), "Add a phone"));
}

// ------------------------------------------------------------ two-factor sign-in
let qrLoaded = null;
async function twoFactor() {
  const me = state.me;
  if (me.totp) {
    const pw = h("input", { class: "input", type: "password", autocomplete: "current-password" });
    const r = await modal({ title: "Two-factor sign-in is on", confirm: "Turn off", danger: true,
      body: h("div", { class: "grid", style: "gap:10px" },
        h("p", { style: "margin:0" }, `Signing in asks for a code from your authenticator app. You have ${me.recovery_left} unused recovery code${me.recovery_left === 1 ? "" : "s"}.`),
        me.trusted ? h("div", { class: "acc-row", style: "padding:0" }, h("div", { class: "grow small" }, `${me.trusted} remembered device${me.trusted === 1 ? "" : "s"} skip the code.`),
          h("button", { class: "btn", type: "button", onclick: async (e) => { await api("trusted", { json: { op: "forget" } }); state.me = await api("me"); e.target.closest(".acc-row").replaceWith(h("div", { class: "small muted" }, "Remembered devices forgotten.")); } }, "Forget all")) : null,
        h("label", { class: "field" }, "To turn it off, enter your password", pw)),
      onOk: () => api("2fa", { json: { op: "disable", password: pw.value } }) });
    if (r != null) { toast("Two-factor sign-in turned off"); await refreshMe(); }
    return;
  }
  const pw = h("input", { class: "input", type: "password", autocomplete: "current-password" });
  let setup = null;
  const r1 = await modal({ title: "Turn on two-factor sign-in", confirm: "Continue",
    body: h("div", { class: "grid", style: "gap:10px" },
      h("p", { style: "margin:0" }, "After your password, signing in will also ask for a 6-digit code from an app on your phone (Google Authenticator, Microsoft Authenticator, 1Password, …)."),
      h("label", { class: "field" }, "Your password", pw)),
    onOk: async () => { setup = await api("2fa", { json: { op: "begin", password: pw.value } }); } });
  if (r1 == null || !setup) return;
  const qrBox = h("div", { class: "qr" }, "Loading…");
  (qrLoaded ||= loadAsset("script", { src: "/vendor/qrcode.js" })).then(() => {
    const qr = qrcode(0, "M"); qr.addData(setup.uri); qr.make();
    qrBox.innerHTML = qr.createSvgTag({ cellSize: 4, margin: 3, scalable: true });
  }).catch(() => (qrBox.textContent = "Couldn't draw the QR code; type the key below instead."));
  const code = h("input", { class: "input", inputmode: "numeric", autocomplete: "one-time-code", placeholder: "123456" });
  let done = null;
  const r2 = await modal({ title: "Scan with your authenticator app", confirm: "Turn on",
    body: h("div", { class: "grid", style: "gap:12px" }, qrBox,
      h("div", { class: "small muted" }, "Can't scan? Add an account manually with this key:", h("code", { class: "secret" }, setup.secret.replace(/(.{4})/g, "$1 ").trim())),
      h("label", { class: "field" }, "Then enter the 6-digit code it shows", code)),
    onOk: async () => { done = await api("2fa", { json: { op: "confirm", code: code.value } }); } });
  if (r2 == null || !done) return;
  await modal({ title: "Save your recovery codes", confirm: "I saved them", noCancel: true,
    body: h("div", { class: "grid", style: "gap:12px" },
      h("p", { style: "margin:0" }, "If you lose your phone, each of these codes lets you sign in once instead of the 6-digit code. Keep them somewhere safe; they won't be shown again."),
      h("pre", { class: "codes" }, done.recovery.join("\n")),
      h("button", { class: "btn", onclick: () => copyText(done.recovery.join("\n")) }, icon("copy"), "Copy codes")) });
  state.me = await api("me"); render(); toast("Two-factor sign-in is on");
}

// ------------------------------------------------------------ admin
let adminTimer = null, sysData = null, statsData = null, jobTimer = null;
function startAdmin() {
  let busy = false;
  const tick = async () => {
    if (busy || document.hidden) return;   // one request at a time; nothing while the tab is in the background
    busy = true;
    try {
      const first = !statsData, prev = statsData?.history;
      // after the first load, only fetch the samples we don't have yet
      const since = prev?.length ? prev[prev.length - 1].t : 0;
      const d = await api("admin/stats" + (since ? `?since=${since}` : ""));
      if (since) d.history = prev.concat(d.history).slice(-360);
      statsData = d;
      if (state.view !== "admin") return;
      if (first) return render();
      // live-refresh only the overview, and not while someone is hovering a chart
      if (state.tab === "overview" && !chartHover) refreshAdmin();
      const b = $(".nav .badge"), n = alertCount();
      if ((b ? +b.textContent : 0) !== n) render();
    } catch {} finally { busy = false; }
  };
  tick(); adminTimer = setInterval(tick, 1000);
  loadSystem();
  tabLoaders[state.tab]?.();
}
function stopAdmin() { clearInterval(adminTimer); adminTimer = null; clearInterval(tabTimer); tabTimer = null; }
let tabTimer = null;
const tabLoaders = {
  overview: () => { if (state.range !== "live") loadHistory(); },
  storage: () => { loadStorage(); loadDupes(); loadQuotas(); loadLib(); loadArchive(); },
  backups: () => loadBackup(),
  settings: () => loadSettings(),
  system: () => loadPi(),
};
async function loadSystem() {
  try { sysData = await api("admin/system"); if (sysData.job.running) pollJob(); refreshAdmin(); } catch (e) { toast(e.message); }
}
function refreshAdmin() {
  const el = $("#admin-body");
  if (!el) return;
  // preserve scroll position inside terminal output
  const term = $(".term", el), atBottom = term && term.scrollTop + term.clientHeight >= term.scrollHeight - 10;
  patch(el, h("div", { id: "admin-body" }, adminBody()));
  syncIndicators();
  document.title = pageTitle();
  const t2 = $(".term", el); if (t2 && (atBottom || !term)) t2.scrollTop = t2.scrollHeight;
}
function adminView() {
  const tabs = [["overview", "Overview"], ["storage", "Storage"], ["backups", "Backups"], ["system", "System"], ["people", "People"], ["settings", "Alerts & security"]];
  return h("div", {},
    h("div", { class: "head" }, h("div", {}, h("h2", {}, "Dashboard"), h("div", { class: "small muted" }, statsData ? `${statsData.model} · up ${fmtUptime(statsData.uptime)}` : "Loading…"))),
    h("div", { class: "tabs", role: "tablist" }, tabs.map(([k, l]) => h("button", { role: "tab", "aria-selected": state.tab === k, class: state.tab === k ? "on" : "", onclick: () => go("admin/" + k) }, l))),
    h("div", { id: "admin-body" }, adminBody()));
}
function adminBody() {
  if (state.tab === "system") return systemTab();
  if (state.tab === "people") return h("div", { class: "grid" }, usersTab(), activityTab());
  if (state.tab === "storage") return storageTab();
  if (state.tab === "backups") return backupsTab();
  if (state.tab === "settings") return settingsTab();
  return overviewTab();
}

function status(level, label) {
  const ic = { good: "check", warn: "alert", crit: "octagon", mute: "x" }[level];
  return h("span", { class: "pill " + level }, icon(ic), label);
}
const level = (v, w, c) => (v >= c ? "crit" : v >= w ? "warn" : "good");

// Numbers that glide to their new value instead of jumping. The rendered text is always
// the value currently on screen, so a re-render never fights the animation.
const NUMS = new Map();
let numRaf = 0;
const fmtNum = (v, dec) => v.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec });
function num(key, v, dec = 0) {
  if (v == null || !isFinite(v)) return "—";
  let n = NUMS.get(key);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!n || reduce) NUMS.set(key, n = { shown: v, target: v, dec });
  else if (v !== n.target) { Object.assign(n, { from: n.shown, target: v, t0: performance.now(), dec }); numRaf ||= requestAnimationFrame(stepNums); }
  return h("span", { class: "num", "data-k": key }, fmtNum(n.shown, n.dec));
}
function stepNums(now) {
  let more = false;
  for (const [k, n] of NUMS) {
    if (n.t0 == null) continue;
    const p = Math.min(1, (now - n.t0) / 800), e = 1 - Math.pow(1 - p, 3);   // ease-out
    n.shown = n.from + (n.target - n.from) * e;
    if (p >= 1) { n.shown = n.target; n.t0 = null; } else more = true;
    const txt = fmtNum(n.shown, n.dec);
    document.querySelectorAll(`.num[data-k="${k}"]`).forEach((el) => { if (el.textContent !== txt) el.textContent = txt; });
  }
  numRaf = more ? requestAnimationFrame(stepNums) : 0;
}

function overviewTab() {
  const s = statsData;
  if (!s) return skelCards();
  const hist = s.history, last = hist[hist.length - 1] || {};
  const temp = last.temp, cpu = last.cpu ?? 0, mem = s.mem.pct;
  const tile = (ic, lbl, val, unit, sub, lvl) => h("div", { class: "card tile" },
    h("div", { class: "lbl" }, icon(ic), lbl, h("span", { style: "margin-left:auto" }, lvl ? status(lvl[0], lvl[1]) : null)),
    h("div", { class: "val" }, val, unit ? h("small", {}, unit) : null), h("div", { class: "sub" }, sub));
  const th = s.throttled;
  const health = th && th.flags.some((f) => f.endsWith("now")) ? ["crit", th.flags[0]] : th && th.flags.length ? ["warn", "Past throttling"] : ["good", "Healthy"];
  const live = state.range === "live";
  const ch = live ? hist : histData?.range === state.range ? histData.points : [];
  const ranges = [["live", "Live"], ["24h", "24 h"], ["7d", "7 days"], ["30d", "30 days"]];
  const hasN = ch.some((d) => d.ntemp != null);
  const shownAlerts = s.alerts.filter((a) => a.level === "crit" || !isDismissed(a.id));
  const backupId = "backup:" + (s.backup.last_ok || 0);
  const dismissBtn = (id) => h("button", { class: "btn ghost icon sm dismiss", "aria-label": "Dismiss", title: "Dismiss", onclick: () => dismissAlert(id) }, icon("x"));
  const nowS = Date.now() / 1000, openN = s.alerts.length, crit = s.alerts.some((a) => a.level === "crit");
  const mounted = s.shares.filter((x) => x.mounted).length;
  const gl = (ic, label, val, lvl, to) => h("button", { class: "gl " + lvl, onclick: () => go(to) }, h("span", { class: "gl-ic" }, icon(ic)),
    h("span", { class: "gl-t" }, h("small", {}, label), h("b", {}, val)));
  const glance = h("div", { class: "glance" },
    gl("backup", "Backup", s.backup.last_ok ? fmtAgo(s.backup.last_ok) : "never ran", !s.backup.last_ok || nowS - s.backup.last_ok > 2 * 86400 ? "warn" : s.backup.check_bad ? "crit" : "good", "admin/backups"),
    gl("bell", "Alerts", openN ? `${openN} open` : "all clear", crit ? "crit" : openN ? "warn" : "good", "admin/settings"),
    gl("drive", "Drives", `${mounted} of ${s.shares.length} connected`, mounted === s.shares.length ? "good" : "mute", "admin/storage/drives"),
    gl("phone", "Phone alerts", s.notify ? "on" : "not set up", s.notify ? "good" : "warn", "admin/settings"));
  const nudge = !s.notify && !isDismissed("notify-nudge") ? h("div", { class: "notice accent" }, icon("bell"),
    h("div", { class: "grow" }, h("b", {}, "Alerts only show up on this page"), h("div", { class: "small" }, "Get them on your phone instead: a disk filling up, the Pi overheating, a failed backup. Takes a minute with the free ntfy app.")),
    h("button", { class: "btn primary", onclick: () => go("admin/settings") }, "Set up"), dismissBtn("notify-nudge")) : null;
  return h("div", { class: "grid" },
    glance, nudge,
    shownAlerts.length ? h("div", { class: "alerts" }, shownAlerts.map((a) => h("div", { class: "notice " + a.level }, icon(a.level === "crit" ? "octagon" : "alert"),
      h("div", { class: "grow" }, h("b", {}, a.title), h("div", { class: "small" }, a.body)), h("span", { class: "small muted", style: "white-space:nowrap" }, "since " + fmtAgo(a.t)),
      a.level !== "crit" ? dismissBtn(a.id) : null))) : null,
    s.backup.enabled && (!s.backup.last_ok || Date.now() / 1000 - s.backup.last_ok > 2 * 86400) && !s.alerts.some((a) => a.title.includes("backup")) && !isDismissed(backupId) ? h("div", { class: "notice" }, icon("backup"),
      h("div", { class: "grow" }, s.backup.last_ok ? `Last backup ${fmtAgo(s.backup.last_ok)}.` : "No backup yet.", " Backups copy the NAS to the USB drive every night while it's plugged in."),
      h("button", { class: "btn", onclick: () => go("admin/backups") }, "Backups"), dismissBtn(backupId)) : null,
    h("div", { class: "grid g5" },
      tile("cpu", "CPU", num("cpu", cpu), "%", `Load ${s.load.map((x) => x.toFixed(2)).join(" · ")}`, [level(cpu, 70, 90), level(cpu, 70, 90) === "good" ? "OK" : level(cpu, 70, 90) === "warn" ? "Busy" : "Maxed"]),
      tile("mem", "Memory", num("mem", mem), "%", `${fmtBytes(s.mem.used)} of ${fmtBytes(s.mem.total)}`, [level(mem, 80, 92), level(mem, 80, 92) === "good" ? "OK" : "High"]),
      tile("temp", "Temperature", num("temp", temp, 1), "°C", s.freq ? `CPU at ${(s.freq / 1000).toFixed(2)} GHz` : "", temp != null ? [level(temp, 70, 80), temp >= 80 ? "Hot" : temp >= 70 ? "Warm" : "Cool"] : null),
      fanTile(s.fan, tile),
      tile("net", "Samba clients", s.smb_clients.length, null, s.smb_clients.length ? s.smb_clients.join(", ") : "No one connected", [s.smb_clients.length ? "good" : "mute", s.smb_clients.length ? "Active" : "Idle"])),
    h("div", { class: "range-bar" }, h("span", { class: "small muted" }, "Charts"),
      h("div", { class: "seg", role: "group", "aria-label": "Chart time range" }, ranges.map(([k, l]) => h("button", { class: state.range === k ? "on" : "", "aria-pressed": state.range === k,
        onclick: () => { state.range = k; if (k !== "live") loadHistory(); refreshAdmin(); } }, l))),
      !live && histData?.range === state.range && !ch.length ? h("span", { class: "small muted" }, "History starts recording now; check back in a few minutes.") : null),
    h("div", { class: "grid g2" },
      chartPanel("CPU usage", ch, [{ key: "cpu", name: "CPU", color: "var(--series-1)" }], { max: 100, ticks: [0, 25, 50, 75, 100], fmt: (v) => v.toFixed(0) + "%" },
        live ? h("div", { class: "cores" }, s.per_core.map((c, i) => h("div", {}, `Core ${i + 1} · ${c.toFixed(0)}%`, h("div", { class: "bar" }, h("i", { style: `width:${c}%` }))))) : null),
      chartPanel("Temperature", ch, hasN ? [{ key: "temp", name: "SoC", color: "var(--series-1)" }, { key: "ntemp", name: "NVMe", color: "var(--series-2)" }] : [{ key: "temp", name: "SoC", color: "var(--series-1)" }], { fit: 10, fmt: (v) => v.toFixed(1) + " °C", tickFmt: (v) => +v.toFixed(1) + "°" }),
      chartPanel("Network", ch, [{ key: "rx", name: "Download", color: "var(--series-1)" }, { key: "tx", name: "Upload", color: "var(--series-2)" }], { bytes: true, floor: 10240, fmt: fmtRate, tickFmt: fmtTickRate }),
      chartPanel("Disk activity (NVMe)", ch, [{ key: "dr", name: "Read", color: "var(--series-1)" }, { key: "dw", name: "Write", color: "var(--series-2)" }], { bytes: true, floor: 10240, fmt: fmtRate, tickFmt: fmtTickRate })),
    h("div", { class: "grid g2" },
      h("div", { class: "card panel" }, h("h4", {}, "Storage"),
        [...s.shares.map((x) => ({ name: x.name, sub: x.path, ...x })), { name: "System disk", sub: "/", mounted: true, ...s.root }].map((d) => {
          // a folder on the system disk: its own files, and the free space it shares with the disk
          const own = d.on_system_disk, used = own ? (d.content ?? 0) : d.used;
          const pct = d.total ? used / d.total : 0;
          return h("div", { class: "storage-row" },
            h("div", { class: "t" }, h("span", {}, h("b", {}, d.name), " ", h("span", { class: "muted small" }, d.sub)),
              !d.mounted ? status("warn", "Not connected")
                : own ? h("span", { class: "muted", title: "Stored on the system disk, so it shares that disk's free space" }, `${d.content == null ? "…" : fmtBytes(d.content)} used · ${fmtBytes(d.free)} free`)
                : h("span", { class: "muted" }, `${fmtBytes(d.used)} / ${fmtBytes(d.total)}`)),
            d.mounted ? h("div", { class: "bar" + (pct > .9 ? " crit" : pct > .8 ? " warn" : "") }, h("i", { style: `width:${pct * 100}%` })) : null);
        })),
      h("div", { class: "card panel" }, h("h4", {}, "System", h("span", { class: "r" }, status(health[0], health[1]))),
        h("dl", { class: "kv" },
          h("dt", {}, "Host"), h("dd", {}, s.host),
          h("dt", {}, "Model"), h("dd", {}, s.model),
          h("dt", {}, "Kernel"), h("dd", {}, s.kernel),
          h("dt", {}, "Uptime"), h("dd", {}, fmtUptime(s.uptime)),
          Object.entries(s.nets).filter(([, n]) => n.ip.length).map(([k, n]) => [h("dt", {}, k), h("dd", {}, n.ip.join(", ") + (n.speed ? ` · ${n.speed} Mb/s` : ""))]),
          h("dt", {}, "Swap"), h("dd", {}, `${fmtBytes(s.swap.used)} / ${fmtBytes(s.swap.total)}`),
          h("dt", {}, "Web users online"), h("dd", {}, s.sessions)))));
}

function fanTile(f, tile) {
  if (!f || f.rpm == null) return tile("fan", "Fan", "—", null, "No fan found", ["mute", "None"]);
  const lvl = f.rpm === 0 ? (f.pwm ? ["crit", "Stopped?"] : ["mute", "Off"]) : f.pwm >= 90 ? ["warn", "Max"] : f.pwm >= 50 ? ["good", "Cooling"] : ["good", "Quiet"];
  return tile("fan", "Fan", num("fan", f.rpm), "rpm",
    h("span", {}, `Power ${f.pwm ?? "?"}%`, h("span", { class: "fanbar" }, h("i", { style: `width:${f.pwm || 0}%` }))), lvl);
}

/* Line/area chart: one y-axis, 2px lines, gradient fill, nice ticks, crosshair + tooltip.
   Drawn at the real pixel width (cached in chartW) so axis text is never stretched. */
let chartW = 0, chartHover = null;   // chartHover: title of the chart being hovered/scrubbed (pauses live refresh)
const niceStep = (raw) => { const p = 10 ** Math.floor(Math.log10(raw)), f = raw / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p; };
function niceTicks(lo, hi, n, unit = 1) {   // unit: 1024^k for byte rates, so ticks land on round KB/MB values
  const step = niceStep(Math.max((hi - lo) / unit, 1e-9) / n) * unit;
  const a = Math.floor(lo / step) * step, b = Math.ceil(hi / step - 1e-9) * step, out = [];
  for (let v = a; v <= b + step / 2; v += step) out.push(+v.toFixed(6));
  return out;
}
const TIME_STEPS = [60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 14400, 21600, 43200, 86400, 172800, 259200, 432000, 604800];
function timeTicks(t0, t1, n) {
  const step = TIME_STEPS.find((s) => (t1 - t0) / s <= n) || 604800, off = new Date().getTimezoneOffset() * 60, out = [];
  for (let t = Math.ceil((t0 - off) / step) * step + off; t <= t1; t += step) out.push(t);
  return { ticks: out, step };
}
const fmtTick = (t, step) => step >= 86400 ? new Date(t * 1000).toLocaleDateString([], { month: "short", day: "numeric" })
  : new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
function syncChartWidth() {
  const c = document.querySelector(".chart");
  const w = c ? Math.round(c.clientWidth) : 0;
  if (w > 0 && Math.abs(w - chartW) > 1) { chartW = w; if (state.view === "admin") refreshAdmin(); }
}
addEventListener("resize", () => requestAnimationFrame(syncChartWidth));
document.addEventListener("pointerdown", (e) => {   // a tap outside a chart clears a pinned touch tooltip
  if (chartHover && !e.target.closest?.(".chart")) { chartHover = null; document.querySelectorAll(".chart").forEach((c) => c.dispatchEvent(new Event("pointerleave"))); }
});

function chartPanel(title, hist, series, opt, extra) {
  const W = chartW || 520, H = 176, id = "c" + title.replace(/\W/g, "");
  const pts = hist.filter((d) => d.gap || series.every((s) => d[s.key] != null));
  while (pts.length && pts[0].gap) pts.shift();
  while (pts.length && pts[pts.length - 1].gap) pts.pop();
  const real = pts.filter((d) => !d.gap);
  const vals = real.flatMap((d) => series.map((s) => d[s.key]));
  // y domain: fixed where the metric has natural bounds, otherwise padded around the data and snapped to nice ticks
  let lo = opt.min ?? 0, hi = opt.max;
  if (opt.fit && vals.length) { lo = Math.min(...vals); hi = Math.max(...vals); const m = Math.max((opt.fit - (hi - lo)) / 2, (hi - lo) * .15); lo -= m; hi += m; }
  if (hi == null) hi = Math.max(opt.floor ?? 1, ...vals) * 1.08;
  const unit = opt.bytes ? 1024 ** Math.max(0, Math.floor(Math.log(Math.max(hi, 1)) / Math.log(1024))) : 1;
  const yt = opt.ticks || niceTicks(lo, hi, 4, unit);
  const min = yt[0], max = yt[yt.length - 1];
  const tickLbl = (v) => (opt.tickFmt || opt.fmt)(v);
  const pad = { l: Math.max(...yt.map((v) => tickLbl(v).length)) * 6.2 + 12, r: 10, t: 10, b: 24 };
  const t0 = pts.length ? pts[0].t : 0, t1 = pts.length ? pts[pts.length - 1].t : 1, span = Math.max(t1 - t0, 1);
  const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
  const x = (t) => pad.l + ((t - t0) / span) * pw;
  const y = (v) => pad.t + (1 - (Math.min(Math.max(v, min), max) - min) / (max - min)) * ph;

  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("width", W); svg.setAttribute("height", H);
  svg.setAttribute("role", "img"); svg.setAttribute("aria-label", `${title} over the last ${fmtSpan(span)}`);
  let s = "<defs>" + series.map((se, i) => `<linearGradient id="${id}g${i}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${se.color}" stop-opacity="${series.length === 1 ? .28 : .16}"/><stop offset="1" stop-color="${se.color}" stop-opacity="0"/></linearGradient>`).join("") + "</defs>";
  yt.forEach((v, i) => {
    const yy = Math.round(y(v)) + .5;
    s += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${yy}" y2="${yy}" stroke="${i ? "var(--grid)" : "var(--border)"}" ${i ? 'stroke-dasharray="3 4"' : ""}/>`;
    s += `<text class="ax" x="${pad.l - 8}" y="${yy + 3.5}" text-anchor="end">${tickLbl(v)}</text>`;
  });
  if (pts.length > 1) {
    const { ticks, step } = timeTicks(t0, t1, Math.max(3, Math.floor(pw / 70)));
    for (const t of ticks) { const xx = x(t); if (xx < pad.l + 16 || xx > W - pad.r - 16) continue;
      s += `<line x1="${xx}" x2="${xx}" y1="${H - pad.b}" y2="${H - pad.b + 4}" stroke="var(--border)"/><text class="ax" x="${xx}" y="${H - 6}" text-anchor="middle">${fmtTick(t, step)}</text>`; }
  }
  // split into runs at gaps (the Pi was off), so lines don't bridge them
  const runs = [[]];
  for (const d of pts) d.gap ? runs.push([]) : runs[runs.length - 1].push(d);
  series.forEach((se, i) => {
    for (const run of runs) {
      if (!run.length) continue;
      const line = run.map((d, j) => `${j ? "L" : "M"}${x(d.t).toFixed(1)},${y(d[se.key]).toFixed(1)}`).join("") + (run.length === 1 ? "h1" : "");
      if (run.length > 1) s += `<path d="${line}L${x(run[run.length - 1].t).toFixed(1)},${y(min)}L${x(run[0].t).toFixed(1)},${y(min)}Z" fill="url(#${id}g${i})"/>`;
      s += `<path d="${line}" fill="none" stroke="${se.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
    }
  });
  const lastPt = real[real.length - 1];
  if (lastPt && state.range === "live") series.forEach((se) => { s += `<circle cx="${x(lastPt.t)}" cy="${y(lastPt[se.key])}" r="3.5" fill="${se.color}" stroke="var(--surface)" stroke-width="2"/>`; });
  s += `<g class="hov"></g>`;
  svg.innerHTML = s;

  const tip = h("div", { class: "tip", hidden: true });
  const show = (el, d) => {
    const g = el.querySelector(".hov"), tp = el.querySelector(".tip");
    if (!d) { g.innerHTML = ""; tp.hidden = true; return; }
    const xx = x(d.t);
    g.innerHTML = `<line x1="${xx}" x2="${xx}" y1="${pad.t}" y2="${H - pad.b}" stroke="var(--text-3)" stroke-dasharray="3 3"/>` +
      series.map((se) => `<circle cx="${xx}" cy="${y(d[se.key])}" r="4.5" fill="${se.color}" stroke="var(--surface)" stroke-width="2"/>`).join("");
    tp.hidden = false;
    tp.replaceChildren(h("div", { class: "when" }, span > 86400 ? new Date(d.t * 1000).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })
        : new Date(d.t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: span < 3600 ? "2-digit" : undefined })),
      ...series.map((se) => h("div", { class: "row" }, h("span", { class: "k", style: `background:${se.color}` }), h("span", {}, se.name), h("b", {}, opt.fmt(d[se.key])))));
    const sx = el.clientWidth / W, right = xx * sx + 14 + tp.offsetWidth < el.clientWidth;
    tp.style.left = (right ? xx * sx + 14 : xx * sx - 14 - tp.offsetWidth) + "px";
    tp.style.top = pad.t + "px";
  };
  const pick = (e) => {
    if (real.length < 2) return;
    const el = e.currentTarget, r = el.getBoundingClientRect(), t = t0 + (((e.clientX - r.left) * (W / r.width) - pad.l) / pw) * span;
    let lo2 = 0, hi2 = real.length - 1;   // binary search for the nearest sample
    while (hi2 - lo2 > 1) { const m = (lo2 + hi2) >> 1; real[m].t < t ? (lo2 = m) : (hi2 = m); }
    chartHover = title;
    show(el, Math.abs(real[lo2].t - t) <= Math.abs(real[hi2].t - t) ? real[lo2] : real[hi2]);
  };
  const wrap = h("div", { class: "chart", style: `height:${H}px`,
    onpointermove: pick, onpointerdown: pick,
    onpointerleave: (e) => { if (e.pointerType === "touch") return; chartHover = null; show(e.currentTarget, null); } }, svg, tip);
  requestAnimationFrame(syncChartWidth);
  return h("div", { class: "card panel" },
    h("h4", {}, title, h("span", { class: "r" }, series.length === 1 && lastPt ? h("span", { class: "now" }, opt.fmt(lastPt[series[0].key])) : state.range === "live" ? "last 6 min" : "")),
    series.length > 1 ? h("div", { class: "legend" }, series.map((se) => h("span", {}, h("i", { style: `background:${se.color}` }), se.name, lastPt ? h("b", {}, opt.fmt(lastPt[se.key])) : null))) : null,
    wrap, extra);
}

// ------------------------------------------------------------ admin: system (Pi controls)
let piData = null, piAt = 0, svcOpen = new Set();   // expanded service groups
async function loadPi() {
  try { piData = await api("admin/pi"); }
  catch (e) {   // the server hasn't been restarted since the Pi controls were added
    if (e.status !== 404) toast(e.message);
    piData = { hostname: statsData?.host || "", timezone: "", timezones: [], services: [], processes: [], eeprom: null, act_led: null, auto_updates: false, ntp: true, helper: 0, lock: { needs: "password", every_time: false } };
  }
  piAt = Date.now(); if (state.tab === "system") refreshAdmin();
  clearTimeout(tabTimer);
  if (state.view === "admin" && state.tab === "system") tabTimer = setTimeout(loadPi, 5000);   // processes + unlock countdown
}
// every change goes through here: the server asks for a passkey (or password) check first when needed
async function piDo(body, done) {
  try {
    const r = await api("admin/pi", { json: body });
    if (r.restarting) { toast("The dashboard is restarting…"); setTimeout(() => location.reload(), 4000); return; }
    if (r.lock) { piData = { ...piData, ...r }; piAt = Date.now(); }
    if (done) toast(done);
    refreshAdmin();
  } catch (e) { if (e.message !== "Cancelled") toast(e.message); }
}
function systemTab() {
  const d = sysData, p = piData;
  if (!d || !p) return h("div", { class: "muted" }, "Loading…");
  const job = d.job, up = d.updates, helperOld = d.helper && p.helper < 3;
  const act = (a, label, cls, confirmText) => h("button", { class: "btn " + (cls || ""), disabled: !d.helper || job.running, onclick: async () => {
    if (confirmText && (await modal({ title: label + "?", body: confirmText, confirm: label, danger: a === "reboot" || a === "shutdown" })) == null) return;
    try { await api("admin/action", { json: { action: a } }); toast(d.actions[a] + " started"); pollJob(); loadPi(); } catch (e) { if (e.message !== "Cancelled") toast(e.message); }
  } }, label);
  const sw = (on, onchange, disabled) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!on, disabled, onchange }));
  const row = (ic, title, desc, ctl) => h("div", { class: "set-row" }, h("span", { class: "set-ic" }, icon(ic)),
    h("div", { class: "grow" }, h("b", {}, title), h("div", { class: "small muted" }, desc)), ctl);
  const svcAct = async (s, verb) => {
    if (s.name === "NetworkManager" && (await modal({ title: "Restart the network?", body: "The Pi drops off the network for a few seconds; this page reconnects on its own.", confirm: "Restart" })) == null) return;
    if (s.name === "tailscaled" && (await modal({ title: "Restart Tailscale?", body: "Remote access drops for a few seconds. If you're connected over Tailscale or the public address, this page reconnects on its own.", confirm: "Restart" })) == null) return;
    piDo({ op: "service", name: s.name, verb }, `${s.label} ${verb === "start" ? "started" : "restarted"}`);
  };
  const svcRow = (s) => {
    const running = s.state === "active";
    return h("tr", {},
      h("td", {}, h("b", {}, s.label), h("div", { class: "small muted mono" }, s.name)),
      h("td", {}, running ? status("good", "Running") : s.state === "inactive" ? status("warn", "Stopped") : status("crit", s.state)),
      h("td", { style: "text-align:right;white-space:nowrap" },
        running ? h("button", { class: "btn ghost sm", disabled: helperOld, onclick: () => svcAct(s, "restart") }, icon("refresh"), "Restart")
          : h("button", { class: "btn sm primary", disabled: helperOld, onclick: () => svcAct(s, "start") }, "Start")));
  };
  const editHost = async () => {
    const r = await modal({ title: "Rename the Pi", input: p.hostname, confirm: "Rename",
      body: h("p", { class: "small muted" }, "Letters, digits and dashes. Devices that find the Pi by name (pi5.local, \\\\pi5) will need the new name; the IP address doesn't change."),
      onOk: (v) => api("admin/pi", { json: { op: "hostname", value: v } }).then((x) => { piData = { ...piData, ...x }; piAt = Date.now(); }) });
    if (r != null) { toast(`Renamed to ${piData.hostname}`); refreshAdmin(); }
  };
  const tzSel = h("select", { class: "input", style: "max-width:220px", disabled: helperOld,
    onchange: (e) => { const v = e.target.value; e.target.value = p.timezone; piDo({ op: "timezone", value: v }, "Time zone set to " + v); } },
    p.timezones.map((z) => h("option", { value: z, selected: z === p.timezone }, z.replace(/_/g, " "))));
  const ee = p.eeprom;
  const killProc = async (pr) => {
    const force = await modal({ title: `End ${pr.name}?`, confirm: "End process", danger: true,
      body: h("div", {}, h("p", {}, `Process ${pr.pid} (run by ${pr.user}) is asked to quit. Unsaved work in it is lost; a system service may be restarted by systemd.`)) });
    if (force == null) return;
    piDo({ op: "kill", pid: pr.pid }, `Asked ${pr.name} to quit`);
  };

  return h("div", { class: "grid" },
    !d.helper ? h("div", { class: "notice" }, icon("alert"), h("div", {}, "Admin actions are off because the privileged helper isn't installed. On the Pi, run ",
      h("code", {}, "sudo bash ~/rc-workspace/nas-web/setup.sh"), " once.")) : null,
    helperOld ? h("div", { class: "notice warn" }, icon("alert"), h("div", {}, "The new Pi controls need an updated helper. On the Pi, run ",
      h("code", {}, "sudo bash ~/rc-workspace/nas-web/setup.sh"), " once.")) : null,
    p.lock.every_time ? h("div", { class: "card panel lockbar" }, icon(p.lock.needs === "passkey" ? "key" : "lock"),
      h("div", { class: "grow" }, h("b", {}, p.lock.needs === "passkey" ? "Every change here asks for your passkey" : "Every change here asks for your password"),
        h("div", { class: "small muted" }, p.lock.needs === "passkey" ? "Power, updates, services and system settings each need their own Face ID, fingerprint or device PIN check."
          : "Passkeys only work on the secure https address, so here each change asks for your password instead."))) : null,
    h("div", { class: "grid g2" },
      h("div", { class: "grid" },
        h("div", { class: "card panel" }, h("h4", {}, icon("power"), "Power"),
        h("p", { class: "small muted", style: "margin:0 0 12px" }, `${p.hostname} has been up ${statsData ? fmtUptime(statsData.uptime) : "—"}.`),
        h("div", { style: "display:flex;gap:8px;flex-wrap:wrap" },
          act("reboot", "Reboot", "danger", "The NAS and this page will be offline for about a minute."),
          helperOld ? null : act("shutdown", "Shut down", "danger", "The Pi turns off. To start it again, press its power button or unplug and replug the power. You can't turn it back on from here."))),
      h("div", { class: "card panel" },
        h("h4", {}, icon("cpu"), "Bootloader firmware", h("span", { class: "r" }, !ee ? null : ee.update ? status("warn", "Update available") : status("good", "Up to date"))),
        ee ? h("dl", { class: "kv" }, h("dt", {}, "Installed"), h("dd", {}, ee.current || "—"), h("dt", {}, "Latest"), h("dd", {}, ee.latest || "—")) : h("div", { class: "muted small" }, "Couldn't read the firmware version."),
        h("p", { class: "small muted" }, "The Pi's built-in startup code. Updates fix boot, USB and power-management issues and take effect after a reboot."),
        ee && ee.update && !helperOld ? act("eeprom-update", "Install firmware update", "", "Stages the new bootloader; it's written on the next reboot. Don't unplug the Pi during that reboot.") : null)),
      h("div", { class: "card panel" }, h("h4", {}, icon("gear"), "Settings"),
        row("drive", "Name", h("span", { class: "mono" }, p.hostname), h("button", { class: "btn ghost sm", disabled: helperOld, onclick: editHost }, "Rename")),
        row("sun", "Time zone", p.ntp ? "Clock synced over the internet" : "Clock not synced", tzSel),
        row("shield", "Automatic security updates", "Installs security fixes every night. Other updates wait for you below.",
          sw(p.auto_updates, (e) => { const on = e.target.checked; e.target.checked = !on; piDo({ op: "auto_updates", value: on }, on ? "Automatic updates on" : "Automatic updates off"); }, helperOld)),
        p.act_led != null ? row("bulb", "Status light", "The green light on the Pi that blinks on disk activity. Turn it off for a dark room.",
          sw(p.act_led, (e) => { const on = e.target.checked; e.target.checked = !on; piDo({ op: "led", value: on }, on ? "Status light on" : "Status light off"); }, helperOld)) : null)),
      h("div", { class: "card panel" },
        h("h4", {}, "Software updates", h("span", { class: "r" }, up.packages.length ? status("warn", `${up.packages.length} available`) : status("good", "Up to date"))),
        up.reboot_required ? h("div", { class: "notice", style: "margin-bottom:12px" }, icon("alert"), "A reboot is needed to finish installing updates.") : null,
        h("div", { style: "display:flex;gap:8px;flex-wrap:wrap" },
          act("update", "Install updates", "primary", "Runs apt update and full-upgrade. Samba keeps running; some services may restart."),
          h("button", { class: "btn ghost", onclick: () => { sysData = null; refreshAdmin(); loadSystem(); } }, icon("refresh"), "Refresh")),
        up.packages.length ? h("div", { class: "scroll", style: "max-height:240px;overflow:auto;margin-top:12px" },
          h("table", { class: "tbl" }, h("tr", {}, h("th", {}, "Package"), h("th", {}, "Installed"), h("th", {}, "New")),
            up.packages.map((x) => h("tr", {}, h("td", {}, x.name), h("td", { class: "mono muted" }, x.old), h("td", { class: "mono" }, x.new))))) : null),
    job.action ? h("div", { class: "card panel" },
      h("h4", {}, d.actions[job.action] || job.action, h("span", { class: "r" }, job.running ? status("warn", "Running…") : job.rc === 0 ? status("good", "Finished") : status("crit", `Failed (exit ${job.rc})`))),
      h("pre", { class: "term" }, job.output || "Starting…")) : null,
    h("div", { class: "card panel" }, h("h4", {}, "Services"),
      [...new Set(p.services.map((x) => (x.group ??= "System")))].map((g) => {
        const list = p.services.filter((x) => x.group === g), down = list.filter((x) => x.state !== "active").length, open = svcOpen.has(g);
        return h("div", { class: "svc-group" + (open ? " open" : "") },
          h("button", { class: "svc-head", "aria-expanded": open, onclick: () => { open ? svcOpen.delete(g) : svcOpen.add(g); refreshAdmin(); } },
            icon("chevron", "i chev"), h("b", {}, g), h("span", { class: "small muted" }, `${list.length} service${list.length === 1 ? "" : "s"}`),
            h("span", { class: "r" }, down ? status("warn", `${down} not running`) : status("good", "All running"))),
          open ? h("table", { class: "tbl" }, list.map(svcRow)) : null);
      })),
    h("div", { class: "card panel" }, h("h4", {}, "Busiest processes", h("span", { class: "r" }, "updates every 5 s")),
      h("div", { class: "scroll" }, h("table", { class: "tbl procs" },
        h("tr", {}, h("th", {}, "Process"), h("th", {}, "User"), h("th", { class: "num" }, "CPU"), h("th", { class: "num" }, "Memory"), h("th", { class: "num" }, "Running for"), h("th", {})),
        p.processes.map((pr) => h("tr", {},
          h("td", {}, h("b", {}, pr.name), h("span", { class: "small muted mono" }, " " + pr.pid)),
          h("td", { class: "muted" }, pr.user), h("td", { class: "num" }, pr.cpu.toFixed(1) + "%"), h("td", { class: "num" }, fmtBytes(pr.mem)),
          h("td", { class: "num muted" }, fmtUptime(pr.age)),
          h("td", { style: "text-align:right" }, pr.self || helperOld ? null : h("button", { class: "btn ghost sm", onclick: () => killProc(pr) }, "End"))))))));
}
function pollJob() {
  clearInterval(jobTimer);
  jobTimer = setInterval(async () => {
    try {
      const j = await api("admin/job");
      if (sysData) sysData.job = j;
      if (state.tab === "system") refreshAdmin();
      if (!j.running) { clearInterval(jobTimer); loadSystem(); }
    } catch { /* during reboot the server goes away */ }
  }, 1000);
}

let usersCache = null;
const FOLDER_ACCESS = [["rw", "Can change files"], ["ro", "View & download only"]];
const gbOf = (bytes) => bytes ? +(bytes / 1024 ** 3).toFixed(2) : 0;
// the fields for a regular user's folder (in Add user and Make user)
function folderFields(shares, name, f) {
  const drive = h("select", { class: "input" }, shares.map((sh) => h("option", { value: sh.id, selected: (f?.share || "nas") === sh.id }, sh.name)));
  const path = h("input", { class: "input", placeholder: "e.g. " + (name || "alex"), value: f?.path || name || "", autocomplete: "off", spellcheck: false });
  path._auto = !f?.path;
  path.oninput = () => (path._auto = false);
  const mode = h("select", { class: "input" }, FOLDER_ACCESS.map(([v, l]) => h("option", { value: v, selected: (f?.mode || "rw") === v }, l)));
  const limit = h("input", { class: "input", type: "number", min: "0", step: "1", placeholder: "No limit", value: f?.limit ? gbOf(f.limit) : "" });
  const box = h("div", { class: "grid", style: "gap:10px" },
    h("div", { class: "grid g2 tight" }, h("label", { class: "field" }, "Drive", drive), h("label", { class: "field" }, "Folder", path)),
    h("div", { class: "grid g2 tight" }, h("label", { class: "field" }, "They can", mode), h("label", { class: "field" }, "Size limit (GB, optional)", limit)),
    h("div", { class: "small muted" }, "They only see this folder: no dashboard, tools, sharing or other folders. It's made if it doesn't exist."));
  return { box, path, value: () => ({ share: drive.value, path: path.value.trim().replace(/^\/+|\/+$/g, ""), mode: mode.value, limit_gb: +limit.value || 0 }) };
}
function usersTab() {
  if (!usersCache) { api("admin/users").then((u) => { usersCache = u; refreshAdmin(); }); return h("div", { class: "card panel" }, skel(4, "lines")); }
  const reload = async () => { usersCache = await api("admin/users"); refreshAdmin(); };
  const shares = usersCache.shares;
  const shareName = (id) => (shares.find((x) => x.id === id) || {}).name || id;
  const addUser = async () => {
    const n = h("input", { class: "input", autocomplete: "off" }), p = h("input", { class: "input", type: "password", autocomplete: "new-password" });
    const role = h("select", { class: "input" }, h("option", { value: "user" }, "User — only their own folder"), h("option", { value: "admin" }, "Admin — everything, incl. dashboard & terminal"));
    const ff = folderFields(shares, "", null);
    n.oninput = () => { if (ff.path._auto) ff.path.value = n.value.trim(); };
    role.onchange = () => (ff.box.hidden = role.value === "admin");
    await modal({ title: "Add user", confirm: "Add", body: h("div", { class: "grid", style: "gap:10px" }, h("label", { class: "field" }, "Username", n), h("label", { class: "field" }, "Password (8+ characters)", p), h("label", { class: "field" }, "Role", role), ff.box),
      onOk: () => api("admin/users", { json: { op: "add", name: n.value.trim(), password: p.value, role: role.value, folder: role.value === "admin" ? undefined : ff.value() } }) }) != null && reload();
  };
  // change one part of a user's folder setup, keeping the rest
  const setFolder = async (u, patch, msg) => {
    const f = { share: u.folder?.share || "nas", path: u.folder?.path || u.name, mode: u.folder?.mode || "rw", limit_gb: gbOf(u.folder?.limit), ...patch };
    try { await api("admin/users", { json: { op: "folder", name: u.name, folder: f } }); toast(msg); reload(); } catch (e) { toast(e.message); }
  };
  const chooseFolder = async (u) => {
    const r = await pickFolder(u.folder?.share || "nas", u.folder?.path || "", `Folder for ${u.name}`);
    if (!r) return;
    if (!r.path) return toast("Pick a folder inside the drive, not the whole drive");
    setFolder(u, { share: r.share, path: r.path }, `${u.name} now uses ${shareName(r.share)} › ${r.path}`);
  };
  const setLimit = async (u) => {
    const v = await modal({ title: `Size limit for ${u.name}`, body: "In GB. Empty or 0 means no limit. Uploads and moves that would go over it are refused.", input: u.folder?.limit ? String(gbOf(u.folder.limit)) : "", confirm: "Save" });
    if (v == null) return;
    const gb = parseFloat(v) || 0;
    setFolder(u, { limit_gb: gb }, gb ? `${u.name}: limited to ${gb} GB` : `${u.name}: no size limit`);
  };
  const makeUser = async (u) => {
    const ff = folderFields(shares, u.name, null);
    const r = await modal({ title: `Make ${u.name} a regular user?`, confirm: "Make user", body: h("div", { class: "grid", style: "gap:10px" },
      h("div", { class: "small" }, `${u.name} loses the dashboard, terminal, tools and every other folder, and only keeps this one:`), ff.box),
      onOk: () => api("admin/users", { json: { op: "role", name: u.name, role: "user", folder: ff.value() } }) });
    if (r != null) reload();
  };
  const you = (u) => u.name === state.me.user ? h("span", { class: "muted" }, " (you)") : null;
  const twofa = (u) => h("td", { class: "twofa" }, u.totp ? status("good", "On") : status(u.role === "admin" ? "warn" : "mute", "Off"), u.passkeys ? h("div", { class: "small muted" }, `${u.passkeys} passkey${u.passkeys === 1 ? "" : "s"}`) : null);
  const actions = (u) => h("td", { class: "acts", style: "text-align:right;white-space:nowrap" },
    u.name !== state.me.user ? h("button", { class: "btn ghost", onclick: async () => {
      if (u.role === "admin") return makeUser(u);
      if ((await modal({ title: `Make ${u.name} an admin?`, body: "Admins can see every folder and use the dashboard, terminal and all tools.", confirm: "Make admin" })) == null) return;
      try { await api("admin/users", { json: { op: "role", name: u.name, role: "admin" } }); reload(); } catch (e) { toast(e.message); }
    } }, u.role === "admin" ? "Make user" : "Make admin") : null,
    h("button", { class: "btn ghost", onclick: async () => {
      const r = await modal({ title: `Rename ${u.name}`, input: u.name, confirm: "Rename", onOk: (v) => api("admin/users", { json: { op: "rename", name: u.name, new_name: v } }) });
      if (r != null) { if (u.name === state.me.user) { state.me = await api("me"); render(); } reload(); toast(`Renamed to ${r}`); }
    } }, "Rename"),
    h("button", { class: "btn ghost", onclick: () => modal({ title: `Reset password for ${u.name}`, input: "", confirm: "Set password", onOk: (v) => api("admin/users", { json: { op: "reset", name: u.name, password: v } }).then(() => toast("Password updated")) }) }, "Reset password"),
    u.passkeys && u.name !== state.me.user ? h("button", { class: "btn ghost", onclick: async () => { if ((await modal({ title: `Remove ${u.name}'s passkeys?`, body: "Use this if a device with their passkey was lost. They can still sign in with their password.", confirm: "Remove", danger: true })) != null) { await api("admin/users", { json: { op: "clearpasskeys", name: u.name } }); reload(); } } }, "Clear passkeys") : null,
    u.totp && u.name !== state.me.user ? h("button", { class: "btn ghost", onclick: async () => { if ((await modal({ title: `Turn off 2FA for ${u.name}?`, body: "Use this if they lost their phone. They can sign in with just the password and set it up again.", confirm: "Turn off" })) != null) { await api("admin/users", { json: { op: "reset2fa", name: u.name } }); reload(); } } }, "Reset 2FA") : null,
    u.name !== state.me.user ? h("button", { class: "btn ghost danger", onclick: async () => { if ((await modal({ title: `Remove ${u.name}?`, body: "They will be signed out and can't sign in again.", confirm: "Remove", danger: true })) != null) { await api("admin/users", { json: { op: "delete", name: u.name } }); reload(); } } }, "Remove") : null);
  // admins first (you at the very top), then everyone else
  const admins = usersCache.users.filter((u) => u.role === "admin").sort((a, b) => (b.name === state.me.user) - (a.name === state.me.user) || a.name.localeCompare(b.name));
  const users = usersCache.users.filter((u) => u.role !== "admin");
  const adminCard = h("div", { class: "card panel admin-pin" },
    h("h4", {}, icon("shield"), "Administrators", h("span", { class: "r muted small", style: "font-weight:400" }, "Full access to every share, the dashboard and the terminal")),
    h("div", { class: "scroll" }, h("table", { class: "tbl stack" }, h("tr", {}, h("th", {}, "Admin"), h("th", {}, "2FA"), h("th", {})),
      admins.map((u) => h("tr", {},
        h("td", { class: "who" }, h("div", { class: "nmcell" }, h("div", { class: "avatar" }, u.name[0].toUpperCase()), h("div", {}, h("b", {}, u.name), you(u)))),
        twofa(u), actions(u))))));
  const folderCell = (u) => {
    const f = u.folder;
    return h("td", { class: "acc", "data-label": "Folder" },
      h("button", { class: "btn ghost sm", title: "Choose another folder", onclick: () => chooseFolder(u) }, icon("folder"),
        f ? `${shareName(f.share)} › ${f.path}` : "Choose a folder…"),
      f?.missing ? h("div", { class: "small", style: "color:var(--warn)" }, "This folder is missing") : null);
  };
  const userCard = h("div", { class: "card panel" },
    h("h4", {}, icon("users"), "Users", h("span", { class: "r" }, h("button", { class: "btn primary", onclick: addUser }, icon("plus"), "Add user"))),
    h("p", { class: "small muted", style: "margin:-4px 0 12px" }, "Each user only sees their own folder on this web page: no dashboard, terminal, tools or sharing. A passkey or 2FA is optional for them. Samba (Windows/Mac file sharing) and WebDAV don't work for these accounts."),
    users.length ? h("div", { class: "scroll" }, h("table", { class: "tbl stack" }, h("tr", {}, h("th", {}, "User"), h("th", {}, "Folder"), h("th", {}, "Access"), h("th", {}, "Limit"), h("th", {}, "2FA"), h("th", {})),
      users.map((u) => h("tr", {}, h("td", { class: "who" }, h("b", {}, u.name), you(u), u.online ? h("span", { class: "small", title: "Signed in now", style: "color:var(--good)" }, " ●") : null,
          h("div", {}, h("button", { class: "linkish small", onclick: () => { actUser = u.name; refreshAdmin(); $("#activity")?.scrollIntoView({ behavior: "smooth", block: "start" }); } }, "Activity →"))),
        folderCell(u),
        h("td", { class: "acc", "data-label": "Access" }, u.folder ? h("select", { class: "input sm", "aria-label": `${u.name}: access`, onchange: (e) => setFolder(u, { mode: e.target.value }, `${u.name}: ${FOLDER_ACCESS.find((a) => a[0] === e.target.value)[1].toLowerCase()}`) },
          FOLDER_ACCESS.map(([v, l]) => h("option", { value: v, selected: u.folder.mode === v }, l))) : h("span", { class: "muted" }, "—")),
        h("td", { class: "acc", "data-label": "Limit" }, u.folder ? h("button", { class: "btn ghost sm", onclick: () => setLimit(u) }, u.folder.limit ? `${gbOf(u.folder.limit)} GB` : "No limit") : h("span", { class: "muted" }, "—")),
        twofa(u),
        actions(u)))))
    : emptyState("users", "No other users yet", "Add an account for each person who should have their own folder. For a short read-only visit, a guest key is simpler."));
  return h("div", { class: "grid" }, adminCard, userCard);
}

let actCache = null;
let actUser = null, actKind = "all";
function activityTab() {
  if (!actCache) { api("admin/activity").then((a) => { actCache = a; refreshAdmin(); setTimeout(() => (actCache = null), 5000); }); return h("div", { class: "card panel", id: "activity" }, skel(5, "lines")); }
  const lbl = { login: "Signed in", "login-failed": "Failed sign-in", upload: "Uploaded", delete: "Deleted permanently", trash: "Moved to trash", restore: "Restored",
    "trash-delete": "Deleted from trash", "trash-empty": "Emptied trash", "trash-purge": "Trash cleanup", rename: "Renamed", move: "Moved", "new-folder": "Created folder",
    "download-folder": "Downloaded folder", "admin-action": "Ran", "password-changed": "Changed password", "link-create": "Created share link", "link-delete": "Revoked share link",
    "link-download": "Downloaded via link", backup: "Backup", settings: "Changed settings", "2fa-enabled": "Turned on 2FA", "2fa-disabled": "Turned off 2FA",
    "2fa-recovery-code-used": "Used a recovery code", "user-add": "Added user", "user-delete": "Removed user", "user-reset": "Reset password", "user-role": "Changed role",
    "user-shares": "Changed share access", "user-reset2fa": "Reset 2FA", terminal: "Opened terminal",
    "login-passkey": "Signed in with passkey", "passkey-added": "Added passkey", "passkey-delete": "Removed passkey", "passkey-rename": "Renamed passkey",
    "device-trusted": "Remembered a device", "account-locked": "Sign-ins paused (too many failures)", "reauth-failed": "Wrong password when confirming", "devices-forgotten": "Forgot remembered devices", "user-rename": "Renamed user", "user-clearpasskeys": "Cleared passkeys",
    "login-guest": "Opened with a guest key", "guest-create": "Made a guest key", "guest-revoke": "Revoked a guest key", "guest-extend": "Extended a guest key",
    "streams-pause": "Paused video copies", "streams-resume": "Resumed video copies", "streams-retry": "Retried video copies", "streams-scan": "Checked for new videos",
    import: "Imported from phone", archive: "Moved to archive", "backup-check": "Checked the backup", "weekly-summary": "Weekly summary", "import-add": "Added a phone", "import-remove": "Removed a phone" };
  const people = [...new Set(actCache.map((a) => a.user).filter(Boolean))].filter((u) => !u.startsWith("guest:") && !u.startsWith("link:") && u !== "-");
  const KINDS = { all: () => true, signins: (a) => a.action.startsWith("login") || ["account-locked", "reauth-failed", "terminal"].includes(a.action) || a.action.startsWith("reauth"),
    files: (a) => ["upload", "delete", "trash", "restore", "trash-delete", "trash-empty", "rename", "move", "new-folder", "download-folder", "import", "archive"].includes(a.action) || a.action.startsWith("dav-"),
    sharing: (a) => a.action.startsWith("link-") || a.action.startsWith("guest-") || a.action === "login-guest",
    problems: (a) => ["login-failed", "account-locked", "reauth-failed"].includes(a.action) || /FAILED/.test(a.detail || "") };
  const list = actCache.filter((a) => (!actUser || a.user === actUser) && KINDS[actKind](a));
  const seg = (cur, opts, set) => h("div", { class: "seg" }, opts.map(([v, l]) => h("button", { class: cur === v ? "on" : "", onclick: () => { set(v); refreshAdmin(); } }, l)));
  return h("div", { class: "card panel", id: "activity" }, h("h4", {}, "Activity", h("span", { class: "r" }, `${list.length} of ${actCache.length} events`)),
    h("div", { class: "act-filter" },
      seg(actKind, [["all", "Everything"], ["signins", "Sign-ins"], ["files", "Files"], ["sharing", "Sharing"], ["problems", "Problems"]], (v) => (actKind = v)),
      people.length > 1 ? seg(actUser || "", [["", "Everyone"], ...people.map((u) => [u, u])], (v) => (actUser = v || null)) : null),
    list.length ? h("div", { class: "scroll" }, h("table", { class: "tbl stack act" }, h("tr", {}, h("th", {}, "When"), h("th", {}, "User"), h("th", {}, "Action"), h("th", {}, "Details"), h("th", {}, "From")),
      list.slice(0, 200).map((a) => h("tr", {}, h("td", { class: "when muted", style: "white-space:nowrap" }, fmtAgo(a.t)), h("td", { class: "who" }, a.user),
        h("td", { class: "what" }, ["login-failed", "account-locked", "reauth-failed"].includes(a.action) || (a.action === "backup" && a.detail.startsWith("FAILED")) ? status("warn", lbl[a.action]) : a.action === "delete" || a.action === "trash-empty" ? h("span", { style: "color:var(--crit)" }, lbl[a.action]) : (lbl[a.action] || a.action)),
        h("td", { class: "det", style: "word-break:break-all" }, a.detail), h("td", { class: "ip mono muted" }, a.ip))))) : h("div", { class: "muted" }, "Nothing matches."));
}

// ------------------------------------------------------------ admin: history
let histData = null;
async function loadHistory() {
  const r = state.range;
  try { const d = await api(`admin/history?range=${r}`); histData = { range: r, points: d.points }; if (state.tab === "overview") refreshAdmin(); } catch (e) { toast(e.message); }
  clearInterval(tabTimer); tabTimer = setInterval(() => state.view === "admin" && state.tab === "overview" && state.range !== "live" && loadHistory(), 60000);
}

// ------------------------------------------------------------ admin: storage
let storData = null, usage = { share: "nas", path: "", data: null, loading: false };
let streamData = null, streamTimer = null;
async function loadStreams() {
  clearTimeout(streamTimer);
  try { streamData = await api("admin/streams"); } catch {}
  if (state.view !== "admin" || state.tab !== "storage") return;
  refreshAdmin();
  if (streamData?.current) streamTimer = setTimeout(loadStreams, 3000);
}
async function streamOp(op) { try { streamData = await api("admin/streams", { json: { op } }); refreshAdmin(); setTimeout(loadStreams, 1500); } catch (e) { toast(e.message); } }
function streamsCard() {
  const s = streamData;
  if (!s) return null;
  const c = s.current, total = s.done + s.skipped + s.failed.length + s.todo + (c ? 1 : 0);
  const holdTxt = s.hold === "hot" ? `Cooling down (${Math.round(s.temp)} °C)` : s.hold === "schedule" ? "Waiting for night" : null;
  const lvl = !s.available ? ["warn", "ffmpeg not installed"] : s.paused ? ["mute", "Paused"] : holdTxt && (c || s.todo) ? ["mute", holdTxt] : c ? ["warn", "Converting"] : ["good", "Up to date"];
  const cfg = s.settings || {};
  const hourSel = (v) => h("select", { class: "input" }, Array.from({ length: 24 }, (_, i) => h("option", { value: i, selected: i === v }, `${String(i).padStart(2, "0")}:00`)));
  const maxT = h("input", { class: "input", type: "number", min: 55, max: s.top || 85, value: cfg.max_temp });
  const resT = h("input", { class: "input", type: "number", min: 45, max: 82, value: cfg.resume_temp });
  const night = h("input", { type: "checkbox", checked: !!cfg.night_only });
  const sh = hourSel(cfg.start_hour), eh = hourSel(cfg.end_hour);
  const saveCfg = async () => { try { streamData = await api("admin/streams", { json: { op: "settings", max_temp: +maxT.value, resume_temp: +resT.value, night_only: night.checked, start_hour: +sh.value, end_hour: +eh.value } }); toast("Saved"); refreshAdmin(); } catch (e) { toast(e.message); } };
  return h("div", { class: "card panel" },
    h("h4", {}, "Video streaming copies", h("span", { class: "r" }, status(...lvl))),
    h("p", { class: "small muted", style: "margin:0 0 10px" }, "Big phone videos (4K, HDR) stall over Wi-Fi and the internet. The Pi makes a small 1080p copy of each in the background; the player uses it, with a switch to the original."),
    !s.available ? h("div", { class: "notice" }, icon("alert"), h("div", {}, "Needs ffmpeg. On the Pi, run ", h("code", {}, "sudo bash ~/rc-workspace/nas-web/setup.sh --no-update"), " once.")) : [
      h("dl", { class: "kv" },
        h("dt", {}, "Ready"), h("dd", {}, `${s.done} cop${s.done === 1 ? "y" : "ies"} · ${fmtBytes(s.bytes)}`),
        h("dt", {}, "Waiting"), h("dd", {}, s.paused ? `${s.todo || "—"} (paused)` : String(s.todo)),
        s.skipped ? [h("dt", {}, "Fine as they are"), h("dd", {}, String(s.skipped))] : null,
        s.last_scan ? [h("dt", {}, "Last check"), h("dd", {}, fmtAgo(s.last_scan))] : null),
      c ? h("div", { class: "storage-row", style: "margin-top:10px" }, h("div", { class: "t" }, h("span", { class: "nm" }, c.name), h("span", { class: "muted" }, (c.held ? "on hold · " : "") + Math.round(c.progress * 100) + "%")),
        h("div", { class: "bar" }, h("i", { style: `width:${Math.max(1, c.progress * 100)}%` }))) : null,
      s.failed.length ? h("div", { class: "notice crit", style: "margin-top:10px" }, icon("alert"), h("div", {}, `${s.failed.length} couldn't be converted: `, s.failed.map((f) => f.name).join(", "),
        h("div", { class: "small muted" }, s.failed[0].error))) : null,
      h("div", { style: "display:flex;gap:8px;flex-wrap:wrap;margin-top:12px" },
        h("button", { class: "btn", onclick: () => streamOp(s.paused ? "resume" : "pause") }, icon(s.paused ? "play" : "pause"), s.paused ? "Resume" : "Pause"),
        !c && !s.paused ? h("button", { class: "btn", onclick: () => streamOp("scan") }, icon("refresh"), "Check for new videos") : null,
        s.failed.length ? h("button", { class: "btn", onclick: () => streamOp("retry") }, icon("restore"), "Retry failed") : null),
      h("details", { style: "margin-top:12px" }, h("summary", {}, "Heat & schedule"),
        h("div", { class: "grid g2 tight", style: "margin-top:10px" },
          h("label", { class: "field" }, "Hold conversions when the CPU reaches (°C)", maxT),
          h("label", { class: "field" }, "Continue once it's back under (°C)", resT)),
        h("label", { class: "check", style: "margin-top:10px" }, night, "Only convert at night"),
        h("div", { class: "grid g2 tight", style: "margin-top:10px" }, h("label", { class: "field" }, "From", sh), h("label", { class: "field" }, "Until", eh)),
        h("p", { class: "small muted" }, `A held conversion is frozen in place, not restarted, so no work is lost. The limit stays at least 2 °C under the overheating alert (${(s.top || 78) + 2} °C), so conversions never keep the Pi in alert. A restart of the dashboard doesn't stop a conversion either.`),
        h("button", { class: "btn primary", onclick: saveCfg }, "Save"))]);
}
async function loadStorage(refresh) {
  loadStreams();
  try { storData = await api("admin/storage" + (refresh ? "?refresh=1" : "")); } catch (e) { toast(e.message); }
  if (state.tab === "storage") refreshAdmin();
  if (!usage.data && !usage.loading) loadUsage();
}
async function loadUsage(refresh) {
  usage.loading = true; if (state.tab === "storage") refreshAdmin();
  try { usage.data = await api(`admin/usage?share=${usage.share}&path=${encodeURIComponent(usage.path)}${refresh ? "&refresh=1" : ""}`); usage.error = null; }
  catch (e) { usage.data = null; usage.error = e.message; }
  usage.loading = false; if (state.tab === "storage") refreshAdmin();
}
async function adminAction(a, confirmText, label) {
  if (confirmText && (await modal({ title: (label || a) + "?", body: confirmText, confirm: label || "OK" })) == null) return false;
  try {
    await api("admin/action", { json: { action: a } }); toast((sysData?.actions?.[a] || a) + " started");
    let fails = 0;
    const poll = setInterval(async () => {
      if (!state.me || ++fails > 120) return clearInterval(poll);   // signed out, or the server's gone for good
      try { const j = await api("admin/job"); fails = 0; if (storData) storData.job = j; if (sysData) sysData.job = j; refreshAdmin();
        if (!j.running) { clearInterval(poll); loadStorage(); loadShares().then(() => render()); } } catch {}
    }, 1000);
    return true;
  } catch (e) { toast(e.message); return false; }
}
// eject from the Storage page or from the drive's own file view
async function ejectDrive(sid) {
  const usb = sid === "usb";
  const moving = (state.transfers || []).some((t) => (t.status === "running" || t.status === "queued") && (t.src_share === sid || t.dst_share === sid));
  if (moving) return toast("A move to or from this drive is still running. Wait for it or cancel it first.");
  const started = await adminAction(usb ? "eject-usb" : "eject-sd",
    usb ? "Finishes writing, unmounts the drive and powers it off so you can unplug it. Anyone using the usb share is disconnected."
        : "Finishes writing and unmounts the card so you can take it out. Anyone using the sd share is disconnected. Put it back in and it mounts by itself.",
    "Eject");
  if (started && state.view === "files" && state.share === sid) {
    let tries = 0;
    const poll = setInterval(async () => { if (!state.me || ++tries > 120) return clearInterval(poll); const j = await api("admin/job").catch(() => null);
      if (j && !j.running) { clearInterval(poll); if (j.rc === 0) { toast(usb ? "Safe to unplug the USB drive" : "Safe to remove the SD card"); go("nas"); } else toast((j.output || "").trim().split("\n").slice(-3).join(" ")); } }, 1000);
  }
}
const helperNotice = (what) => h("div", { class: "notice" }, icon("alert"), h("div", {}, `${what} needs the updated admin helper. On the Pi, run `, h("code", {}, "sudo bash ~/rc-workspace/nas-web/setup.sh --no-update"), " once."));
function storageTab() {
  const d = storData;
  if (!d) return skelCards();
  const sm = d.smart, usb = d.usb, job = d.job;
  const usbShare = d.shares.find((x) => x.id === "usb");
  const usbJob = job && (job.action === "mount-usb" || job.action === "eject-usb") ? job : null;
  const drives = h("div", { class: "card panel" },
    h("h4", {}, "Drive health", h("span", { class: "r" }, h("button", { class: "btn ghost", onclick: () => { storData = null; refreshAdmin(); loadStorage(true); } }, icon("refresh"), "Check now"))),
    sm.error === "helper" ? helperNotice("Reading drive health") : sm.error ? h("div", { class: "notice" }, icon("alert"), h("div", {}, sm.error === "smartmontools is not installed" ? ["smartmontools isn't installed yet. Run ", h("code", {}, "sudo bash ~/rc-workspace/nas-web/setup.sh --no-update"), "."] : sm.error)) : null,
    sm.drives.map((x) => {
      const lvl = x.problems.length ? ["crit", "Problem"] : x.unsupported ? ["mute", "No health data"] : x.passed === false ? ["crit", "Failing"] : ["good", "Healthy"];
      const kv = [["Device", x.device + (x.protocol ? ` · ${x.protocol}` : "")], x.capacity && ["Capacity", fmtBytes(x.capacity)], x.temp != null && ["Temperature", `${x.temp} °C`],
        x.used_pct != null && ["Life used", `${x.used_pct}%`], x.spare != null && ["Spare blocks", `${x.spare}% (warns at ${x.spare_threshold}%)`],
        x.hours != null && ["Powered on", x.hours > 48 ? `${Math.round(x.hours / 24)} days (${x.hours} h)` : `${x.hours} h`], x.written && ["Data written", fmtBytes(x.written)],
        x.media_errors != null && ["Media errors", String(x.media_errors)], x.unsafe_shutdowns != null && ["Unsafe shutdowns", String(x.unsafe_shutdowns)]].filter(Boolean);
      return h("div", { class: "drive" },
        h("div", { class: "drive-h" }, icon(x.device.includes("nvme") ? "drive" : "usb"), h("b", {}, x.model || x.device), h("span", { class: "r" }, status(...lvl))),
        x.problems.length ? h("div", { class: "notice crit" }, icon("octagon"), h("div", {}, x.problems.join("; "), ". Make sure your backup is current.")) : null,
        x.unsupported ? h("div", { class: "small muted" }, x.unsupported) : null,
        x.used_pct != null ? h("div", { class: "lifebar" }, h("div", { class: "small muted" }, "Wear"), h("div", { class: "bar" + (x.used_pct >= 90 ? " crit" : x.used_pct >= 70 ? " warn" : "") }, h("i", { style: `width:${Math.max(1, x.used_pct)}%` }))) : null,
        h("dl", { class: "kv" }, kv.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])));
    }),
    !sm.error && !sm.drives.length ? h("div", { class: "muted" }, "No drives found.") : null);
  const usbCard = h("div", { class: "card panel" },
    h("h4", {}, "USB archive drive", h("span", { class: "r" }, usb.mounted ? status("good", "Connected") : usb.present ? status("warn", "Plugged in, not mounted") : status("mute", "Not plugged in"))),
    usb.mounted && usbShare ? h("div", { class: "storage-row" }, h("div", { class: "t" }, h("span", {}, h("b", {}, usbShare.name), " ", h("span", { class: "muted small" }, usbShare.path)), h("span", { class: "muted" }, `${fmtBytes(usbShare.used)} / ${fmtBytes(usbShare.total)}`)),
      h("div", { class: "bar" }, h("i", { style: `width:${usbShare.used / usbShare.total * 100}%` }))) : h("p", { class: "small muted" }, usb.present ? "The drive is plugged in. Mount it to use it." : "Plug the USB drive into the Pi, then press Mount. While it's unplugged, the usb share refuses connections so nothing gets saved to the wrong disk."),
    h("div", { style: "display:flex;gap:8px;flex-wrap:wrap;margin-top:12px" },
      h("button", { class: "btn", disabled: usb.mounted || job?.running || !d.helper, onclick: () => adminAction("mount-usb") }, icon("usb"), "Mount"),
      h("button", { class: "btn", disabled: !usb.mounted || job?.running || d.helper < 2, onclick: () => ejectDrive("usb") }, icon("eject"), "Eject safely")),
    d.helper < 2 ? h("div", { style: "margin-top:12px" }, helperNotice("Safe eject")) : null,
    usbJob ? h("pre", { class: "term", style: "margin-top:12px" }, usbJob.output || "…") : null);
  const sd = d.sd || {}, sdShare = d.shares.find((x) => x.id === "sd");
  const sdJob = job && (job.action === "mount-sd" || job.action === "eject-sd") ? job : null;
  const sdCard = sdShare ? h("div", { class: "card panel" },
    h("h4", {}, "SD card", h("span", { class: "r" }, sd.mounted ? status("good", "Connected") : sd.present ? status("warn", "Inserted, not mounted") : status("mute", "Not inserted"))),
    sd.mounted ? h("div", { class: "storage-row" }, h("div", { class: "t" }, h("span", {}, h("b", {}, sdShare.name), " ", h("span", { class: "muted small" }, sdShare.path)), h("span", { class: "muted" }, `${fmtBytes(sdShare.used)} / ${fmtBytes(sdShare.total)}`)),
      h("div", { class: "bar" }, h("i", { style: `width:${sdShare.used / sdShare.total * 100}%` })))
      : h("p", { class: "small muted" }, sd.present ? "The card is in. Mount it to use it." : "Put the card in the Pi's SD slot; it mounts by itself. While it's out, the sd share refuses connections."),
    h("div", { style: "display:flex;gap:8px;flex-wrap:wrap;margin-top:12px" },
      h("button", { class: "btn", disabled: sd.mounted || !sd.present || job?.running || d.helper < 4, onclick: () => adminAction("mount-sd") }, icon("sdcard"), "Mount"),
      h("button", { class: "btn", disabled: !sd.mounted || job?.running || d.helper < 4, onclick: () => ejectDrive("sd") }, icon("eject"), "Eject safely")),
    d.helper < 4 ? h("div", { style: "margin-top:12px" }, helperNotice("Mounting and ejecting the SD card")) : null,
    sdJob ? h("pre", { class: "term", style: "margin-top:12px" }, sdJob.output || "…") : null) : null;
  // four sections instead of one long page
  const subs = [["space", "Space", "treemap"], ["drives", "Drives", "drive"], ["cleanup", "Clean up", "archive"], ["media", "Media", "vid"]];
  const sub = subs.some(([k]) => k === state.sub) ? state.sub : "space";
  const arcN = arcData?.result?.count || 0, dupN = dupData?.count || 0;
  const badge = { cleanup: arcN + dupN ? fmtBytes((arcData?.result?.total || 0) + (dupData?.wasted || 0)) : null,
    drives: sm.drives.some((x) => x.problems.length) ? "!" : null, media: streamData?.current ? "●" : null };
  const nav = h("div", { class: "seg subnav", role: "tablist", "aria-label": "Storage sections" }, subs.map(([k, l, ic]) =>
    h("button", { class: sub === k ? "on" : "", role: "tab", "aria-selected": sub === k, onclick: () => go("admin/storage/" + k) }, icon(ic), l,
      badge[k] ? h("span", { class: "sb" }, badge[k]) : null)));
  const body = sub === "drives" ? [h("div", { class: "grid g2" }, drives, usbCard), sdCard]
    : sub === "cleanup" ? [archiveCard(), dupesCard()]
    : sub === "media" ? [streamsCard(), libCard()]
    : [spaceCard(d), quotasCard()];
  return h("div", { class: "grid" }, nav, h("div", { class: "grid sub-body", "data-sub": sub }, body));
}

// ------------------------------------------------------------ admin: storage map (treemap + file types)
const FILE_TYPES = { photos: "jpg jpeg png gif webp heic heif bmp tif tiff raw dng cr2 cr3 nef arw orf rw2 avif svg psd", videos: "mp4 mov m4v mkv avi webm mts m2ts 3gp wmv mpg mpeg ts flv",
  music: "mp3 m4a aac flac wav ogg opus wma aiff alac mid", documents: "pdf doc docx odt rtf txt md xls xlsx ods csv ppt pptx odp pps ppsx key pages numbers hwp hwpx epub",
  archives: "zip rar 7z tar gz tgz bz2 xz zst iso dmg img apk ipa exe msi deb pkg" };
const TYPE_NAME = { photos: "Photos", videos: "Videos", music: "Music", documents: "Documents", archives: "Archives", other: "Other" };
const fileType = (n) => { const e = ext(n); for (const [t, v] of Object.entries(FILE_TYPES)) if (v.split(" ").includes(e)) return t; return "other"; };
// squarified treemap (Bruls, Huizing & van Wijk): rows of tiles kept as close to square as possible
function squarify(items, x, y, w, hh) {
  const out = [], worst = (row, side) => { const s = row.reduce((a, r) => a + r.v, 0), mx = Math.max(...row.map((r) => r.v)), mn = Math.min(...row.map((r) => r.v)); return Math.max(side * side * mx / (s * s), s * s / (side * side * mn)); };
  let rest = items.filter((r) => r.v > 0);
  while (rest.length) {
    const side = Math.min(w, hh);
    let row = [rest[0]], best = worst(row, side), i = 1;
    for (; i < rest.length; i++) { const cand = row.concat(rest[i]), wv = worst(cand, side); if (wv > best) break; row = cand; best = wv; }
    const sum = row.reduce((a, r) => a + r.v, 0);
    if (w >= hh) { const cw = sum / hh; let cy = y; for (const r of row) { const rh = r.v / cw; out.push({ ...r, x0: x, y0: cy, w: cw, h: rh }); cy += rh; } x += cw; w -= cw; }
    else { const rh = sum / w; let cx = x; for (const r of row) { const rw = r.v / rh; out.push({ ...r, x0: cx, y0: y, w: rw, h: rh }); cx += rw; } y += rh; hh -= rh; }
    rest = rest.slice(row.length);
  }
  return out;
}
function zoomInto(el, then) {   // the clicked tile grows to fill the map, the others fade, then the folder opens
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return then();
  el.parentElement.classList.add("zooming"); el.classList.add("grow");
  Object.assign(el.style, { left: "0%", top: "0%", width: "100%", height: "100%" });
  setTimeout(then, 330);
}
function typeBar(types, total) {
  const ent = Object.entries(types || {}).filter(([, b]) => b > 0).sort((a, b) => b[1] - a[1]);
  if (!ent.length || !total) return null;
  return h("div", { class: "types" },
    h("div", { class: "type-bar" }, ent.map(([t, b]) => h("i", { class: "t-" + t, style: `width:${Math.max(0.6, b / total * 100)}%`, title: `${TYPE_NAME[t] || t}: ${fmtBytes(b)}` }))),
    h("div", { class: "legend small" }, ent.map(([t, b]) => h("span", {}, h("i", { class: "t-" + t }), TYPE_NAME[t] || t, " ", h("b", {}, fmtBytes(b))))));
}
function treemap(u, nav) {
  const items = u.items.filter((x) => x.size > 0);
  if (!items.length) return h("div", { class: "muted", style: "padding:20px 0" }, "Empty folder.");
  const W = 1000, H = innerWidth < 700 ? 1000 : 430, total = items.reduce((a, x) => a + x.size, 0);
  const rects = squarify(items.map((it) => ({ it, v: it.size / total * W * H })), 0, 0, W, H);
  let di = 0;
  return h("div", { class: "tmap", style: `aspect-ratio:${W} / ${H}` }, rects.map((r, i) => {
    const it = r.it, big = r.w > 110 && r.h > 54, mid = r.w > 56 && r.h > 26;
    const shade = it.dir ? Math.max(52, 88 - (di++) * 6) : null;   // folders: coloured by what fills them most
    const cls = "tm" + (it.dir ? " dir t-" + (it.type || "other") : it.other ? " other" : " t-" + fileType(it.name));
    return h(it.dir ? "button" : "div", { class: cls, title: `${it.name} · ${fmtBytes(it.size)}${it.dir ? ` · ${it.files.toLocaleString()} files` : ""}`,
      style: `left:${r.x0 / W * 100}%;top:${r.y0 / H * 100}%;width:${r.w / W * 100}%;height:${r.h / H * 100}%;--i:${Math.min(i, 18)}${shade ? `;--p:${shade}%` : ""}`,
      onclick: it.dir ? (ev) => zoomInto(ev.currentTarget, () => nav(join(usage.path, it.name))) : null },
      mid ? h("span", { class: "tm-l" }, it.dir && big ? icon("folder", "i xs") : null, h("b", {}, it.name),
        big ? h("small", {}, `${fmtBytes(it.size)} · ${Math.round(it.size / u.size * 100)}%`) : null) : null);
  }));
}
function spaceCard(d) {
  const u = usage.data, parts = usage.path ? usage.path.split("/") : [];
  const nav = (p) => { usage.path = p; usage.data = null; loadUsage(); };
  const mode = localGet("spaceView") === "list" ? "list" : "map";
  const setMode = (m) => { localSet("spaceView", m); refreshAdmin(); };
  const list = () => h("div", { class: "usage" }, u.items.map((it) => h("div", { class: "urow" + (it.dir ? " dir" : ""), onclick: it.dir ? () => nav(join(usage.path, it.name)) : null },
    h("span", { class: "ficon " + (it.dir ? "dir" : it.other ? "file" : kind(it.name)) }, icon(it.dir ? "folder" : it.other ? "more" : kind(it.name))),
    h("div", { class: "grow" }, h("div", { class: "t" }, h("span", { class: "nm" }, it.name), h("span", { class: "muted" }, fmtBytes(it.size))),
      h("div", { class: "bar" }, h("i", { style: `width:${u.size ? Math.max(0.5, it.size / u.size * 100) : 0}%` }))))));
  return h("div", { class: "card panel space-card" },
    h("h4", {}, "What's using space", h("span", { class: "r" },
      h("div", { class: "seg" }, d.shares.filter((x) => x.mounted).map((x) => h("button", { class: usage.share === x.id ? "on" : "", onclick: () => { usage.share = x.id; nav(""); } }, x.name))),
      h("div", { class: "seg", role: "group", "aria-label": "View" }, [["map", "treemap", "Map"], ["list", "list", "List"]].map(([k, ic, l]) =>
        h("button", { class: mode === k ? "on" : "", title: l, "aria-label": l, onclick: () => setMode(k) }, icon(ic)))),
      h("button", { class: "btn ghost icon", "aria-label": "Rescan", title: "Rescan", onclick: () => loadUsage(true) }, icon("refresh")))),
    h("nav", { class: "crumbs small" }, h("button", { onclick: () => nav("") }, (d.shares.find((x) => x.id === usage.share) || {}).name),
      parts.map((p, i) => [h("span", { class: "sep" }, "/"), h("button", { onclick: () => nav(parts.slice(0, i + 1).join("/")) }, p)]),
      u ? h("button", { class: "btn ghost sm", style: "margin-left:8px", onclick: () => setQuota(usage.share, usage.path) }, icon("lock"), "Size limit…") : null),
    usage.loading && !u ? skel(1, "block") : usage.error ? h("div", { class: "muted" }, usage.error) : u ? [
      h("div", { class: "space-sum" }, h("b", {}, fmtBytes(u.size)), h("span", { class: "small muted" }, ` in ${u.files.toLocaleString()} files · scanned ${fmtAgo(u.scanned)}`,
        u.trash ? [" · ", h("a", { href: "#trash/" + usage.share }, `Trash: ${fmtBytes(u.trash)}`)] : null)),
      typeBar(u.types, u.size),
      u.items.length ? (mode === "map" ? treemap(u, nav) : list()) : h("div", { class: "muted" }, "Empty folder."),
      h("div", { class: "space-foot small" }, mode === "map" ? h("span", { class: "muted" }, "Tap a folder to look inside.") : null,
        h("a", { href: "#" + join(usage.share, usage.path) }, "Open this folder in Files →"))] : null);
}

// ------------------------------------------------------------ admin: archive suggestions (Clean up)
let arcData = null, arcTimer = null;
const arcSel = new Set();
async function loadArchive() {
  clearTimeout(arcTimer);
  try { arcData = await api("admin/archive"); } catch {}
  if (state.view === "admin" && state.tab === "storage") refreshAdmin();
  if (arcData?.running) arcTimer = setTimeout(loadArchive, 1500);
}
function archiveCard() {
  const d = arcData;
  if (!d) return h("div", { class: "card panel" }, skel(3, "lines"));
  const r = d.result, c = d.settings, items = r?.items || [];
  for (const p of [...arcSel]) if (!items.some((i) => i.path === p)) arcSel.delete(p);
  const picked = items.filter((i) => arcSel.has(i.path)), pickedSize = picked.reduce((a, i) => a + i.size, 0);
  const months = h("input", { class: "input sm", type: "number", min: 1, max: 120, value: c.months, style: "width:76px" });
  const mb = h("input", { class: "input sm", type: "number", min: 1, value: c.min_mb, style: "width:90px" });
  const to = h("select", { class: "input sm" }, d.targets.map((t) => h("option", { value: t.id }, `${t.name} (${fmtBytes(t.free)} free)`)));
  const toggle = (p) => { arcSel.has(p) ? arcSel.delete(p) : arcSel.add(p); refreshAdmin(); };
  const scan = async () => { try { await api("admin/archive", { json: { op: "settings", months: +months.value, min_mb: +mb.value } }); setTimeout(loadArchive, 300); } catch (e) { toast(e.message); } };
  const move = async () => {
    const t = d.targets.find((x) => x.id === to.value);
    if (!t || !picked.length) return;
    if ((await modal({ title: `Move ${picked.length} item${picked.length === 1 ? "" : "s"} to ${t.name}?`, confirm: "Move",
      body: h("div", {}, h("p", {}, `${fmtBytes(pickedSize)} moves off the NAS and keeps its folders, e.g. NAS › ${picked[0].path} becomes ${t.name} › ${picked[0].path}.`),
        h("p", { class: "small muted" }, "It copies first, checks the copy, and only then removes the original. You can move things back any time.")),
      onOk: async () => { const res = await api("admin/archive", { json: { op: "move", to: t.id, paths: picked.map((i) => i.path) } }); res.jobs.forEach(addTransfer); } })) == null) return;
    arcSel.clear(); toast("Moving in the background"); setTimeout(loadArchive, 1500);
  };
  return h("div", { class: "card panel" },
    h("h4", {}, "Archive suggestions", h("span", { class: "r" }, d.running ? status("warn", "Looking…") : r ? status(items.length ? "warn" : "good", items.length ? `${fmtBytes(r.total)} could move` : "Nothing old") : null)),
    h("p", { class: "small muted", style: "margin:-4px 0 12px" }, "Big folders and files on the NAS that haven't changed in a long time and weren't opened here since. Move them to the archive drive to keep the fast NVMe for what you use. Opening files over Samba can't be seen, so double-check before moving."),
    h("div", { class: "arc-cfg small" }, "Older than", months, "months, at least", mb, "MB", h("button", { class: "btn sm", onclick: scan, disabled: d.running }, icon("refresh"), "Look again"),
      r ? h("span", { class: "muted" }, `checked ${fmtAgo(r.t)}`) : null),
    items.length ? h("div", { class: "arc-list" }, items.slice(0, 80).map((i) => h("label", { class: "arc-row" + (arcSel.has(i.path) ? " sel" : "") },
      h("input", { type: "checkbox", checked: arcSel.has(i.path), onchange: () => toggle(i.path) }),
      h("span", { class: "ficon " + (i.dir ? "dir" : kind(i.path)) }, icon(i.dir ? "folder" : kind(i.path))),
      h("span", { class: "grow" }, h("b", {}, i.path.split("/").pop()), h("small", { class: "muted" }, `/${i.path} · ${i.dir ? `${i.files} files · ` : ""}last touched ${fmtDate(i.newest)}`)),
      h("b", { class: "arc-sz" }, fmtBytes(i.size))))) : r && !d.running ? h("div", { class: "muted small", style: "padding:8px 0" }, `Nothing on the NAS is older than ${c.months} months and bigger than ${c.min_mb} MB.`) : null,
    items.length ? h("div", { class: "arc-act" },
      h("span", { class: "small" }, picked.length ? `${picked.length} picked · ${fmtBytes(pickedSize)}` : "Pick what to move"),
      d.targets.length ? [to, h("button", { class: "btn primary", disabled: !picked.length, onclick: move }, icon("archive"), "Move")]
        : h("span", { class: "small muted" }, "Plug in the USB drive or the SD card to move things there.")) : null);
}


// ------------------------------------------------------------ admin: duplicates, size limits, file index
let dupData = null, dupShare = "nas", quotaData = null, libData = null, dupTimer = null;
async function loadDupes() {
  clearTimeout(dupTimer);
  try { dupData = await api(`admin/dupes?share=${dupShare}`); } catch {}
  if (state.view !== "admin" || state.tab !== "storage") return;
  refreshAdmin();
  if (dupData?.running) dupTimer = setTimeout(loadDupes, 1500);
}
async function loadQuotas() { try { quotaData = await api("admin/quotas"); } catch {} if (state.tab === "storage") refreshAdmin(); }
async function loadLib() { try { libData = await api("admin/library"); } catch {} if (state.tab === "storage") refreshAdmin(); }
async function setQuota(share, path, cur) {
  const name = path ? path.split("/").pop() : (state.shares.find((s) => s.id === share) || {}).name;
  const v = await modal({ title: `Size limit for “${name}”`, body: "In GB. Uploads (web page and network drive) and moves into this folder stop when it's full. 0 removes the limit. Samba can't be limited this way.",
    input: cur ? String(+(cur / 2 ** 30).toFixed(2)) : "50", confirm: "Save",
    onOk: (x) => { if (!(+x >= 0)) throw new Error("Enter a number of GB"); return api("admin/quotas", { json: { share, path, limit_gb: +x } }); } });
  if (v != null) { toast(+v ? "Limit set" : "Limit removed"); loadQuotas(); }
}
function dupesCard() {
  const d = dupData;
  const shares = (storData?.shares || []).filter((x) => x.mounted);
  const scan = async () => { try { await api("admin/dupes", { json: { op: "scan", share: dupShare } }); setTimeout(loadDupes, 400); } catch (e) { toast(e.message); } };
  const trashOthers = async (groups) => {
    const paths = groups.flatMap((g) => g.items.slice(1).map((i) => i.path));
    const bytes = groups.reduce((a, g) => a + g.wasted, 0);
    if ((await modal({ title: `Move ${paths.length} extra cop${paths.length === 1 ? "y" : "ies"} to the Trash?`,
      body: `Keeps the oldest copy in each group and frees ${fmtBytes(bytes)} once the Trash is emptied. You can restore them from the Trash.`, confirm: "Move to Trash",
      onOk: () => api("delete", { json: { share: dupShare, paths } }) })) == null) return;
    toast("Moved to the Trash"); loadDupes();
  };
  const open = (p) => go(join(dupShare, p.split("/").slice(0, -1).join("/")));
  return h("div", { class: "card panel" },
    h("h4", {}, "Duplicate files", h("span", { class: "r" },
      shares.length > 1 ? h("div", { class: "seg" }, shares.map((x) => h("button", { class: dupShare === x.id ? "on" : "", onclick: () => { dupShare = x.id; dupData = null; loadDupes(); } }, x.name))) : null)),
    !d ? h("div", { class: "muted" }, "Loading…") : d.running ? [h("div", { class: "small muted" }, (d.phase || "Working") + "…"),
      h("div", { class: "bar", style: "margin-top:8px" }, h("i", { style: `width:${Math.max(1, d.progress * 100)}%` }))]
    : [
      h("p", { class: "small muted", style: "margin:-4px 0 10px" }, d.t ? (d.count ? `${d.count} group${d.count === 1 ? "" : "s"} of identical files · ${fmtBytes(d.wasted)} could be freed · checked ${fmtAgo(d.t)}` : `No duplicates among ${d.files ?? 0} files · checked ${fmtAgo(d.t)}`)
        : "Finds files with exactly the same content, whatever their names. Only files of the same size are read, so it's quick."),
      d.error ? h("div", { class: "notice crit" }, icon("alert"), h("div", {}, d.error)) : null,
      d.groups.length ? h("div", { class: "dupes" }, d.groups.slice(0, 50).map((g) => h("div", { class: "dgroup" },
        h("div", { class: "t" }, h("b", {}, `${g.items.length} × ${fmtBytes(g.size)}`), h("button", { class: "btn ghost sm", onclick: () => trashOthers([g]) }, icon("trash"), "Keep oldest")),
        g.items.map((it, i) => h("div", { class: "small" + (i ? "" : " keep") }, h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); open(it.path); } }, "/" + it.path),
          h("span", { class: "muted" }, ` · ${fmtDate(it.mtime)}${i ? "" : " · kept"}`)))))) : null,
      h("div", { style: "display:flex;gap:8px;flex-wrap:wrap;margin-top:12px" },
        h("button", { class: "btn" + (d.t ? "" : " primary"), onclick: scan }, icon("search"), d.t ? "Check again" : "Find duplicates"),
        d.groups.length > 1 ? h("button", { class: "btn", onclick: () => trashOthers(d.groups) }, icon("trash"), `Keep oldest of all (${fmtBytes(d.wasted)})`) : null)]);
}
function quotasCard() {
  const q = quotaData;
  return h("div", { class: "card panel" },
    h("h4", {}, "Folder size limits"),
    h("p", { class: "small muted", style: "margin:-4px 0 10px" }, "Cap how big a folder can get — for example each person's folder. Set one from “What's using space” above (open the folder, then Size limit…)."),
    !q ? h("div", { class: "muted" }, "Loading…") : q.length ? q.map((x) => {
      const pct = x.used != null ? x.used / x.limit : 0;
      return h("div", { class: "storage-row" },
        h("div", { class: "t" }, h("span", { class: "nm" }, `${(state.shares.find((s) => s.id === x.share) || {}).name || x.share} › ${x.path || "(whole share)"}`),
          x.over ? status("crit", "Over the limit") : null,
          h("span", { class: "muted" }, x.missing ? "folder is gone" : x.used == null ? "drive not connected" : `${fmtBytes(x.used)} of ${fmtBytes(x.limit)}`),
          h("button", { class: "btn ghost icon sm", "aria-label": "Change limit", onclick: () => setQuota(x.share, x.path, x.limit) }, icon("edit"))),
        h("div", { class: "bar" + (pct >= 1 ? " crit" : pct > .9 ? " warn" : "") }, h("i", { style: `width:${Math.min(100, Math.max(0.5, pct * 100))}%` })),
        x.over ? h("div", { class: "small muted" }, "Uploads here are blocked, but copies over Samba can't be: move or delete something to get back under.") : null);
    }) : h("div", { class: "muted small" }, "No limits set."));
}
function libCard() {
  const l = libData;
  if (!l) return null;
  return h("div", { class: "card panel" },
    h("h4", {}, "Search & photo index", h("span", { class: "r" }, l.running ? status("warn", `Reading ${l.phase || "files"}… ${l.done}/${l.todo}`) : l.error ? status("crit", "Error") : status("good", "Up to date"))),
    h("p", { class: "small muted", style: "margin:-4px 0 10px" }, "The Pi reads the date each photo and video was taken (for Photos) and the words in documents (so the search box finds text inside PDF, Word, Excel, PowerPoint, HWP and text files). It runs in the background at low priority and only re-reads files that changed."),
    h("dl", { class: "kv" },
      h("dt", {}, "Photos & videos"), h("dd", {}, `${l.images} photos · ${l.videos} videos`),
      h("dt", {}, "Documents"), h("dd", {}, `${l.docs_with_text} of ${l.docs} searchable`),
      h("dt", {}, "Last update"), h("dd", {}, l.last ? fmtAgo(l.last) : "not yet")),
    l.error ? h("div", { class: "notice crit", style: "margin-top:10px" }, icon("alert"), h("div", {}, l.error)) : null,
    h("button", { class: "btn", style: "margin-top:12px", disabled: l.running, onclick: async () => { await api("admin/library", { json: {} }); toast("Update starts in a few seconds"); setTimeout(loadLib, 20000); } }, icon("refresh"), "Update now"));
}

// ------------------------------------------------------------ admin: backups
let bkData = null;
async function loadBackup() {
  try { bkData = await api("admin/backup"); } catch (e) { toast(e.message); }
  if (state.tab === "backups") refreshAdmin();
  clearTimeout(tabTimer);
  if ((bkData?.running || bkData?.offsite?.running || bkData?.health?.verifying) && state.tab === "backups") tabTimer = setTimeout(loadBackup, 1500);
}
function backupsTab() {
  const d = bkData;
  if (!d) return skelCards();
  const st = d.state, cfg = d.settings, last = st.runs[0];
  const next = (() => { const n = new Date(); n.setMinutes(0, 0, 0); n.setHours(cfg.hour); if (n <= new Date()) n.setDate(n.getDate() + 1); return n; })();
  const lvl = d.running ? ["warn", "Running…"] : !st.last_ok ? ["warn", "Never ran"] : last && !last.ok ? ["crit", "Last run failed"] : Date.now() / 1000 - st.last_ok > cfg.overdue_days * 86400 ? ["warn", "Overdue"] : ["good", "Up to date"];
  const hour = h("select", { class: "input" }, Array.from({ length: 24 }, (_, i) => h("option", { value: i, selected: i === cfg.hour }, `${String(i).padStart(2, "0")}:00`)));
  const en = h("input", { type: "checkbox", checked: cfg.enabled });
  const keep = h("input", { class: "input", type: "number", min: 1, max: 3650, value: cfg.keep_days });
  const over = h("input", { class: "input", type: "number", min: 1, max: 365, value: cfg.overdue_days });
  const save = async () => { try { await api("admin/backup", { json: { op: "settings", enabled: en.checked, hour: +hour.value, keep_days: +keep.value, overdue_days: +over.value } }); toast("Backup settings saved"); loadBackup(); } catch (e) { toast(e.message); } };
  const run = async () => { try { await api("admin/backup", { json: { op: "run" } }); toast("Backup started"); setTimeout(loadBackup, 500); } catch (e) { toast(e.message); } };
  return h("div", { class: "grid" },
    h("div", { class: "grid g2" },
      h("div", { class: "card panel" },
        h("h4", {}, "NAS → USB backup", h("span", { class: "r" }, status(...lvl))),
        h("dl", { class: "kv" },
          h("dt", {}, "Last good backup"), h("dd", {}, st.last_ok ? `${fmtAgo(st.last_ok)} (${new Date(st.last_ok * 1000).toLocaleString()})` : "—"),
          h("dt", {}, "Next"), h("dd", {}, !cfg.enabled ? "Automatic backups are off" : d.waiting ? "Waiting for the USB drive" : next.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })),
          h("dt", {}, "Copies to"), h("dd", {}, d.dest),
          h("dt", {}, "USB drive"), h("dd", {}, d.usb.mounted ? "Connected" : d.usb.present ? "Plugged in (mounts automatically)" : "Not plugged in")),
        d.waiting || (!d.usb.mounted && !d.usb.present) ? h("div", { class: "notice", style: "margin-top:12px" }, icon("usb"), h("div", {}, "Plug the USB drive into the Pi. A missed backup starts by itself within a minute of the drive appearing.")) : null,
        h("div", { style: "display:flex;gap:8px;margin-top:12px;flex-wrap:wrap" },
          h("button", { class: "btn primary", disabled: d.running, onclick: run }, icon("backup"), d.running ? "Backing up…" : "Back up now"),
          h("button", { class: "btn ghost", onclick: () => go("usb/nas-backup") }, icon("folder"), "Browse backup"))),
      h("div", { class: "card panel" },
        h("h4", {}, "Schedule"),
        h("div", { class: "grid", style: "gap:12px" },
          h("label", { class: "check" }, en, "Back up automatically every night"),
          h("label", { class: "field" }, "Time", hour),
          h("label", { class: "field" }, "Keep changed and deleted files for (days)", keep),
          h("label", { class: "field" }, "Alert if there's no backup for (days)", over),
          h("div", {}, h("button", { class: "btn primary", onclick: save }, "Save"))),
        h("p", { class: "small muted", style: "margin:12px 0 0" }, "The backup mirrors the NAS into nas-backup/current. When a file changes or is deleted, the old copy moves to nas-backup/versions/<date> and is kept for the days above. The Trash isn't backed up."))),
    h("div", { class: "grid g2" }, backupHealthCard(d), restoreTestCard(d)),
    d.running || d.output ? h("div", { class: "card panel" }, h("h4", {}, d.running ? "Running backup" : "Last run output"), h("pre", { class: "term" }, d.output || "Starting…")) : null,
    offsiteCard(d),
    h("div", { class: "card panel" }, h("h4", {}, "History", h("span", { class: "r" }, `${st.runs.length} run${st.runs.length === 1 ? "" : "s"}`)),
      st.runs.length ? h("div", { class: "scroll" }, h("table", { class: "tbl" },
        h("tr", {}, h("th", {}, "Started"), h("th", {}, "Result"), h("th", {}, "Copied"), h("th", {}, "Took"), h("th", {}, "How")),
        st.runs.map((r) => h("tr", {},
          h("td", { style: "white-space:nowrap" }, new Date(r.start * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })),
          h("td", {}, r.ok ? status("good", "OK") : [status("crit", "Failed"), h("div", { class: "small muted" }, r.msg)]),
          h("td", { class: "muted" }, r.ok ? `${r.stats["Number of regular files transferred"] || 0} files · ${r.stats["Total transferred file size"] || "0"}` : "—"),
          h("td", { class: "muted" }, fmtSpanShort(r.end - r.start)),
          h("td", { class: "muted" }, r.trigger === "manual" ? `by ${r.user}` : "scheduled"))))) : h("div", { class: "muted" }, "No backups yet.")));
}

function backupHealthCard(d) {
  const x = d.health || {};
  const total = (x.size || 0) + (x.versions || 0), cap = total + (x.free || 0);
  const room = x.days_left != null ? (x.days_left > 730 ? "years at this rate" : `about ${Math.round(x.days_left)} days at this rate`)
    : x.per_day != null ? "it isn't growing" : "needs a few nights of history";
  const lvl = !x.size ? ["mute", "No data yet"] : x.days_left != null && x.days_left < 30 ? ["crit", "Filling up"] : x.days_left != null && x.days_left < 90 ? ["warn", "Watch space"] : ["good", "Healthy"];
  return h("div", { class: "card panel" },
    h("h4", {}, "Backup health", h("span", { class: "r" }, status(...lvl))),
    !x.size ? h("p", { class: "small muted", style: "margin:0" }, "Size, changes and the room left on the drive show up here after the first backup.") : [
      h("div", { class: "stack-bar", title: `${fmtBytes(x.size)} mirror + ${fmtBytes(x.versions)} older versions, ${fmtBytes(x.free)} free` },
        h("i", { style: `width:${cap ? x.size / cap * 100 : 0}%` }), h("i", { class: "b", style: `width:${cap ? (x.versions || 0) / cap * 100 : 0}%` })),
      h("div", { class: "legend small" }, h("span", {}, h("i", {}), "Copy of the NAS ", h("b", {}, fmtBytes(x.size))), h("span", {}, h("i", { class: "b" }), "Older versions ", h("b", {}, fmtBytes(x.versions))), h("span", {}, h("i", { class: "c" }), "Free ", h("b", {}, fmtBytes(x.free)))),
      h("dl", { class: "kv", style: "margin-top:12px" },
        x.files != null ? [h("dt", {}, "Files in the backup"), h("dd", {}, x.files.toLocaleString())] : null,
        h("dt", {}, "Changed in the last run"), h("dd", {}, x.changed != null ? fmtBytes(x.changed) : "—"),
        x.per_day != null ? [h("dt", {}, "Growth"), h("dd", {}, `${x.per_day >= 0 ? "+" : "−"}${fmtBytes(Math.abs(x.per_day))} a day`)] : null,
        h("dt", {}, "Room left"), h("dd", {}, room))]);
}
function restoreTestCard(d) {
  const x = d.health || {}, v = x.verify;
  const lvl = x.verifying ? ["warn", "Checking…"] : !v ? ["mute", "Not run yet"] : v.error ? ["warn", "Couldn't check"] : v.bad.length ? ["crit", `${v.bad.length} mismatch${v.bad.length === 1 ? "" : "es"}`] : ["good", "Passed"];
  const run = async () => { try { await api("admin/backup", { json: { op: "verify" } }); toast("Checking the backup…"); setTimeout(loadBackup, 600); } catch (e) { toast(e.message); } };
  return h("div", { class: "card panel" },
    h("h4", {}, "Restore test", h("span", { class: "r" }, status(...lvl))),
    h("p", { class: "small muted", style: "margin:-4px 0 12px" }, "Once a week the Pi reads a sample of files back from the backup and compares them byte for byte with the NAS. It proves the backup can really be restored, not just that it ran."),
    v ? h("dl", { class: "kv" },
      h("dt", {}, "Last check"), h("dd", {}, `${fmtAgo(v.t)}${v.trigger === "manual" ? ` · by ${v.user}` : ""}`),
      v.error ? [h("dt", {}, "Result"), h("dd", {}, v.error)] : [
        h("dt", {}, "Identical"), h("dd", {}, `${v.ok} of ${v.checked} files · ${fmtBytes(v.bytes)} read`),
        v.skipped ? [h("dt", {}, "Skipped"), h("dd", {}, `${v.skipped} changed since the backup`)] : null]) : null,
    v && v.bad.length ? h("div", { class: "notice crit", style: "margin-top:10px" }, icon("octagon"), h("div", {}, "These differ from the NAS: ", v.bad.slice(0, 5).join(", "),
      h("div", { class: "small muted" }, "Run a backup, check the drives' health, then test again."))) : null,
    h("div", { style: "display:flex;gap:8px;margin-top:12px" },
      h("button", { class: "btn", disabled: x.verifying || d.running || !d.state.last_ok || !d.usb.mounted, onclick: run }, icon("check2"), x.verifying ? "Checking…" : "Test now"),
      !d.usb.mounted ? h("span", { class: "small muted", style: "align-self:center" }, "Needs the USB drive") : null));
}
function offsiteCard(d) {
  const o = d.offsite, c = o.settings, st = o.state, last = (st.runs || [])[0];
  const inp = (v, attrs = {}) => h("input", { class: "input", value: v ?? "", ...attrs });
  const host = inp(c.host, { placeholder: "100.x.y.z or my-pc (Tailscale name)", autocapitalize: "off", spellcheck: "false" });
  const user = inp(c.user, { placeholder: "your user on that computer", autocapitalize: "off", spellcheck: "false" });
  const port = inp(c.port, { type: "number", min: 1, max: 65535 });
  const path = inp(c.path, { placeholder: "nas-backup  (in that user's home folder)", autocapitalize: "off", spellcheck: "false" });
  const bw = inp(c.bwlimit_mb || "", { type: "number", min: 0, step: "0.5", placeholder: "no limit" });
  const en = h("input", { type: "checkbox", checked: c.enabled });
  const hour = h("select", { class: "input" }, Array.from({ length: 24 }, (_, i) => h("option", { value: i, selected: i === c.hour }, `${String(i).padStart(2, "0")}:00`)));
  const vals = () => ({ host: host.value, user: user.value, port: +port.value || 22, path: path.value, bwlimit_mb: +bw.value || 0, enabled: en.checked, hour: +hour.value });
  const save = async (quiet) => { await api("admin/backup", { json: { op: "offsite-settings", ...vals() } }); if (!quiet) toast("Saved"); };
  const test = async (btn) => {
    btn.disabled = true;
    try { await save(true); const r = await api("admin/backup", { json: { op: "offsite-test" } }); r.ok ? toast(r.msg) : modal({ title: "Couldn't connect", body: r.msg, noCancel: true }); }
    catch (e) { toast(e.message); }
    btn.disabled = false; loadBackup();
  };
  const run = async () => { try { await save(true); await api("admin/backup", { json: { op: "offsite-run" } }); toast("Offsite backup started"); setTimeout(loadBackup, 500); } catch (e) { toast(e.message); } };
  const lvl = o.running ? ["warn", "Running…"] : !c.enabled ? ["mute", "Off"] : !st.last_ok ? ["warn", "Never ran"] : last && !last.ok ? ["crit", "Last run failed"] : ["good", "Up to date"];
  const cmd = `mkdir -p ~/.ssh && echo '${o.pubkey}' >> ~/.ssh/authorized_keys`;
  return h("div", { class: "card panel" },
    h("h4", {}, "Offsite copy (another computer)", h("span", { class: "r" }, status(...lvl))),
    h("p", { class: "small muted", style: "margin:-4px 0 12px" }, "A second copy somewhere else protects against the Pi's drive failing, theft, fire or a power surge that takes out the Pi and the USB drive together. Any computer with SSH and rsync works — another Pi, a Linux PC, a Mac with Remote Login on, a friend's machine. With Tailscale on both, it works from anywhere."),
    h("div", { class: "grid g2" },
      h("div", { class: "grid", style: "gap:12px" },
        h("div", { class: "grid g2 tight" }, h("label", { class: "field" }, "Computer", host), h("label", { class: "field" }, "SSH port", port)),
        h("div", { class: "grid g2 tight" }, h("label", { class: "field" }, "User", user), h("label", { class: "field" }, "Folder there", path)),
        h("label", { class: "field" }, "Speed limit (MB/s)", bw),
        h("label", { class: "check" }, en, "Copy automatically every night at ", hour),
        h("div", { style: "display:flex;gap:8px;flex-wrap:wrap" },
          h("button", { class: "btn primary", onclick: () => save().then(loadBackup).catch((e) => toast(e.message)) }, "Save"),
          h("button", { class: "btn", onclick: (e) => test(e.currentTarget) }, icon("check"), "Test connection"),
          h("button", { class: "btn", disabled: o.running || !o.dest, onclick: run }, icon("backup"), o.running ? "Copying…" : "Copy now"))),
      h("div", {},
        h("b", { class: "small" }, "1. Let this NAS in"),
        h("p", { class: "small muted", style: "margin:4px 0 6px" }, "On the other computer, run this once in a terminal (as the user above). It only lets this NAS's own key sign in."),
        h("div", { class: "dav-url" }, h("code", { class: "small", style: "user-select:text;word-break:break-all" }, cmd), h("button", { class: "btn ghost icon sm", "aria-label": "Copy command", onclick: () => copyText(cmd) }, icon("copy"))),
        h("b", { class: "small", style: "display:block;margin-top:10px" }, "2. Fill in the form and press Test connection"),
        h("dl", { class: "kv", style: "margin-top:10px" },
          h("dt", {}, "Last good copy"), h("dd", {}, st.last_ok ? `${fmtAgo(st.last_ok)} (${new Date(st.last_ok * 1000).toLocaleString()})` : "—"),
          h("dt", {}, "Copies to"), h("dd", { class: "mono small" }, o.dest || "—"),
          last ? [h("dt", {}, "Last run"), h("dd", {}, last.ok ? `OK · ${last.stats["Number of regular files transferred"] || 0} files, ${last.stats["Total transferred file size"] || "0"} · ${fmtSpanShort(last.end - last.start)}` : h("span", { style: "color:var(--crit)" }, last.msg))] : null),
        h("p", { class: "small muted" }, "Same layout as the USB backup: current/ mirrors the NAS, versions/<date> keeps changed and deleted files for the days set above. A missed night is retried every 2 hours, so a computer that was asleep catches up."))),
    o.running || o.output ? h("details", { open: o.running, style: "margin-top:12px" }, h("summary", {}, o.running ? "Running…" : "Last run output"), h("pre", { class: "term" }, o.output || "Starting…")) : null);
}
const fmtSpanShort = (s) => s < 60 ? `${Math.round(s)} s` : s < 3600 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;

// ------------------------------------------------------------ admin: weekly summary
function summaryCard() {
  const d = sumData;
  if (!d) return null;
  const c = d.settings, last = d.last || {};
  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const en = h("input", { type: "checkbox", checked: c.enabled });
  const day = h("select", { class: "input" }, days.map((n, i) => h("option", { value: i, selected: i === c.weekday }, n)));
  const hour = h("select", { class: "input" }, Array.from({ length: 24 }, (_, i) => h("option", { value: i, selected: i === c.hour }, `${String(i).padStart(2, "0")}:00`)));
  const save = async () => { try { await api("admin/summary", { json: { op: "settings", enabled: en.checked, weekday: +day.value, hour: +hour.value } }); toast("Saved"); loadSettings(); } catch (e) { toast(e.message); } };
  const send = async (b) => { b.disabled = true; try { await api("admin/summary", { json: { op: "send" } }); toast("Summary sent"); loadSettings(); } catch (e) { toast(e.message); } b.disabled = false; };
  return h("div", { class: "card panel" },
    h("h4", {}, "Weekly summary", h("span", { class: "r" }, status(c.enabled ? (setData.alerts.ntfy_url || setData.alerts.email.host ? "good" : "warn") : "mute", c.enabled ? (setData.alerts.ntfy_url || setData.alerts.email.host ? "On" : "No channel yet") : "Off"))),
    h("div", { class: "grid g2" },
      h("div", { class: "grid", style: "gap:12px;align-content:start" },
        h("p", { class: "small muted", style: "margin:0" }, "One short message a week, so you hear from the NAS when things are fine too: storage and what was added, temperatures, backups and the restore test, sign-ins, and room you could free."),
        h("label", { class: "check" }, en, "Send it every week"),
        h("div", { class: "grid g2 tight" }, h("label", { class: "field" }, "Day", day), h("label", { class: "field" }, "Time", hour)),
        last.t ? h("div", { class: "small muted" }, `Last sent ${fmtAgo(last.t)}`, last.errors?.length ? h("span", { style: "color:var(--crit)" }, " · " + last.errors.join("; ")) : null) : null,
        h("div", { style: "display:flex;gap:8px;flex-wrap:wrap" }, h("button", { class: "btn primary", onclick: save }, "Save"),
          h("button", { class: "btn", onclick: (e) => send(e.currentTarget) }, icon("bell"), "Send one now"))),
      h("div", {}, h("div", { class: "small muted", style: "margin-bottom:6px" }, "This week's, as it would look now"),
        h("div", { class: "msg-preview" }, h("b", {}, d.preview.title), h("pre", {}, d.preview.body)))));
}

// ------------------------------------------------------------ admin: alerts & security
let setData = null, secData = null, sumData = null;
async function loadSettings() {
  try { [setData, secData, sumData] = await Promise.all([api("admin/settings"), api("admin/security"), api("admin/summary").catch(() => null)]); } catch (e) { toast(e.message); }
  if (state.tab === "settings") refreshAdmin();
}
function settingsTab() {
  if (!setData || !secData) return skelCards();
  const a = setData.alerts, em = a.email, sec = secData;
  const inp = (v, attrs = {}) => h("input", { class: "input", value: v ?? "", ...attrs });
  const ntfy = inp(a.ntfy_url, { placeholder: "https://ntfy.sh/your-secret-topic" });
  const disk = inp(a.disk_pct, { type: "number", min: 50, max: 99 }), temp = inp(a.temp_c, { type: "number", min: 50, max: 95 });
  const host = inp(em.host, { placeholder: "smtp.gmail.com" }), port = inp(em.port, { type: "number" });
  const secu = h("select", { class: "input" }, [["starttls", "STARTTLS (port 587)"], ["ssl", "SSL/TLS (port 465)"], ["none", "None"]].map(([v, l]) => h("option", { value: v, selected: em.security === v }, l)));
  const user = inp(em.username, { autocomplete: "off" }), pass = inp(em.password, { type: "password", autocomplete: "new-password", placeholder: "App password" });
  const from = inp(em.from, { placeholder: "(same as username)" }), to = inp(em.to, { placeholder: "you@example.com" });
  const trashDays = inp(setData.trash_days, { type: "number", min: 1, max: 365 });
  const save = async () => {
    try {
      await api("admin/settings", { json: { alerts: { ntfy_url: ntfy.value, disk_pct: +disk.value, temp_c: +temp.value,
        email: { host: host.value, port: +port.value, security: secu.value, username: user.value, password: pass.value, from: from.value, to: to.value } }, trash_days: +trashDays.value } });
      state.me.trash_days = +trashDays.value; toast("Saved"); loadSettings();
    } catch (e) { toast(e.message); }
  };
  const test = async (btn) => { btn.disabled = true; try { await save(); await api("admin/test-alert", { json: {} }); toast("Test alert sent"); } catch (e) { toast(e.message); } btn.disabled = false; loadSettings(); };
  const newTopic = () => { const r = Array.from(crypto.getRandomValues(new Uint8Array(9)), (b) => "abcdefghijkmnpqrstuvwxyz23456789"[b % 32]).join(""); ntfy.value = `https://ntfy.sh/pi5-nas-${r}`; };
  // phone setup: 1) the app, 2) scan the topic, 3) save & test
  const qrBox = h("div", { class: "qr sm" });
  const drawQr = () => {
    const url = ntfy.value.trim();
    if (!/^https?:\/\//.test(url)) { qrBox.replaceChildren(h("div", { class: "small muted", style: "padding:10px;text-align:center" }, "Press New topic")); return; }
    (qrLoaded ||= loadAsset("script", { src: "/vendor/qrcode.js" })).then(() => { const q = qrcode(0, "M"); q.addData(url); q.make(); qrBox.innerHTML = q.createSvgTag({ cellSize: 3, margin: 2, scalable: true }); }).catch(() => {});
  };
  ntfy.addEventListener("input", () => { clearTimeout(drawQr._t); drawQr._t = setTimeout(drawQr, 300); });
  const ntfyHelp = h("div", { class: "ntfy-help" }, qrBox,
    h("ol", { class: "small" },
      h("li", {}, "Install ", h("b", {}, "ntfy"), " (free): ", h("a", { href: "https://apps.apple.com/app/ntfy/id1625396347", target: "_blank", rel: "noopener" }, "iPhone"), " · ",
        h("a", { href: "https://play.google.com/store/apps/details?id=io.heckel.ntfy", target: "_blank", rel: "noopener" }, "Android"), "."),
      h("li", {}, "Press ", h("b", {}, "New topic"), " (or keep yours), then scan this code with the phone's camera, or in the app tap + and type the topic name."),
      h("li", {}, "Press ", h("b", {}, "Save & send test"), ". The test should pop up on the phone.")));
  setTimeout(drawQr, 0);
  const f2b = sec.fail2ban, au = sec.auto_updates, fu = sec.funnel, tf = sec.twofa;
  const secRow = (ok, title, desc, extra) => h("div", { class: "sec-row" }, status(ok === null ? "mute" : ok ? "good" : "warn", ok === null ? "Not set up" : ok ? "On" : "Off"), h("div", { class: "grow" }, h("b", {}, title), h("div", { class: "small muted" }, desc), extra));
  const needSetup = !f2b.installed || !au.installed;
  return h("div", { class: "grid" },
    h("div", { class: "grid g2" },
      h("div", { class: "card panel" },
        h("h4", {}, "Alerts", h("span", { class: "r" }, a.ntfy_url || em.host ? status("good", "On") : status("mute", "Not set up"))),
        h("p", { class: "small muted", style: "margin:-4px 0 12px" }, "Get a message when a disk is nearly full, the Pi overheats or loses power, a drive reports problems, a service stops, or backups fail or stop happening."),
        h("div", { class: "grid", style: "gap:12px" },
          h("label", { class: "field" }, "Phone push via ntfy", h("div", { style: "display:flex;gap:8px" }, ntfy, h("button", { class: "btn", type: "button", onclick: () => { newTopic(); drawQr(); }, title: "Make up a random topic" }, "New topic")),
            h("small", { class: "muted" }, "Anyone who knows the topic can read the alerts, so keep it random.")),
          ntfyHelp,
          h("details", { open: !!em.host }, h("summary", {}, "E-mail"),
            h("div", { class: "grid g2 tight", style: "margin-top:10px" },
              h("label", { class: "field" }, "SMTP server", host), h("label", { class: "field" }, "Port", port),
              h("label", { class: "field" }, "Security", secu), h("label", { class: "field" }, "Send to", to),
              h("label", { class: "field" }, "Username", user), h("label", { class: "field" }, "Password", pass),
              h("label", { class: "field" }, "From address", from)),
            h("p", { class: "small muted" }, "For Gmail use smtp.gmail.com, port 587 and an app password (Google Account → Security → App passwords).")),
          h("div", { class: "grid g2 tight" }, h("label", { class: "field" }, "Warn when a disk is fuller than (%)", disk), h("label", { class: "field" }, "Warn when the Pi is hotter than (°C)", temp)),
          h("label", { class: "field" }, "Keep deleted files in the Trash for (days)", trashDays),
          setData.last_error ? h("div", { class: "notice crit" }, icon("alert"), h("div", {}, "Last delivery failed: ", setData.last_error)) : null,
          h("div", { style: "display:flex;gap:8px" }, h("button", { class: "btn primary", onclick: save }, "Save"), h("button", { class: "btn", onclick: (e) => test(e.currentTarget) }, icon("bell"), "Save & send test")))),
      h("div", { class: "card panel" },
        h("h4", {}, "Security"),
        needSetup ? h("div", { class: "notice", style: "margin-bottom:12px" }, icon("alert"), h("div", {}, "Some protections aren't installed yet. On the Pi, run ", h("code", {}, "sudo bash ~/rc-workspace/nas-web/setup.sh --no-update"), " once.")) : null,
        h("div", { class: "sec-list" },
          secRow(fu.public ? true : fu.tailnet_url ? true : false, fu.public ? "Public HTTPS (Tailscale Funnel)" : "HTTPS",
            fu.public ? ["This page is reachable from the whole internet at ", h("a", { href: fu.url, target: "_blank", rel: "noopener" }, fu.url), ", with a real certificate. Share links use this address."]
              : fu.tailnet_url ? ["Reachable from your Tailscale devices at ", h("a", { href: fu.tailnet_url }, fu.tailnet_url), "."] : "Only plain HTTP on your home network. To add HTTPS and outside access, run: sudo tailscale funnel --bg 80"),
          secRow(tf.admins_with_2fa === tf.admins ? true : false, "Two-factor sign-in for admins",
            `${tf.admins_with_2fa} of ${tf.admins} admin${tf.admins === 1 ? "" : "s"} use it.` + (fu.public && tf.admins_with_2fa < tf.admins ? " Since the page is public, every admin should turn it on (account menu, bottom left)." : ""),
            !state.me.totp ? h("button", { class: "btn", style: "margin-top:6px", onclick: twoFactor }, icon("lock"), "Turn on for me") : null),
          secRow(!f2b.installed ? null : f2b.active, "Block repeated SSH login failures (fail2ban)",
            !f2b.installed ? "Not installed." : f2b.active ? `${f2b.banned ?? "?"} address${f2b.banned === 1 ? "" : "es"} blocked right now, ${f2b.total ?? "?"} since it started. 5 failures in 10 minutes = blocked for 1 hour.` : "Installed but not running.",
            f2b.ips?.length ? h("div", { class: "small mono muted" }, f2b.ips.join(" ")) : null),
          secRow(!au.installed ? null : au.enabled && au.timer, "Automatic security updates",
            !au.installed ? "Not installed." : au.enabled ? "Security fixes install by themselves every day. Other updates still wait for you (System & updates)." + (au.last ? ` Last: ${au.last.replace(/^[\d-]+ [\d:,]+ INFO /, "")}` : "") : "Installed but turned off."),
          secRow(true, "Web sign-in protection", "8 wrong passwords from one address in 5 minutes locks that address out for a while.")))),
    summaryCard(),
    setData.active.length || setData.sent.length ? h("div", { class: "card panel" }, h("h4", {}, "Recent alerts"),
      h("div", { class: "scroll" }, h("table", { class: "tbl" }, h("tr", {}, h("th", {}, "When"), h("th", {}, "Alert"), h("th", {}, "Delivery")),
        setData.sent.map((x) => h("tr", {}, h("td", { class: "muted", style: "white-space:nowrap" }, fmtAgo(x.t)),
          h("td", {}, status(x.level === "crit" ? "crit" : x.level === "warn" ? "warn" : "good", x.level === "ok" ? "OK" : x.level === "crit" ? "Critical" : "Warning"), " ", x.title),
          h("td", { class: "small" }, x.errors.length ? h("span", { style: "color:var(--crit)" }, x.errors.join("; ")) : a.ntfy_url || em.host ? "Sent" : h("span", { class: "muted" }, "Not sent (no channel set up)"))))))) : null);
}

boot();
