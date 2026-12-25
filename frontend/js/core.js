// Core helpers: DOM builder (no innerHTML for user data), API client, icons, toasts, dialogs.
export const state = { user: null, pollers: [] };

const SVGNS = "http://www.w3.org/2000/svg";
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  apply(el, attrs, kids);
  return el;
}
export function s(tag, attrs, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  apply(el, attrs, kids);
  return el;
}
function apply(el, attrs, kids) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.setAttribute("class", v);
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (k === "checked" || k === "selected" || k === "disabled" || k === "multiple") { if (v) el[k] = true; }
    else el.setAttribute(k, v === true ? "" : v);
  }
  add(el, kids);
}
function add(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}
export const clear = (el) => { while (el.firstChild) el.removeChild(el.firstChild); return el; };

// Trusted, static icon paths only (never user data).
const ICONS = {
  logo: '<path d="M3 12h4l2-6 4 12 2-6h6"/>', home: '<path d="M3 11l9-8 9 8v10H3z"/>', upload: '<path d="M12 16V4m0 0l-4 4m4-4l4 4M4 20h16"/>',
  folder: '<path d="M3 6h6l2 2h10v11H3z"/>', users: '<circle cx="9" cy="8" r="3"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6M16 5a3 3 0 010 6M21 20c0-2.5-1.5-4.6-3.6-5.5"/>',
  bell: '<path d="M6 9a6 6 0 1112 0c0 6 2 7 2 7H4s2-1 2-7zM10 20a2 2 0 004 0"/>', user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>', menu: '<path d="M4 6h16M4 12h16M4 18h16"/>', check: '<path d="M5 12l5 5 9-10"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>', clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>', alert: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
  file: '<path d="M6 3h8l5 5v13H6z"/><path d="M14 3v5h5"/>', chart: '<path d="M4 20V4M4 20h16M8 16v-5M13 16V8M18 16v-8"/>', building: '<path d="M4 21V4h10v17M14 9h6v12M8 8h2M8 12h2M8 16h2"/>',
  msg: '<path d="M4 5h16v11H9l-5 4z"/>', cpu: '<rect x="6" y="6" width="12" height="12" rx="1"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>', scan: '<path d="M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M4 12h16"/>',
  stethoscope: '<path d="M6 3v6a4 4 0 008 0V3M10 13v3a4 4 0 008 0v-2"/><circle cx="18" cy="12" r="2"/>', logout: '<path d="M10 4H4v16h6M16 8l4 4-4 4M20 12H9"/>',
  zoom: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4M8 11h6M11 8v6"/>', rotate: '<path d="M20 12a8 8 0 11-3-6.2M20 4v5h-5"/>', ruler: '<path d="M3 17L17 3l4 4L7 21z"/><path d="M7 13l2 2M10 10l2 2M13 7l2 2"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/>', hand: '<path d="M8 12V5a1.5 1.5 0 013 0v6M11 11V4a1.5 1.5 0 013 0v7M14 11V6a1.5 1.5 0 013 0v8c0 4-2 7-6 7-3 0-5-2-6-5l-1-4a1.5 1.5 0 013-.5z"/>',
  expand: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>', columns: '<rect x="3" y="4" width="18" height="16" rx="1"/><path d="M12 4v16"/>', download: '<path d="M12 4v12m0 0l-4-4m4 4l4-4M4 20h16"/>',
  plus: '<path d="M12 5v14M5 12h14"/>', flag: '<path d="M5 21V4h11l-2 4 2 4H5"/>', send: '<path d="M21 3L3 11l7 3 3 7z"/>', info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
  heart: '<path d="M12 20s-8-5-8-11a4.5 4.5 0 018-2.5A4.5 4.5 0 0120 9c0 6-8 11-8 11z"/>', lock: '<rect x="5" y="11" width="14" height="10" rx="1"/><path d="M8 11V8a4 4 0 018 0v3"/>',
  "map-pin": '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0114 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>', refresh: '<path d="M20 11a8 8 0 00-14-4M4 4v4h4M4 13a8 8 0 0014 4M20 20v-4h-4"/>',
};
export function icon(name, cls = "") {
  const el = document.createElementNS(SVGNS, "svg");
  el.setAttribute("viewBox", "0 0 24 24");
  el.setAttribute("class", "ico " + cls);
  el.setAttribute("aria-hidden", "true");
  el.innerHTML = ICONS[name] || ICONS.file; // static constants only
  return el;
}

// ---------- API ----------
export class ApiError extends Error { constructor(msg, status) { super(msg); this.status = status; } }
export async function api(method, path, body) {
  const opt = { method, credentials: "same-origin", headers: { "X-Requested-With": "medimaging" } };
  if (body instanceof FormData) opt.body = body;
  else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
  let res;
  try { res = await fetch(path, opt); } catch { throw new ApiError("Cannot reach the server. Check your connection.", 0); }
  let data = null;
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok) {
    if (res.status === 401 && state.user) { state.user = null; location.hash = "#/login"; }
    throw new ApiError((data && data.error) || `Request failed (${res.status})`, res.status);
  }
  return data;
}
export const get = (p) => api("GET", p);
export const post = (p, b = {}) => api("POST", p, b);
export const put = (p, b = {}) => api("PUT", p, b);
export const del = (p) => api("DELETE", p);

