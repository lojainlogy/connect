// Shared UI pieces used by all three role dashboards.
import { h, icon, get, post, put, state, onLeave, fmtDate, fmtDateTime, empty, loading, field, pager, debounce, q, avatar, toast, showError, clear } from "./core.js";

export const STATUS = {
  draft: ["", "file"], uploaded: ["b-blue", "upload"], processing: ["b-blue", "cpu"], ai_completed: ["b-teal", "cpu"], awaiting_doctor: ["b-amber", "clock"],
  under_review: ["b-blue", "eye"], info_requested: ["b-amber", "alert"], report_ready: ["b-green", "file"], completed: ["b-green", "check"], processing_failed: ["b-red", "alert"],
};
export const STATUS_LABELS = { draft: "Draft", uploaded: "Uploaded", processing: "Processing", ai_completed: "AI Analysis Completed", awaiting_doctor: "Awaiting Doctor", under_review: "Under Review", info_requested: "Additional Information Requested", report_ready: "Report Ready", completed: "Completed", processing_failed: "Processing Failed" };
export const statusBadge = (st, label) => { const [c, i] = STATUS[st] || ["", "file"]; return h("span", { class: "badge " + c }, icon(i), label || STATUS_LABELS[st] || st); };
export const caseLink = (role, id) => (role === "doctor" ? `#/review/${id}` : role === "hospital" ? `#/hospital/cases` : `#/cases/${id}`);

export function timeline(events) {
  const LBL = { created: "Case created", status_changed: "Status", assigned: "Assigned", files_added: "Files added", assessment_saved: "Assessment saved", assessment_confirmed: "Assessment confirmed", report_generated: "Report drafted" };
  return h("ol", { class: "timeline" }, events.map((e) => h("li", null, h("div", null, h("b", null, e.detail || LBL[e.event] || e.event)),
    h("div", { class: "muted small" }, fmtDateTime(e.created_at), e.actor_role ? ` · ${e.actor_role}` : " · system"))));
}

