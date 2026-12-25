"""Start the web app (port 8000) and the AI inference service (port 8001).

    python run.py              # both services
    python run.py --no-ai      # web app only (AI panels will show 'service not connected')
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def main():
    from backend.app import db, seed
    db.init()
    if os.environ.get("MEDIMAGING_SEED_DEMO", "1") == "1" and seed.seed():
        print(f"\nDemo accounts created (password: {seed.DEMO_PASSWORD}):\n"
              "  patient@demo.local   dr.radiology@demo.local   dr.chest@demo.local   hospital@demo.local\n")
    db.flush_now()   # make sure demo accounts are in Firebase before the web process starts
    procs = []
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    # Hosting providers (Render, Railway, Fly...) set PORT and need 0.0.0.0.
    hosted = "PORT" in os.environ
    host = os.environ.get("MEDIMAGING_HOST", "0.0.0.0" if hosted else "127.0.0.1")
    port = os.environ.get("PORT") or os.environ.get("MEDIMAGING_PORT", "8000")
    if "--no-ai" not in sys.argv:
        procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "ai_service.app.main:app", "--host", "127.0.0.1", "--port", "8001",
                                       "--log-level", "warning"], cwd=ROOT, env=env))
    procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", host, "--port", port,
                                   "--proxy-headers", "--forwarded-allow-ips", "*"], cwd=ROOT, env=env))
    print(f"Open http://{host}:{port}   (Ctrl+C to stop)")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
