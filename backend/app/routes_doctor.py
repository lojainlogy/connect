"""Doctor workflow: review, assessment, information requests, referral, reports, affiliations, stats."""
import json
from collections import Counter

from starlette.responses import Response

from . import db, events, workflow
from .reports import build_pdf
from .routes_cases import _ai_summary, ai_payload
from .web import ApiError, audit, clean, read_json, route

AI_REVIEW_LABELS = {"not_reviewed": "Not reviewed", "confirmed": "Confirmed by physician", "rejected": "Rejected by physician",
                    "modified": "Modified by physician"}


@route("/api/doctor/stats", roles=("doctor",))
def stats(request, user):
    rows = db.all("""SELECT c.id,c.status,a.priority FROM cases c JOIN case_assignments a ON a.case_id=c.id
                     WHERE a.doctor_id=? AND a.status='active' AND c.status!='draft'""", (user["id"],))
    cnt = Counter(r["status"] for r in rows)
    ai_priority = sum(1 for r in rows if _ai_summary(r["id"])["urgency"] == "Priority Review" and r["status"] != "completed")
    recent = db.all("""SELECT e.event,e.detail,e.created_at,c.case_code,c.id case_id FROM case_events e JOIN cases c ON c.id=e.case_id
                       JOIN case_assignments a ON a.case_id=c.id AND a.doctor_id=? AND a.status='active'
                       WHERE c.status!='draft' ORDER BY e.id DESC LIMIT 8""", (user["id"],))
    return {"total": len(rows), "new": cnt["awaiting_doctor"] + cnt["ai_completed"] + cnt["processing"] + cnt["uploaded"] + cnt["processing_failed"],
            "pending_review": cnt["awaiting_doctor"] + cnt["ai_completed"] + cnt["processing_failed"],
            "under_review": cnt["under_review"] + cnt["info_requested"], "completed": cnt["completed"] + cnt["report_ready"],
            "priority_flagged": sum(1 for r in rows if r["priority"] and r["status"] != "completed"),
            "ai_priority_experimental": ai_priority, "by_status": dict(cnt), "recent": recent}


def _doc_case(request, user):
    c = workflow.get_case(user, request.path_params["cid"], write=True)
    return c


@route("/api/doctor/cases/{cid:int}/start", ("POST",), roles=("doctor",))
def start_review(request, user):
    c = _doc_case(request, user)
    if c["status"] == "under_review":
        return {"ok": True}
    workflow.set_status(c["id"], "under_review", user["id"], "Doctor started review")
    events.notify(c["patient_id"], "review_started", "A doctor started reviewing your case", f"Case {c['case_code']}", c["id"])
    audit(request, user, "review_started", "case", c["case_code"])
    return {"ok": True}


@route("/api/doctor/cases/{cid:int}/priority", ("POST",), roles=("doctor",))
async def set_priority(request, user):
    c = _doc_case(request, user)
    b = await read_json(request)
    priority = 1 if b.get("priority") else 0
    current = db.one("SELECT priority FROM case_assignments WHERE case_id=? AND doctor_id=? AND status='active'", (c["id"], user["id"]))
    was_priority = bool(current and current["priority"])
    db.run("UPDATE case_assignments SET priority=? WHERE case_id=? AND status='active'", (priority, c["id"]))
    if priority and not was_priority:
        workflow.add_event(c["id"], user["id"], "priority_flagged", "Doctor marked this case for priority review")
        audit(request, user, "priority_flagged", "case", c["case_code"])
    elif not priority and was_priority:
        workflow.add_event(c["id"], user["id"], "priority_cleared", "Doctor cleared the priority review flag")
        audit(request, user, "priority_cleared", "case", c["case_code"])
    return {"ok": True, "priority": bool(priority)}


def _require_reviewing(c):
    if c["status"] not in ("under_review", "info_requested", "report_ready"):
        raise ApiError(409, "Start the review before writing an assessment.")


