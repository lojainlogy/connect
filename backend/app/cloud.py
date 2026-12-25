"""Optional Firebase persistence (Firestore for records, Cloud Storage for files).

SQLite stays the query engine, so every JOIN/GROUP BY in the routes keeps working. This module:
  * on startup, rebuilds the local SQLite file from Firestore (and downloads stored files);
  * after every write, a background thread copies the changed rows to Firestore (and new files to Storage).
Enabled when firebase/serviceAccountKey.json exists, or FIREBASE_SERVICE_ACCOUNT (JSON text) / GOOGLE_APPLICATION_CREDENTIALS is set.
Single server instance only. Set FIREBASE_STORAGE_BUCKET to also keep uploaded files (needs the Blaze plan).
"""
import json
import logging
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from common.settings import DATA_DIR, DB_PATH

log = logging.getLogger("cloud")
ROOT = Path(__file__).resolve().parents[2]
KEY_FILE = Path(os.environ.get("FIREBASE_KEY_FILE", ROOT / "firebase" / "serviceAccountKey.json"))
PK = {"patient_profiles": "user_id", "doctor_profiles": "user_id", "hospital_profiles": "user_id",
      "hospital_uploaded_cases": "case_id"}                       # every other table uses "id"
SYNC_DIRS = ("storage", "avatars")                                 # folders under DATA_DIR mirrored to Storage
DEBOUNCE = 1.0

_store = None
_tables: list = []
_lock = threading.RLock()
_dirty: set = set()
_wake = threading.Event()
_last: dict = {}      # table -> {pk: json text} as last written to the cloud
_blobs: dict = {}     # relative path -> local fingerprint as last uploaded
_started = False


class FirestoreStore:
    def __init__(self):
        import firebase_admin
        from firebase_admin import credentials, firestore, storage
        raw = os.environ.get("FIREBASE_SERVICE_ACCOUNT")
        if raw:
            cred = credentials.Certificate(json.loads(raw))
        elif KEY_FILE.is_file():
            cred = credentials.Certificate(str(KEY_FILE))
        else:
            cred = credentials.ApplicationDefault()
        bucket = os.environ.get("FIREBASE_STORAGE_BUCKET")
        firebase_admin.initialize_app(cred, {"storageBucket": bucket} if bucket else {})
        self.fs = firestore.client()
        self.bucket = storage.bucket() if bucket else None

    def load(self, table):
        return {d.id: d.to_dict() for d in self.fs.collection(table).stream()}

    def write(self, table, upserts: dict, deletes: list):
        ops = [("set", k, v) for k, v in upserts.items()] + [("del", k, None) for k in deletes]
        for i in range(0, len(ops), 400):
            b = self.fs.batch()
            for op, k, v in ops[i:i + 400]:
                ref = self.fs.collection(table).document(k)
                b.set(ref, v) if op == "set" else b.delete(ref)
            b.commit()

    has_blobs = property(lambda self: self.bucket is not None)

    def list_blobs(self):
        return [b.name for b in self.bucket.list_blobs()]

    def upload(self, name, path):
        self.bucket.blob(name).upload_from_filename(str(path))

    def download(self, name, path):
        self.bucket.blob(name).download_to_filename(str(path))

    def delete_blob(self, name):
        self.bucket.blob(name).delete()


class FakeStore:
    """In-memory stand-in used by the tests."""
    has_blobs = True

    def __init__(self):
        self.tables, self.files = {}, {}

    def load(self, t):
        return dict(self.tables.get(t, {}))

    def write(self, t, upserts, deletes):
        d = self.tables.setdefault(t, {})
        d.update(upserts)
        for k in deletes:
            d.pop(k, None)

    def list_blobs(self):
        return list(self.files)

    def upload(self, name, path):
        self.files[name] = Path(path).read_bytes()

    def download(self, name, path):
        Path(path).write_bytes(self.files[name])

    def delete_blob(self, name):
        self.files.pop(name, None)


