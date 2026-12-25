// Patient dashboard pages.
import { h, icon, get, post, put, del, uploadForm, state, field, pageHead, toast, showError, modal, confirmDialog, fmtDate, fmtDateTime, fmtSize, empty, loading, clear, onLeave } from "./core.js";
import { statusBadge, timeline, aiLive, messagesPanel, casesList, doctorDirectory, notificationsPage, profilePage, STATUS_LABELS } from "./shared.js";
import { createViewer } from "./viewer.js";
import { nearbyFinder } from "./nearby.js";

const EXT = [".dcm", ".jpg", ".jpeg", ".png", ".pdf"], MAX_MB = 50, MAX_FILES = 30;

export async function dashboard() {
  const [st, notes] = await Promise.all([get("/api/patient/stats"), get("/api/notifications?page_size=5")]);
  const n = (...ks) => ks.reduce((a, k) => a + (st.by_status[k] || 0), 0);
  const stat = (v, l) => h("div", { class: "card stat" }, h("b", null, v), h("span", null, l));
  const root = h("div", null, pageHead(`Welcome, ${(state.user.profile.full_name || "").split(" ")[0] || "there"}`, [["Dashboard"]],
    h("a", { class: "btn primary", href: "#/upload" }, icon("upload"), "Upload a case"), "Track your cases and reports in one place."));
  root.append(h("div", { class: "grid g4" }, stat(st.total, "Total submitted cases"), stat(n("uploaded", "processing", "ai_completed", "awaiting_doctor", "processing_failed"), "Awaiting review"),
    stat(n("under_review", "info_requested"), "Under review"), stat(n("report_ready", "completed"), "Reports ready / completed")));
  const act = h("div", { class: "card" }, h("h3", null, "Recent activity"));
  if (!st.recent.length) act.append(empty("No activity yet. Upload your first case to get started.", "upload"));
  else act.append(h("ul", { class: "timeline" }, st.recent.map((e) => h("li", null, h("div", null, h("a", { href: `#/cases/${e.case_id}`, class: "mono" }, e.case_code), " Â· ", e.detail || e.event), h("div", { class: "muted small" }, fmtDateTime(e.created_at))))));
  const nt = h("div", { class: "card" }, h("h3", null, "Notifications"));
  if (!notes.items.length) nt.append(h("div", { class: "muted small" }, "Nothing new."));
  notes.items.forEach((x) => nt.append(h("div", { style: { marginBottom: ".5rem" } }, h("b", { class: "small" }, x.title), h("div", { class: "muted small" }, x.body || ""))));
  nt.append(h("a", { href: "#/notifications", class: "small" }, "View all"));
  root.append(h("div", { class: "grid g2", style: { marginTop: "1rem" } }, act, nt));
  root.append(h("div", { class: "alert a-info", style: { marginTop: "1rem" } }, "AI-generated content is preliminary and unverified. Only your doctor's confirmed report is a medical assessment."));
  return root;
}

export const myCases = (query) => h("div", null, pageHead("My cases", [["Dashboard", "#/dashboard"], ["My cases"]], h("a", { class: "btn primary", href: "#/upload" }, icon("plus"), "New case")), casesList({ role: "patient", fixedStatus: query.status }));
export const notifications = async () => h("div", null, pageHead("Notifications", [["Dashboard", "#/dashboard"], ["Notifications"]]), await notificationsPage("patient"));
export const profile = async () => h("div", null, pageHead("Profile & privacy", [["Dashboard", "#/dashboard"], ["Profile"]]), await profilePage());


