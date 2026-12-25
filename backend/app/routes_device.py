"""Read-only feed for the Raspberry Pi Pico W screen. Sends no names, titles or images."""
import hmac
import os

from . import db
from .routes_cases import _ai_summary
from .web import ApiError, route

SCREEN_WORDS = {"Priority Review": "PRIORITY", "Routine Review": "ROUTINE", "Insufficient Information": "CHECK"}


@route("/api/device", public=True)
def device_feed(request, user):
    key = os.environ.get("DEVICE_KEY", "")
    sent = request.headers.get("x-device-key", "")
    if not key or not hmac.compare_digest(sent.encode(), key.encode()):
        raise ApiError(401, "Wrong device key.")

    email = os.environ.get("DEVICE_DOCTOR_EMAIL", "dr.radiology@demo.local")
    row = db.one("""SELECT a.id, a.case_id, a.priority flagged, a.created_at, c.ai_consent
                    FROM case_assignments a JOIN cases c ON c.id=a.case_id JOIN users u ON u.id=a.doctor_id
                    WHERE u.email=? AND a.status='active' AND c.status!='draft'
                    ORDER BY a.id DESC LIMIT 1""", (email,))
    if not row:
        return {"id": "", "priority": "NONE"}

    ai = _ai_summary(row["case_id"])
    if row["flagged"]:                                    # the doctor marked it by hand
        priority = "PRIORITY"
    elif ai["urgency"]:
        priority = SCREEN_WORDS.get(ai["urgency"], "CHECK")
    elif ai["status"] in ("completed", "failed") or not row["ai_consent"]:
        priority = "NO AI"
    else:
        priority = "PENDING"
    # Time first, so a newer case always compares as bigger, even if the database was reset.
    return {"id": f"{row['created_at']}#{row['id']:08d}", "priority": priority}
