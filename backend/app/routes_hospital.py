"""Hospital: affiliations, departments, institutional overview and analytics (all computed from stored data)."""
from collections import Counter
import io
from datetime import datetime, timedelta, timezone

from . import db, events, workflow, analysis
from common import dicom_lite
from PIL import Image
from starlette.responses import Response
from common.settings import MAX_FILE_MB, MAX_FILES_PER_CASE, MAX_REQUEST_MB, STORAGE_DIR
from .routes_cases import _check_size, _store_all, _insert_files, case_dir
from .web import ApiError, audit, clean, read_json, route

H = ("hospital",)
BASE_CASES = """FROM cases c JOIN case_assignments a ON a.case_id=c.id AND a.status='active'
                JOIN doctor_hospital_affiliations f ON f.doctor_id=a.doctor_id AND f.hospital_id=? AND f.status='approved'
                WHERE c.status!='draft'"""


def _hours(a, b):
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 3600
    except Exception:
        return None


@route("/api/hospital/overview", roles=H)
def overview(request, user):
    hid = user["id"]
    docs = db.all("""SELECT p.availability FROM doctor_hospital_affiliations f JOIN doctor_profiles p ON p.user_id=f.doctor_id
                     WHERE f.hospital_id=? AND f.status='approved'""", (hid,))
    cases = db.all(f"SELECT c.id,c.status,c.specialty,c.submitted_at {BASE_CASES}", (hid,))
    st = Counter(c["status"] for c in cases)
    pending = sum(st[k] for k in ("uploaded", "processing", "ai_completed", "awaiting_doctor", "processing_failed", "under_review", "info_requested"))
    dept = db.all("""SELECT d.name, COUNT(DISTINCT f.doctor_id) doctors FROM hospital_departments d
                     LEFT JOIN doctor_hospital_affiliations f ON f.department_id=d.id AND f.status='approved' WHERE d.hospital_id=? GROUP BY d.id""", (hid,))
    pend_req = db.one("SELECT COUNT(*) n FROM doctor_hospital_affiliations WHERE hospital_id=? AND status='requested'", (hid,))["n"]
    return {"total_doctors": len(docs), "active_doctors": sum(1 for d in docs if d["availability"] != "unavailable"),
            "total_cases": len(cases), "pending_cases": pending, "completed_cases": st["completed"] + st["report_ready"],
            "pending_affiliation_requests": pend_req, "departments": dept, "by_status": dict(st)}


@route("/api/hospital/analytics", roles=H)
def analytics(request, user):
    hid = user["id"]
    rows = db.all(f"SELECT c.id,c.status,c.specialty,c.submitted_at,a.doctor_id {BASE_CASES}", (hid,))
    today = datetime.now(timezone.utc).date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    per_day = Counter((r["submitted_at"] or "")[:10] for r in rows)
    ev = db.all(f"""SELECT e.case_id,e.status_to,MIN(e.created_at) t FROM case_events e JOIN (SELECT c.id {BASE_CASES}) x ON x.id=e.case_id
                    WHERE e.status_to IN('under_review','report_ready') GROUP BY e.case_id,e.status_to""", (hid,))
    first = {(e["case_id"], e["status_to"]): e["t"] for e in ev}
    t_start, t_report = [], []
    for r in rows:
        s = first.get((r["id"], "under_review"))
        if s and r["submitted_at"]:
            t_start.append(_hours(r["submitted_at"], s))
        rp = first.get((r["id"], "report_ready"))
        if s and rp:
            t_report.append(_hours(s, rp))
    avg = lambda xs: round(sum(x for x in xs if x is not None) / len([x for x in xs if x is not None]), 2) if [x for x in xs if x is not None] else None
    load = db.all("""SELECT p.full_name name, COUNT(CASE WHEN c.status NOT IN('completed','report_ready','draft') THEN 1 END) open_cases,
                     COUNT(c.id) total_cases FROM doctor_hospital_affiliations f JOIN doctor_profiles p ON p.user_id=f.doctor_id
                     LEFT JOIN case_assignments a ON a.doctor_id=f.doctor_id AND a.status='active'
                     LEFT JOIN cases c ON c.id=a.case_id AND c.status!='draft'
                     WHERE f.hospital_id=? AND f.status='approved' GROUP BY f.doctor_id ORDER BY open_cases DESC""", (hid,))
    return {"over_time": [{"date": d, "count": per_day.get(d, 0)} for d in days],
            "by_specialty": [{"label": k or "Unspecified", "count": v} for k, v in Counter(r["specialty"] for r in rows).most_common()],
            "by_status": [{"label": workflow.STATUS_LABELS[k], "count": v} for k, v in Counter(r["status"] for r in rows).most_common()],
            "avg_hours_to_review_start": avg(t_start), "avg_hours_review_to_report": avg(t_report), "workload": load,
            "note": "Aggregate counts for cases assigned to affiliated doctors. Individual case details are visible only for cases the patient shared with institutions."}


