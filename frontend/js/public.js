// Public pages and authentication screens.
import { h, s, icon, get, post, state, clear, field, toast, showError, avatar } from "./core.js";
import { doctorDirectory } from "./shared.js";
import { nearbyFinder } from "./nearby.js";

const SPECIALTIES = [
  ["Radiology", "Plain films, CT, MRI and ultrasound image review."], ["Cardiology", "Heart and vascular imaging studies."], ["Pulmonology", "Chest imaging and lung conditions."],
  ["Neurology", "Brain and spine imaging."], ["Orthopedics", "Bone, joint and musculoskeletal imaging."], ["Oncology", "Imaging follow-up in cancer care."],
  ["Gastroenterology", "Abdominal and digestive tract imaging."], ["Pediatrics", "Imaging questions for children."],
];
const FEATURES = [
  ["cpu", "AI-assisted medical image analysis", "Uploaded images pass through a processing pipeline. When trained models are connected, their output is shown as preliminary and unverified."],
  ["scan", "Medical image upload and viewing", "DICOM, JPG, PNG and PDF files. Doctors review studies in an integrated viewer with zoom, window/level and slices."],
  ["stethoscope", "Remote doctor consultation", "Choose a doctor from the directory and send your case for review without travelling."],
  ["flag", "Urgency classification research", "An experimental research module for review prioritisation. It is never a clinical triage decision."],
  ["folder", "Medical case management", "Every case has a unique ID, a clear status and a timeline from upload to report."],
  ["lock", "Secure medical records", "Role-based access, protected file storage, audit logs and consent controls."],
  ["building", "Hospital integration", "Institutions manage affiliated doctors, departments and aggregate statistics."],
  ["bell", "Notifications and case tracking", "Real events (case received, review started, report published) notify the people involved."],
];
const FAQ = [
  ["Does the AI diagnose me?", "No. AI output is preliminary and unverified. Only a physician can review and confirm findings, and the final report is written by the doctor."],
  ["Are the AI models available now?", "This prototype is built so trained models can be connected. Until one is, the platform clearly shows that the AI module is unavailable instead of showing simulated results."],
  ["Which files can I upload?", "DICOM (.dcm), JPG, JPEG, PNG and PDF. Files are checked for type and content before they are accepted."],
  ["Who can see my case?", "You, and the doctor you send it to. A hospital sees only a case summary, and only if you allow institutional visibility for that case."],
  ["Is this for emergencies?", "No. If you think you are having a medical emergency, contact your local emergency services immediately."],
  ["Is this a certified medical device?", "No. It is a student engineering and AI research prototype and has not been clinically validated."],
];

export function heroVisual() {
  const svg = s("svg", { viewBox: "0 0 460 370", role: "img", "aria-label": "Illustration: a medical image flows from the patient through preliminary AI analysis to a physician who confirms it", style: { width: "100%", height: "auto" } });
  svg.append(s("rect", { x: 1, y: 1, width: 458, height: 236, rx: 8, fill: "#0d1620", stroke: "#2d4057" }));
  for (let i = 1; i < 11; i++) svg.append(s("line", { x1: i * 41.8, y1: 2, x2: i * 41.8, y2: 236, stroke: "#14202e" }));
  [[112, 88], [84, 64], [54, 40]].forEach(([rx, ry], i) => svg.append(s("ellipse", { cx: 230, cy: 118, rx, ry, fill: i === 2 ? "#13273b" : "none", stroke: ["#35506f", "#4b6a8d", "#5f82a8"][i], "stroke-width": 1.5 })));
  svg.append(s("path", { d: "M230 40v156M150 118h160", stroke: "#22404f", "stroke-dasharray": "3 4" }), s("rect", { x: 14, y: 14, width: 150, height: 22, rx: 3, fill: "#0b2545" }),
    s("text", { x: 22, y: 29, fill: "#9fd9e0", "font-size": 11 }, "CT · slice 42 / 128"), s("rect", { x: 14, y: 206, width: 200, height: 20, rx: 3, fill: "#0b2545" }),
    s("text", { x: 22, y: 220, fill: "#c3d1e3", "font-size": 11 }, "AI analysis: preliminary, unverified"));
  svg.append(s("line", { x1: 2, y1: 118, x2: 458, y2: 118, stroke: "#22b8c7", "stroke-opacity": ".35" }));
  const node = (x, label, sub, stroke, dash) => [s("circle", { cx: x, cy: 300, r: 28, fill: "#0e2a4d", stroke, "stroke-width": 2, "stroke-dasharray": dash || "" }), s("text", { x, y: 305, fill: "#fff", "font-size": 13, "text-anchor": "middle", "font-weight": 700 }, label), s("text", { x, y: 350, fill: "#c3d1e3", "font-size": 11.5, "text-anchor": "middle" }, sub)];
  svg.append(...node(70, "You", "Upload case", "#22b8c7"), ...node(230, "AI", "Preliminary analysis", "#6d8fb8", "4 3"), ...node(390, "Dr", "Review & report", "#6fc29a"));
  [[100, 200], [260, 360]].forEach(([a, b]) => svg.append(s("path", { d: `M${a} 300H${b}`, stroke: "#6d8fb8", "stroke-width": 1.5, "marker-end": "url(#ar)" })));
  const defs = s("defs", null, s("marker", { id: "ar", markerWidth: 8, markerHeight: 8, refX: 6, refY: 4, orient: "auto" }, s("path", { d: "M0 0L8 4L0 8z", fill: "#6d8fb8" })));
  svg.prepend(defs);
  return svg;
}