// ---------------- AI panels ----------------
const PIPE = [["uploaded", "Uploaded"], ["validating", "Validating"], ["running_analysis", "Running AI analysis"], ["processing_results", "Processing results"], ["completed", "Completed"]];
export function aiPanel(ai) {
  const root = h("div");
  root.append(h("div", { class: "alert a-warn" }, h("b", null, "AI-generated, preliminary and unverified. "), "Research prototype output, not a diagnosis, and not clinically validated. A physician reviews every case."));
  const st = ai.processing_status;
  if (st === "not_started") { root.append(h("div", { class: "alert a-info" }, "AI analysis has not been run for this case (it requires the patient's consent).")); return root; }
  if (["uploaded", "validating", "running_analysis", "processing_results"].includes(st)) {
    const at = PIPE.findIndex((p) => p[0] === st);
    root.append(h("div", { class: "aibox" }, h("span", { class: "tag" }, "AI processing"), h("div", { class: "row" }, h("span", { class: "spin" }), h("b", null, PIPE[at][1] + "…")),
      h("div", { class: "stepper" }, PIPE.map((p, i) => h("span", { class: "step " + (i < at ? "done" : i === at ? "now" : "") }, p[1])))));
    return root;
  }
  if (st === "failed") {
    root.append(h("div", { class: "alert a-err" }, h("b", null, "AI processing failed. "), (ai.errors || []).join(" ") || "Unknown error.", h("div", { class: "small", style: { marginTop: ".3rem" } }, "The case can still be reviewed by a physician.")));
    return root;
  }
  const r = ai.result, d = r.diagnosis_analysis, u = r.urgency_classification, pre = r.preprocessing;
  // Module 1
  const m1 = h("div", { class: "aibox" }, h("span", { class: "tag" }, "AI · Module 1"), h("h4", null, "Medical diagnosis AI"));
  if (!d.available) m1.append(h("div", { class: "unavail" }, icon("info"), h("div", null, d.reason || "Diagnosis model is not currently available.", h("div", { class: "small" }, "No findings are shown because no trained and evaluated model is connected."))));
  else {
    m1.append(h("dl", { class: "kv" }, h("dt", null, "Model"), h("dd", null, `${d.model_name || ""} ${d.model_version || ""}`), h("dt", null, "Task"), h("dd", null, d.task || "—"),
      h("dt", null, "Uncertainty"), h("dd", null, d.uncertainty == null ? "Not provided" : d.uncertainty.toFixed(2))));
    m1.append(h("h4", { style: { marginTop: ".6rem" } }, "Predicted findings"));
    d.predictions.forEach((p) => m1.append(h("div", { class: "bar" }, h("span", { style: { width: "130px" } }, p.label), h("div", { class: "track" }, h("i", { style: { width: p.score * 100 + "%" } })), h("b", null, (p.score * 100).toFixed(0) + "%"))));
    if (!d.predictions.length) m1.append(h("div", { class: "muted small" }, "The model returned no findings above its reporting threshold."));
    if (d.explanation) m1.append(h("div", { class: "small", style: { marginTop: ".4rem" } }, "Visual explanation: ", typeof d.explanation === "string" ? d.explanation : "available"));
    if ((d.limitations || []).length) m1.append(h("div", { class: "small muted", style: { marginTop: ".4rem" } }, h("b", null, "Limitations: "), d.limitations.join(" · ")));
  }
  // Module 2
  const m2 = h("div", { class: "aibox" }, h("span", { class: "tag" }, "AI · Module 2 · Experimental"), h("h4", null, "Urgency classification AI"));
  if (!u.available) m2.append(h("div", { class: "unavail" }, icon("info"), h("div", null, u.reason || "Urgency classification model is not currently available.")));
  else m2.append(h("div", { class: "row" }, h("span", { class: "badge b-amber" }, u.category), u.confidence != null ? h("span", { class: "small muted" }, `confidence ${(u.confidence * 100).toFixed(0)}%`) : null),
    u.explanation ? h("div", { class: "small" }, String(u.explanation)) : null);
  m2.append(h("div", { class: "small muted", style: { marginTop: ".4rem" } }, u.disclaimer));
  // Module 3
  const m3 = h("div", { class: "aibox" }, h("span", { class: "tag" }, "AI · Module 3 · Image processing"), h("h4", null, "Preprocessing and image quality"),
    h("div", { class: "small" }, pre.status || "—"), h("div", { class: "small muted" }, "Technical image-quality heuristics only. These are not medical findings."));
  (r.files || []).forEach((f) => m3.append(h("div", { style: { marginTop: ".5rem", fontSize: ".85rem" } }, h("div", { class: "row" }, h("b", null, f.name), h("span", { class: "badge " + (f.status === "inspected" ? "b-green" : f.status === "unsupported" ? "b-amber" : "b-red") }, f.status)),
    h("div", { class: "muted" }, Object.entries(f.details || {}).filter(([k]) => k !== "quality_frame").map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(" · ")),
    [...(f.quality_notes || []), ...(f.notes || [])].map((n) => h("div", null, "• " + n)))));
  if ((r.processing_errors || []).length) m3.append(h("div", { class: "alert a-err", style: { marginTop: ".5rem" } }, r.processing_errors.join(" ")));
  root.append(m1, m2, m3, h("div", { class: "muted small" }, `Processed ${fmtDateTime(ai.updated_at)} · ${r.model_version ? "model " + r.model_version : "no trained model used"}`));
  return root;
}

export function aiLive(caseId, initial, onDone) {
  const box = h("div");
  let alive = true, timer = null;
  const draw = (ai) => { clear(box); box.append(aiPanel(ai)); };
  const busy = (st) => ["uploaded", "validating", "running_analysis", "processing_results"].includes(st);
  const tick = async () => {
    if (!alive) return;
    try {
      const ai = await get(`/api/ai/results/${caseId}`);
      draw(ai);
      if (busy(ai.processing_status)) timer = setTimeout(tick, 1500); else onDone && onDone(ai);
    } catch { timer = setTimeout(tick, 4000); }
  };
  draw(initial);
  if (busy(initial.processing_status)) timer = setTimeout(tick, 1200);
  onLeave(() => { alive = false; clearTimeout(timer); });
  box.refresh = () => { clearTimeout(timer); tick(); };
  return box;
}