// ---------------- patient medical history ----------------
export async function medicalHistory() {
  const root = h("div");
  let records = [];

  const typeLabels = {
    condition: "Medical condition",
    surgery: "Surgery",
    medication: "Medication",
    allergy: "Allergy",
    other: "Other",
  };

  const statusLabels = {
    unverified: "Unverified ? Patient reported",
    verified: "Verified by a doctor",
    disputed: "Disputed ? Needs clarification",
  };

  const sourceLabels = {
    patient_reported: "Reported by patient",
    physician_confirmed: "Physician confirmed",
    imported_document: "Imported document",
  };

  function draw() {
    const list = h("div", { class: "grid", style: { marginTop: "1rem" } });

    if (!records.length) {
      list.append(empty("No medical history entries yet."));
    } else {
      records.forEach((item) => {
        list.append(
          h("div", { class: "card" },
            h("div", { class: "row", style: { justifyContent: "space-between", alignItems: "start" } },
              h("div", null,
                h("h3", null, typeLabels[item.entry_type] || "Other"),
                h("p", { class: "small muted" },
                  item.recorded_date ? `Date: ${item.recorded_date}` : "Date not specified"
                )
              ),
              h("button", {
                class: "btn sm",
                onclick: () => openEditor(item),
              }, "Edit")
            ),
            h("p", null, item.description),
            h("p", { class: "small muted" },
              sourceLabels[item.source_type] || item.source_type
            ),
            h("p", { class: "small" },
              statusLabels[item.verification_status] || "Review status unavailable"
            )
          )
        );
      });
    }

    clear(root).append(
      pageHead("Medical History", [["Dashboard", "#/dashboard"], ["Medical History"]]),
      h("div", { class: "alert" },
        "This page stores medical history information. Patient-reported entries are not confirmed diagnoses. AI-generated findings are not medical history and must not be treated as verified records."
      ),
      h("div", { class: "card" },
        h("div", { class: "row", style: { justifyContent: "space-between", alignItems: "center" } },
          h("div", null,
            h("h3", null, "Your medical records"),
            h("p", { class: "small muted" }, "Keep your reported conditions, surgeries, medications and allergies organized.")
          ),
          h("button", { class: "btn primary", onclick: () => openEditor() }, "Add entry")
        )
      ),
      list
    );
  }

  function openEditor(item = null) {
    const type = h("select", null,
      ...Object.entries(typeLabels).map(([value, label]) =>
        h("option", { value, selected: value === (item?.entry_type || "condition") }, label)
      )
    );
    const description = h("textarea", {
      rows: 4,
      maxlength: 2000,
      placeholder: "Describe the medical history entry...",
    });
    description.value = item?.description || "";

    const recordedDate = h("input", { type: "date" });
    recordedDate.value = item?.recorded_date || "";

    const error = h("div", { class: "err", role: "alert" });

    let dialog;
    dialog = modal(
      item ? "Edit medical history" : "Add medical history",
      h("div", null,
        field("Entry type", type),
        field("Description", description),
        field("Date (optional)", recordedDate, { optional: true }),
        h("p", { class: "small muted" },
          "New entries are marked Unverified. Editing a verified entry sends it back for review."
        ),
        error,
        h("div", { class: "row", style: { marginTop: ".8rem" } },
          h("button", {
            class: "btn primary",
            onclick: async () => {
              const payload = {
                entry_type: type.value,
                description: description.value,
                recorded_date: recordedDate.value,
              };
              try {
                if (!payload.description.trim()) {
                  error.textContent = "Please enter a description.";
                  return;
                }
                if (item) {
                  await put(`/api/patient/medical-history/${item.id}`, payload);
                } else {
                  await post("/api/patient/medical-history", payload);
                }
                dialog.close();
                toast(item ? "History entry updated" : "History entry added", "ok");
                await load();
              } catch (e) {
                error.textContent = e.message || "Could not save this entry.";
              }
            },
          }, item ? "Save changes" : "Add entry")
        )
      )
    );
  }

  async function load() {
    try {
      const data = await get("/api/patient/medical-history");
      records = data.history || [];
      draw();
    } catch (e) {
      clear(root).append(
        pageHead("Medical History", [["Dashboard", "#/dashboard"], ["Medical History"]]),
        h("div", { class: "alert a-err" }, e.message || "Could not load medical history.")
      );
    }
  }

  await load();
  return root;
}

export async function findDoctor() {
  return h("div", null, pageHead("Find a doctor", [["Dashboard", "#/dashboard"], ["Doctor directory"]], null, "Registered doctors can receive cases through MedImaging. Nearby map listings are external and cannot receive cases here unless registered."),
    nearbyFinder({ patient: true }), await doctorDirectory({ onSelect: (d) => (location.hash = "#/upload?doctor=" + d.id) }));
}