@route("/api/doctor/cases/{cid:int}/assessment", ("POST", "PUT"), roles=("doctor",))
async def save_assessment(request, user):
    c = _doc_case(request, user)
    _require_reviewing(c)
    b = await read_json(request)
    final = b.get("action") == "confirm"
    review = b.get("ai_review") if b.get("ai_review") in AI_REVIEW_LABELS else "not_reviewed"
    cur = db.one("SELECT * FROM doctor_assessments WHERE case_id=? AND doctor_id=?", (c["id"], user["id"]))
    vals = [clean(b.get(k), 8000) for k in ("findings", "assessment", "recommendations", "additional_requests", "followup", "report_text")]
    if final and not (vals[0] and vals[1]):
        raise ApiError(400, "Findings and assessment are required to confirm.")
    if final and review == "not_reviewed" and ai_payload(c["id"])["result"] and (
            ai_payload(c["id"])["result"]["diagnosis_analysis"]["available"] or ai_payload(c["id"])["result"]["urgency_classification"]["available"]):
        raise ApiError(400, "Record your review of the AI output (confirm, reject or modify) before confirming.")
    status = "final" if final else (cur["status"] if cur and cur["status"] == "final" and b.get("action") != "draft" else "draft")
    if cur:
        db.run("""UPDATE doctor_assessments SET findings=?,assessment=?,recommendations=?,additional_requests=?,followup=?,report_text=?,
                  ai_review=?,ai_review_note=?,status=?,updated_at=? WHERE id=?""",
               (*vals, review, clean(b.get("ai_review_note"), 2000), status, db.now(), cur["id"]))
    else:
        db.run("""INSERT INTO doctor_assessments(case_id,doctor_id,findings,assessment,recommendations,additional_requests,followup,report_text,
                  ai_review,ai_review_note,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (c["id"], user["id"], *vals, review, clean(b.get("ai_review_note"), 2000), status, db.now(), db.now()))
    workflow.add_event(c["id"], user["id"], "assessment_confirmed" if final else "assessment_saved", "Assessment confirmed" if final else "Draft saved")
    return {"ok": True, "status": status}


@route("/api/doctor/cases/{cid:int}/request-information", ("POST",), roles=("doctor",))
async def request_info(request, user):
    c = _doc_case(request, user)
    if c["status"] != "under_review":
        raise ApiError(409, "Information can be requested while the case is under review.")
    msg = clean((await read_json(request)).get("message"), 4000)
    if not msg:
        raise ApiError(400, "Describe what additional information or images you need.")
    db.run("INSERT INTO messages(case_id,sender_id,kind,body,created_at) VALUES(?,?,?,?,?)", (c["id"], user["id"], "info_request", msg, db.now()))
    workflow.set_status(c["id"], "info_requested", user["id"], "Doctor requested additional information")
    events.notify(c["patient_id"], "info_requested", "Your doctor needs more information", f"Case {c['case_code']}: {msg[:120]}", c["id"])
    events.emit("doctor.responded", case_code=c["case_code"])
    return {"ok": True}


@route("/api/doctor/cases/{cid:int}/refer", ("POST",), roles=("doctor",))
async def refer(request, user):
    c = _doc_case(request, user)
    if c["status"] not in ("under_review", "awaiting_doctor", "ai_completed", "processing_failed"):
        raise ApiError(409, "This case cannot be referred in its current state.")
    b = await read_json(request)
    target = int(b.get("doctor_id") or 0)
    if target == user["id"]:
        raise ApiError(400, "Choose a different doctor.")
    d = workflow.assign_doctor(c, target, user["id"])
    if c["status"] == "under_review":
        workflow.set_status(c["id"], "awaiting_doctor", user["id"], "Referred to another doctor")
    events.notify(d["id"], "case_received", "Case referred to you", f"Case {c['case_code']}: {c['title']}", c["id"])
    events.notify(c["patient_id"], "case_referred", "Your case was referred", f"Case {c['case_code']} was referred to {d['full_name']}.", c["id"])
    events.emit("case.received", case_code=c["case_code"])
    return {"ok": True}


def _report_body(c, user):
    a = db.one("SELECT * FROM doctor_assessments WHERE case_id=? AND doctor_id=?", (c["id"], user["id"]))
    if not a:
        raise ApiError(409, "Save an assessment first.")
    dp = db.one("SELECT * FROM doctor_profiles WHERE user_id=?", (user["id"],))
    pp = db.one("SELECT * FROM patient_profiles WHERE user_id=?", (c["patient_id"],))
    ai = ai_payload(c["id"])["result"]
    summary = None
    if ai:
        parts = []
        d, u = ai["diagnosis_analysis"], ai["urgency_classification"]
        if d["available"]:
            parts.append(f"Model {d.get('model_name')} {d.get('model_version')}: " + "; ".join(f"{p['label']} ({p['score']:.2f})" for p in d["predictions"]))
        if u["available"]:
            parts.append(f"Experimental urgency category: {u['category']} (research output, not validated triage)")
        summary = "\n".join(parts) or "No trained AI model was available; no AI findings were produced."
    return {"case_code": c["case_code"], "patient_name": pp["full_name"], "patient_code": pp["patient_code"], "specialty": c["specialty"],
            "modality": c["modality"], "imaging_date": c["imaging_date"], "doctor_name": dp["full_name"], "doctor_specialty": dp["specialty"],
            "doctor_qualifications": dp["qualifications"], "report_date": db.now()[:10], "findings": a["findings"], "assessment": a["assessment"],
            "recommendations": a["recommendations"], "followup": a["followup"], "report_text": a["report_text"],
            "ai": {"summary": summary, "review_label": AI_REVIEW_LABELS[a["ai_review"]], "review_note": a["ai_review_note"]}}, a


@route("/api/doctor/cases/{cid:int}/report", ("POST",), roles=("doctor",))
async def report_action(request, user):
    c = _doc_case(request, user)
    _require_reviewing(c)
    action = (await read_json(request)).get("action", "generate")
    body, a = _report_body(c, user)
    existing = db.one("SELECT * FROM medical_reports WHERE case_id=?", (c["id"],))
    if existing and existing["status"] == "published":
        raise ApiError(409, "This report is already published.")
    if action == "publish" and a["status"] != "final":
        raise ApiError(409, "Confirm your assessment before publishing the report.")
    if existing:
        db.run("UPDATE medical_reports SET body_json=?,assessment_id=?,updated_at=? WHERE id=?", (json.dumps(body), a["id"], db.now(), existing["id"]))
    else:
        db.run("INSERT INTO medical_reports(case_id,doctor_id,assessment_id,body_json,created_at,updated_at) VALUES(?,?,?,?,?,?)",
               (c["id"], user["id"], a["id"], json.dumps(body), db.now(), db.now()))
    workflow.add_event(c["id"], user["id"], "report_generated", "Report draft generated")
    if action == "publish":
        db.run("UPDATE medical_reports SET status='published',published_at=? WHERE case_id=?", (db.now(), c["id"]))
        if c["status"] != "report_ready":
            workflow.set_status(c["id"], "report_ready", user["id"], "Report published")
        events.notify(c["patient_id"], "report_published", "Your report is ready", f"Case {c['case_code']}", c["id"])
        events.emit("report.published", case_code=c["case_code"])
        audit(request, user, "report_published", "case", c["case_code"])
    return {"ok": True, "published": action == "publish"}


@route("/api/doctor/cases/{cid:int}/complete", ("POST",), roles=("doctor",))
def complete(request, user):
    c = _doc_case(request, user)
    r = db.one("SELECT status FROM medical_reports WHERE case_id=?", (c["id"],))
    if not r or r["status"] != "published":
        raise ApiError(409, "Publish the report before completing the case.")
    workflow.set_status(c["id"], "completed", user["id"], "Case completed")
    events.notify(c["patient_id"], "case_completed", "Your case is completed", f"Case {c['case_code']}", c["id"])
    return {"ok": True}


@route("/api/cases/{cid:int}/report.pdf", roles=("doctor", "patient"))
def report_pdf(request, user):
    c = workflow.get_case(user, request.path_params["cid"])
    r = db.one("SELECT * FROM medical_reports WHERE case_id=?", (c["id"],))
    if not r or (user["role"] == "patient" and r["status"] != "published"):
        raise ApiError(404, "No report available.")
    audit(request, user, "report_downloaded", "case", c["case_code"])
    return Response(build_pdf(json.loads(r["body_json"]), r["status"]), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="report-{c["case_code"]}.pdf"', "X-Content-Type-Options": "nosniff",
                             "Cache-Control": "private, no-store"})


# ---------------- affiliations (doctor side) ----------------
@route("/api/doctor/affiliations", roles=("doctor",))
def my_affiliations(request, user):
    rows = db.all("""SELECT f.id,f.status,f.hospital_id,h.name hospital_name,dp.name department FROM doctor_hospital_affiliations f
                     JOIN hospital_profiles h ON h.user_id=f.hospital_id LEFT JOIN hospital_departments dp ON dp.id=f.department_id
                     WHERE f.doctor_id=? AND f.status!='removed' ORDER BY f.id""", (user["id"],))
    return {"affiliations": rows}


@route("/api/doctor/affiliations", ("POST",), roles=("doctor",))
async def request_affiliation(request, user):
    hid = int((await read_json(request)).get("hospital_id") or 0)
    if not db.one("SELECT 1 FROM users WHERE id=? AND role='hospital'", (hid,)):
        raise ApiError(404, "Hospital not found.")
    ex = db.one("SELECT * FROM doctor_hospital_affiliations WHERE doctor_id=? AND hospital_id=?", (user["id"], hid))
    if ex and ex["status"] in ("approved", "requested"):
        raise ApiError(409, "Already affiliated or pending.")
    if ex:
        db.run("UPDATE doctor_hospital_affiliations SET status='requested',updated_at=? WHERE id=?", (db.now(), ex["id"]))
    else:
        db.run("INSERT INTO doctor_hospital_affiliations(doctor_id,hospital_id,status,created_at,updated_at) VALUES(?,?,'requested',?,?)",
               (user["id"], hid, db.now(), db.now()))
    name = db.one("SELECT full_name FROM doctor_profiles WHERE user_id=?", (user["id"],))["full_name"]
    events.notify(hid, "affiliation_request", "Affiliation request", f"{name} asked to join your institution.")
    return {"ok": True}


@route("/api/doctor/affiliations/{aid:int}/respond", ("POST",), roles=("doctor",))
async def respond_invite(request, user):
    a = db.one("SELECT * FROM doctor_hospital_affiliations WHERE id=? AND doctor_id=? AND status='invited'", (request.path_params["aid"], user["id"]))
    if not a:
        raise ApiError(404, "Invitation not found.")
    accept = bool((await read_json(request)).get("accept"))
    db.run("UPDATE doctor_hospital_affiliations SET status=?,updated_at=? WHERE id=?", ("approved" if accept else "removed", db.now(), a["id"]))
    return {"ok": True}