// ---------------- messages ----------------
export function messagesPanel(caseId, { canWrite = true, onSent } = {}) {
  const list = h("div", { class: "msgs", "aria-live": "polite" });
  const ta = h("textarea", { placeholder: "Write a message…", "aria-label": "Message", style: { minHeight: "60px" } });
  let alive = true;
  const load = async () => {
    try {
      const { messages } = await get(`/api/cases/${caseId}/messages`);
      const atEnd = list.scrollTop + list.clientHeight >= list.scrollHeight - 30;
      clear(list);
      if (!messages.length) list.append(h("div", { class: "muted small" }, "No messages yet."));
      messages.forEach((m) => list.append(h("div", { class: "msg" + (m.mine ? " mine" : "") + (m.kind === "info_request" ? " req" : "") },
        h("small", null, (m.kind === "info_request" ? "Information request · " : "") + (m.mine ? "You" : m.sender_name || m.sender_role) + " · " + fmtDateTime(m.created_at) + (m.mine && m.read_at ? " · read" : "")), m.body)));
      if (atEnd) list.scrollTop = list.scrollHeight;
    } catch { /* ignore transient */ }
  };
  const send = async () => {
    const body = ta.value.trim(); if (!body) return;
    try { await post(`/api/cases/${caseId}/messages`, { body }); ta.value = ""; await load(); list.scrollTop = list.scrollHeight; onSent && onSent(); } catch (e) { showError(e); }
  };
  load();
  const t = setInterval(() => alive && load(), 10000);
  onLeave(() => { alive = false; clearInterval(t); });
  return h("div", null, list, canWrite ? h("div", { class: "col", style: { marginTop: ".5rem" } }, ta, h("div", { class: "row" }, h("button", { class: "btn teal sm", onclick: send }, icon("send"), "Send"),
    h("span", { class: "hint" }, "Do not use messages for emergencies. Contact local emergency services."))) : null);
}

// ---------------- case list (cards for patients, table for doctors/hospital) ----------------
export function casesList({ role, fixedStatus, pageSize = 10, extraFilters = false, rowAction, priorityOnly = false }) {
  const root = h("div"), results = h("div");
  const st = { q: "", status: fixedStatus || "", sort: role === "doctor" ? "priority" : "date_desc", page: 1, date_from: "", date_to: "", specialty: "" };
  const inp = (type, key, ph) => h("input", { type, placeholder: ph, "aria-label": ph || key, value: st[key], oninput: debounce((e) => { st[key] = e.target.value; st.page = 1; load(); }, 300) });
  const sel = (key, opts, label) => h("select", { "aria-label": label, onchange: (e) => { st[key] = e.target.value; st.page = 1; load(); } }, opts.map(([v, l]) => h("option", { value: v, selected: st[key] === v }, l)));
  const statusOpts = [["", "All statuses"], ...Object.entries(STATUS_LABELS).filter(([k]) => role !== "doctor" || k !== "draft").map(([k, v]) => [k, v])];
  root.append(h("div", { class: "toolbar" },
    h("div", { class: "grow" }, h("label", null, "Search"), inp("search", "q", "Search by ID, title or specialty")),
    h("div", null, h("label", null, "Status"), sel("status", statusOpts, "Status")),
    h("div", null, h("label", null, "Sort"), sel("sort", role === "doctor" ? [["priority", "Priority first"], ["date_desc", "Newest first"], ["date_asc", "Oldest first"], ["updated", "Recently updated"]] : [["date_desc", "Newest first"], ["date_asc", "Oldest first"], ["updated", "Recently updated"]], "Sort")),
    extraFilters ? [h("div", null, h("label", null, "From"), inp("date", "date_from")), h("div", null, h("label", null, "To"), inp("date", "date_to"))] : null), results);
  async function load() {
    clear(results).append(loading());
    try {
      const d = await get("/api/cases?" + q({ ...st, page_size: pageSize, priority_only: priorityOnly ? "1" : undefined }));
      clear(results);
      if (!d.items.length) { results.append(empty(st.q || st.status ? "No cases match your filters." : role === "patient" ? "You have not submitted any cases yet." : "No cases to show.", "folder",
        role === "patient" && !st.q && !st.status ? h("a", { class: "btn primary", href: "#/upload", style: { marginTop: ".8rem" } }, icon("upload"), "Upload your first case") : null)); return; }
      results.append(role === "patient" ? caseCards(d.items) : caseTable(d.items, role, rowAction), pager(d.total, d.page, d.page_size, (p) => { st.page = p; load(); }));
    } catch (e) { clear(results).append(h("div", { class: "alert a-err" }, e.message)); }
  }
  load();
  return root;
}