const featureGrid = () => h("div", { class: "grid g2" }, FEATURES.map(([i, t, d]) => h("div", { class: "feat" }, h("div", { class: "ic" }, icon(i)), h("div", null, h("h4", null, t), h("p", null, d)))));
const stepsRow = () => h("div", { class: "steps" }, [["Upload your medical case", "Add DICOM, JPG, PNG or PDF files and a few details. Most fields are optional."], ["AI processes the supported files", "Files are validated and prepared. Connected models add preliminary output."],
  ["A doctor reviews the case", "The physician examines the images and any AI output, and forms their own assessment."], ["Receive your report and follow-up", "Your doctor publishes a report. You can message them and track the case."]].map(([t, d]) => h("div", { class: "s" }, h("h4", null, t), h("p", { class: "muted small" }, d))));
const faq = () => h("div", null, FAQ.map(([q, a]) => h("details", null, h("summary", null, q), h("p", null, a))));
const section = (title, lead, body, alt) => h("section", { class: "section" + (alt ? " alt" : ""), id: title.toLowerCase().replace(/[^a-z]+/g, "-") }, h("div", { class: "wrap" }, h("h2", null, title), lead ? h("p", { class: "lead" }, lead) : null, body));

export function landing() {
  const root = h("div");
  root.append(h("section", { class: "hero" }, h("div", { class: "wrap" },
    h("div", null, h("h1", null, "Medical Imaging. Smarter Analysis. Connected Care."),
      h("p", null, "A unified platform connecting patients, physicians, and healthcare institutions through accessible medical imaging, AI-assisted analysis, and remote medical consultation."),
      h("div", { class: "row", style: { marginTop: "1.2rem" } }, h("a", { class: "btn teal", href: state.user ? "#/upload" : "#/register" }, icon("upload"), "Upload Your Case"), h("a", { class: "btn ghost", href: "#/doctors" }, icon("search"), "Find a Doctor")),
      h("p", { class: "small", style: { marginTop: "1rem", color: "#9db2c9" } }, "AI supports physicians; it does not replace them. Research prototype, not for emergencies.")),
    heroVisual())));
  root.append(section("Features", "Everything needed to move a medical imaging case from upload to report.", featureGrid()));
  root.append(section("How it works", null, stepsRow(), true));
  root.append(section("Supported medical file formats", null, h("div", { class: "grid g4" }, [["DICOM (.dcm)", "Uncompressed single-frame, multi-frame and multi-slice studies."], ["JPG / JPEG", "Ordinary medical images and photographs."], ["PNG", "Lossless exported images."], ["PDF", "Reports and scanned documents. Inspected for text and images."]]
    .map(([t, d]) => h("div", { class: "card" }, h("h4", null, t), h("p", { class: "muted small", style: { margin: 0 } }, d))))));
  root.append(section("Featured specialties", null, h("div", { class: "grid g4" }, SPECIALTIES.slice(0, 8).map(([t, d]) => h("div", { class: "card" }, h("h4", null, t), h("p", { class: "muted small", style: { margin: 0 } }, d)))), true));
  root.append(section("How AI assists medical professionals", null, h("div", { class: "grid g3" }, [["Prepares the data", "Validates files, reads metadata, normalises images and reports basic image-quality notes."], ["Offers preliminary output", "When a trained model is connected it provides predictions with confidence and uncertainty, always labelled as AI-generated."], ["Leaves decisions to the doctor", "The physician confirms, rejects or modifies AI output. Their assessment is stored separately and is the only one in the final report."]].map(([t, d]) => h("div", { class: "card" }, h("h4", null, t), h("p", { class: "muted small", style: { margin: 0 } }, d))))));
  root.append(section("Platform benefits", null, h("div", { class: "grid g3" }, [["Patients", "Submit imaging remotely, track every step, and get a physician's report in one place."], ["Doctors", "A focused review workspace with image viewer, AI context and structured reporting."], ["Institutions", "Manage affiliated doctors and departments, and see aggregate workload statistics."]].map(([t, d]) => h("div", { class: "card" }, h("h3", null, t), h("p", { class: "muted", style: { margin: 0 } }, d)))), true));
  root.append(section("Frequently asked questions", null, faq()));
  return root;
}

