"""Auth, profile, public directories, notifications."""
import io
import re
import secrets
from datetime import datetime, timedelta, timezone

from PIL import Image
from starlette.responses import FileResponse, JSONResponse, Response

from common.settings import AVATAR_DIR, CONSENT_VERSION, HTTPS_ONLY, OUTBOX_DIR

from . import db
from .security import (hash_password, hash_token, limiter, make_token, password_problem, verify_password)
from .web import ApiError, audit, client_ip, clean, page_args, read_json, route

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
SPECIALTIES = ["Radiology", "Cardiology", "Pulmonology", "Neurology", "Orthopedics", "Oncology", "Gastroenterology",
               "Pediatrics", "General Medicine", "Other"]


def _limit(request, key, n=10):
    if not limiter.allow(f"{key}:{client_ip(request)}", n):
        raise ApiError(429, "Too many attempts. Please wait a minute and try again.")


def profile_of(u):
    if u["role"] == "patient":
        p = db.one("SELECT * FROM patient_profiles WHERE user_id=?", (u["id"],))
    elif u["role"] == "doctor":
        p = db.one("SELECT * FROM doctor_profiles WHERE user_id=?", (u["id"],))
    else:
        p = db.one("SELECT * FROM hospital_profiles WHERE user_id=?", (u["id"],))
    return p or {}


def me_payload(u):
    unread = db.one("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND read_at IS NULL", (u["id"],))["n"]
    return {"id": u["id"], "email": u["email"], "role": u["role"], "profile": profile_of(u), "unread_notifications": unread}


def _session(user):
    resp = JSONResponse(me_payload(user))
    resp.set_cookie("session", make_token(user["id"], user["role"]), httponly=True, samesite="lax",
                    secure=HTTPS_ONLY, max_age=8 * 3600, path="/")
    return resp


@route("/api/auth/register", ("POST",), public=True)
async def register(request, _):
    _limit(request, "register", 8)
    b = await read_json(request)
    role = b.get("role")
    email = (clean(b.get("email"), 254) or "").lower()
    pw = b.get("password") or ""
    if role != "patient":
        raise ApiError(403, "Professional accounts must be created by an administrator.")
    if not EMAIL_RE.match(email):
        raise ApiError(400, "Enter a valid email address.")
    if problem := password_problem(pw):
        raise ApiError(400, problem)
    if db.one("SELECT 1 FROM users WHERE email=?", (email,)):
        raise ApiError(409, "An account with this email already exists.")
    name = clean(b.get("full_name") if role != "hospital" else b.get("name"), 120)
    if not name:
        raise ApiError(400, "Name is required.")
    if role == "patient" and not b.get("consent"):
        raise ApiError(400, "You must accept the privacy notice and consent to continue.")
    if role == "doctor" and not clean(b.get("specialty"), 80):
        raise ApiError(400, "Specialty is required for doctors.")
    uid = db.run("INSERT INTO users(email,password_hash,role,created_at) VALUES(?,?,?,?)", (email, hash_password(pw), role, db.now()))
    if role == "patient":
        from .workflow import new_code
        db.run("INSERT INTO patient_profiles(user_id,patient_code,full_name,dob,sex,phone,consent_version,consented_at) VALUES(?,?,?,?,?,?,?,?)",
               (uid, new_code("PT", "patient_profiles", "patient_code"), name, clean(b.get("dob"), 20), clean(b.get("sex"), 20),
                clean(b.get("phone"), 40), CONSENT_VERSION, db.now()))
    elif role == "doctor":
        db.run("INSERT INTO doctor_profiles(user_id,full_name,specialty,qualifications,bio,phone) VALUES(?,?,?,?,?,?)",
               (uid, name, clean(b.get("specialty"), 80), clean(b.get("qualifications"), 300), clean(b.get("bio"), 1000), clean(b.get("phone"), 40)))
        hid = b.get("hospital_id")
        if hid and db.one("SELECT 1 FROM users WHERE id=? AND role='hospital'", (hid,)):
            db.run("INSERT INTO doctor_hospital_affiliations(doctor_id,hospital_id,status,created_at,updated_at) VALUES(?,?,'requested',?,?)",
                   (uid, hid, db.now(), db.now()))
    else:
        db.run("INSERT INTO hospital_profiles(user_id,name,city,address,phone,description) VALUES(?,?,?,?,?,?)",
               (uid, name, clean(b.get("city"), 80), clean(b.get("address"), 300), clean(b.get("phone"), 40), clean(b.get("description"), 1000)))
    user = db.one("SELECT id,email,role,is_active FROM users WHERE id=?", (uid,))
    audit(request, user, "register", "user", uid)
    return _session(user)