function caseCards(items) {
  return h("div", { class: "grid g2" }, items.map((c) => h("div", { class: "card" },
    h("div", { class: "row" }, h("b", { class: "mono" }, c.case_code), h("span", { class: "right" }, statusBadge(c.status))),
    h("h3", { style: { margin: ".4rem 0 .2rem" } }, c.title),
    h("dl", { class: "kv" }, h("dt", null, "Specialty"), h("dd", null, c.specialty || "—"), h("dt", null, "Doctor"), h("dd", null, c.doctor_name || "Not assigned yet"),
      h("dt", null, "Submitted"), h("dd", null, fmtDate(c.submitted_at || c.created_at)), h("dt", null, "Updated"), h("dd", null, fmtDateTime(c.updated_at))),
    h("a", { class: "btn sm", href: `#/cases/${c.id}`, style: { marginTop: ".7rem" } }, "Open case"))));
}

function caseTable(items, role, rowAction) {
  const head = role === "doctor" ? ["", "Case ID", "Patient", "Submitted", "Specialty", "Status", "AI processing", "Urgency (experimental)", ""] : ["Case ID", "Specialty", "Doctor", "Status", "Submitted", ""];
  return h("div", { class: "tablewrap card", style: { padding: 0 } }, h("table", null, h("thead", null, h("tr", null, head.map((x) => h("th", null, x)))),
    h("tbody", null, items.map((c) => h("tr", { class: role === "doctor" ? "click" : "", onclick: role === "doctor" ? () => (location.hash = `#/review/${c.id}`) : null },
      role === "doctor" ? [h("td", null, c.priority ? h("span", { title: "Flagged by physician", class: "badge b-red" }, icon("flag")) : null), h("td", { class: "mono" }, c.case_code), h("td", { class: "mono" }, c.patient_code || "—"),
        h("td", null, fmtDate(c.submitted_at)), h("td", null, c.specialty || "—"), h("td", null, statusBadge(c.status)),
        h("td", null, h("span", { class: "badge" }, (c.ai.status || "").replace(/_/g, " "))), h("td", null, c.ai.urgency ? h("span", { class: "badge b-amber" }, c.ai.urgency) : h("span", { class: "muted small" }, "n/a")),
        h("td", null, h("a", { class: "btn sm", href: `#/review/${c.id}` }, "Open"))]
        : [h("td", { class: "mono" }, c.case_code), h("td", null, c.specialty || "—"), h("td", null, c.doctor_name || "—"), h("td", null, statusBadge(c.status)), h("td", null, fmtDate(c.submitted_at)),
          h("td", null, rowAction ? rowAction(c) : null)])))));
}

