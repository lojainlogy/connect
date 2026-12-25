"""Safe notification feed for the Connect X Pico W displays."""

import hmac
import os

from . import db
from .web import route, ApiError


DOCTOR_TYPES = (
    "case_received",
    "files_added",
    "message",
)

PATIENT_TYPES = (
    "case_uploaded",
    "case_assigned",
    "ai_completed",
    "ai_failed",
    "review_started",
    "info_requested",
    "case_referred",
    "report_published",
    "case_completed",
    "hospital_case_uploaded",
    "message",
)

SAFE_LABELS = {
    "case_received": "New case received",
    "files_added": "New files added",
    "message": "New message",
    "case_uploaded": "Case uploaded",
    "case_assigned": "Doctor assigned",
    "ai_completed": "AI analysis completed",
    "ai_failed": "AI analysis needs attention",
    "review_started": "Review started",
    "info_requested": "More information requested",
    "case_referred": "Case referred",
    "report_published": "Report published",
    "case_completed": "Case completed",
    "hospital_case_uploaded": "Hospital case uploaded",
}


def _get_account(email, expected_role):
    account = db.one(
        """
        SELECT id
        FROM users
        WHERE email = ? AND role = ? AND is_active = 1
        """,
        (email, expected_role),
    )

    if not account:
        raise ApiError(503, "A configured device account is unavailable.")

    return account["id"]


def _get_cursor(request, name):
    value = request.query_params.get(name)

    if value is None:
        return None

    try:
        cursor = int(value)
        if cursor < 0:
            raise ValueError
        return cursor
    except ValueError:
        raise ApiError(400, "Invalid notification cursor.")


def _read_notifications(user_id, allowed_types, after_id, limit):
    # First connection: establish a baseline without replaying old alerts.
    if after_id is None:
        latest = db.one(
            "SELECT COALESCE(MAX(id), 0) AS latest_id "
            "FROM notifications WHERE user_id = ?",
            (user_id,),
        )
        return {
            "notifications": [],
            "latest_id": int(latest["latest_id"]),
        }

    placeholders = ",".join("?" for _ in allowed_types)

    rows = db.all(
        f"""
        SELECT n.id, n.type, c.case_code
        FROM notifications AS n
        LEFT JOIN cases AS c ON c.id = n.case_id
        WHERE n.user_id = ?
          AND n.id > ?
          AND n.type IN ({placeholders})
        ORDER BY n.id ASC
        LIMIT ?
        """,
        (user_id, after_id, *allowed_types, limit),
    )

    notifications = [
        {
            "id": int(row["id"]),
            "type": row["type"],
            "label": SAFE_LABELS.get(row["type"], "New update"),
            "case_code": row["case_code"],
        }
        for row in rows
    ]

    latest_id = (
        int(rows[-1]["id"])
        if rows
        else after_id
    )

    return {
        "notifications": notifications,
        "latest_id": latest_id,
    }


@route(
    "/api/device/notifications",
    methods=("GET",),
    public=True,
)
def device_notifications(request, user):
    expected_key = os.environ.get("DEVICE_KEY", "")
    supplied_key = request.headers.get("x-device-key", "")

    if (
        not expected_key
        or not supplied_key
        or not hmac.compare_digest(supplied_key, expected_key)
    ):
        raise ApiError(401, "Device authentication failed.")

    doctor_email = os.environ.get(
        "DEVICE_DOCTOR_EMAIL",
        "dr.radiology@demo.local",
    )
    patient_email = os.environ.get(
        "DEVICE_PATIENT_EMAIL",
        "patient@demo.local",
    )

    try:
        limit = int(os.environ.get("DEVICE_POLL_LIMIT", "5"))
    except ValueError:
        raise ApiError(503, "Invalid device configuration.")

    limit = max(1, min(limit, 10))

    doctor_id = _get_account(doctor_email, "doctor")
    patient_id = _get_account(patient_email, "patient")

    doctor_after = _get_cursor(request, "doctor_after")
    patient_after = _get_cursor(request, "patient_after")

    return {
        "doctor": _read_notifications(
            doctor_id,
            DOCTOR_TYPES,
            doctor_after,
            limit,
        ),
        "patient": _read_notifications(
            patient_id,
            PATIENT_TYPES,
            patient_after,
            limit,
        ),
    }