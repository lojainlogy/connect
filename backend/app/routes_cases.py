"""Cases, files, messages, AI results. Every read goes through workflow.get_case()."""
import hashlib
import io
import json
import re
import uuid
from pathlib import Path

from PIL import Image
from starlette.responses import FileResponse, Response

from common import dicom_lite
from common.settings import MAX_FILE_MB, MAX_FILES_PER_CASE, MAX_REQUEST_MB, STORAGE_DIR

from . import analysis, db, events, workflow
from .validation import ValidationError, validate_file
from .web import ApiError, audit, clean, page_args, read_json, route

AI_DISCLAIMER = ("AI-generated, preliminary and unverified. Not a diagnosis. A physician must review the case. "
                 "These models are research prototypes and have not been clinically validated.")


def _flag(v):
    return 1 if str(v).lower() in ("1", "true", "on", "yes") else 0


def case_dir(code):
    d = STORAGE_DIR / "cases" / code
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(name):
    return re.sub(r"[\x00-\x1f\\/]", "_", Path(name or "file").name)[:200] or "file"


async def _store(code, upload):
    key = uuid4_hex()
    path = case_dir(code) / key
    size, sha = 0, hashlib.sha256()
    limit = MAX_FILE_MB * 1024 * 1024
    with open(path, "wb") as out:
        while chunk := await upload.read(1 << 20):
            size += len(chunk)
            if size > limit:
                break
            sha.update(chunk)
            out.write(chunk)
    try:
        if size > limit:
            raise ValidationError(f"'{upload.filename}': larger than the {MAX_FILE_MB} MB limit.")
        kind, mime, status, note = validate_file(path, upload.filename or "", size)
    except ValidationError:
        path.unlink(missing_ok=True)
        raise
    return dict(key=key, path=path, name=_safe_name(upload.filename), size=size, sha=sha.hexdigest(), kind=kind, mime=mime, status=status, note=note)


def uuid4_hex():
    return uuid.uuid4().hex


async def _store_all(code, uploads, existing_count):
    uploads = [u for u in uploads if hasattr(u, "read") and u.filename]
    if existing_count + len(uploads) > MAX_FILES_PER_CASE:
        raise ApiError(400, f"A case can have at most {MAX_FILES_PER_CASE} files.")
    saved, errors = [], []
    for u in uploads:
        try:
            saved.append(await _store(code, u))
        except ValidationError as e:
            errors.append(str(e))
    if errors:
        for s in saved:
            s["path"].unlink(missing_ok=True)
        raise ApiError(400, " ".join(errors))
    return saved