// ---------------- doctor directory ----------------
export async function doctorDirectory({ onSelect, publicView = false } = {}) {
  const root = h("div"), list = h("div");
  const f = { q: "", specialty: "", hospital_id: "", availability: "" };
  const [{ specialties }, { hospitals }] = await Promise.all([get("/api/public/specialties"), get("/api/public/hospitals")]);
  const sel = (key, label, opts) => h("div", null, h("label", null, label), h("select", { onchange: (e) => { f[key] = e.target.value; load(); } }, opts.map(([v, l]) => h("option", { value: v }, l))));
  root.append(h("div", { class: "toolbar" }, h("div", { class: "grow" }, h("label", null, "Name"), h("input", { type: "search", placeholder: "Search doctors by name", oninput: debounce((e) => { f.q = e.target.value; load(); }) })),
    sel("specialty", "Specialty", [["", "All specialties"], ...specialties.map((x) => [x, x])]), sel("hospital_id", "Hospital", [["", "All hospitals"], ...hospitals.map((x) => [x.id, x.name])]),
    sel("availability", "Availability", [["", "Any"], ["available", "Available"], ["limited", "Limited"], ["unavailable", "Unavailable"]])), list);
  async function load() {
    clear(list).append(loading());
    const { doctors } = await get("/api/public/doctors?" + q(f));
    clear(list);
    if (!doctors.length) { list.append(empty("No doctors match your search.", "users")); return; }
    list.append(h("div", { class: "grid g2" }, doctors.map((d) => h("div", { class: "card dcard" }, avatar(d.full_name, d.id, d.has_photo, true),
      h("div", { class: "body" }, h("h3", { style: { margin: 0 } }, d.full_name),
        h("div", { class: "row" }, h("span", { class: "badge b-teal" }, d.specialty), h("span", { class: "badge " + (d.availability === "available" ? "b-green" : d.availability === "limited" ? "b-amber" : "b-red") }, d.availability), d.verified ? h("span", { class: "badge b-navy" }, "Verified") : null),
        h("p", { class: "muted" }, d.qualifications || "Qualifications not provided"), h("p", null, d.bio || ""),
        h("p", { class: "small" }, icon("building"), " ", d.hospitals.length ? d.hospitals.map((x) => x.name).join(", ") : "Independent (no hospital affiliation)"),
        publicView ? h("a", { class: "btn sm", href: "#/login" }, "Sign in to send a case")
          : onSelect ? h("button", { class: "btn teal sm", disabled: d.availability === "unavailable", onclick: () => onSelect(d) }, d.availability === "unavailable" ? "Not accepting cases" : "Select this doctor") : null)))));
  }
  load();
  return root;
}

// ---------------- notifications page ----------------
export async function notificationsPage(role) {
  const root = h("div"), list = h("div");
  let page = 1;
  async function load() {
    clear(list).append(loading());
    const d = await get(`/api/notifications?page=${page}&page_size=15`);
    clear(list);
    if (!d.items.length) { list.append(empty("No notifications yet.", "bell")); return; }
    list.append(h("div", { class: "card", style: { padding: 0 } }, d.items.map((n) => h("div", { class: "item", style: { padding: ".8rem 1rem", borderBottom: "1px solid var(--border)", background: n.read_at ? "" : "#f1f9fa", cursor: n.case_id ? "pointer" : "" },
      onclick: async () => { if (!n.read_at) await put(`/api/notifications/${n.id}/read`); if (n.case_id) location.hash = caseLink(role, n.case_id); else load(); } },
      h("div", { class: "row" }, h("b", null, n.title), !n.read_at ? h("span", { class: "badge b-teal" }, "New") : null, h("span", { class: "muted small right" }, fmtDateTime(n.created_at))), h("div", { class: "muted small" }, n.body || "")))), pager(d.total, d.page, d.page_size, (p) => { page = p; load(); }));
  }
  root.append(h("div", { class: "row", style: { marginBottom: ".8rem" } }, h("button", { class: "btn sm", onclick: async () => { await post("/api/notifications/read-all"); toast("All marked as read", "ok"); load(); window.dispatchEvent(new Event("notif-refresh")); } }, icon("check"), "Mark all as read")), list);
  load();
  return root;
}