@route("/api/auth/login", ("POST",), public=True)
async def login(request, _):
    _limit(request, "login", 10)
    b = await read_json(request)
    email = (clean(b.get("email"), 254) or "").lower()
    u = db.one("SELECT * FROM users WHERE email=?", (email,))
    ok = bool(u) and u["is_active"] and verify_password(b.get("password") or "", u["password_hash"])
    if not ok:
        audit(request, None, "login_failed", "user", email)
        raise ApiError(401, "Incorrect email or password.")
    audit(request, u, "login", "user", u["id"])
    return _session(u)


@route("/api/auth/logout", ("POST",), public=True)
def logout(request, _):
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("session", path="/")
    return resp


@route("/api/auth/me")
def me(request, user):
    return me_payload(user)


@route("/api/auth/forgot-password", ("POST",), public=True)
async def forgot(request, _):
    _limit(request, "forgot", 5)
    b = await read_json(request)
    email = (clean(b.get("email"), 254) or "").lower()
    u = db.one("SELECT id FROM users WHERE email=? AND is_active=1", (email,))
    if u:
        token = secrets.token_urlsafe(32)
        db.run("INSERT INTO password_reset_tokens(user_id,token_hash,expires_at) VALUES(?,?,?)",
               (u["id"], hash_token(token), (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds")))
        # No mail server in this prototype: the "email" is written to the outbox folder.
        (OUTBOX_DIR / f"reset-{u['id']}-{int(datetime.now().timestamp())}.txt").write_text(
            f"To: {email}\nSubject: Password reset\n\nOpen /#/reset?token={token}\nThis link expires in 1 hour.\n")
    return {"ok": True, "message": "If the account exists, a reset link has been sent."}


@route("/api/auth/reset-password", ("POST",), public=True)
async def reset(request, _):
    _limit(request, "reset", 8)
    b = await read_json(request)
    pw = b.get("password") or ""
    if problem := password_problem(pw):
        raise ApiError(400, problem)
    t = db.one("SELECT * FROM password_reset_tokens WHERE token_hash=?", (hash_token(str(b.get("token") or "")),))
    if not t or t["used_at"] or t["expires_at"] < datetime.now(timezone.utc).isoformat(timespec="seconds"):
        raise ApiError(400, "This reset link is invalid or has expired.")
    db.run("UPDATE users SET password_hash=? WHERE id=?", (hash_password(pw), t["user_id"]))
    db.run("UPDATE password_reset_tokens SET used_at=? WHERE id=?", (db.now(), t["id"]))
    return {"ok": True}


@route("/api/auth/change-password", ("POST",))
async def change_password(request, user):
    b = await read_json(request)
    row = db.one("SELECT password_hash FROM users WHERE id=?", (user["id"],))
    if not verify_password(b.get("current_password") or "", row["password_hash"]):
        raise ApiError(400, "Current password is incorrect.")
    if problem := password_problem(b.get("new_password") or ""):
        raise ApiError(400, problem)
    db.run("UPDATE users SET password_hash=? WHERE id=?", (hash_password(b["new_password"]), user["id"]))
    audit(request, user, "password_changed", "user", user["id"])
    return {"ok": True}


@route("/api/me", ("PUT",))
async def update_me(request, user):
    b = await read_json(request)
    if user["role"] == "patient":
        db.run("UPDATE patient_profiles SET full_name=COALESCE(?,full_name),dob=?,sex=?,phone=? WHERE user_id=?",
               (clean(b.get("full_name"), 120), clean(b.get("dob"), 20), clean(b.get("sex"), 20), clean(b.get("phone"), 40), user["id"]))
    elif user["role"] == "doctor":
        av = b.get("availability")
        if av not in ("available", "limited", "unavailable"):
            av = db.one("SELECT availability a FROM doctor_profiles WHERE user_id=?", (user["id"],))["a"]
        db.run("UPDATE doctor_profiles SET full_name=COALESCE(?,full_name),specialty=COALESCE(?,specialty),qualifications=?,bio=?,phone=?,availability=? WHERE user_id=?",
               (clean(b.get("full_name"), 120), clean(b.get("specialty"), 80), clean(b.get("qualifications"), 300),
                clean(b.get("bio"), 1000), clean(b.get("phone"), 40), av, user["id"]))
    else:
        db.run("UPDATE hospital_profiles SET name=COALESCE(?,name),city=?,address=?,phone=?,description=? WHERE user_id=?",
               (clean(b.get("name"), 120), clean(b.get("city"), 80), clean(b.get("address"), 300), clean(b.get("phone"), 40),
                clean(b.get("description"), 1000), user["id"]))
    return me_payload(user)


@route("/api/me/photo", ("PUT",), roles=("doctor", "hospital"))
async def upload_photo(request, user):
    form = await request.form()
    f = form.get("photo")
    if not hasattr(f, "read"):
        raise ApiError(400, "Choose an image file.")
    data = await f.read()
    if len(data) > 3 * 1024 * 1024:
        raise ApiError(400, "Photo must be under 3 MB.")
    try:
        im = Image.open(io.BytesIO(data))
        im = im.convert("RGB")
        im.thumbnail((320, 320))
        im.save(AVATAR_DIR / f"{user['id']}.jpg", "JPEG", quality=85)  # re-encoded: strips metadata and any payload
    except Exception:
        raise ApiError(400, "Not a readable image.")
    table = "doctor_profiles" if user["role"] == "doctor" else "hospital_profiles"
    db.run(f"UPDATE {table} SET has_photo=1 WHERE user_id=?", (user["id"],))
    return {"ok": True}


# ---------------- public directories ----------------
@route("/api/public/avatar/{uid:int}", public=True)
def avatar(request, _):
    uid = request.path_params["uid"]
    p = AVATAR_DIR / f"{uid}.jpg"
    if not p.exists():
        raise ApiError(404, "No photo.")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=300"})


@route("/api/health", public=True)
def health(request, _):
    db.one("SELECT 1 x")
    return {"status": "ok"}


@route("/api/public/specialties", public=True)
def specialties(request, _):
    used = [r["specialty"] for r in db.all("SELECT DISTINCT specialty FROM doctor_profiles ORDER BY specialty")]
    return {"specialties": sorted(set(SPECIALTIES) | set(used)), "in_use": used}


@route("/api/public/doctors", public=True)
def public_doctors(request, _):
    qp = request.query_params
    where, args = ["u.is_active=1"], []
    if qp.get("q"):
        where.append("(p.full_name LIKE ? OR p.qualifications LIKE ?)")
        args += [f"%{qp['q'][:60]}%"] * 2
    if qp.get("specialty"):
        where.append("p.specialty=?"); args.append(qp["specialty"])
    if qp.get("availability") in ("available", "limited", "unavailable"):
        where.append("p.availability=?"); args.append(qp["availability"])
    if qp.get("hospital_id"):
        where.append("EXISTS(SELECT 1 FROM doctor_hospital_affiliations f WHERE f.doctor_id=u.id AND f.hospital_id=? AND f.status='approved')")
        args.append(qp["hospital_id"])
    rows = db.all(f"""SELECT u.id, p.full_name, p.specialty, p.qualifications, p.bio, p.availability, p.has_photo, p.verified
                      FROM users u JOIN doctor_profiles p ON p.user_id=u.id WHERE {' AND '.join(where)} ORDER BY p.full_name""", args)
    for r in rows:
        r["hospitals"] = db.all("""SELECT h.user_id id, h.name FROM doctor_hospital_affiliations f
                                   JOIN hospital_profiles h ON h.user_id=f.hospital_id WHERE f.doctor_id=? AND f.status='approved'""", (r["id"],))
    return {"doctors": rows}


@route("/api/public/hospitals", public=True)
def public_hospitals(request, _):
    rows = db.all("""SELECT u.id, h.name, h.city, h.address, h.description, h.has_photo,
                     (SELECT COUNT(*) FROM doctor_hospital_affiliations f WHERE f.hospital_id=u.id AND f.status='approved') doctors
                     FROM users u JOIN hospital_profiles h ON h.user_id=u.id WHERE u.is_active=1 ORDER BY h.name""")
    for r in rows:
        r["departments"] = [d["name"] for d in db.all("SELECT name FROM hospital_departments WHERE hospital_id=? ORDER BY name", (r["id"],))]
    return {"hospitals": rows}


@route("/api/public/contact", ("POST",), public=True)
async def contact(request, _):
    _limit(request, "contact", 5)
    b = await read_json(request)
    msg = clean(b.get("message"), 3000)
    if not msg:
        raise ApiError(400, "Please write a message.")
    db.run("INSERT INTO contact_messages(name,email,message,created_at) VALUES(?,?,?,?)",
           (clean(b.get("name"), 100), clean(b.get("email"), 254), msg, db.now()))
    return {"ok": True}


# ---------------- notifications ----------------
@route("/api/notifications")
def notifications(request, user):
    page, size = page_args(request, 20, 100)
    unread_only = request.query_params.get("unread") == "1"
    cond = "user_id=?" + (" AND read_at IS NULL" if unread_only else "")
    total = db.one(f"SELECT COUNT(*) n FROM notifications WHERE {cond}", (user["id"],))["n"]
    rows = db.all(f"SELECT * FROM notifications WHERE {cond} ORDER BY id DESC LIMIT ? OFFSET ?", (user["id"], size, (page - 1) * size))
    unread = db.one("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND read_at IS NULL", (user["id"],))["n"]
    return {"items": rows, "total": total, "unread": unread, "page": page, "page_size": size}


@route("/api/notifications/{nid:int}/read", ("PUT",))
def read_notification(request, user):
    db.run("UPDATE notifications SET read_at=COALESCE(read_at,?) WHERE id=? AND user_id=?", (db.now(), request.path_params["nid"], user["id"]))
    return {"ok": True}


@route("/api/notifications/read-all", ("POST",))
def read_all(request, user):
    db.run("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL", (db.now(), user["id"]))
    return {"ok": True}