// ---------------- upload ----------------
export async function uploadPage(query) {
  const [{ specialties }, { doctors }] = await Promise.all([get("/api/public/specialties"), get("/api/public/doctors")]);
  let files = [];
  const f = {
    title: h("input", { type: "text", maxlength: 160, placeholder: "e.g. Chest X-ray, March 2026" }),
    specialty: h("select", null, h("option", { value: "" }, "Not sure"), specialties.map((x) => h("option", null, x))),
    modality: h("select", null, ["", "X-ray", "CT", "MRI", "Ultrasound", "Mammography", "Other"].map((x) => h("option", { value: x }, x || "Unknown"))),
    imaging_date: h("input", { type: "date" }), symptoms: h("textarea", { placeholder: "Why was the exam done? Any symptoms?" }), history: h("textarea", { placeholder: "Relevant conditions, medications, previous examsâ€¦" }), notes: h("textarea"),
    preferred: h("select", null, h("option", { value: "" }, "I will choose later"), doctors.map((d) => h("option", { value: d.id, disabled: d.availability === "unavailable" }, `${d.full_name} Â· ${d.specialty}${d.availability === "unavailable" ? " (not accepting cases)" : ""}`))),
    ai: h("input", { type: "checkbox", id: "c-ai", checked: true }), inst: h("input", { type: "checkbox", id: "c-inst" }),
  };
  if (query.doctor) f.preferred.value = query.doctor;
  const list = h("div", { class: "filegrid" }), fileErr = h("div", { class: "err", role: "alert" }), bar = h("i"), prog = h("div", { class: "progress hide" }, bar), formErr = h("div", { class: "err", role: "alert" });
  const input = h("input", { type: "file", multiple: true, accept: ".dcm,.jpg,.jpeg,.png,.pdf", class: "sr", "aria-label": "Choose files" });
  const dz = h("div", { class: "dropzone", tabindex: "0", role: "button", "aria-label": "Add medical files",
    onclick: () => input.click(), onkeydown: (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), input.click()),
    ondragover: (e) => { e.preventDefault(); dz.classList.add("over"); }, ondragleave: () => dz.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); dz.classList.remove("over"); addFiles([...e.dataTransfer.files]); } },
  icon("upload"), h("div", null, h("b", null, "Drag and drop files here"), " or click to browse"), h("div", { class: "hint" }, `DICOM (.dcm), JPG, JPEG, PNG or PDF Â· up to ${MAX_MB} MB each Â· up to ${MAX_FILES} files per case`), input);
  input.onchange = () => { addFiles([...input.files]); input.value = ""; };
  function addFiles(fs) {
    const problems = [];
    fs.forEach((file) => {
      const ext = "." + file.name.split(".").pop().toLowerCase();
      if (!EXT.includes(ext)) problems.push(`${file.name}: unsupported type.`);
      else if (file.size > MAX_MB * 1048576) problems.push(`${file.name}: larger than ${MAX_MB} MB.`);
      else if (file.size === 0) problems.push(`${file.name}: file is empty.`);
      else if (files.length >= MAX_FILES) problems.push(`Only ${MAX_FILES} files per case.`);
      else if (!files.some((x) => x.name === file.name && x.size === file.size)) files.push(file);
    });
    fileErr.textContent = problems.join(" "); drawFiles();
  }
  function drawFiles() {
    clear(list);
    files.forEach((file, i) => {
      const ext = file.name.split(".").pop().toLowerCase(), isImg = ["jpg", "jpeg", "png"].includes(ext);
      list.append(h("div", { class: "fileitem" }, h("button", { class: "x", type: "button", "aria-label": `Remove ${file.name}`, onclick: () => { files.splice(i, 1); drawFiles(); } }, "Ã—"),
        h("div", { class: "thumb" }, isImg ? h("img", { src: URL.createObjectURL(file), alt: "" }) : ext === "dcm" ? "DICOM" : "PDF"), h("div", { class: "meta" }, file.name, h("div", { class: "muted" }, fmtSize(file.size)))));
    });
  }
  async function submit(asDraft) {
    formErr.textContent = "";
    if (!f.title.value.trim()) { formErr.textContent = "Please give your case a title."; f.title.focus(); return; }
    if (!asDraft && !files.length) { formErr.textContent = "Add at least one medical file, or save as a draft."; return; }
    const fd = new FormData();
    fd.append("title", f.title.value); fd.append("specialty", f.specialty.value); fd.append("modality", f.modality.value); fd.append("imaging_date", f.imaging_date.value);
    fd.append("symptoms", f.symptoms.value); fd.append("history", f.history.value); fd.append("notes", f.notes.value); fd.append("preferred_doctor_id", f.preferred.value);
    fd.append("ai_consent", f.ai.checked ? "1" : "0"); fd.append("institutional_consent", f.inst.checked ? "1" : "0"); fd.append("submit", asDraft ? "0" : "1");
    files.forEach((x) => fd.append("files", x, x.name));
    const btns = document.querySelectorAll("#upload-actions button"); btns.forEach((b) => (b.disabled = true)); prog.classList.remove("hide");
    try {
      const r = await uploadForm("/api/cases", fd, (p) => (bar.style.width = Math.round(p * 100) + "%"));
      toast(asDraft ? "Draft saved." : `Case ${r.case_code} submitted.`, "ok"); location.hash = `#/cases/${r.id}`;
    } catch (e) { formErr.textContent = e.message; btns.forEach((b) => (b.disabled = false)); prog.classList.add("hide"); bar.style.width = 0; }
  }
  const root = h("div", null, pageHead("Upload a medical case", [["Dashboard", "#/dashboard"], ["Upload case"]], null, "Only a title and at least one file are required. Everything else is optional."));
  root.append(h("div", { class: "grid g2", style: { alignItems: "start" } },
    h("div", { class: "card" }, h("h3", null, "1. Medical files"), dz, fileErr, list),
    h("div", { class: "card" }, h("h3", null, "2. Case information"), field("Case title", f.title), h("div", { class: "grid g2" }, field("Medical specialty", f.specialty, { optional: true }), field("Imaging modality", f.modality, { optional: true })),
      field("Date of imaging", f.imaging_date, { optional: true }), field("Symptoms or reason for examination", f.symptoms, { optional: true }), field("Relevant medical history", f.history, { optional: true }), field("Notes for the doctor", f.notes, { optional: true }), field("Preferred doctor", f.preferred, { optional: true }), h("p", { class: "small muted" }, "Need to find a local clinic?", h("a", { href: "#/find-doctor" }, " Search nearby providers")))));
  root.append(h("div", { class: "card", style: { marginTop: "1rem" } }, h("h3", null, "3. Consent and privacy"),
    h("div", { class: "check" }, f.ai, h("label", { for: "c-ai" }, "Run AI-assisted preliminary analysis on my files. Analysis happens on this platform's own AI service. Results are preliminary and unverified.")),
    h("div", { class: "check" }, f.inst, h("label", { for: "c-inst" }, "Let the institution of my doctor see a summary of this case (status and specialty only, never my files or history).")),
    formErr, prog, h("div", { class: "row", id: "upload-actions", style: { marginTop: ".6rem" } }, h("button", { class: "btn primary", onclick: () => submit(false) }, icon("send"), "Submit case"), h("button", { class: "btn", onclick: () => submit(true) }, "Save as draft"), h("a", { class: "btn ghost", href: "#/cases" }, "Cancel"))));
  return root;
}