def enabled() -> bool:
    return (_store is not None or KEY_FILE.is_file()
            or bool(os.environ.get("FIREBASE_SERVICE_ACCOUNT") or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")))


def use_store(s):
    global _store, _started
    _store, _started = s, False


def store():
    global _store
    if _store is None:
        _store = FirestoreStore()
    return _store


def _set_tables(schema):
    global _tables
    _tables = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", schema)


def authorizer(action, a1, a2, dbname, source):
    """SQLite calls this for every statement; remember which tables get written (INSERT=18, UPDATE=23, DELETE=9)."""
    if action in (18, 23, 9) and a1 in _tables:
        _dirty.add(a1)
        _wake.set()
    return 0


def _fingerprint(p: Path):
    st = p.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def _local_files():
    out = {}
    for d in SYNC_DIRS:
        for p in (DATA_DIR / d).rglob("*"):
            if p.is_file():
                out[p.relative_to(DATA_DIR).as_posix()] = _fingerprint(p)
    return out


def hydrate(schema):
    """Replace the local SQLite file with the contents of Firestore (call before the app opens the database)."""
    _set_tables(schema)
    for suffix in ("", "-wal", "-shm"):
        Path(str(DB_PATH) + suffix).unlink(missing_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.executescript(schema)
    c.execute("PRAGMA foreign_keys=OFF")
    for t in _tables:
        cols = {r[1] for r in c.execute(f"PRAGMA table_info({t})")}
        for doc in store().load(t).values():
            row = {k: v for k, v in doc.items() if k in cols}
            if row:
                c.execute(f"INSERT OR REPLACE INTO {t}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
    c.commit()
    c.close()
    if store().has_blobs:
        for name in store().list_blobs():
            dest = (DATA_DIR / name).resolve()
            if DATA_DIR.resolve() in dest.parents:
                dest.parent.mkdir(parents=True, exist_ok=True)
                store().download(name, dest)
    log.info("Restored database from Firestore (%d tables)", len(_tables))


def _rows(c, t):
    pk = PK.get(t, "id")
    return {str(r[pk]): json.dumps(dict(r), sort_keys=True, default=str) for r in c.execute(f"SELECT * FROM {t}")}


def _open():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def flush():
    """Copy every changed row (and file) to the cloud. Safe to call from any thread."""
    with _lock:
        c = _open()
        try:
            while _dirty:
                t = _dirty.pop()
                try:
                    now = _rows(c, t)
                    old = _last.get(t, {})
                    ups = {k: json.loads(v) for k, v in now.items() if old.get(k) != v}
                    dels = [k for k in old if k not in now]
                    if ups or dels:
                        store().write(t, ups, dels)
                    _last[t] = now
                except Exception:
                    _dirty.add(t)
                    raise
        finally:
            c.close()
        if store().has_blobs:
            local = _local_files()
            for rel, fp in local.items():
                if _blobs.get(rel) != fp:
                    store().upload(rel, DATA_DIR / rel)
                    _blobs[rel] = fp
            for rel in [r for r in _blobs if r not in local]:
                store().delete_blob(rel)
                del _blobs[rel]


def _loop():
    while True:
        _wake.wait()
        time.sleep(DEBOUNCE)
        _wake.clear()
        try:
            flush()
        except Exception:
            log.exception("Cloud sync failed; will retry")
            time.sleep(5)
            _wake.set()


def start():
    """Record what the cloud already holds (the local file was just restored from it) and start the sync thread."""
    global _started
    if not enabled() or _started:
        return
    with _lock:
        c = _open()
        for t in _tables:
            _last[t] = _rows(c, t)
        c.close()
        _blobs.clear()
        if store().has_blobs:
            _blobs.update(_local_files())
        _started = True
    threading.Thread(target=_loop, daemon=True, name="cloud-sync").start()


def shutdown():
    if _started:
        try:
            flush()
        except Exception:
            log.exception("Final cloud sync failed")
