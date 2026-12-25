// Integrated viewer. DICOM and images: zoom, pan, rotate, window/level (DICOM), slices, measure, compare, fullscreen.
// DICOM frames are rendered server-side by the built-in reader. To use Cornerstone3D/OHIF instead, replace Pane.load().
import { h, s, icon, get, clear } from "./core.js";

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

class Pane {
  constructor(files, idx, onTool) {
    this.files = files; this.tool = "pan"; this.info = null; this.measure = []; this.seq = 0;
    this.reset();
    this.select = h("select", { "aria-label": "File", onchange: () => this.load(files[this.select.value]) },
      files.map((f, i) => h("option", { value: i }, `${f.name} (${f.kind.toUpperCase()})`)));
    this.stage = h("div", { class: "stage", tabindex: "0", "aria-label": "Image stage. Drag to pan, scroll to zoom, arrow keys change slice." });
    this.hud = h("div", { class: "hud" });
    this.slider = h("input", { type: "range", min: 0, max: 0, value: 0, "aria-label": "Slice", oninput: () => { this.frame = +this.slider.value; this.refresh(); this.updateHud(); } });
    this.preset = h("select", { "aria-label": "Window preset", class: "hide", onchange: () => this.applyPreset() });
    this.foot = h("div", { class: "vfoot hide" }, h("span", null, "Slice"), this.slider, this.preset);
    this.el = h("div", { class: "pane" }, files.length > 1 || idx ? h("div", { class: "vbar" }, this.select) : null, this.stage, this.foot);
    this.select.value = String(Math.min(idx, files.length - 1));
    this.bind();
  }
  reset() { Object.assign(this, { scale: 1, tx: 0, ty: 0, rot: 0 }); this.frame = this.frame || 0; this.fitPending = true; }
  setTool(t) { this.tool = t; this.stage.className = "stage" + (t === "wl" ? " wl" : t === "measure" ? " measure" : ""); }
  async load(file) {
    const my = ++this.seq;
    clear(this.stage); this.foot.classList.add("hide"); this.info = null; this.measure = [];
    if (!file) { this.stage.append(h("div", { class: "vmsg" }, "No file selected.")); return; }
    if (file.kind === "pdf") {
      this.stage.style.cursor = "default";
      this.stage.append(h("iframe", { class: "pdfview", src: `/api/files/${file.id}/content`, title: file.name }));
      return;
    }
    this.stage.append(h("div", { class: "vmsg" }, h("span", { class: "spin" })));
    let info;
    try { info = await get(`/api/files/${file.id}/info`); } catch (e) { if (my === this.seq) { clear(this.stage); this.stage.append(h("div", { class: "vmsg" }, e.message)); } return; }
    if (my !== this.seq) return;
    this.info = info; clear(this.stage);
    if (!info.renderable) {
      this.stage.append(h("div", { class: "vmsg" }, icon("alert"), h("div", null, "This file cannot be displayed in the viewer."), h("div", { class: "small" }, info.reason || info.note || ""),
        h("a", { class: "btn sm", style: { marginTop: ".6rem" }, href: `/api/files/${file.id}/content`, download: file.name }, icon("download"), "Download original")));
      return;
    }
    this.frame = Math.floor((info.frames || 1) / 2) * (info.kind === "dicom" ? 1 : 0);
    this.wc = info.window_center; this.ww = info.window_width;
    this.dicom = file.kind === "dicom" && !info.is_color;
    this.img = h("img", { alt: file.name, draggable: "false" });
    this.svg = s("svg", { viewBox: `0 0 ${info.columns} ${info.rows}` });
    this.layer = h("div", { class: "layer", style: { width: info.columns + "px", height: info.rows + "px" } }, this.img, this.svg);
    this.stage.append(this.layer, this.hud);
    this.slider.max = Math.max(0, (info.frames || 1) - 1); this.slider.value = this.frame;
    this.foot.classList.toggle("hide", !(info.frames > 1 || this.dicom));
    this.slider.parentElement.firstChild.style.display = info.frames > 1 ? "" : "none"; this.slider.style.display = info.frames > 1 ? "" : "none";
    clear(this.preset);
    if (this.dicom) {
      const ps = [["Default", null], ["Full range", "full"]];
      if ((info.modality || "") === "CT") ps.push(["CT soft tissue", [40, 400]], ["CT lung", [-600, 1500]], ["CT bone", [400, 1800]]);
      ps.forEach(([n, v], i) => this.preset.append(h("option", { value: i }, n)));
      this.presets = ps; this.preset.classList.remove("hide");
    } else this.preset.classList.add("hide");
    this.reset(); this.fit(); this.refresh(true); this.updateHud();
  }
  applyPreset() {
    const p = this.presets[+this.preset.value][1], i = this.info;
    if (!p) { this.wc = i.window_center; this.ww = i.window_width; }
    else if (p === "full") { this.wc = (i.value_min + i.value_max) / 2; this.ww = Math.max(1, i.value_max - i.value_min); }
    else [this.wc, this.ww] = p;
    this.refresh(); this.updateHud();
  }
  url() {
    const f = this.files[this.select.value];
    if (!this.dicom) return `/api/files/${f.id}/render`;
    return `/api/files/${f.id}/render?frame=${this.frame}&wc=${this.wc}&ww=${this.ww}`;
  }
  refresh(first) {
    if (!this.img) return;
    const u = this.url(), n = ++this.rseq || (this.rseq = 1), im = new Image();
    im.onload = () => { if (n === this.rseq) this.img.src = u; };
    im.onerror = () => { if (n === this.rseq) { this.img.removeAttribute("src"); this.hud.textContent = "Image could not be rendered."; } };
    im.src = u;
  }
  fit() {
    if (!this.info) return;
    const r = this.stage.getBoundingClientRect();
    const w = this.rot % 180 ? this.info.rows : this.info.columns, hh = this.rot % 180 ? this.info.columns : this.info.rows;
    this.scale = Math.max(0.05, Math.min((r.width || 600) / w, (r.height || 500) / hh) * 0.95); this.tx = this.ty = 0; this.apply();
  }
  apply() {
    if (!this.layer) return;
    this.layer.style.transform = `translate(calc(-50% + ${this.tx}px), calc(-50% + ${this.ty}px)) rotate(${this.rot}deg) scale(${this.scale})`;
    this.drawMeasure();
  }
  zoom(f, cx = 0, cy = 0) {
    const ns = clamp(this.scale * f, 0.05, 40);
    this.tx = cx - (cx - this.tx) * (ns / this.scale); this.ty = cy - (cy - this.ty) * (ns / this.scale); this.scale = ns; this.apply(); this.updateHud();
  }
  rotate(d) { this.rot = (this.rot + d + 360) % 360; this.fit(); this.updateHud(); }
  toImage(e) {
    const r = this.stage.getBoundingClientRect();
    let x = e.clientX - (r.left + r.width / 2) - this.tx, y = e.clientY - (r.top + r.height / 2) - this.ty;
    const a = (-this.rot * Math.PI) / 180, c = Math.cos(a), sn = Math.sin(a);
    [x, y] = [x * c - y * sn, x * sn + y * c];
    return [x / this.scale + this.info.columns / 2, y / this.scale + this.info.rows / 2];
  }
  drawMeasure() {
    if (!this.svg) return;
    clear(this.svg);
    const m = this.measure, k = 1 / this.scale;
    m.forEach(([x, y]) => this.svg.append(s("circle", { cx: x, cy: y, r: 4 * k, fill: "none", stroke: "#22b8c7", "stroke-width": 1.5 * k })));
    if (m.length === 2) this.svg.append(s("line", { x1: m[0][0], y1: m[0][1], x2: m[1][0], y2: m[1][1], stroke: "#22b8c7", "stroke-width": 1.5 * k }));
  }
  measureText() {
    if (this.measure.length < 2) return "";
    const [[x1, y1], [x2, y2]] = this.measure, ps = this.info.pixel_spacing;
    const px = Math.hypot(x2 - x1, y2 - y1);
    if (ps && ps.length >= 2) return `Length ${(Math.hypot((x2 - x1) * ps[1], (y2 - y1) * ps[0])).toFixed(1)} mm (${px.toFixed(0)} px)`;
    return `Length ${px.toFixed(0)} px (no pixel spacing in file; not calibrated)`;
  }
  updateHud() {
    if (!this.info) return;
    const i = this.info, lines = [`${i.columns}×${i.rows}px · zoom ${(this.scale * 100).toFixed(0)}% · rot ${this.rot}°`];
    if (i.frames > 1) lines.push(`Slice ${this.frame + 1}/${i.frames}`);
    if (this.dicom) lines.push(`W ${Math.round(this.ww)} / L ${Math.round(this.wc)}`);
    const mt = this.measureText(); if (mt) lines.push(mt);
    this.hud.textContent = ""; lines.forEach((l) => this.hud.append(h("div", null, l)));
  }
  bind() {
    const st = this.stage; let drag = null;
    st.addEventListener("wheel", (e) => {
      if (!this.info) return; e.preventDefault();
      const r = st.getBoundingClientRect();
      this.zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2);
    }, { passive: false });
    st.addEventListener("pointerdown", (e) => {
      if (!this.info || e.button !== 0) return;
      st.focus();
      if (this.tool === "measure") {
        const p = this.toImage(e);
        this.measure = this.measure.length >= 2 ? [p] : [...this.measure, p]; this.drawMeasure(); this.updateHud(); return;
      }
      drag = { x: e.clientX, y: e.clientY }; st.setPointerCapture(e.pointerId);
    });
    st.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag = { x: e.clientX, y: e.clientY };
      if (this.tool === "pan") { this.tx += dx; this.ty += dy; this.apply(); }
      else if (this.tool === "wl" && this.dicom) {
        const range = Math.max(1, this.info.value_max - this.info.value_min) / 400;
        this.ww = Math.max(1, this.ww + dx * range); this.wc += dy * range; this.refresh(); this.updateHud();
      }
    });
    const end = () => { drag = null; };
    st.addEventListener("pointerup", end); st.addEventListener("pointercancel", end);
    st.addEventListener("keydown", (e) => {
      if (!this.info) return;
      const step = { ArrowUp: -1, ArrowLeft: -1, PageUp: -1, ArrowDown: 1, ArrowRight: 1, PageDown: 1 }[e.key];
      if (step && this.info.frames > 1) { e.preventDefault(); this.frame = clamp(this.frame + step, 0, this.info.frames - 1); this.slider.value = this.frame; this.refresh(); this.updateHud(); }
      if (e.key === "+" || e.key === "=") this.zoom(1.15); if (e.key === "-") this.zoom(1 / 1.15);
    });
  }
}

