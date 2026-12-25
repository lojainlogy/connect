"""Case workflow: allowed status transitions, timeline events, and object-level access control."""
import secrets

from . import db
from .web import ApiError

STATUS_LABELS = {
    "draft": "Draft", "uploaded": "Uploaded", "processing": "Processing", "ai_completed": "AI Analysis Completed",
    "awaiting_doctor": "Awaiting Doctor", "under_review": "Under Review",
    "info_requested": "Additional Information Requested", "report_ready": "Report Ready",
    "completed": "Completed", "processing_failed": "Processing Failed",
}

TRANSITIONS = {
    "draft": {"uploaded"},
    "uploaded": {"processing", "awaiting_doctor"},
    "processing": {"ai_completed", "awaiting_doctor", "processing_failed"},
    "ai_completed": {"awaiting_doctor", "under_review", "processing"},
    "awaiting_doctor": {"under_review", "processing"},
    "processing_failed": {"processing", "awaiting_doctor", "under_review"},
    "under_review": {"info_requested", "report_ready", "awaiting_doctor"},
    "info_requested": {"under_review"},
    "report_ready": {"completed", "under_review"},
    "completed": set(),
}

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_code(prefix: str, table: str, col: str) -> str:
    while True:
        code = f"{prefix}-" + "".join(secrets.choice(_ALPHABET) for _ in range(6))
        if not db.one(f"SELECT 1 FROM {table} WHERE {col}=?", (code,)):
            return code


def add_event(case_id, actor_id, event, detail=None, status_to=None):
    db.run("INSERT INTO case_events(case_id,actor_id,event,detail,status_to,created_at) VALUES(?,?,?,?,?,?)",
           (case_id, actor_id, event, detail, status_to, db.now()))


def set_status(case_id, new, actor_id=None, detail=None):
    c = db.one("SELECT status FROM cases WHERE id=?", (case_id,))
    if not c:
        raise ApiError(404, "Case not found.")
    if new not in TRANSITIONS.get(c["status"], set()):
        raise ApiError(409, f"Cannot move case from '{STATUS_LABELS[c['status']]}' to '{STATUS_LABELS[new]}'.")
    db.run("UPDATE cases SET status=?, updated_at=? WHERE id=?", (new, db.now(), case_id))
    add_event(case_id, actor_id, "status_changed", detail or STATUS_LABELS[new], new)


# ---------- Access control: every case/file/report read goes through here ----------
def get_case(user, case_id, *, write=False):
    """Return the case row if `user` may access it, else 404 (never reveals that a case exists)."""
    try:
        cid = int(case_id)
    except (TypeError, ValueError):
        raise ApiError(404, "Case not found.")
    c = db.one("SELECT * FROM cases WHERE id=?", (cid,))
    if not c:
        raise ApiError(404, "Case not found.")
    role = user["role"]
    if role == "patient":
        if c["patient_id"] != user["id"]:
            raise ApiError(404, "Case not found.")
    elif role == "doctor":
        if c["status"] == "draft" or not db.one(
                "SELECT 1 FROM case_assignments WHERE case_id=? AND doctor_id=? AND status='active'", (cid, user["id"])):
            raise ApiError(404, "Case not found.")
    else:  # hospital: summary only, needs affiliation + patient consent; never files/history
        if write or not c["institutional_consent"] or not db.one(
                """SELECT 1 FROM case_assignments a JOIN doctor_hospital_affiliations f ON f.doctor_id=a.doctor_id
                   WHERE a.case_id=? AND a.status='active' AND f.hospital_id=? AND f.status='approved'""", (cid, user["id"])):
            raise ApiError(404, "Case not found.")
    return c


def active_assignment(case_id):
    return db.one("""SELECT a.*, d.full_name doctor_name, d.specialty doctor_specialty FROM case_assignments a
                     JOIN doctor_profiles d ON d.user_id=a.doctor_id WHERE a.case_id=? AND a.status='active'""", (case_id,))


def assign_doctor(case, doctor_id, assigned_by):
    d = db.one("SELECT u.id,p.full_name,p.availability FROM users u JOIN doctor_profiles p ON p.user_id=u.id WHERE u.id=? AND u.is_active=1",
               (doctor_id,))
    if not d:
        raise ApiError(404, "Doctor not found.")
    if d["availability"] == "unavailable":
        raise ApiError(409, "This doctor is currently not accepting cases.")
    db.run("UPDATE case_assignments SET status='referred' WHERE case_id=? AND status='active'", (case["id"],))
    db.run("INSERT INTO case_assignments(case_id,doctor_id,assigned_by,status,created_at) VALUES(?,?,?,'active',?)",
           (case["id"], doctor_id, assigned_by, db.now()))
    add_event(case["id"], assigned_by, "assigned", f"Assigned to {d['full_name']}")
    return d
