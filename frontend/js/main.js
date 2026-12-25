// Router + shells (public site and role-based dashboard).
import { h, icon, get, post, state, clear, clearPollers, loading, showError, avatar } from "./core.js";
import * as pub from "./public.js";
import * as patient from "./patient.js";
import * as doctor from "./doctor.js";
import * as hospital from "./hospital.js";
import * as nearby from "./nearby.js";

const app = document.getElementById("app");
const NAV = {
  patient: [["#/dashboard", "home", "Overview"], ["#/upload", "upload", "Upload case"], ["#/cases", "folder", "My cases"], ["#/find-doctor", "users", "Doctor directory"], ["#/medical-history", "clipboard-list", "Medical History"], ["#/notifications", "bell", "Notifications", true], ["#/profile", "user", "Profile & privacy"]],
  doctor: [["#/dashboard", "home", "Overview"], ["#/queue", "folder", "Case queue"], ["#/priority", "flag", "Priority review"], ["#/nearby-doctors", "map-pin", "Nearby providers"], ["#/notifications", "bell", "Notifications", true], ["#/profile", "user", "Profile"]],
  hospital: [["#/dashboard", "home", "Overview"], ["#/hospital/upload", "upload", "Upload & share"], ["#/hospital/doctors", "users", "Doctors"], ["#/nearby-doctors", "map-pin", "Nearby providers"], ["#/hospital/departments", "building", "Departments"], ["#/hospital/cases", "folder", "Institutional cases"], ["#/hospital/analytics", "chart", "Analytics"], ["#/notifications", "bell", "Notifications", true], ["#/profile", "user", "Profile"]],
};
const PAGES = {
  patient: { dashboard: () => patient.dashboard(), upload: (q) => patient.uploadPage(q), cases: (q) => patient.myCases(q), "find-doctor": () => patient.findDoctor(), "medical-history": () => patient.medicalHistory(), notifications: () => patient.notifications(), profile: () => patient.profile() },
  doctor: { dashboard: () => doctor.dashboard(), queue: () => doctor.queue(), priority: () => doctor.priorityCases(), "nearby-doctors": () => nearby.page("doctor"), notifications: () => doctor.notifications(), profile: () => doctor.profile() },
  hospital: { dashboard: () => hospital.dashboard(), "nearby-doctors": () => nearby.page("hospital"), "hospital/upload": () => hospital.uploadPortal(), "hospital/doctors": () => hospital.doctors(), "hospital/departments": () => hospital.departments(), "hospital/cases": () => hospital.cases(), "hospital/analytics": () => hospital.analytics(), notifications: () => hospital.notifications(), profile: () => hospital.profile() },
};
const PUBLIC = ["", "about", "how-it-works", "features", "specialties", "doctors", "hospitals", "contact", "login", "register", "forgot", "reset", "privacy", "terms"];