export const aboutPage = () => h("div", { class: "wrap section" }, h("h1", null, "About the project"),
  h("p", { class: "lead" }, "MedImaging is a student engineering and AI research prototype that connects patients, doctors and hospitals around medical imaging."),
  h("div", { class: "card" }, h("h3", null, "What it is"), h("p", null, "A single web application where the interface and permissions change with the user's role. Patients upload imaging cases, doctors review them with the help of preliminary AI analysis, and hospitals manage their affiliated doctors."),
    h("h3", null, "What it is not"), h("ul", null, h("li", null, "Not a clinically validated or certified medical device."), h("li", null, "Not a replacement for a doctor, and not for emergencies."), h("li", null, "AI models are research components. When none is connected, the platform says so instead of simulating results."))),
  h("div", { style: { marginTop: "1rem" } }, featureGrid()));
export const howPage = () => h("div", { class: "wrap section" }, h("h1", null, "How it works"), stepsRow(), h("div", { class: "card", style: { marginTop: "1rem" } }, h("h3", null, "Case statuses"), h("p", { class: "muted" }, "Draft → Uploaded → Processing → AI Analysis Completed → Awaiting Doctor → Under Review → (Additional Information Requested) → Report Ready → Completed. If processing fails, the case can still be reviewed by a doctor.")));
export const featuresPage = () => h("div", { class: "wrap section" }, h("h1", null, "Features"), featureGrid());
export const specialtiesPage = () => h("div", { class: "wrap section" }, h("h1", null, "Medical specialties"), h("div", { class: "grid g3" }, SPECIALTIES.map(([t, d]) => h("div", { class: "card" }, h("h3", null, t), h("p", { class: "muted", style: { margin: 0 } }, d)))));
export const legalPage = (kind) => h("div", { class: "wrap section" }, h("h1", null, kind === "privacy" ? "Privacy notice" : "Terms of use"), h("div", { class: "card" },
  kind === "privacy" ? [h("p", null, "This is a prototype. Do not upload information you are not comfortable sharing with the project team and the doctor you choose."), h("ul", null, h("li", null, "Your cases are visible to you and to the doctor assigned to them."), h("li", null, "Hospitals see a summary only if you allow institutional visibility for a case."), h("li", null, "AI analysis runs only with your consent and on this system's own AI service. Images are not sent to third-party AI services."), h("li", null, "Access to files and reports is logged."))]
    : [h("p", null, "This platform is a student research prototype. It does not provide emergency care, is not clinically validated, and AI output is preliminary and unverified."), h("p", null, "Doctors are responsible for their own medical judgment. Use of this prototype does not create a doctor–patient relationship beyond the consultations you choose to have.")]));

export async function doctorsPage() { const d = await doctorDirectory({ publicView: !state.user, onSelect: state.user && state.user.role === "patient" ? (x) => (location.hash = "#/upload?doctor=" + x.id) : null }); return h("div", { class: "wrap section" }, h("h1", null, "Doctor directory"), h("p", { class: "muted" }, "Registered doctors on MedImaging. Nearby listings come from OpenStreetMap volunteers and link to maps; they are not verified by this platform."), nearbyFinder(), d); }
export async function hospitalsPage() {
  const { hospitals } = await get("/api/public/hospitals");
  return h("div", { class: "wrap section" }, h("h1", null, "Hospitals and institutions"), hospitals.length ? h("div", { class: "grid g2" }, hospitals.map((x) => h("div", { class: "card dcard" }, avatar(x.name, x.id, x.has_photo, true),
    h("div", { class: "body" }, h("h3", { style: { margin: 0 } }, x.name), h("div", { class: "muted small" }, [x.city, x.address].filter(Boolean).join(" · ")), h("p", null, x.description || ""),
      h("div", { class: "row" }, h("span", { class: "badge b-teal" }, `${x.doctors} affiliated doctor${x.doctors === 1 ? "" : "s"}`), x.departments.map((d) => h("span", { class: "badge" }, d))))))) : h("p", { class: "muted" }, "No institutions registered yet."));
}
export function contactPage() {
  const name = h("input", { type: "text" }), email = h("input", { type: "email" }), msg = h("textarea");
  return h("div", { class: "authwrap wide" }, h("h1", null, "Contact"), h("div", { class: "card" }, h("p", { class: "muted" }, "Questions about the project? Send us a message. Do not include medical details here, and do not use this form for emergencies."),
    field("Name", name, { optional: true }), field("Email", email, { optional: true }), field("Message", msg),
    h("button", { class: "btn primary", onclick: async () => { try { await post("/api/public/contact", { name: name.value, email: email.value, message: msg.value }); toast("Message sent. Thank you.", "ok"); name.value = email.value = msg.value = ""; } catch (e) { showError(e); } } }, "Send message")));
}