export function uploadForm(path, form, onProgress) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", path);
    x.setRequestHeader("X-Requested-With", "medimaging");
    x.upload.onprogress = (e) => e.lengthComputable && onProgress && onProgress(e.loaded / e.total);
    x.onload = () => {
      let d = null; try { d = JSON.parse(x.responseText); } catch { /* */ }
      x.status >= 200 && x.status < 300 ? resolve(d) : reject(new ApiError((d && d.error) || `Upload failed (${x.status})`, x.status));
    };
    x.onerror = () => reject(new ApiError("Upload failed: connection problem.", 0));
    x.send(form);
  });
}

// ---------- UI helpers ----------
export function toast(msg, kind = "") {
  const t = h("div", { class: "toast " + kind, role: "status" }, msg);
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), kind === "err" ? 7000 : 3800);
}
export function showError(e) { toast(e && e.message ? e.message : String(e), "err"); }

export function modal(title, content, { wide = false, onClose } = {}) {
  const close = () => { bg.remove(); document.removeEventListener("keydown", esc); onClose && onClose(); };
  const esc = (e) => e.key === "Escape" && close();
  const bg = h("div", { class: "modal-bg", onclick: (e) => e.target === bg && close() },
    h("div", { class: "modal" + (wide ? " wide" : ""), role: "dialog", "aria-modal": "true", "aria-label": title },
      h("div", { class: "row", style: { marginBottom: ".6rem" } }, h("h2", { style: { margin: 0 } }, title),
        h("button", { class: "btn ghost sm right", "aria-label": "Close", onclick: close }, icon("x"))), content));
  document.addEventListener("keydown", esc);
  document.body.append(bg);
  return { close, el: bg };
}
export function confirmDialog(title, message, okLabel = "Confirm", danger = false) {
  return new Promise((resolve) => {
    const m = modal(title, h("div", null, h("p", null, message),
      h("div", { class: "row", style: { justifyContent: "flex-end" } },
        h("button", { class: "btn", onclick: () => { resolve(false); m.close(); } }, "Cancel"),
        h("button", { class: "btn " + (danger ? "danger" : "primary"), onclick: () => { resolve(true); m.close(); } }, okLabel))), { onClose: () => resolve(false) });
  });
}

export const fmtDate = (iso) => { if (!iso) return "—"; const d = new Date(iso); return isNaN(d) ? iso : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }); };
export const fmtDateTime = (iso) => { if (!iso) return "—"; const d = new Date(iso); return isNaN(d) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }); };
export const fmtSize = (n) => n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB";
export const initials = (n) => (n || "?").replace(/^(Dr\.?|Prof\.?)\s+/i, "").split(/\s+/).slice(0, 2).map((x) => x[0]).join("").toUpperCase();
export const debounce = (fn, ms = 300) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

export function avatar(name, id, hasPhoto, big = false) {
  return h("span", { class: "avatar" + (big ? " lg" : ""), "aria-hidden": "true" },
    hasPhoto ? h("img", { src: `/api/public/avatar/${id}`, alt: "" }) : initials(name));
}
export const loading = () => h("div", { class: "loading" }, h("span", { class: "spin", role: "status", "aria-label": "Loading" }));
export const empty = (msg, ic = "folder", action) => h("div", { class: "empty" }, icon(ic), h("div", null, msg), action || null);

export function field(label, input, { hint, optional } = {}) {
  return h("div", { class: "field" }, h("label", null, label, optional ? h("span", { class: "opt" }, " (optional)") : null), input, hint ? h("div", { class: "hint" }, hint) : null);
}
export function pager(total, page, size, onPage) {
  const pages = Math.max(1, Math.ceil(total / size));
  if (total <= size) return h("div", { class: "pager muted small" }, `${total} result${total === 1 ? "" : "s"}`);
  return h("div", { class: "pager" }, h("span", { class: "muted small" }, `${(page - 1) * size + 1}–${Math.min(total, page * size)} of ${total}`),
    h("button", { class: "btn sm", disabled: page <= 1, onclick: () => onPage(page - 1) }, "Previous"),
    h("span", { class: "small" }, `Page ${page} / ${pages}`),
    h("button", { class: "btn sm", disabled: page >= pages, onclick: () => onPage(page + 1) }, "Next"));
}
export function pageHead(title, crumbs = [], actions = null, sub = null) {
  return h("div", null,
    crumbs.length ? h("nav", { class: "crumbs", "aria-label": "Breadcrumb" }, crumbs.map(([l, href], i) => [i ? " / " : "", href ? h("a", { href }, l) : l])) : null,
    h("div", { class: "page-head" }, h("div", null, h("h1", null, title), sub ? h("div", { class: "muted" }, sub) : null), actions ? h("div", { class: "row right" }, actions) : null));
}
export function onLeave(fn) { state.pollers.push(fn); }
export function clearPollers() { state.pollers.forEach((f) => { try { f(); } catch { /* */ } }); state.pollers = []; }
export const q = (obj) => Object.entries(obj).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join("&");
