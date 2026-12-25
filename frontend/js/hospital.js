// Hospital dashboard: overview, doctors, departments, institutional cases, analytics.
import { h, icon, get, post, put, del, uploadForm, state, field, pageHead, toast, showError, confirmDialog, fmtDate, fmtDateTime, fmtSize, empty, clear, avatar } from "./core.js";
import { statusBadge, casesList, notificationsPage, profilePage } from "./shared.js";
import { hbars, lineChart } from "./charts.js";
import { nearbyFinder } from "./nearby.js";

export async function dashboard() {
  const [o, an] = await Promise.all([get("/api/hospital/overview"), get("/api/hospital/analytics")]);
  const stat = (v, l) => h("div", { class: "card stat" }, h("b", null, v), h("span", null, l));
  const root = h("div", null, pageHead(state.user.profile.name, [["Dashboard"]], h("a", { class: "btn primary", href: "#/hospital/doctors" }, "Manage doctors")));
  if (o.pending_affiliation_requests) root.append(h("div", { class: "alert a-warn" }, `${o.pending_affiliation_requests} doctor affiliation request(s) are waiting for approval. `, h("a", { href: "#/hospital/doctors" }, "Review")));
  root.append(h("div", { class: "grid g4" }, stat(o.total_doctors, "Affiliated doctors"), stat(o.active_doctors, "Active doctors"), stat(o.total_cases, "Total cases"), stat(o.pending_cases, "Pending cases"), stat(o.completed_cases, "Completed cases")));
  root.append(h("div", { class: "grid g2", style: { marginTop: "1rem" } },
    h("div", { class: "card" }, h("h3", null, "Cases received (last 30 days)"), lineChart(an.over_time)),
    h("div", { class: "card" }, h("h3", null, "Department statistics"), o.departments.length ? hbars(o.departments.map((d) => ({ label: d.name, count: d.doctors })), {}) : empty("No departments yet.", "building"), h("div", { class: "muted small" }, "Doctors per department"))));
  root.append(h("div", { class: "alert a-info", style: { marginTop: "1rem" } }, an.note));
  return root;
}

export async function analytics() {
  const an = await get("/api/hospital/analytics");
  const fmt = (v) => (v == null ? "n/a" : v < 1 ? `${Math.round(v * 60)} min` : `${v} h`);
  return h("div", null, pageHead("Analytics", [["Dashboard", "#/dashboard"], ["Analytics"]], null, "Calculated from stored case data for cases assigned to your affiliated doctors."),
    h("div", { class: "grid g3" }, h("div", { class: "card stat" }, h("b", null, fmt(an.avg_hours_to_review_start)), h("span", null, "Average time from submission to review start")),
      h("div", { class: "card stat" }, h("b", null, fmt(an.avg_hours_review_to_report)), h("span", null, "Average review time to report")), h("div", { class: "card stat" }, h("b", null, an.over_time.reduce((a, b) => a + b.count, 0)), h("span", null, "Cases in the last 30 days"))),
    h("div", { class: "grid g2", style: { marginTop: "1rem" } }, h("div", { class: "card" }, h("h3", null, "Cases received over time"), lineChart(an.over_time)), h("div", { class: "card" }, h("h3", null, "Cases by status"), hbars(an.by_status)),
      h("div", { class: "card" }, h("h3", null, "Cases by specialty"), hbars(an.by_specialty)),
      h("div", { class: "card" }, h("h3", null, "Doctor workload (open cases)"), hbars(an.workload.map((w) => ({ label: w.name, count: w.open_cases }))))));
}

