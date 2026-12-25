"""SQLite persistence (stdlib sqlite3). Schema mirrors the planned PostgreSQL design."""
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from common.settings import DB_PATH

from . import cloud

_local = threading.local()

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN('patient','doctor','hospital')), is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS patient_profiles(
  user_id INTEGER PRIMARY KEY REFERENCES users(id), patient_code TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
  dob TEXT, sex TEXT, phone TEXT, consent_version TEXT, consented_at TEXT);
CREATE TABLE IF NOT EXISTS doctor_profiles(
  user_id INTEGER PRIMARY KEY REFERENCES users(id), full_name TEXT NOT NULL, specialty TEXT NOT NULL,
  qualifications TEXT, bio TEXT, phone TEXT, availability TEXT NOT NULL DEFAULT 'available',
  verified INTEGER NOT NULL DEFAULT 0, has_photo INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS hospital_profiles(
  user_id INTEGER PRIMARY KEY REFERENCES users(id), name TEXT NOT NULL, city TEXT, address TEXT, phone TEXT,
  description TEXT, has_photo INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS hospital_departments(
  id INTEGER PRIMARY KEY, hospital_id INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL, specialty TEXT,
  UNIQUE(hospital_id,name));
CREATE TABLE IF NOT EXISTS doctor_hospital_affiliations(
  id INTEGER PRIMARY KEY, doctor_id INTEGER NOT NULL REFERENCES users(id), hospital_id INTEGER NOT NULL REFERENCES users(id),
  department_id INTEGER REFERENCES hospital_departments(id),
  status TEXT NOT NULL CHECK(status IN('requested','invited','approved','removed')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(doctor_id,hospital_id));
CREATE TABLE IF NOT EXISTS cases(
  id INTEGER PRIMARY KEY, case_code TEXT NOT NULL UNIQUE, patient_id INTEGER NOT NULL REFERENCES users(id),
  title TEXT NOT NULL, specialty TEXT, modality TEXT, imaging_date TEXT, symptoms TEXT, history TEXT, notes TEXT,
  preferred_doctor_id INTEGER REFERENCES users(id), status TEXT NOT NULL,
  ai_consent INTEGER NOT NULL DEFAULT 0, institutional_consent INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, submitted_at TEXT);
CREATE INDEX IF NOT EXISTS idx_cases_patient ON cases(patient_id);
CREATE TABLE IF NOT EXISTS patient_history_entries(
  id INTEGER PRIMARY KEY,
  patient_id INTEGER NOT NULL REFERENCES users(id),
  entry_type TEXT NOT NULL,
  description TEXT NOT NULL,
  recorded_date TEXT,
  source_type TEXT NOT NULL DEFAULT 'patient_reported'
    CHECK(source_type IN('patient_reported','physician_confirmed','imported_document')),
  verification_status TEXT NOT NULL DEFAULT 'unverified'
    CHECK(verification_status IN('unverified','verified','disputed')),
  verified_by INTEGER REFERENCES users(id),
  verified_at TEXT,
  source_case_id INTEGER REFERENCES cases(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_patient
ON patient_history_entries(patient_id, recorded_date);
CREATE TABLE IF NOT EXISTS case_assignments(
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), doctor_id INTEGER NOT NULL REFERENCES users(id),
  assigned_by INTEGER REFERENCES users(id), status TEXT NOT NULL DEFAULT 'active' CHECK(status IN('active','referred')),
  priority INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_assign_doctor ON case_assignments(doctor_id,status);
CREATE TABLE IF NOT EXISTS case_events(
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), actor_id INTEGER REFERENCES users(id),
  event TEXT NOT NULL, detail TEXT, status_to TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hospital_uploaded_cases(
  case_id INTEGER PRIMARY KEY REFERENCES cases(id), hospital_id INTEGER NOT NULL REFERENCES users(id),
  sent_to_patient INTEGER NOT NULL DEFAULT 1, sent_to_doctor INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_hospital_uploads ON hospital_uploaded_cases(hospital_id,created_at);
CREATE TABLE IF NOT EXISTS medical_files(
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), original_name TEXT NOT NULL, stored_key TEXT NOT NULL UNIQUE,
  mime TEXT, kind TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, validation_status TEXT NOT NULL, validation_note TEXT,
  uploaded_by INTEGER REFERENCES users(id), uploaded_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ai_model_versions(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, task TEXT NOT NULL, version TEXT NOT NULL, trained_on TEXT, limitations TEXT,
  active INTEGER NOT NULL DEFAULT 0, UNIQUE(name,version));
CREATE TABLE IF NOT EXISTS ai_analysis_results(
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), model_version_id INTEGER REFERENCES ai_model_versions(id),
  processing_status TEXT NOT NULL, result_json TEXT, errors_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS doctor_assessments(
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), doctor_id INTEGER NOT NULL REFERENCES users(id),
  findings TEXT, assessment TEXT, recommendations TEXT, additional_requests TEXT, followup TEXT, report_text TEXT,
  ai_review TEXT NOT NULL DEFAULT 'not_reviewed' CHECK(ai_review IN('not_reviewed','confirmed','rejected','modified')),
  ai_review_note TEXT, status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN('draft','final')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(case_id,doctor_id));
CREATE TABLE IF NOT EXISTS medical_reports(
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL UNIQUE REFERENCES cases(id), doctor_id INTEGER NOT NULL REFERENCES users(id),
  assessment_id INTEGER REFERENCES doctor_assessments(id), body_json TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN('draft','published')), published_at TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), sender_id INTEGER NOT NULL REFERENCES users(id),
  kind TEXT NOT NULL DEFAULT 'message', body TEXT NOT NULL, created_at TEXT NOT NULL, read_at TEXT);
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), type TEXT NOT NULL, case_id INTEGER REFERENCES cases(id),
  title TEXT NOT NULL, body TEXT, created_at TEXT NOT NULL, read_at TEXT);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id,read_at);
CREATE TABLE IF NOT EXISTS audit_logs(
  id INTEGER PRIMARY KEY, actor_id INTEGER, action TEXT NOT NULL, entity TEXT, entity_id TEXT, ip TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS password_reset_tokens(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), token_hash TEXT NOT NULL UNIQUE,
  expires_at TEXT NOT NULL, used_at TEXT);
CREATE TABLE IF NOT EXISTS contact_messages(
  id INTEGER PRIMARY KEY, name TEXT, email TEXT, message TEXT, created_at TEXT NOT NULL);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def conn() -> sqlite3.Connection:
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA journal_mode=WAL")
        if cloud.enabled():
            c.set_authorizer(cloud.authorizer)   # lets the cloud layer see which tables change
        _local.c = c
    return c


def init():
    if cloud.enabled():
        cloud._set_tables(SCHEMA)
        if os.environ.get("MEDIMAGING_HYDRATED") != "1":       # run.py restores once, then child processes reuse the file
            old = getattr(_local, "c", None)
            if old is not None:
                old.close()
                _local.c = None
            cloud.hydrate(SCHEMA)
            os.environ["MEDIMAGING_HYDRATED"] = "1"
    c = conn()
    c.executescript(SCHEMA)
    c.commit()
    cloud.start()


def flush_now():
    if cloud.enabled():
        cloud.flush()


def shutdown():
    cloud.shutdown()


def all(sql, args=()):
    return [dict(r) for r in conn().execute(sql, args).fetchall()]


def one(sql, args=()):
    r = conn().execute(sql, args).fetchone()
    return dict(r) if r else None


def run(sql, args=()):
    c = conn()
    cur = c.execute(sql, args)
    c.commit()
    return cur.lastrowid


@contextmanager
def tx():
    c = conn()
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