// ---------------- profile / settings ----------------
export async function profilePage() {
  const me = await get("/api/auth/me"), p = me.profile, role = me.role;
  const inputs = {};
  const tx = (key, label, o = {}) => { inputs[key] = o.area ? h("textarea", { value: p[key] || "" }) : h("input", { type: o.type || "text", value: p[key] || "" }); return field(label, inputs[key], { optional: o.optional, hint: o.hint }); };
  const form = h("div", { class: "card" }, h("h2", null, "Profile"));
  if (role === "patient") form.append(tx("full_name", "Full name"), h("div", { class: "grid g2" }, tx("dob", "Date of birth", { type: "date", optional: true }), tx("sex", "Sex", { optional: true })), tx("phone", "Phone", { optional: true }),
    h("div", { class: "small muted" }, `Your patient ID is ${p.patient_code}. Consent recorded ${fmtDate(p.consented_at)} (version ${p.consent_version}).`));
  if (role === "doctor") {
    inputs.availability = h("select", null, ["available", "limited", "unavailable"].map((v) => h("option", { value: v, selected: p.availability === v }, v[0].toUpperCase() + v.slice(1))));
    form.append(tx("full_name", "Full name"), tx("specialty", "Specialty"), tx("qualifications", "Qualifications"), tx("bio", "Short bio", { area: true, optional: true }), tx("phone", "Contact phone", { optional: true }), field("Availability", inputs.availability));
  }
  if (role === "hospital") form.append(tx("name", "Institution name"), tx("city", "City", { optional: true }), tx("address", "Address", { optional: true }), tx("phone", "Phone", { optional: true }), tx("description", "Description", { area: true, optional: true }));
  const save = h("button", { class: "btn primary", onclick: async () => {
    const body = {}; Object.entries(inputs).forEach(([k, el]) => (body[k] = el.value));
    try { const r = await put("/api/me", body); state.user = { ...state.user, profile: r.profile }; toast("Profile saved", "ok"); window.dispatchEvent(new Event("profile-updated")); } catch (e) { showError(e); }
  } }, "Save changes");
  form.append(save);
  const root = h("div", { class: "grid g2" }, form);
  const side = h("div", { class: "col" });
  if (role !== "patient") {
    const file = h("input", { type: "file", accept: "image/jpeg,image/png", "aria-label": "Photo" });
    side.append(h("div", { class: "card" }, h("h3", null, "Profile picture"), h("div", { class: "row" }, avatar(p.full_name || p.name, me.id, p.has_photo, true), file,
      h("button", { class: "btn sm", onclick: async () => { if (!file.files[0]) return; const fd = new FormData(); fd.append("photo", file.files[0]); try { await put("/api/me/photo", fd); toast("Photo updated", "ok"); } catch (e) { showError(e); } } }, "Upload"))));
  }
  if (role === "doctor") side.append(await affiliationsCard());
  const cur = h("input", { type: "password", autocomplete: "current-password" }), nw = h("input", { type: "password", autocomplete: "new-password" });
  side.append(h("div", { class: "card" }, h("h3", null, "Change password"), field("Current password", cur), field("New password", nw, { hint: "At least 8 characters, with letters and digits." }),
    h("button", { class: "btn", onclick: async () => { try { await post("/api/auth/change-password", { current_password: cur.value, new_password: nw.value }); cur.value = nw.value = ""; toast("Password changed", "ok"); } catch (e) { showError(e); } } }, "Update password")));
  root.append(side);
  return root;
}

async function affiliationsCard() {
  const card = h("div", { class: "card" }, h("h3", null, "Hospital affiliations"));
  async function load() {
    const [{ affiliations }, { hospitals }] = await Promise.all([get("/api/doctor/affiliations"), get("/api/public/hospitals")]);
    clear(card).append(h("h3", null, "Hospital affiliations"));
    if (!affiliations.length) card.append(h("div", { class: "muted small" }, "Not affiliated with any institution."));
    affiliations.forEach((a) => card.append(h("div", { class: "row", style: { marginBottom: ".4rem" } }, h("b", null, a.hospital_name), a.department ? h("span", { class: "muted small" }, a.department) : null,
      h("span", { class: "badge " + (a.status === "approved" ? "b-green" : "b-amber") }, a.status === "invited" ? "invitation received" : a.status === "requested" ? "request pending" : a.status),
      a.status === "invited" ? h("span", { class: "right row" }, h("button", { class: "btn sm teal", onclick: async () => { await post(`/api/doctor/affiliations/${a.id}/respond`, { accept: true }); toast("Joined", "ok"); load(); } }, "Accept"),
        h("button", { class: "btn sm", onclick: async () => { await post(`/api/doctor/affiliations/${a.id}/respond`, { accept: false }); load(); } }, "Decline")) : null)));
    const have = new Set(affiliations.map((a) => a.hospital_id)), sel = h("select", { "aria-label": "Hospital" }, hospitals.filter((x) => !have.has(x.id)).map((x) => h("option", { value: x.id }, x.name)));
    if (sel.options.length) card.append(h("div", { class: "row", style: { marginTop: ".6rem" } }, sel, h("button", { class: "btn sm", onclick: async () => { try { await post("/api/doctor/affiliations", { hospital_id: +sel.value }); toast("Request sent", "ok"); load(); } catch (e) { showError(e); } } }, "Request affiliation")));
  }
  await load();
  return card;
}