export async function doctors() {
  const root = h("div"), body = h("div");
  root.append(pageHead("Doctors", [["Dashboard", "#/dashboard"], ["Doctors"]]), nearbyFinder({ hospital: true }), body);
  async function load() {
    const [{ doctors }, { departments }] = await Promise.all([get("/api/hospital/doctors"), get("/api/hospital/departments")]);
    clear(body);
    const email = h("input", { type: "email", placeholder: "doctor@example.com", "aria-label": "Doctor email" });
    body.append(h("div", { class: "card" }, h("h3", null, "Invite a doctor"), h("div", { class: "row" }, email, h("button", { class: "btn teal", onclick: async () => { try { await post("/api/hospital/doctors/invite", { email: email.value }); toast("Invitation sent", "ok"); load(); } catch (e) { showError(e); } } }, icon("send"), "Invite")),
      h("div", { class: "hint" }, "The doctor must already have an account. They accept the invitation from their profile page.")));
    const tb = h("tbody");
    doctors.forEach((d) => tb.append(h("tr", null, h("td", null, h("div", { class: "row" }, avatar(d.full_name, d.doctor_id, false), h("div", null, h("b", null, d.full_name), h("div", { class: "muted small" }, d.email)))), h("td", null, d.specialty),
      h("td", null, h("span", { class: "badge " + (d.status === "approved" ? "b-green" : "b-amber") }, d.status === "requested" ? "awaiting your approval" : d.status === "invited" ? "invited" : "approved")),
      h("td", null, d.status === "approved" ? h("select", { "aria-label": "Department", onchange: async (e) => { try { await put(`/api/hospital/affiliations/${d.affiliation_id}/department`, { department_id: e.target.value ? +e.target.value : null }); toast("Department updated", "ok"); } catch (x) { showError(x); } } },
        h("option", { value: "" }, "Unassigned"), departments.map((x) => h("option", { value: x.id, selected: x.id === d.department_id }, x.name))) : "—"), h("td", null, d.availability), h("td", null, d.open_cases),
      h("td", null, h("div", { class: "row" }, d.status === "requested" ? h("button", { class: "btn sm teal", onclick: async () => { await post(`/api/hospital/affiliations/${d.affiliation_id}/approve`); toast("Approved", "ok"); load(); } }, "Approve") : null,
        h("button", { class: "btn sm danger", onclick: async () => { if (await confirmDialog("Remove affiliation", `Remove ${d.full_name} from your institution?`, "Remove", true)) { await del(`/api/hospital/affiliations/${d.affiliation_id}`); load(); } } }, d.status === "requested" || d.status === "invited" ? "Cancel" : "Remove"))))));
    body.append(h("div", { class: "card", style: { padding: 0, marginTop: "1rem" } }, doctors.length ? h("div", { class: "tablewrap" }, h("table", null, h("thead", null, h("tr", null, ["Doctor", "Specialty", "Status", "Department", "Availability", "Open cases", ""].map((x) => h("th", null, x)))), tb)) : empty("No affiliated doctors yet. Invite one above.", "users")));
  }
  await load();
  return root;
}

export async function departments() {
  const root = h("div"), body = h("div");
  root.append(pageHead("Departments", [["Dashboard", "#/dashboard"], ["Departments"]]), body);
  async function load() {
    const { departments } = await get("/api/hospital/departments");
    clear(body);
    const name = h("input", { type: "text", placeholder: "Department name", "aria-label": "Department name" }), spec = h("input", { type: "text", placeholder: "Specialty (optional)", "aria-label": "Specialty" });
    body.append(h("div", { class: "card" }, h("h3", null, "Add department"), h("div", { class: "row" }, name, spec, h("button", { class: "btn teal", onclick: async () => { try { await post("/api/hospital/departments", { name: name.value, specialty: spec.value }); load(); } catch (e) { showError(e); } } }, icon("plus"), "Add"))),
      h("div", { class: "card", style: { marginTop: "1rem" } }, departments.length ? departments.map((d) => h("div", { class: "row", style: { padding: ".4rem 0", borderBottom: "1px solid var(--border)" } }, h("b", null, d.name), h("span", { class: "muted small" }, d.specialty || ""),
        h("button", { class: "btn sm danger right", onclick: async () => { if (await confirmDialog("Delete department", `Delete ${d.name}? Doctors in it become unassigned.`, "Delete", true)) { await del(`/api/hospital/departments/${d.id}`); load(); } } }, "Delete"))) : empty("No departments yet.", "building")));
  }
  await load();
  return root;
}

export const cases = () => h("div", null, pageHead("Institutional cases", [["Dashboard", "#/dashboard"], ["Cases"]], null, "Only cases assigned to your affiliated doctors where the patient allowed institutional visibility. Summary view: no images, history or patient identity."),
  casesList({ role: "hospital", extraFilters: true, rowAction: (c) => h("button", { class: "btn sm", onclick: () => caseDialog(c) }, "Details / reassign") }));

import { modal } from "./core.js";
async function caseDialog(c) {
  const [d, { doctors }] = await Promise.all([get(`/api/cases/${c.id}`), get("/api/hospital/doctors")]);
  const approved = doctors.filter((x) => x.status === "approved");
  const sel = h("select", { "aria-label": "Doctor" }, approved.map((x) => h("option", { value: x.doctor_id, selected: d.doctor && x.doctor_id === d.doctor.id }, `${x.full_name} (${x.open_cases} open)`)));
  const canAssign = ["awaiting_doctor", "ai_completed", "processing_failed"].includes(d.status);
  const m = modal(d.case_code, h("div", null, h("div", { class: "row" }, statusBadge(d.status), h("span", { class: "muted small" }, `${d.specialty || "No specialty"} · assigned to ${d.doctor ? d.doctor.name : "no one"}`)),
    h("h4", { style: { marginTop: ".8rem" } }, "History"), h("ul", { class: "timeline" }, d.timeline.map((e) => h("li", null, e.detail || e.event, h("div", { class: "muted small" }, fmtDate(e.created_at))))),
    canAssign ? h("div", { class: "row" }, sel, h("button", { class: "btn teal", onclick: async () => { try { await post(`/api/hospital/cases/${c.id}/assign`, { doctor_id: +sel.value }); m.close(); toast("Case reassigned", "ok"); location.reload(); } catch (e) { showError(e); } } }, "Assign doctor")) : h("div", { class: "hint" }, "Assignment is only possible before the review has started.")));
}
export const notifications = async () => h("div", null, pageHead("Notifications", [["Dashboard", "#/dashboard"], ["Notifications"]]), await notificationsPage("hospital"));
export const profile = async () => h("div", null, pageHead("Institution profile", [["Dashboard", "#/dashboard"], ["Profile"]]), await profilePage());