// ---------------- auth ----------------
export function loginPage(done) {
  const email = h("input", { type: "email", autocomplete: "username", required: true }), pw = h("input", { type: "password", autocomplete: "current-password", required: true }), err = h("div", { class: "err", role: "alert" });
  const submit = async (e) => {
    e.preventDefault(); err.textContent = "";
    try { state.user = await post("/api/auth/login", { email: email.value, password: pw.value }); done(); } catch (x) { err.textContent = x.message; }
  };
  return h("div", { class: "authwrap" }, h("div", { class: "card" }, h("h1", null, "Sign in"), h("form", { onsubmit: submit }, field("Email", email), field("Password", pw), err,
    h("button", { class: "btn primary", type: "submit", style: { width: "100%", justifyContent: "center" } }, "Sign in"),
    h("div", { class: "row small", style: { marginTop: ".8rem" } }, h("a", { href: "#/forgot" }, "Forgot password?"), h("a", { class: "right", href: "#/register" }, "Create an account")))));
}

export async function registerPage(done, preRole) {
  const f = {}, mk = (k, type = "text") => (f[k] = h("input", { type, id: "r-" + k }));
  ["full_name", "email", "password", "dob", "phone"].forEach((k) => mk(k, k === "password" ? "password" : k === "email" ? "email" : k === "dob" ? "date" : "text"));
  f.consent = h("input", { type: "checkbox", id: "consent" });
  const dyn = h("div"), err = h("div", { class: "err", role: "alert" });

  dyn.append(field("Full name", f.full_name),
    field("Email", f.email),
    field("Password", f.password, { hint: "At least 8 characters, with letters and digits." }),
    h("div", { class: "grid g2" },
      field("Date of birth", f.dob, { optional: true }),
      field("Phone", f.phone, { optional: true })),
    h("div", { class: "check" }, f.consent,
      h("label", { for: "consent" }, "I have read the ",
        h("a", { href: "#/privacy", target: "_blank" }, "privacy notice"),
        " and consent to my data being stored and processed on this platform. I understand AI output is preliminary and this is a research prototype.")));

  const submit = async (e) => {
    e.preventDefault(); err.textContent = "";
    const body = {
      role: "patient",
      email: f.email.value,
      password: f.password.value,
      full_name: f.full_name.value,
      dob: f.dob.value,
      phone: f.phone.value,
      consent: f.consent.checked
    };
    try { state.user = await post("/api/auth/register", body); toast("Account created. Welcome!", "ok"); done(); } catch (x) { err.textContent = x.message; }
  };

  return h("div", { class: "authwrap wide" }, h("div", { class: "card" },
    h("h1", null, "Create your patient account"),
    h("form", { onsubmit: submit }, dyn, err,
      h("button", { class: "btn primary", type: "submit" }, "Create account")),
    h("p", { class: "small", style: { marginTop: ".8rem" } },
      "Already registered? ", h("a", { href: "#/login" }, "Sign in"))));
}

export function forgotPage() {
  const email = h("input", { type: "email" }), out = h("div");
  return h("div", { class: "authwrap" }, h("div", { class: "card" }, h("h1", null, "Reset your password"), h("p", { class: "muted" }, "Enter your email and we will send a reset link."), field("Email", email), out,
    h("button", { class: "btn primary", onclick: async () => { try { const r = await post("/api/auth/forgot-password", { email: email.value }); clear(out).append(h("div", { class: "alert a-ok" }, r.message)); } catch (e) { showError(e); } } }, "Send reset link"),
    h("div", { class: "hint", style: { marginTop: ".6rem" } }, "Prototype note: no mail server is configured, so the link is written to the server's outbox folder (data/outbox).")));
}
export function resetPage(token, done) {
  const pw = h("input", { type: "password", autocomplete: "new-password" }), err = h("div", { class: "err" });
  return h("div", { class: "authwrap" }, h("div", { class: "card" }, h("h1", null, "Choose a new password"), field("New password", pw, { hint: "At least 8 characters, with letters and digits." }), err,
    h("button", { class: "btn primary", onclick: async () => { try { await post("/api/auth/reset-password", { token, password: pw.value }); toast("Password updated. Please sign in.", "ok"); done(); } catch (e) { err.textContent = e.message; } } }, "Update password")));
}
