"""Shared settings for the backend and the AI service."""
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("MEDIMAGING_DATA", ROOT / "data"))
STORAGE_DIR = DATA_DIR / "storage"          # protected: never served as static files
AVATAR_DIR = DATA_DIR / "avatars"
OUTBOX_DIR = DATA_DIR / "outbox"            # "emails" (password reset links) land here in this prototype
DB_PATH = DATA_DIR / "medimaging.sqlite3"

for _d in (DATA_DIR, STORAGE_DIR, AVATAR_DIR, OUTBOX_DIR):
    _d.mkdir(parents=True, exist_ok=True)

MAX_FILE_MB = int(os.environ.get("MEDIMAGING_MAX_FILE_MB", "50"))
MAX_FILES_PER_CASE = 30
MAX_REQUEST_MB = 300

AI_URL = os.environ.get("MEDIMAGING_AI_URL", "http://127.0.0.1:8001")
HTTPS_ONLY = os.environ.get("MEDIMAGING_HTTPS", "0") == "1"   # sets Secure flag on the session cookie
CONSENT_VERSION = "2026-11-prototype-v1"


def _secret(name: str) -> str:
    env = os.environ.get(f"MEDIMAGING_{name.upper()}")   # optional: keeps sessions valid across restarts
    if env:
        return env
    p = DATA_DIR / f".{name}"
    if not p.exists():
        p.write_text(secrets.token_hex(32))
        try:
            p.chmod(0o600)
        except OSError:
            pass
    return p.read_text().strip()


SECRET_KEY = _secret("secret_key")
AI_TOKEN = _secret("ai_token")       # shared between backend and AI service only