@route("/api/hospital/doctors", roles=H)
def doctors(request, user):
    rows = db.all("""SELECT f.id affiliation_id,f.status,f.doctor_id,f.department_id,dp.name department,p.full_name,p.specialty,p.qualifications,
                     p.availability, u.email FROM doctor_hospital_affiliations f JOIN doctor_profiles p ON p.user_id=f.doctor_id
                     JOIN users u ON u.id=f.doctor_id LEFT JOIN hospital_departments dp ON dp.id=f.department_id
                     WHERE f.hospital_id=? AND f.status!='removed' ORDER BY f.status,p.full_name""", (user["id"],))
    for r in rows:
        r["open_cases"] = db.one("""SELECT COUNT(*) n FROM case_assignments a JOIN cases c ON c.id=a.case_id WHERE a.doctor_id=? AND a.status='active'
                                    AND c.status NOT IN('draft','completed','report_ready')""", (r["doctor_id"],))["n"]
    return {"doctors": rows}


@route("/api/hospital/doctors/invite", ("POST",), roles=H)
async def invite(request, user):
    email = (clean((await read_json(request)).get("email"), 254) or "").lower()
    d = db.one("SELECT u.id FROM users u JOIN doctor_profiles p ON p.user_id=u.id WHERE u.email=? AND u.is_active=1", (email,))
    if not d:
        raise ApiError(404, "No doctor account was found for that email. Ask the doctor to register first.")
    ex = db.one("SELECT * FROM doctor_hospital_affiliations WHERE doctor_id=? AND hospital_id=?", (d["id"], user["id"]))
    if ex and ex["status"] in ("approved", "invited"):
        raise ApiError(409, "This doctor is already affiliated or invited.")
    if ex and ex["status"] == "requested":
        db.run("UPDATE doctor_hospital_affiliations SET status='approved',updated_at=? WHERE id=?", (db.now(), ex["id"]))
    elif ex:
        db.run("UPDATE doctor_hospital_affiliations SET status='invited',updated_at=? WHERE id=?", (db.now(), ex["id"]))
    else:
        db.run("INSERT INTO doctor_hospital_affiliations(doctor_id,hospital_id,status,created_at,updated_at) VALUES(?,?,'invited',?,?)",
               (d["id"], user["id"], db.now(), db.now()))
    name = db.one("SELECT name FROM hospital_profiles WHERE user_id=?", (user["id"],))["name"]
    events.notify(d["id"], "affiliation_invite", "Hospital invitation", f"{name} invited you to join their institution. Respond in your profile.")
    return {"ok": True}


def _aff(user, aid):
    a = db.one("SELECT * FROM doctor_hospital_affiliations WHERE id=? AND hospital_id=?", (aid, user["id"]))
    if not a:
        raise ApiError(404, "Affiliation not found.")
    return a