def _insert_files(case_id, saved, user_id):
    for s in saved:
        db.run("""INSERT INTO medical_files(case_id,original_name,stored_key,mime,kind,size,sha256,validation_status,validation_note,uploaded_by,uploaded_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
               (case_id, s["name"], s["key"], s["mime"], s["kind"], s["size"], s["sha"], s["status"], s["note"], user_id, db.now()))


def _check_size(request):
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > MAX_REQUEST_MB * 1024 * 1024:
        raise ApiError(413, "Upload is too large.")


# ---------------------------------------------------------------- create / submit
def submit_case(case, user):
    n = db.one("SELECT COUNT(*) n FROM medical_files WHERE case_id=?", (case["id"],))["n"]
    if n == 0:
        raise ApiError(400, "Add at least one medical file before submitting.")
    db.run("UPDATE cases SET submitted_at=? WHERE id=?", (db.now(), case["id"]))
    workflow.set_status(case["id"], "uploaded", user["id"], "Case submitted")
    events.notify(user["id"], "case_uploaded", "Case uploaded", f"Case {case['case_code']} was uploaded successfully.", case["id"])
    if case["preferred_doctor_id"]:
        d = workflow.assign_doctor(case, case["preferred_doctor_id"], user["id"])
        events.notify(d["id"], "case_received", "New case received", f"Case {case['case_code']}: {case['title']}", case["id"])
        events.notify(user["id"], "case_assigned", "Doctor received your case", f"Case {case['case_code']} was sent to {d['full_name']}.", case["id"])
        events.emit("case.received", case_code=case["case_code"])
    if case["ai_consent"]:
        analysis.start(case["id"], True, user["id"])
    else:
        workflow.set_status(case["id"], "awaiting_doctor", None, "AI analysis skipped (not consented)")


@route("/api/cases", ("POST",), roles=("patient",))
async def create_case(request, user):
    _check_size(request)
    form = await request.form()
    title = clean(form.get("title"), 160)
    if not title:
        raise ApiError(400, "Case title is required.")
    pref = form.get("preferred_doctor_id")
    pref = int(pref) if pref and str(pref).isdigit() else None
    if pref:
        d = db.one("SELECT availability FROM doctor_profiles WHERE user_id=?", (pref,))
        if not d:
            raise ApiError(404, "Selected doctor not found.")
        if d["availability"] == "unavailable":
            raise ApiError(409, "The selected doctor is not accepting cases right now.")
    code = workflow.new_code("CASE", "cases", "case_code")
    saved = await _store_all(code, form.getlist("files"), 0)
    submit = _flag(form.get("submit", "1"))
    if submit and not saved:
        raise ApiError(400, "Add at least one medical file, or save the case as a draft.")
    cid = db.run("""INSERT INTO cases(case_code,patient_id,title,specialty,modality,imaging_date,symptoms,history,notes,preferred_doctor_id,
                    status,ai_consent,institutional_consent,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (code, user["id"], title, clean(form.get("specialty"), 80), clean(form.get("modality"), 40), clean(form.get("imaging_date"), 20),
                  clean(form.get("symptoms")), clean(form.get("history")), clean(form.get("notes")), pref, "draft",
                  _flag(form.get("ai_consent")), _flag(form.get("institutional_consent")), db.now(), db.now()))
    workflow.add_event(cid, user["id"], "created", "Case created", "draft")
    _insert_files(cid, saved, user["id"])
    case = db.one("SELECT * FROM cases WHERE id=?", (cid,))
    if submit:
        submit_case(case, user)
    audit(request, user, "case_created", "case", code)
    return {"id": cid, "case_code": code, "status": db.one("SELECT status FROM cases WHERE id=?", (cid,))["status"]}


@route("/api/cases/{cid:int}/submit", ("POST",), roles=("patient",))
def submit_existing(request, user):
    c = workflow.get_case(user, request.path_params["cid"], write=True)
    if c["status"] != "draft":
        raise ApiError(409, "Only draft cases can be submitted.")
    submit_case(c, user)
    return {"ok": True}


@route("/api/cases/{cid:int}", ("PUT",), roles=("patient",))
async def edit_case(request, user):
    c = workflow.get_case(user, request.path_params["cid"], write=True)
    if c["status"] != "draft":
        raise ApiError(409, "Only draft cases can be edited. Use messages to add information to a submitted case.")
    b = await read_json(request)
    db.run("""UPDATE cases SET title=COALESCE(?,title),specialty=?,modality=?,imaging_date=?,symptoms=?,history=?,notes=?,
              ai_consent=?,institutional_consent=?,updated_at=? WHERE id=?""",
           (clean(b.get("title"), 160), clean(b.get("specialty"), 80), clean(b.get("modality"), 40), clean(b.get("imaging_date"), 20),
            clean(b.get("symptoms")), clean(b.get("history")), clean(b.get("notes")), _flag(b.get("ai_consent")),
            _flag(b.get("institutional_consent")), db.now(), c["id"]))
    return {"ok": True}


@route("/api/cases/{cid:int}/send", ("POST",), roles=("patient",))
async def send_to_doctor(request, user):
    c = workflow.get_case(user, request.path_params["cid"], write=True)
    if c["status"] in ("draft", "completed", "report_ready", "under_review", "info_requested"):
        raise ApiError(409, "This case can no longer be re-routed to another doctor.")
    b = await read_json(request)
    d = workflow.assign_doctor(c, int(b.get("doctor_id") or 0), user["id"])
    events.notify(d["id"], "case_received", "New case received", f"Case {c['case_code']}: {c['title']}", c["id"])
    events.notify(user["id"], "case_assigned", "Doctor received your case", f"Case {c['case_code']} was sent to {d['full_name']}.", c["id"])
    events.emit("case.received", case_code=c["case_code"])
    return {"ok": True}


@route("/api/cases/{cid:int}/files", ("POST",), roles=("patient",))
async def add_files(request, user):
    _check_size(request)
    c = workflow.get_case(user, request.path_params["cid"], write=True)
    if c["status"] == "completed":
        raise ApiError(409, "This case is completed.")
    form = await request.form()
    n = db.one("SELECT COUNT(*) n FROM medical_files WHERE case_id=?", (c["id"],))["n"]
    saved = await _store_all(c["case_code"], form.getlist("files"), n)
    if not saved:
        raise ApiError(400, "No files received.")
    _insert_files(c["id"], saved, user["id"])
    if c["status"] != "draft":
        workflow.add_event(c["id"], user["id"], "files_added", f"{len(saved)} file(s) added by patient")
        a = workflow.active_assignment(c["id"])
        if a:
            events.notify(a["doctor_id"], "files_added", "Patient added files", f"Case {c['case_code']}", c["id"])
        if c["status"] == "info_requested":
            workflow.set_status(c["id"], "under_review", user["id"], "Patient provided additional information")
        if c["ai_consent"]:
            analysis.start(c["id"], False, user["id"])
    return {"ok": True, "added": len(saved)}


@route("/api/files/{fid:int}", ("DELETE",), roles=("patient",))
def delete_file(request, user):
    f = db.one("SELECT * FROM medical_files WHERE id=?", (request.path_params["fid"],))
    if not f:
        raise ApiError(404, "File not found.")
    c = workflow.get_case(user, f["case_id"], write=True)
    if c["status"] != "draft":
        raise ApiError(409, "Files can only be removed while the case is a draft.")
    (STORAGE_DIR / "cases" / c["case_code"] / f["stored_key"]).unlink(missing_ok=True)
    db.run("DELETE FROM medical_files WHERE id=?", (f["id"],))
    return {"ok": True}


# ---------------------------------------------------------------- listing
def _ai_summary(case_id):
    r = db.one("SELECT processing_status,result_json FROM ai_analysis_results WHERE case_id=? ORDER BY id DESC LIMIT 1", (case_id,))
    if not r:
        return {"status": "not_started", "urgency": None}
    urg = None
    if r["result_json"]:
        u = json.loads(r["result_json"]).get("urgency_classification", {})
        urg = u.get("category") if u.get("available") else None
    return {"status": r["processing_status"], "urgency": urg}


@route("/api/cases")
def list_cases(request, user):
    qp = request.query_params
    page, size = page_args(request)
    where, args = [], []
    if user["role"] == "patient":
        where.append("c.patient_id=?"); args.append(user["id"])
    elif user["role"] == "doctor":
        where += ["a.doctor_id=?", "a.status='active'", "c.status!='draft'"]; args.append(user["id"])
    else:
        where += ["c.institutional_consent=1", "c.status!='draft'",
                  "EXISTS(SELECT 1 FROM doctor_hospital_affiliations f WHERE f.doctor_id=a.doctor_id AND f.hospital_id=? AND f.status='approved')"]
        args.append(user["id"])
        where.append("a.status='active'")
    if qp.get("q"):
        where.append("(c.title LIKE ? OR c.case_code LIKE ? OR c.specialty LIKE ?)"); args += [f"%{qp['q'][:60]}%"] * 3
    if qp.get("status"):
        where.append("c.status=?"); args.append(qp["status"])
    if qp.get("priority_only") == "1":
        if user["role"] != "doctor":
            raise ApiError(403, "Priority review filter is only available to doctors.")
        where.append("COALESCE(a.priority,0)=1")
    if qp.get("specialty"):
        where.append("c.specialty=?"); args.append(qp["specialty"])
    if qp.get("date_from"):
        where.append("date(c.created_at)>=date(?)"); args.append(qp["date_from"])
    if qp.get("date_to"):
        where.append("date(c.created_at)<=date(?)"); args.append(qp["date_to"])
    order = {"date_asc": "c.created_at ASC", "updated": "c.updated_at DESC", "priority": "COALESCE(a.priority,0) DESC, c.created_at ASC"}.get(
        qp.get("sort"), "c.created_at DESC")
    join = "LEFT JOIN case_assignments a ON a.case_id=c.id AND a.status='active'" if user["role"] == "patient" else "JOIN case_assignments a ON a.case_id=c.id"
    base = f"FROM cases c {join} LEFT JOIN doctor_profiles d ON d.user_id=a.doctor_id LEFT JOIN patient_profiles pp ON pp.user_id=c.patient_id WHERE {' AND '.join(where)}"
    total = db.one(f"SELECT COUNT(*) n {base}", args)["n"]
    rows = db.all(f"""SELECT c.id,c.case_code,c.title,c.specialty,c.modality,c.status,c.created_at,c.updated_at,c.submitted_at,
                      d.full_name doctor_name, a.doctor_id, COALESCE(a.priority,0) priority, pp.patient_code
                      {base} ORDER BY {order} LIMIT ? OFFSET ?""", args + [size, (page - 1) * size])
    for r in rows:
        r["status_label"] = workflow.STATUS_LABELS[r["status"]]
        if user["role"] == "doctor":
            r["ai"] = _ai_summary(r["id"])
        if user["role"] == "hospital":
            r.pop("patient_code", None)
        if user["role"] != "doctor":
            r.pop("priority", None)
    return {"items": rows, "total": total, "page": page, "page_size": size}


# ---------------------------------------------------------------- detail
def _files(case_id):
    return db.all("""SELECT id,original_name name,kind,mime,size,validation_status,validation_note,uploaded_at
                     FROM medical_files WHERE case_id=? ORDER BY id""", (case_id,))


def ai_payload(case_id):
    r = db.one("SELECT * FROM ai_analysis_results WHERE case_id=? ORDER BY id DESC LIMIT 1", (case_id,))
    if not r:
        return {"processing_status": "not_started", "result": None, "errors": [], "disclaimer": AI_DISCLAIMER}
    return {"id": r["id"], "processing_status": r["processing_status"], "result": json.loads(r["result_json"]) if r["result_json"] else None,
            "errors": json.loads(r["errors_json"]) if r["errors_json"] else [], "created_at": r["created_at"], "updated_at": r["updated_at"],
            "disclaimer": AI_DISCLAIMER}


def _timeline(case_id):
    return db.all("""SELECT e.event,e.detail,e.status_to,e.created_at,u.role actor_role FROM case_events e
                     LEFT JOIN users u ON u.id=e.actor_id WHERE e.case_id=? ORDER BY e.id""", (case_id,))


def _report_for(user, case_id):
    r = db.one("SELECT * FROM medical_reports WHERE case_id=?", (case_id,))
    if not r or (user["role"] == "patient" and r["status"] != "published"):
        return None
    return {"id": r["id"], "status": r["status"], "published_at": r["published_at"], "updated_at": r["updated_at"], "body": json.loads(r["body_json"])}


@route("/api/cases/{cid:int}")
def case_detail(request, user):
    c = workflow.get_case(user, request.path_params["cid"])
    a = workflow.active_assignment(c["id"])
    base = {"id": c["id"], "case_code": c["case_code"], "title": c["title"], "specialty": c["specialty"], "status": c["status"],
            "status_label": workflow.STATUS_LABELS[c["status"]], "created_at": c["created_at"], "updated_at": c["updated_at"],
            "doctor": ({"id": a["doctor_id"], "name": a["doctor_name"], "specialty": a["doctor_specialty"]} if a else None)}
    if user["role"] == "hospital":  # summary only
        base["timeline"] = _timeline(c["id"])
        return base
    pp = db.one("SELECT patient_code,full_name,dob,sex FROM patient_profiles WHERE user_id=?", (c["patient_id"],))
    base.update({"modality": c["modality"], "imaging_date": c["imaging_date"], "symptoms": c["symptoms"], "history": c["history"],
                 "notes": c["notes"], "ai_consent": bool(c["ai_consent"]), "institutional_consent": bool(c["institutional_consent"]),
                 "submitted_at": c["submitted_at"], "patient": pp, "files": _files(c["id"]), "ai": ai_payload(c["id"]),
                 "timeline": _timeline(c["id"]), "report": _report_for(user, c["id"])})
    if user["role"] == "patient":
        base["patient"] = pp
    else:
        base["priority"] = a["priority"] if a else 0
        base["assessment"] = db.one("SELECT * FROM doctor_assessments WHERE case_id=? AND doctor_id=?", (c["id"], user["id"]))
    return base


@route("/api/cases/{cid:int}/files")
def case_files(request, user):
    c = workflow.get_case(user, request.path_params["cid"])
    if user["role"] == "hospital":
        raise ApiError(404, "Case not found.")
    return {"files": _files(c["id"])}


@route("/api/cases/{cid:int}/status")
def case_status(request, user):
    c = workflow.get_case(user, request.path_params["cid"])
    return {"status": c["status"], "label": workflow.STATUS_LABELS[c["status"]], "timeline": _timeline(c["id"]),
            "ai_status": ai_payload(c["id"])["processing_status"]}


# ---------------------------------------------------------------- file access
def _file_for(user, fid):
    f = db.one("SELECT * FROM medical_files WHERE id=?", (fid,))
    if not f or user["role"] not in ("patient", "doctor"):
        raise ApiError(404, "File not found.")
    c = workflow.get_case(user, f["case_id"])
    p = STORAGE_DIR / "cases" / c["case_code"] / f["stored_key"]
    if not p.exists():
        raise ApiError(404, "File not found.")
    return f, c, p


_SECURE = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}