function parse() {
  const raw = location.hash.replace(/^#\/?/, ""), [path, qs] = raw.split("?");
  return { path: path.replace(/\/$/, ""), query: Object.fromEntries(new URLSearchParams(qs || "")) };
}
const go = (hash) => { if (location.hash === hash) render(); else location.hash = hash; };
const afterAuth = () => go("#/dashboard");

async function boot() {
  try { state.user = await get("/api/auth/me"); } catch { state.user = null; }
  window.addEventListener("hashchange", render);
  window.addEventListener("notif-refresh", refreshCount);
  render();
}

async function render() {
  clearPollers();
  const { path, query } = parse();
  clear(app).append(loading());
  window.scrollTo(0, 0);
  try {
    let view;
    const seg = path.split("/");
    if (state.user && (path === "login" || path === "register")) return go("#/dashboard");
    if (PUBLIC.includes(path)) view = publicShell(await publicView(path, query), path);
    else if (!state.user) return go("#/login");
    else view = await dashShell(path, query, seg);
    clear(app).append(view);
    const t = document.querySelector("h1"); if (t) { t.setAttribute("tabindex", "-1"); document.title = t.textContent + " · MedImaging"; }
  } catch (e) {
    clear(app).append(h("div", { class: "authwrap wide" }, h("div", { class: "alert a-err" }, e.message || "Something went wrong."), h("a", { class: "btn", href: "#/" }, "Back to home")));
  }
}

async function publicView(path, query) {
  switch (path) {
    case "": return pub.landing();
    case "about": return pub.aboutPage();
    case "how-it-works": return pub.howPage();
    case "features": return pub.featuresPage();
    case "specialties": return pub.specialtiesPage();
    case "doctors": return pub.doctorsPage();
    case "hospitals": return pub.hospitalsPage();
    case "contact": return pub.contactPage();
    case "login": return pub.loginPage(afterAuth);
    case "register": return pub.registerPage(afterAuth);
    case "forgot": return pub.forgotPage();
    case "reset": return pub.resetPage(query.token || "", () => go("#/login"));
    case "privacy": return pub.legalPage("privacy");
    case "terms": return pub.legalPage("terms");
  }
}

function publicShell(content, path) {
  const link = (href, label) => h("a", { href }, label);
  const header = h("header", { class: "pubhead" }, h("div", { class: "in" }, h("a", { class: "brand", href: "#/" }, icon("logo"), "MedImaging"),
    h("nav", { "aria-label": "Main" }, link("#/about", "About"), link("#/how-it-works", "How it works"), link("#/features", "Features"), link("#/specialties", "Specialties"), link("#/doctors", "Doctors"), link("#/hospitals", "Hospitals"), link("#/contact", "Contact")),
    h("span", { class: "right row" }, state.user ? h("a", { class: "btn primary sm", href: "#/dashboard" }, "Go to dashboard") : [h("a", { class: "btn sm", href: "#/login" }, "Sign in"), h("a", { class: "btn primary sm", href: "#/register" }, "Register")])));
  const footer = h("footer", { class: "foot" }, h("div", { class: "wrap grid g3" },
    h("div", null, h("h4", null, "MedImaging"), h("p", null, "A student engineering and AI research prototype for medical imaging and remote consultation. Not clinically validated. Not for emergencies.")),
    h("div", null, h("h4", null, "Platform"), link("#/how-it-works", "How it works"), link("#/doctors", "Doctor directory"), link("#/hospitals", "Hospitals")),
    h("div", null, h("h4", null, "Project"), link("#/about", "About"), link("#/contact", "Contact"), link("#/privacy", "Privacy"), link("#/terms", "Terms"))));
  return h("div", null, h("a", { href: "#main", class: "sr" }, "Skip to content"), header, h("main", { id: "main" }, content), footer);
}

async function dashShell(path, query, seg) {
  const role = state.user.role, nav = NAV[role];
  let content;
  if (seg[0] === "cases" && seg[1] && role === "patient") content = await patient.caseDetail(+seg[1]);
  else if (seg[0] === "review" && seg[1] && role === "doctor") content = await doctor.review(+seg[1]);
  else if (PAGES[role][path]) content = await PAGES[role][path](query);
  else if (PUBLIC.includes(path)) content = null;
  else content = h("div", { class: "empty" }, h("h2", null, "Page not found"), h("a", { class: "btn", href: "#/dashboard" }, "Go to dashboard"));

  const side = h("aside", { class: "sidebar", id: "side" }, h("a", { class: "brand", href: "#/" }, icon("logo"), "MedImaging"), h("div", { class: "sep", style: { paddingTop: 0 } }, { patient: "Patient", doctor: "Doctor", hospital: "Hospital" }[role]),
    h("nav", { class: "nav", "aria-label": "Dashboard" }, nav.map(([href, ic, label, isN]) => {
      const active = location.hash.split("?")[0] === href || (href === "#/cases" && seg[0] === "cases") || (href === "#/queue" && seg[0] === "review") || (href === "#/priority" && path === "priority");
      return h("a", { href, class: active ? "active" : "", "aria-current": active ? "page" : null, onclick: () => side.classList.remove("open") }, icon(ic), label, isN ? h("span", { class: "cnt hide", id: "nav-cnt" }) : null);
    })));
  const dot = h("span", { class: "dot hide", id: "bell-dot" });
  const pop = h("div", { class: "pop hide", role: "region", "aria-label": "Recent notifications" });
  const bell = h("button", { class: "iconbtn", "aria-label": "Notifications", onclick: async () => {
    pop.classList.toggle("hide"); if (pop.classList.contains("hide")) return;
    clear(pop).append(loading());
    const d = await get("/api/notifications?page_size=6"); clear(pop);
    if (!d.items.length) pop.append(h("div", { class: "item muted" }, "No notifications yet."));
    d.items.forEach((n) => pop.append(h("div", { class: "item" + (n.read_at ? "" : " unread"), onclick: () => { pop.classList.add("hide"); location.hash = "#/notifications"; } }, h("b", null, n.title), h("div", { class: "muted small" }, n.body || ""))));
    pop.append(h("div", { class: "item", style: { textAlign: "center" }, onclick: () => { pop.classList.add("hide"); location.hash = "#/notifications"; } }, "View all"));
  } }, icon("bell"), dot);
  const nm = state.user.profile.full_name || state.user.profile.name || state.user.email;
  const pm = h("div", { class: "pop hide", style: { width: "220px" } }, h("div", { class: "item" }, h("b", null, nm), h("div", { class: "muted small" }, state.user.email)), h("a", { class: "item", href: "#/profile", style: { display: "block", color: "inherit", textDecoration: "none" }, onclick: () => pm.classList.add("hide") }, "Profile & settings"),
    h("div", { class: "item", onclick: async () => { await post("/api/auth/logout"); state.user = null; location.hash = "#/"; } }, icon("logout"), " Sign out"));
  const searchBox = h("input", { type: "search", placeholder: role === "hospital" ? "Search cases…" : "Search cases by ID or title…", "aria-label": "Search", onkeydown: (e) => { if (e.key === "Enter" && role !== "hospital") location.hash = role === "doctor" ? "#/queue" : "#/cases"; } });
  const top = h("header", { class: "topbar" }, h("button", { class: "iconbtn menu-btn", "aria-label": "Menu", onclick: () => side.classList.toggle("open") }, icon("menu")),
    h("div", { class: "search" }, icon("search"), searchBox), h("span", { class: "right row" }, h("div", { class: "rel" }, bell, pop), h("div", { class: "rel" }, h("button", { class: "iconbtn", "aria-label": "Account menu", onclick: () => pm.classList.toggle("hide") }, avatar(nm, state.user.id, state.user.profile.has_photo)), pm)));
  document.addEventListener("click", (e) => { if (!pop.contains(e.target) && !bell.contains(e.target)) pop.classList.add("hide"); });
  setTimeout(refreshCount, 0);
  const poll = setInterval(refreshCount, 20000); import("./core.js").then((m) => m.onLeave(() => clearInterval(poll)));
  return h("div", { class: "app" }, side, h("div", { class: "main" }, top, h("main", { class: "page", id: "main" }, content)));
}

async function refreshCount() {
  if (!state.user) return;
  try {
    const d = await get("/api/notifications?page_size=1&unread=1");
    const dot = document.getElementById("bell-dot"), cnt = document.getElementById("nav-cnt");
    [dot, cnt].forEach((el) => { if (el) { el.textContent = d.unread > 99 ? "99+" : d.unread; el.classList.toggle("hide", !d.unread); } });
  } catch { /* ignore */ }
}

boot();