// Hospital upload portal: send uploaded imaging to a patient record and optionally an affiliated doctor.
export async function uploadPortal() {
  const [{ doctors }] = await Promise.all([get("/api/hospital/upload-options")]);
  const approved = doctors.filter(d => d.availability !== "unavailable");
  let files=[];
  const patientEmail=h("input",{type:"email",placeholder:"patient@example.com",required:true});
  const title=h("input",{maxlength:160,placeholder:"e.g. Chest X-ray examination",required:true});
  const doctor=h("select",null,h("option",{value:""},"Choose an affiliated doctor"),approved.map(d=>h("option",{value:d.id},`${d.full_name} · ${d.specialty}`)));
  const specialty=h("input",{placeholder:"Specialty (optional)"});
  const modality=h("select",null,["","X-ray","CT","MRI","Ultrasound","Mammography","Other"].map(x=>h("option",{value:x},x||"Choose modality")));
  const date=h("input",{type:"date"}); const notes=h("textarea",{placeholder:"Notes for the doctor (optional)"});
  const toPatient=h("input",{type:"checkbox",checked:true}),toDoctor=h("input",{type:"checkbox",checked:true}), consent=h("input",{type:"checkbox"}), ai=h("input",{type:"checkbox"});
  const fileErr=h("div",{class:"err",role:"alert"}), list=h("div",{class:"filegrid"}), input=h("input",{type:"file",multiple:true,accept:".dcm,.jpg,.jpeg,.png,.pdf",class:"sr"});
  const dz=h("div",{class:"dropzone",tabindex:0,role:"button",onclick:()=>input.click(),onkeydown:e=>(e.key==="Enter"||e.key===" ")&&(e.preventDefault(),input.click()),ondragover:e=>{e.preventDefault();dz.classList.add("over")},ondragleave:()=>dz.classList.remove("over"),ondrop:e=>{e.preventDefault();dz.classList.remove("over");addFiles([...e.dataTransfer.files])}},icon("upload"),h("div",null,h("b",null,"Drop medical files here")," or click to browse"),h("div",{class:"hint"},"DICOM, JPG/JPEG, PNG or PDF · up to 50 MB per file · 30 files per case"),input);
  input.onchange=()=>{addFiles([...input.files]);input.value=""};
  function addFiles(fs){const errs=[];for(const f of fs){const ext="."+f.name.split(".").pop().toLowerCase();if(![".dcm",".jpg",".jpeg",".png",".pdf"].includes(ext))errs.push(`${f.name}: unsupported type`);else if(f.size>50*1048576)errs.push(`${f.name}: larger than 50 MB`);else if(!f.size)errs.push(`${f.name}: empty file`);else if(files.length>=30)errs.push("Maximum 30 files");else if(!files.some(x=>x.name===f.name&&x.size===f.size))files.push(f)}fileErr.textContent=errs.join(" · ");draw()}
  function draw(){clear(list);files.forEach((f,i)=>list.append(h("div",{class:"fileitem"},h("button",{class:"x",type:"button",onclick:()=>{files.splice(i,1);draw()}},"×"),h("div",{class:"thumb"},f.name.toLowerCase().endsWith(".dcm")?"DICOM":f.type.startsWith("image/")?h("img",{src:URL.createObjectURL(f),alt:""}):"PDF"),h("div",{class:"meta"},f.name,h("div",{class:"muted"},fmtSize(f.size))))))}
  const err=h("div",{class:"err",role:"alert"}), progress=h("div",{class:"progress hide"},h("i"));
  async function send(){err.textContent="";if(!patientEmail.value.trim()){err.textContent="Enter the patient's registered email.";return}if(!title.value.trim()){err.textContent="Add a case title.";return}if(!files.length){err.textContent="Choose at least one file.";return}if(!consent.checked){err.textContent="Confirm that the patient authorized this upload and sharing.";return}if(toDoctor.checked&&!doctor.value){err.textContent="Choose a doctor, or untick Send to doctor.";return}if(!toPatient.checked&&!toDoctor.checked){err.textContent="Select at least one recipient.";return}
    const fd=new FormData();fd.append("patient_email",patientEmail.value);fd.append("title",title.value);fd.append("doctor_id",doctor.value);fd.append("specialty",specialty.value);fd.append("modality",modality.value);fd.append("imaging_date",date.value);fd.append("notes",notes.value);fd.append("patient_consent","1");fd.append("send_patient",toPatient.checked?"1":"0");fd.append("send_doctor",toDoctor.checked?"1":"0");fd.append("ai_consent",ai.checked?"1":"0");files.forEach(f=>fd.append("files",f,f.name));
    submit.disabled=true;progress.classList.remove("hide");try{const result=await uploadForm("/api/hospital/upload",fd,p=>progress.firstChild.style.width=Math.round(p*100)+"%");toast(`Uploaded ${result.case_code} successfully`, "ok");patientEmail.value="";title.value="";notes.value="";files=[];draw();await loadSent();}catch(e){err.textContent=e.message}finally{submit.disabled=false;progress.classList.add("hide");progress.firstChild.style.width="0"}}
  const submit=h("button",{class:"btn primary"},icon("send"),"Upload & send");
  submit.onclick=send;
  const sent=h("div"), sentLoading=h("div",{class:"muted small"},"Loading sent cases…");
  async function loadSent(){clear(sent);sent.append(sentLoading);try{const {cases}=await get("/api/hospital/sent-cases");clear(sent);if(!cases.length){sent.append(empty("No uploads sent yet.","upload"));return}cases.forEach(c=>{const card=h("div",{class:"card",style:{marginBottom:".75rem"}},h("div",{class:"row",wrap:"wrap"},h("div",null,h("b",null,c.case_code),h("div",{class:"muted small"},c.title)),h("span",{class:"badge b-blue"},c.status.replaceAll("_"," ")),h("span",{class:"right muted small"},fmtDateTime(c.created_at))),h("div",{class:"muted small",style:{marginTop:".5rem"}},`Patient: ${c.patient_name} (${c.patient_email}) · Doctor: ${c.doctor_name||"Not assigned"} · ${c.modality||"Modality not set"}`));
      const actions=h("div",{class:"row",style:{marginTop:".5rem",flexWrap:"wrap"}},h("a",{class:"btn sm",href:`/api/hospital/cases/${c.id}/export?format=pdf`},icon("download"),"Case PDF"));
      c.files.forEach(f=>{const base=`/api/hospital/cases/${c.id}/export?file_id=${f.id}&format=`;actions.append(h("a",{class:"btn sm ghost",href:base+"original"},"Original"));if(f.kind!=="pdf")actions.append(h("a",{class:"btn sm ghost",href:base+"png"},"PNG"),h("a",{class:"btn sm ghost",href:base+"jpg"},"JPG"))});card.append(actions);sent.append(card)})}catch(e){clear(sent);sent.append(h("div",{class:"alert a-err"},e.message))}}
  await loadSent();
  const root=h("div",null,pageHead("Upload & share medical files",[["Dashboard","#/dashboard"],["Upload & share"]],null,"Hospital upload portal. Uploaded cases become available in the patient's My Cases and the assigned doctor's queue."));
  root.append(h("div",{class:"grid g2",style:{alignItems:"start"}},h("div",{class:"card"},h("h3",null,"1. Medical files"),dz,fileErr,list),h("div",{class:"card"},h("h3",null,"2. Recipients & case details"),field("Patient's registered email",patientEmail),field("Case title",title),field("Doctor",doctor,{optional:true,hint:"Only doctors approved as affiliated with this hospital are listed."}),h("div",{class:"grid g2"},field("Specialty",specialty,{optional:true}),field("Modality",modality,{optional:true})),field("Imaging date",date,{optional:true}),field("Notes for doctor",notes,{optional:true}),h("div",{class:"check"},toDoctor,h("label",null,"Send to selected doctor")),h("div",{class:"check"},toPatient,h("label",null,"Notify patient and add to their case list")),h("div",{class:"check"},consent,h("label",null,"Patient authorized this upload and sharing (required)")),h("div",{class:"check"},ai,h("label",null,"Run preliminary AI analysis (requires patient consent)")),h("div",{class:"hint"},"This prototype is not clinically validated. AI results are not a diagnosis."),err,progress,h("div",{class:"row",style:{marginTop:".75rem"}},submit))));
  root.append(h("div",{class:"card",style:{marginTop:"1rem"}},h("div",{class:"row"},h("h2",null,"Sent cases"),h("button",{class:"btn sm right",onclick:loadSent},icon("refresh-cw"),"Refresh")),sent));
  return root;
}