export function createViewer(files, { height } = {}) {
  const root = h("div", { class: "viewer" });
  if (!files.length) return h("div", { class: "card empty" }, "No files to display.");
  const panes = [], wrap = h("div", { class: "vpanes" });
  const btns = {};
  const mk = (name, ic, label, fn, toggle) => {
    const b = h("button", { type: "button", title: label, "aria-label": label, onclick: () => fn(b) }, icon(ic), h("span", { class: "small" }, label));
    if (toggle) btns[toggle] = b; return b;
  };
  const setTool = (t) => { Object.entries(btns).forEach(([k, b]) => b.classList.toggle("on", k === t)); panes.forEach((p) => p.setTool(t)); };
  const all = (fn) => panes.forEach(fn);
  const bar = h("div", { class: "vbar" },
    mk("pan", "hand", "Pan", () => setTool("pan"), "pan"), mk("wl", "sun", "Window/Level", () => setTool("wl"), "wl"), mk("m", "ruler", "Measure", () => setTool("measure"), "measure"),
    h("span", { style: { width: "1px", background: "#2d4057", alignSelf: "stretch" } }),
    mk("zi", "zoom", "Zoom in", () => all((p) => p.zoom(1.25))), mk("zo", "zoom", "Zoom out", () => all((p) => p.zoom(0.8))),
    mk("rl", "rotate", "Rotate", () => all((p) => p.rotate(90))), mk("fit", "scan", "Fit", () => all((p) => { p.fit(); p.updateHud(); })),
    mk("cmp", "columns", "Compare", (b) => {
      if (panes.length === 1) { const p2 = new Pane(files, Math.min(1, files.length - 1), setTool); panes.push(p2); wrap.append(p2.el); wrap.classList.add("two"); p2.load(files[p2.select.value]); b.classList.add("on"); }
      else { panes.pop().el.remove(); wrap.classList.remove("two"); b.classList.remove("on"); panes[0].fit(); }
    }),
    mk("fs", "expand", "Full screen", () => (document.fullscreenElement ? document.exitFullscreen() : root.requestFullscreen && root.requestFullscreen())));
  const p1 = new Pane(files, 0, setTool);
  panes.push(p1); wrap.append(p1.el); root.append(bar, wrap);
  if (height) p1.stage.style.height = height;
  setTool("pan");
  setTimeout(() => p1.load(files[0]), 0);
  document.addEventListener("fullscreenchange", () => setTimeout(() => all((p) => p.fit()), 80));
  root.select = (fileId) => { const i = files.findIndex((f) => f.id === fileId); if (i >= 0) { p1.select.value = String(i); p1.load(files[i]); } };
  root.append(h("div", { class: "vfoot" }, h("span", null, "Scroll: zoom · Drag: pan / window-level · Arrow keys: slices"),
    h("span", { class: "right" }, "For review only. Measurements are indicative; calibrate against the original study.")));
  return root;
}
