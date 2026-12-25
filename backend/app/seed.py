"""Demo accounts only (no fake cases, no fake AI results). Run automatically on an empty database by run.py."""
from . import db
from .security import hash_password

DEMO_PASSWORD = "Demo#12345"

DOCTORS = [
    ("dr.radiology@demo.local", "Dr. Demo Radiologist", "Radiology", "MD, Radiology (demo account)", "Demo profile for testing the imaging review workflow."),
    ("dr.chest@demo.local", "Dr. Demo Pulmonologist", "Pulmonology", "MD, Pulmonary Medicine (demo account)", "Demo profile for testing referrals and messaging."),
    ("dr.neuro@demo.local", "Dr. Demo Neurologist", "Neurology", "MD, Neurology (demo account)", "Demo profile. Marked limited availability."),
]


def seed():
    if db.one("SELECT 1 FROM users LIMIT 1"):
        return False
    pw = hash_password(DEMO_PASSWORD)
    now = db.now()
    hid = db.run("INSERT INTO users(email,password_hash,role,created_at) VALUES(?,?,?,?)", ("hospital@demo.local", pw, "hospital", now))
    db.run("INSERT INTO hospital_profiles(user_id,name,city,address,phone,description) VALUES(?,?,?,?,?,?)",
           (hid, "Demo University Hospital", "Assiut", "Demo address", "+20 000 000 0000", "Demo institution for testing. Not a real hospital."))
    dep = {}
    for n, s in (("Radiology", "Radiology"), ("Pulmonology", "Pulmonology"), ("Neurology", "Neurology")):
        dep[n] = db.run("INSERT INTO hospital_departments(hospital_id,name,specialty) VALUES(?,?,?)", (hid, n, s))
    for i, (email, name, spec, qual, bio) in enumerate(DOCTORS):
        uid = db.run("INSERT INTO users(email,password_hash,role,created_at) VALUES(?,?,?,?)", (email, pw, "doctor", now))
        db.run("INSERT INTO doctor_profiles(user_id,full_name,specialty,qualifications,bio,availability,verified) VALUES(?,?,?,?,?,?,1)",
               (uid, name, spec, qual, bio, "limited" if i == 2 else "available"))
        db.run("INSERT INTO doctor_hospital_affiliations(doctor_id,hospital_id,department_id,status,created_at,updated_at) VALUES(?,?,?,'approved',?,?)",
               (uid, hid, dep[spec], now, now))
    pid = db.run("INSERT INTO users(email,password_hash,role,created_at) VALUES(?,?,?,?)", ("patient@demo.local", pw, "patient", now))
    db.run("INSERT INTO patient_profiles(user_id,patient_code,full_name,consent_version,consented_at) VALUES(?,?,?,?,?)",
           (pid, "PT-DEMO01", "Demo Patient", "2026-11-prototype-v1", now))
    return True
