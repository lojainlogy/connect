"""Patient medical history with ownership checks and clinician review."""
from datetime import date

from . import db, workflow
from .web import ApiError, audit, clean, read_json, route


ENTRY_TYPES = {"condition", "surgery", "medication", "allergy", "other"}
REVIEW_STATUSES = {"verified", "disputed"}


def _history_row(row):
    return dict(row)


def _valid_entry(data):
    entry_type = clean(data.get("entry_type"), 40)
    description = clean(data.get("description"), 2000)
    recorded_date = clean(data.get("recorded_date"), 10) or None

    if entry_type not in ENTRY_TYPES:
        raise ApiError(400, "Invalid medical history entry type.")
    if not description:
        raise ApiError(400, "Description is required.")

    if recorded_date:
        try:
            date.fromisoformat(recorded_date)
        except ValueError:
            raise ApiError(400, "Date must use YYYY-MM-DD format.")

    return entry_type, description, recorded_date


@route("/api/patient/medical-history", roles=("patient",))
def patient_history(request, user):
    rows = db.all(
        """SELECT id, entry_type, description, recorded_date, source_type,
                  verification_status, verified_by, verified_at,
                  created_at, updated_at
           FROM patient_history_entries
           WHERE patient_id=?
           ORDER BY recorded_date DESC, id DESC""",
        (user["id"],),
    )
    return {"history": [_history_row(row) for row in rows]}


@route("/api/patient/medical-history", ("POST",), roles=("patient",))
async def add_patient_history(request, user):
    data = await read_json(request)
    entry_type, description, recorded_date = _valid_entry(data)
    now = db.now()

    history_id = db.run(
        """INSERT INTO patient_history_entries
           (patient_id, entry_type, description, recorded_date,
            source_type, verification_status, created_at, updated_at)
           VALUES (?, ?, ?, ?, 'patient_reported', 'unverified', ?, ?)""",
        (user["id"], entry_type, description, recorded_date, now, now),
    )

    audit(request, user, "medical_history_created", "patient_history_entry", history_id)
    return {"ok": True, "id": history_id}


@route("/api/patient/medical-history/{hid:int}", ("PUT",), roles=("patient",))
async def update_patient_history(request, user):
    history_id = request.path_params["hid"]
    existing = db.one(
        "SELECT id FROM patient_history_entries WHERE id=? AND patient_id=?",
        (history_id, user["id"]),
    )
    if not existing:
        raise ApiError(404, "Medical history entry not found.")

    data = await read_json(request)
    entry_type, description, recorded_date = _valid_entry(data)

    db.run(
        """UPDATE patient_history_entries
           SET entry_type=?, description=?, recorded_date=?,
               source_type='patient_reported',
               verification_status='unverified',
               verified_by=NULL, verified_at=NULL, updated_at=?
           WHERE id=? AND patient_id=?""",
        (entry_type, description, recorded_date, db.now(), history_id, user["id"]),
    )

    audit(request, user, "medical_history_updated", "patient_history_entry", history_id)
    return {"ok": True}


@route("/api/doctor/cases/{cid:int}/history", roles=("doctor",))
def doctor_patient_history(request, user):
    case = workflow.get_case(user, request.path_params["cid"])

    rows = db.all(
        """SELECT id, entry_type, description, recorded_date, source_type,
                  verification_status, verified_by, verified_at,
                  created_at, updated_at
           FROM patient_history_entries
           WHERE patient_id=?
           ORDER BY recorded_date DESC, id DESC""",
        (case["patient_id"],),
    )
    return {"history": [_history_row(row) for row in rows]}


@route(
    "/api/doctor/cases/{cid:int}/history/{hid:int}/review",
    ("POST",),
    roles=("doctor",),
)
async def review_patient_history(request, user):
    case = workflow.get_case(user, request.path_params["cid"])
    history_id = request.path_params["hid"]

    entry = db.one(
        "SELECT id FROM patient_history_entries WHERE id=? AND patient_id=?",
        (history_id, case["patient_id"]),
    )
    if not entry:
        raise ApiError(404, "Medical history entry not found.")

    action = clean((await read_json(request)).get("action"), 20)
    if action not in REVIEW_STATUSES:
        raise ApiError(400, "Action must be verified or disputed.")

    db.run(
        """UPDATE patient_history_entries
           SET verification_status=?, verified_by=?, verified_at=?, updated_at=?
           WHERE id=? AND patient_id=?""",
        (action, user["id"], db.now(), db.now(), history_id, case["patient_id"]),
    )

    audit(request, user, "medical_history_reviewed", "patient_history_entry", history_id)
    return {"ok": True, "verification_status": action}
