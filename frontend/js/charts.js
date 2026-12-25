// Minimal SVG charts. All data passed in comes from the API (real stored data).
import { h, s } from "./core.js";

export function hbars(items, { empty = "No data yet." } = {}) {
  if (!items.length) return h("div", { class: "muted small" }, empty);
  const max = Math.max(...items.map((i) => i.count), 1);
  return h("div", null, items.map((i) => h("div", { class: "hbar" }, h("span", { title: i.label }, i.label),
    h("div", { class: "track" }, h("i", { style: { width: (i.count / max) * 100 + "%" } })), h("b", null, i.count))));
}

export function lineChart(points, { height = 170 } = {}) {
  const W = 640, H = height, p = { l: 28, r: 8, t: 8, b: 22 };
  const max = Math.max(...points.map((d) => d.count), 1);
  const x = (i) => p.l + (i * (W - p.l - p.r)) / Math.max(points.length - 1, 1);
  const y = (v) => H - p.b - (v / max) * (H - p.t - p.b);
  const d = points.map((pt, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(pt.count).toFixed(1)}`).join(" ");
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Cases received over the last 30 days", style: { width: "100%", height: "auto" } });
  for (let g = 0; g <= 2; g++) {
    const v = Math.round((max * g) / 2), yy = y(v);
    svg.append(s("line", { x1: p.l, x2: W - p.r, y1: yy, y2: yy, stroke: "#e3e9f0" }), s("text", { x: 2, y: yy + 3 }, String(v)));
  }
  svg.append(s("path", { d: `${d} L${x(points.length - 1)},${y(0)} L${x(0)},${y(0)} Z`, class: "area" }), s("path", { d, class: "line" }));
  [0, Math.floor(points.length / 2), points.length - 1].forEach((i) => svg.append(s("text", { x: x(i), y: H - 6, "text-anchor": i === 0 ? "start" : i === points.length - 1 ? "end" : "middle" }, points[i].date.slice(5))));
  return svg;
}