@route("/api/files/{fid:int}/content")
def file_content(request, user):
    f, c, p = _file_for(user, request.path_params["fid"])
    if f["kind"] == "dicom":
        return FileResponse(p, media_type="application/octet-stream", filename=f["original_name"], headers=_SECURE)
    return FileResponse(p, media_type=f["mime"], headers={**_SECURE, "Content-Disposition": "inline"})


@route("/api/files/{fid:int}/info")
def file_info(request, user):
    f, c, p = _file_for(user, request.path_params["fid"])
    audit(request, user, "file_viewed", "file", f["id"])
    out = {"id": f["id"], "name": f["original_name"], "kind": f["kind"], "status": f["validation_status"], "note": f["validation_note"]}
    if f["kind"] == "dicom":
        try:
            d, off, buf = dicom_lite.parse(p)
            gray, _ = dicom_lite.frame_gray(p, d["frames"] // 2)
            lo, hi = float(gray.min()), float(gray.max())
            out.update(renderable=True, frames=d["frames"], rows=d["rows"], columns=d["columns"], modality=d["modality"],
                       pixel_spacing=d["pixel_spacing"], window_center=d["window_center"] if d["window_center"] is not None else (lo + hi) / 2,
                       window_width=d["window_width"] or max(hi - lo, 1.0), value_min=lo, value_max=hi, is_color=d["samples_per_pixel"] > 1)
        except dicom_lite.DicomError as e:
            out.update(renderable=False, reason=str(e))
    elif f["kind"] == "image":
        with Image.open(p) as im:
            out.update(renderable=True, frames=1, rows=im.height, columns=im.width, pixel_spacing=None)
    else:
        try:
            from pypdf import PdfReader
            out.update(renderable=False, pages=len(PdfReader(str(p)).pages))
        except Exception:
            out.update(renderable=False)
    return out


@route("/api/files/{fid:int}/render")
def file_render(request, user):
    f, c, p = _file_for(user, request.path_params["fid"])
    qp = request.query_params
    if f["kind"] == "pdf":
        raise ApiError(400, "PDF files are viewed with the document viewer.")
    try:
        mx = min(4096, max(32, int(qp.get("max", 0)))) if qp.get("max") else None
        if f["kind"] == "dicom":
            wc = float(qp["wc"]) if qp.get("wc") not in (None, "") else None
            ww = float(qp["ww"]) if qp.get("ww") not in (None, "") else None
            im, _ = dicom_lite.render(p, int(qp.get("frame", 0)), wc, ww)
        else:
            im = Image.open(p)
            im.load()
    except ApiError:
        raise
    except dicom_lite.DicomError as e:
        raise ApiError(422, str(e))
    except (ValueError, OSError):
        raise ApiError(400, "Invalid render parameters or unreadable image.")
    if mx:
        im.thumbnail((mx, mx))
    if im.mode not in ("L", "RGB"):
        im = im.convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png", headers=_SECURE)


# ---------------------------------------------------------------- messages
@route("/api/cases/{cid:int}/messages")
def get_messages(request, user):
    c = workflow.get_case(user, request.path_params["cid"])
    if user["role"] == "hospital":
        raise ApiError(404, "Case not found.")
    db.run("UPDATE messages SET read_at=? WHERE case_id=? AND sender_id!=? AND read_at IS NULL", (db.now(), c["id"], user["id"]))
    rows = db.all("""SELECT m.id,m.kind,m.body,m.created_at,m.read_at,m.sender_id,u.role sender_role,
                     COALESCE(d.full_name,p.full_name) sender_name FROM messages m JOIN users u ON u.id=m.sender_id
                     LEFT JOIN doctor_profiles d ON d.user_id=u.id LEFT JOIN patient_profiles p ON p.user_id=u.id
                     WHERE m.case_id=? ORDER BY m.id""", (c["id"],))
    for r in rows:
        r["mine"] = r["sender_id"] == user["id"]
    return {"messages": rows}


@route("/api/cases/{cid:int}/messages", ("POST",), roles=("patient", "doctor"))
async def post_message(request, user):
    c = workflow.get_case(user, request.path_params["cid"])
    a = workflow.active_assignment(c["id"])
    if not a:
        raise ApiError(409, "Messaging opens once a doctor has received the case.")
    if c["status"] == "completed":
        raise ApiError(409, "This case is completed.")
    body = clean((await read_json(request)).get("body"), 4000)
    if not body:
        raise ApiError(400, "Message cannot be empty.")
    db.run("INSERT INTO messages(case_id,sender_id,kind,body,created_at) VALUES(?,?,?,?,?)", (c["id"], user["id"], "message", body, db.now()))
    to = a["doctor_id"] if user["role"] == "patient" else c["patient_id"]
    events.notify(to, "message", "New message", f"Case {c['case_code']}", c["id"])
    if user["role"] == "doctor":
        events.emit("doctor.responded", case_code=c["case_code"])
    elif c["status"] == "info_requested":
        workflow.set_status(c["id"], "under_review", user["id"], "Patient responded to the information request")
    return {"ok": True}


# ---------------------------------------------------------------- AI endpoints
@route("/api/ai/health")
def ai_health(request, user):
    return analysis.health()


@route("/api/ai/results/{cid:int}")
def ai_results(request, user):
    c = workflow.get_case(user, request.path_params["cid"])
    if user["role"] == "hospital":
        raise ApiError(404, "Case not found.")
    return ai_payload(c["id"])


@route("/api/ai/status/{cid:int}")
def ai_status(request, user):
    c = workflow.get_case(user, request.path_params["cid"])
    if user["role"] == "hospital":
        raise ApiError(404, "Case not found.")
    p = ai_payload(c["id"])
    return {"processing_status": p["processing_status"], "errors": p["errors"]}


@route("/api/ai/analyze/{cid:int}", ("POST",), roles=("patient", "doctor"))
async def ai_analyze(request, user):
    c = workflow.get_case(user, request.path_params["cid"])
    if c["status"] == "draft":
        raise ApiError(409, "Submit the case before running analysis.")
    b = await read_json(request) if request.headers.get("content-length", "0") != "0" else {}
    if not c["ai_consent"]:
        if user["role"] == "patient" and b.get("consent") is True:
            db.run("UPDATE cases SET ai_consent=1 WHERE id=?", (c["id"],))
        else:
            raise ApiError(409, "The patient has not consented to AI-assisted analysis for this case.")
    last = db.one("SELECT processing_status FROM ai_analysis_results WHERE case_id=? ORDER BY id DESC LIMIT 1", (c["id"],))
    if last and last["processing_status"] not in ("completed", "failed"):
        raise ApiError(409, "Analysis is already running.")
    # Re-runs only touch the AI result, except retrying a failed case, which moves it back through the workflow.
    analysis.start(c["id"], c["status"] == "processing_failed", user["id"])
    return {"ok": True}


# ---------------------------------------------------------------- patient dashboard
@route("/api/patient/stats", roles=("patient",))
def patient_stats(request, user):
    from collections import Counter
    rows = db.all("SELECT status FROM cases WHERE patient_id=?", (user["id"],))
    recent = db.all("""SELECT e.event,e.detail,e.created_at,c.case_code,c.id case_id FROM case_events e JOIN cases c ON c.id=e.case_id
                       WHERE c.patient_id=? ORDER BY e.id DESC LIMIT 8""", (user["id"],))
    return {"total": len(rows), "by_status": dict(Counter(r["status"] for r in rows)), "recent": recent}