// ---------------- case details ----------------
export async function caseDetail(id) {
  let c = await get(`/api/cases/${id}`);
  const root = h("div");
  const body = h("div");
  root.append(body);
  const draw = () => {
    clear(body);
    body.append(pageHead(c.title, [["Dashboard", "#/dashboard"], ["My cases", "#/cases"], [c.case_code]], [statusBadge(c.status), c.report ? h("a", { class: "btn sm teal", href: `/api/cases/${id}/report.pdf`, target: "_blank" }, icon("download"), "Download report (PDF)") : null],
      h("span", null, h("span", { class: "mono" }, c.case_code), " Â· submitted ", fmtDate(c.submitted_at || c.created_at))));
    if (c.status === "info_requested") body.append(h("div", { class: "alert a-warn" }, h("b", null, "Your doctor needs more information. "), "Reply in the messages section or add more files below."));
    if (c.status === "processing_failed") body.append(h("div", { class: "alert a-err" }, "Automated processing failed. A doctor can still review your case."));
    const left = h("div", { class: "col" }), right = h("div", { class: "col" });
    // files
    const files = h("div", { class: "card" }, h("div", { class: "row" }, h("h3", { style: { margin: 0 } }, "Medical files"), h("span", { class: "right row" },
      c.files.length ? h("button", { class: "btn sm", onclick: () => openViewer() }, icon("eye"), "Open viewer") : null,
      c.status !== "completed" ? h("button", { class: "btn sm", onclick: () => addMore() }, icon("plus"), "Add files") : null)));
    const grid = h("div", { class: "filegrid" });
    c.files.forEach((fl) => grid.append(h("div", { class: "fileitem" }, c.status === "draft" ? h("button", { class: "x", "aria-label": `Remove ${fl.name}`, onclick: async () => { if (await confirmDialog("Remove file", `Remove ${fl.name}?`, "Remove", true)) { try { await del(`/api/files/${fl.id}`); await reload(); } catch (e) { showError(e); } } } }, "Ã—") : null,
      h("div", { class: "thumb", style: { cursor: "pointer" }, onclick: () => openViewer(fl.id) }, fl.kind === "pdf" ? "PDF" : h("img", { src: `/api/files/${fl.id}/render?max=240`, alt: fl.name, onerror: (e) => e.target.replaceWith(document.createTextNode(fl.kind === "dicom" ? "DICOM" : "IMG")) })),
      h("div", { class: "meta" }, fl.name, h("div", { class: "muted" }, `${fl.kind.toUpperCase()} Â· ${fmtSize(fl.size)}`), fl.validation_status === "limited" ? h("div", { class: "badge b-amber" }, "limited preview") : null))));
    files.append(c.files.length ? grid : empty("No files yet.", "file"));
    left.append(files);
    if (c.status === "draft") left.append(h("div", { class: "card" }, h("p", null, "This case is a draft. Submit it to send it for processing and review."), h("button", { class: "btn primary", onclick: async () => { try { await post(`/api/cases/${id}/submit`); toast("Case submitted", "ok"); await reload(); } catch (e) { showError(e); } } }, icon("send"), "Submit case")));
    // info
    left.append(h("div", { class: "card" }, h("h3", null, "Case information"), h("dl", { class: "kv" }, h("dt", null, "Specialty"), h("dd", null, c.specialty || "â€”"), h("dt", null, "Modality"), h("dd", null, c.modality || "â€”"), h("dt", null, "Imaging date"), h("dd", null, fmtDate(c.imaging_date)),
      h("dt", null, "Symptoms"), h("dd", null, c.symptoms || "â€”"), h("dt", null, "History"), h("dd", null, c.history || "â€”"), h("dt", null, "Notes"), h("dd", null, c.notes || "â€”"),
      h("dt", null, "Consents"), h("dd", null, `AI analysis: ${c.ai_consent ? "yes" : "no"} Â· Institution summary: ${c.institutional_consent ? "yes" : "no"}`))));
    // report
    if (c.report) {
      const b = c.report.body;
      left.append(h("div", { class: "card" }, h("h3", null, "Doctor's report"), h("div", { class: "docbox" }, h("span", { class: "tag" }, "Physician-confirmed"), h("h4", null, "Findings"), h("p", { style: { whiteSpace: "pre-wrap" } }, b.findings || "â€”"), h("h4", null, "Assessment"), h("p", { style: { whiteSpace: "pre-wrap" } }, b.assessment || "â€”"),
        h("h4", null, "Recommendations"), h("p", { style: { whiteSpace: "pre-wrap" } }, b.recommendations || "â€”"), h("h4", null, "Follow-up"), h("p", { style: { whiteSpace: "pre-wrap" } }, b.followup || "â€”"), h("div", { class: "muted small" }, `${b.doctor_name} Â· ${fmtDate(c.report.published_at)}`)),
        b.ai && b.ai.summary ? h("div", { class: "aibox" }, h("span", { class: "tag" }, "AI-generated Â· preliminary Â· unverified"), h("div", { class: "small", style: { whiteSpace: "pre-wrap" } }, b.ai.summary), h("div", { class: "small muted" }, "Doctor's review of AI output: " + b.ai.review_label)) : null));
    }
    // AI
    const aiCard = h("div", { class: "card" }, h("div", { class: "row" }, h("h3", { style: { margin: 0 } }, "AI analysis (preliminary)"), h("span", { class: "right" }, aiAction())));
    aiCard.append(h("div", { style: { marginTop: ".6rem" } }, aiLive(id, c.ai, () => reload(true))));
    left.append(aiCard);
    // right
    right.append(h("div", { class: "card" }, h("h3", null, "Doctor"), c.doctor ? h("div", null, h("b", null, c.doctor.name), h("div", { class: "muted small" }, c.doctor.specialty))
      : h("div", null, h("p", { class: "muted" }, "No doctor has received this case yet."), c.status !== "draft" ? h("button", { class: "btn teal sm", onclick: chooseDoctor }, "Send to a doctor") : null)));
    right.append(h("div", { class: "card" }, h("h3", null, "Case timeline"), timeline(c.timeline)));
    right.append(h("div", { class: "card" }, h("h3", null, "Messages"), c.doctor ? messagesPanel(id, { canWrite: c.status !== "completed" }) : h("div", { class: "muted small" }, "Messaging opens once a doctor has received your case.")));
    body.append(h("div", { class: "grid", style: { gridTemplateColumns: "minmax(0,3fr) minmax(0,2fr)", alignItems: "start" } }, left, right));
  };
  function aiAction() {
    if (c.status === "draft") return null;
    if (!c.ai_consent) return h("button", { class: "btn sm", onclick: async () => { if (await confirmDialog("Allow AI analysis", "Allow AI-assisted preliminary analysis of this case? Output is unverified and reviewed by a doctor.", "Allow")) { try { await post(`/api/ai/analyze/${id}`, { consent: true }); await reload(); } catch (e) { showError(e); } } } }, "Allow AI analysis");
    if (["completed", "failed"].includes(c.ai.processing_status)) return h("button", { class: "btn sm", onclick: async () => { try { await post(`/api/ai/analyze/${id}`); toast("Analysis restarted", "ok"); await reload(); } catch (e) { showError(e); } } }, icon("refresh"), "Re-run");
    return null;
  }
  function openViewer(fileId) {
    const v = createViewer(c.files); const m = modal("Medical image viewer", v, { wide: true }); if (fileId) setTimeout(() => v.select(fileId), 30);
  }
  function addMore() {
    const inp = h("input", { type: "file", multiple: true, accept: ".dcm,.jpg,.jpeg,.png,.pdf" }); const err = h("div", { class: "err" }); const bar = h("i"); const pr = h("div", { class: "progress hide" }, bar);
    const m = modal("Add files", h("div", null, inp, err, pr, h("div", { class: "row", style: { marginTop: ".8rem" } }, h("button", { class: "btn primary", onclick: async () => {
      if (!inp.files.length) return; const fd = new FormData(); [...inp.files].forEach((x) => fd.append("files", x, x.name)); pr.classList.remove("hide");
      try { await uploadForm(`/api/cases/${id}/files`, fd, (p) => (bar.style.width = p * 100 + "%")); m.close(); toast("Files added", "ok"); await reload(); } catch (e) { err.textContent = e.message; pr.classList.add("hide"); }
    } }, "Upload"))));
  }
  async function chooseDoctor() {
    const dir = await doctorDirectory({ onSelect: async (d) => { try { await post(`/api/cases/${id}/send`, { doctor_id: d.id }); m.close(); toast(`Sent to ${d.full_name}`, "ok"); await reload(); } catch (e) { showError(e); } } });
    const m = modal("Choose a doctor", dir, { wide: true });
  }
  async function reload(soft) { c = await get(`/api/cases/${id}`); draw(); }
  draw();
  // keep status fresh while processing
  const t = setInterval(async () => { try { if (["uploaded", "processing"].includes(c.status)) { const s = await get(`/api/cases/${id}/status`); if (s.status !== c.status) await reload(); } } catch { /* */ } }, 2500);
  onLeave(() => clearInterval(t));
  return root;
}