@route("/api/hospital/affiliations/{aid:int}/approve", ("POST",), roles=H)
def approve(request, user):
    a = _aff(user, request.path_params["aid"])
    if a["status"] != "requested":
        raise ApiError(409, "No pending request.")
    db.run("UPDATE doctor_hospital_affiliations SET status='approved',updated_at=? WHERE id=?", (db.now(), a["id"]))
    events.notify(a["doctor_id"], "affiliation_approved", "Affiliation approved", "Your hospital affiliation was approved.")
    return {"ok": True}


@route("/api/hospital/affiliations/{aid:int}", ("DELETE",), roles=H)
def remove(request, user):
    a = _aff(user, request.path_params["aid"])
    db.run("UPDATE doctor_hospital_affiliations SET status='removed',department_id=NULL,updated_at=? WHERE id=?", (db.now(), a["id"]))
    return {"ok": True}


@route("/api/hospital/affiliations/{aid:int}/department", ("PUT",), roles=H)
async def set_department(request, user):
    a = _aff(user, request.path_params["aid"])
    did = (await read_json(request)).get("department_id")
    if did and not db.one("SELECT 1 FROM hospital_departments WHERE id=? AND hospital_id=?", (did, user["id"])):
        raise ApiError(404, "Department not found.")
    db.run("UPDATE doctor_hospital_affiliations SET department_id=?,updated_at=? WHERE id=?", (did or None, db.now(), a["id"]))
    return {"ok": True}


@route("/api/hospital/departments", roles=H)
def departments(request, user):
    return {"departments": db.all("SELECT id,name,specialty FROM hospital_departments WHERE hospital_id=? ORDER BY name", (user["id"],))}


@route("/api/hospital/departments", ("POST",), roles=H)
async def add_department(request, user):
    b = await read_json(request)
    name = clean(b.get("name"), 80)
    if not name:
        raise ApiError(400, "Department name is required.")
    if db.one("SELECT 1 FROM hospital_departments WHERE hospital_id=? AND name=?", (user["id"], name)):
        raise ApiError(409, "Department already exists.")
    db.run("INSERT INTO hospital_departments(hospital_id,name,specialty) VALUES(?,?,?)", (user["id"], name, clean(b.get("specialty"), 80)))
    return {"ok": True}


@route("/api/hospital/departments/{did:int}", ("DELETE",), roles=H)
def del_department(request, user):
    db.run("UPDATE doctor_hospital_affiliations SET department_id=NULL WHERE department_id=? AND hospital_id=?", (request.path_params["did"], user["id"]))
    db.run("DELETE FROM hospital_departments WHERE id=? AND hospital_id=?", (request.path_params["did"], user["id"]))
    return {"ok": True}


@route("/api/hospital/cases/{cid:int}/assign", ("POST",), roles=H)
async def assign_case(request, user):
    """Reassign a consented case to another approved doctor of THIS hospital (only before the review has started)."""
    c = workflow.get_case(user, request.path_params["cid"])
    if c["status"] not in ("awaiting_doctor", "ai_completed", "processing_failed"):
        raise ApiError(409, "Only cases waiting for a doctor can be reassigned.")
    did = int((await read_json(request)).get("doctor_id") or 0)
    if not db.one("SELECT 1 FROM doctor_hospital_affiliations WHERE doctor_id=? AND hospital_id=? AND status='approved'", (did, user["id"])):
        raise ApiError(400, "Choose a doctor affiliated with your institution.")
    d = workflow.assign_doctor(c, did, user["id"])
    events.notify(d["id"], "case_received", "Case assigned to you", f"Case {c['case_code']}: {c['title']}", c["id"])
    events.notify(c["patient_id"], "case_assigned", "Your case was assigned", f"Case {c['case_code']} was assigned to {d['full_name']}.", c["id"])
    return {"ok": True}


# ---------------- hospital upload, sharing and export ----------------
@route("/api/hospital/upload-options", roles=H)
def upload_options(request, user):
    docs = db.all("""SELECT f.doctor_id id,p.full_name,p.specialty,p.availability FROM doctor_hospital_affiliations f
                   JOIN doctor_profiles p ON p.user_id=f.doctor_id WHERE f.hospital_id=? AND f.status='approved'
                   ORDER BY p.full_name""", (user["id"],))
    return {"doctors": docs}


