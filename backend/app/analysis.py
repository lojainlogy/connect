"""Background AI processing: backend -> AI service over HTTP. Never fabricates results."""
import json
import threading
import urllib.error
import urllib.request

from common.settings import AI_TOKEN, AI_URL, STORAGE_DIR

from . import db, events, workflow

UNAVAILABLE_MSG = "AI analysis service is not connected or is unavailable."


def health():
    try:
        with urllib.request.urlopen(AI_URL + "/v1/health", timeout=3) as r:
            return {"connected": True, **json.loads(r.read())}
    except Exception:
        return {"connected": False, "status": "unavailable", "models": {"diagnosis": None, "urgency": None}}


def _call(payload):
    req = urllib.request.Request(AI_URL + "/v1/analyze", data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Internal-Token": AI_TOKEN})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())


def _set(rid, status, result=None, errors=None):
    db.run("UPDATE ai_analysis_results SET processing_status=?, result_json=COALESCE(?,result_json), errors_json=COALESCE(?,errors_json), updated_at=? WHERE id=?",
           (status, json.dumps(result) if result is not None else None, json.dumps(errors) if errors is not None else None, db.now(), rid))


def start(case_id: int, drive_case_status: bool, actor_id=None):
    rid = db.run("INSERT INTO ai_analysis_results(case_id,processing_status,created_at,updated_at) VALUES(?,?,?,?)",
                 (case_id, "uploaded", db.now(), db.now()))
    threading.Thread(target=_run, args=(case_id, rid, drive_case_status, actor_id), daemon=True).start()
    return rid


def _run(case_id, rid, drive, actor_id):
    case = db.one("SELECT * FROM cases WHERE id=?", (case_id,))
    try:
        if drive:
            workflow.set_status(case_id, "processing", actor_id, "AI pipeline started")
        _set(rid, "validating")
        files = db.all("SELECT * FROM medical_files WHERE case_id=? AND validation_status IN('valid','limited')", (case_id,))
        payload_files = []
        for f in files:
            p = STORAGE_DIR / "cases" / case["case_code"] / f["stored_key"]
            if not p.exists():
                raise RuntimeError(f"stored file missing: {f['original_name']}")
            payload_files.append({"id": f["id"], "name": f["original_name"], "kind": f["kind"], "path": str(p)})
        _set(rid, "running_analysis")
        result = _call({"case_id": case["case_code"], "files": payload_files,
                        "case_context": {"specialty": case["specialty"], "modality": case["modality"]}})
        _set(rid, "processing_results")
        any_model = result["diagnosis_analysis"]["available"] or result["urgency_classification"]["available"]
        _set(rid, "completed", result, result.get("processing_errors", []))
        events.notify(case["patient_id"], "ai_completed", "AI processing finished",
                      f"Case {case['case_code']}: automated processing finished." +
                      ("" if any_model else " No trained AI model is connected, so there are no AI findings."), case_id)
        events.emit("analysis.completed", case_code=case["case_code"])
        if drive:
            workflow.set_status(case_id, "ai_completed" if any_model else "awaiting_doctor", None,
                                "AI analysis completed" if any_model else "AI pipeline finished; no trained models connected")
    except Exception as exc:
        msg = UNAVAILABLE_MSG if isinstance(exc, (urllib.error.URLError, ConnectionError, TimeoutError)) else f"Processing failed: {exc}"
        _set(rid, "failed", None, [msg])
        events.notify(case["patient_id"], "ai_failed", "AI processing failed", f"Case {case['case_code']}: {msg}", case_id)
        if drive:
            try:
                workflow.set_status(case_id, "processing_failed", None, msg)
            except Exception:
                pass
