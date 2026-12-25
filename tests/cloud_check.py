"""Restart simulation: write data, sync to a fake Firestore, wipe the local disk, restore, compare."""
import os, shutil, sys, tempfile
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ["MEDIMAGING_DATA"] = tmp
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app import cloud, db, seed
from common.settings import DATA_DIR, DB_PATH, STORAGE_DIR

fake = cloud.FakeStore()
cloud.use_store(fake)
db.init(); assert seed.seed()
(STORAGE_DIR / "cases" / "C-1").mkdir(parents=True)
(STORAGE_DIR / "cases" / "C-1" / "scan.dcm").write_bytes(b"DICM-test")
db.run("INSERT INTO contact_messages(name,email,message,created_at) VALUES(?,?,?,?)", ("A", "a@x.y", "hello", db.now()))
db.flush_now()
before = {t: db.all(f"SELECT * FROM {t} ORDER BY 1") for t in cloud._tables}
assert len(fake.tables["users"]) == 5 and "storage/cases/C-1/scan.dcm" in fake.files

# change + delete propagate
db.run("UPDATE contact_messages SET message='edited' WHERE name='A'")
db.run("INSERT INTO contact_messages(name,email,message,created_at) VALUES('B','b@x.y','tmp',?)", (db.now(),))
db.run("DELETE FROM contact_messages WHERE name='B'")
db.flush_now()
assert [d["message"] for d in fake.tables["contact_messages"].values()] == ["edited"]
before = {t: db.all(f"SELECT * FROM {t} ORDER BY 1") for t in cloud._tables}

# simulate Render restart: lose the whole disk, keep only the fake cloud
db._local.c.close(); db._local.c = None
shutil.rmtree(tmp); os.makedirs(tmp)
for d in ("storage", "avatars", "outbox"): os.makedirs(os.path.join(tmp, d))
os.environ.pop("MEDIMAGING_HYDRATED", None)
db.init()
after = {t: db.all(f"SELECT * FROM {t} ORDER BY 1") for t in cloud._tables}
assert before == after, "restored data differs"
assert (STORAGE_DIR / "cases" / "C-1" / "scan.dcm").read_bytes() == b"DICM-test"
assert db.one("SELECT 1 FROM users WHERE email='patient@demo.local'")
print("CLOUD SYNC OK:", sum(len(v) for v in after.values()), "rows restored")