@route("/api/hospital/upload", ("POST",), roles=H)
async def upload_case_for_patient(request, user):
    """Upload on behalf of a registered patient. Patient-sharing consent is required."""
    _check_size(request)
    form = await request.form()
    title = clean(form.get("title"), 160)
    email = (clean(form.get("patient_email"), 254) or "").lower()
    if not title:
        raise ApiError(400, "Case title is required.")
    patient = db.one("SELECT u.id,p.full_name FROM users u JOIN patient_profiles p ON p.user_id=u.id WHERE lower(u.email)=? AND u.role='patient' AND u.is_active=1", (email,))
    if not patient:
        raise ApiError(404, "No active patient account found for this email. The patient must register first.")
    consent = str(form.get("patient_consent", "0")).lower() in ("1", "true", "on", "yes")
    if not consent:
        raise ApiError(400, "Confirm that the patient authorized this upload and sharing.")
    send_patient = str(form.get("send_patient", "1")).lower() in ("1", "true", "on", "yes")
    send_doctor = str(form.get("send_doctor", "1")).lower() in ("1", "true", "on", "yes")
    if not (send_patient or send_doctor):
        raise ApiError(400, "Select at least one recipient.")
    did_raw = form.get("doctor_id")
    did = int(did_raw) if did_raw and str(did_raw).isdigit() else None
    if send_doctor:
        if not did:
            raise ApiError(400, "Choose a doctor to send this case to.")
        affiliation = db.one("""SELECT f.status,p.availability FROM doctor_hospital_affiliations f
                            JOIN doctor_profiles p ON p.user_id=f.doctor_id WHERE f.doctor_id=? AND f.hospital_id=?""", (did,user["id"]))
        if not affiliation or affiliation["status"] != "approved":
            raise ApiError(403, "Choose a doctor affiliated with and approved by this hospital.")
        if affiliation["availability"] == "unavailable":
            raise ApiError(409, "The selected doctor is not currently accepting cases.")
    else:
        did = None
    saved_files = [x for x in form.getlist("files") if getattr(x, "filename", "")]
    if not saved_files:
        raise ApiError(400, "Upload at least one DICOM, image or PDF file.")
    if len(saved_files) > MAX_FILES_PER_CASE:
        raise ApiError(400, f"A case can contain up to {MAX_FILES_PER_CASE} files.")
    code = workflow.new_code("CASE", "cases", "case_code")
    saved = await _store_all(code, saved_files, 0)
    ai_consent = str(form.get("ai_consent", "0")).lower() in ("1", "true", "on", "yes")
    cid = db.run("""INSERT INTO cases(case_code,patient_id,title,specialty,modality,imaging_date,symptoms,history,notes,preferred_doctor_id,
                  status,ai_consent,institutional_consent,created_at,updated_at,submitted_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (code, patient["id"], title, clean(form.get("specialty"),80), clean(form.get("modality"),40), clean(form.get("imaging_date"),20),
                  clean(form.get("symptoms")), clean(form.get("history")), clean(form.get("notes")), did,
                  "draft", int(ai_consent), 1, db.now(), db.now(), db.now()))
    workflow.add_event(cid, user["id"], "hospital_upload", f"Uploaded by hospital {user['id']} on behalf of patient", "draft")
    _insert_files(cid, saved, user["id"])
    db.run("INSERT INTO hospital_uploaded_cases(case_id,hospital_id,sent_to_patient,sent_to_doctor,created_at) VALUES(?,?,?,?,?)",
           (cid,user["id"],int(send_patient),int(send_doctor),db.now()))
    case = db.one("SELECT * FROM cases WHERE id=?", (cid,))
    workflow.set_status(cid, "uploaded", user["id"], "Hospital uploaded medical files")
    assigned = None
    if send_doctor and did:
        assigned = workflow.assign_doctor(case, did, user["id"])
        events.notify(did, "case_received", "Hospital sent a new case", f"Case {code}: {title}", cid)
        events.emit("case.received", case_code=code)
    if ai_consent:
        analysis.start(cid, True, user["id"])
    else:
        workflow.set_status(cid, "awaiting_doctor", user["id"], "AI analysis skipped")
    if send_patient:
        events.notify(patient["id"], "hospital_case_uploaded", "Medical files received", f"Your hospital uploaded case {code}. You can view it in My Cases.", cid)
    events.notify(user["id"], "hospital_upload_complete", "Upload completed", f"Case {code} uploaded and shared.", cid)
    audit(request, user, "hospital_case_uploaded", "case", code)
    return {"id":cid,"case_code":code,"status":db.one("SELECT status FROM cases WHERE id=?",(cid,))["status"],
            "patient_name":patient["full_name"],"sent_to_patient":send_patient,"sent_to_doctor":bool(assigned)}


def _hospital_uploaded_case(user, cid):
    row = db.one("SELECT * FROM hospital_uploaded_cases WHERE case_id=? AND hospital_id=?", (cid,user["id"]))
    if not row:
        raise ApiError(404, "Case not found.")
    c = db.one("SELECT * FROM cases WHERE id=?", (cid,))
    if not c:
        raise ApiError(404, "Case not found.")
    return c, row


@route("/api/hospital/sent-cases", roles=H)
def sent_cases(request, user):
    rows = db.all("""SELECT c.id,c.case_code,c.title,c.status,c.modality,c.specialty,c.created_at,c.imaging_date,
                   p.full_name patient_name,u.email patient_email, d.full_name doctor_name,
                   x.sent_to_patient,x.sent_to_doctor
                   FROM hospital_uploaded_cases x JOIN cases c ON c.id=x.case_id
                   JOIN patient_profiles p ON p.user_id=c.patient_id JOIN users u ON u.id=c.patient_id
                   LEFT JOIN case_assignments a ON a.case_id=c.id AND a.status='active'
                   LEFT JOIN doctor_profiles d ON d.user_id=a.doctor_id
                   WHERE x.hospital_id=? ORDER BY x.created_at DESC LIMIT 100""", (user["id"],))
    for r in rows:
        r["files"] = db.all("SELECT id,original_name,kind,size,validation_status FROM medical_files WHERE case_id=? ORDER BY id",(r["id"],))
    return {"cases":rows}


@route("/api/hospital/cases/{cid:int}/export", roles=H)
def export_uploaded_case(request, user):
    c, upload = _hospital_uploaded_case(user, request.path_params["cid"])
    files = db.all("SELECT * FROM medical_files WHERE case_id=? ORDER BY id",(c["id"],))
    qp=request.query_params; fmt=(qp.get("format") or "pdf").lower(); fid=qp.get("file_id")
    def image_for(f, frame=0):
        path=STORAGE_DIR / "cases" / c["case_code"] / f["stored_key"]
        if not path.exists(): raise ApiError(404,"File is missing from storage.")
        if f["kind"]=="dicom":
            try: im,_=dicom_lite.render(path,int(frame))
            except Exception as e: raise ApiError(422,str(e))
        elif f["kind"] in ("image", "jpg", "jpeg", "png") or (f["mime"] or "").startswith("image/"):
            try: im=Image.open(path); im.load()
            except Exception: raise ApiError(422,"Image file could not be opened.")
        else: raise ApiError(400,"This file is not an image. PDFs can be downloaded separately from the case file list.")
        return im
    if fmt == "original":
        if not fid: raise ApiError(400,"Select a file to download.")
        f=db.one("SELECT * FROM medical_files WHERE id=? AND case_id=?",(fid,c["id"]))
        if not f: raise ApiError(404,"File not found.")
        path=STORAGE_DIR / "cases" / c["case_code"] / f["stored_key"]
        if not path.exists(): raise ApiError(404,"File is missing from storage.")
        return Response(path.read_bytes(),media_type=f["mime"] or "application/octet-stream",headers={"Content-Disposition":f'attachment; filename="{f["original_name"]}"',"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})
    if fmt in ("png","jpg","jpeg"):
        if not fid: raise ApiError(400,"Select a file to export as an image.")
        f=db.one("SELECT * FROM medical_files WHERE id=? AND case_id=?",(fid,c["id"]))
        if not f: raise ApiError(404,"File not found.")
        im=image_for(f,qp.get("frame",0)); target="JPEG" if fmt in ("jpg","jpeg") else "PNG"
        if target=="JPEG" and im.mode not in ("RGB",): im=im.convert("RGB")
        buf=io.BytesIO()
        if target=="JPEG": im.save(buf,target,quality=92)
        else: im.save(buf,target)
        ext="jpg" if target=="JPEG" else "png"
        return Response(buf.getvalue(),media_type="image/jpeg" if ext=="jpg" else "image/png",headers={"Content-Disposition":f'attachment; filename="{c["case_code"]}-{f["id"]}.{ext}"',"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})
    if fmt!="pdf": raise ApiError(400,"Export format must be pdf, png or jpg.")
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,Image as RImage,PageBreak
    from xml.sax.saxutils import escape
    buf=io.BytesIO(); doc=SimpleDocTemplate(buf,pagesize=A4,leftMargin=16*mm,rightMargin=16*mm,topMargin=16*mm,bottomMargin=16*mm)
    styles=getSampleStyleSheet(); story=[Paragraph("Hospital Imaging Case Export",styles["Title"]),Spacer(1,5*mm)]
    patient=db.one("SELECT full_name,patient_code FROM patient_profiles WHERE user_id=?",(c["patient_id"],))
    ass=workflow.active_assignment(c["id"]); doctor_name=ass.get("doctor_name") if ass else "Not assigned"
    meta=[["Case code",c["case_code"],"Patient",patient["full_name"] if patient else "—"],
          ["Title",c["title"],"Doctor",doctor_name],
          ["Modality",c["modality"] or "—","Specialty",c["specialty"] or "—"],
          ["Imaging date",c["imaging_date"] or "—","Status",workflow.STATUS_LABELS.get(c["status"],c["status"])]]
    t=Table(meta,colWidths=[25*mm,62*mm,25*mm,62*mm]);t.setStyle(TableStyle([("GRID",(0,0),(-1,-1),.35,colors.lightgrey),("BACKGROUND",(0,0),(0,-1),colors.HexColor("#eaf4f5")),("BACKGROUND",(2,0),(2,-1),colors.HexColor("#eaf4f5")),("VALIGN",(0,0),(-1,-1),"TOP")]));story.append(t)
    story += [Spacer(1,5*mm),Paragraph("Attached imaging files",styles["Heading2"])]
    for f in files:
        story.append(Paragraph(escape(f["original_name"]),styles["BodyText"]))
        if f["kind"]=="pdf":
            story.append(Paragraph("PDF source file not embedded in this image bundle. Download the original separately.",styles["Italic"]))
            story.append(Spacer(1,3*mm));continue
        try:
            im=image_for(f,0)
            if im.mode not in ("RGB","L"): im=im.convert("RGB")
            tmp=io.BytesIO(); im.save(tmp,format="PNG");tmp.seek(0)
            img=RImage(tmp,width=175*mm,height=235*mm,kind="proportional");story.append(img);story.append(Spacer(1,3*mm))
        except ApiError as e: story.append(Paragraph(escape(e.msg),styles["Italic"]))
    doc.build(story)
    audit(request,user,"hospital_case_exported","case",c["case_code"])
    return Response(buf.getvalue(),media_type="application/pdf",headers={"Content-Disposition":f'attachment; filename="{c["case_code"]}-export.pdf"',"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})
