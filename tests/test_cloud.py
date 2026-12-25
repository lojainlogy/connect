import subprocess, sys
from pathlib import Path

def test_cloud_roundtrip():
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("cloud_check.py"))], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
