"""One-time check that MedImaging can reach your Firebase project.

1. Save the downloaded service-account key as  firebase/serviceAccountKey.json
2. Run:  python tools/connect_firebase.py
It fills in firebase/.firebaserc, then writes and deletes one test document (and test file if a bucket is set).
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
KEY = Path(os.environ.get("FIREBASE_KEY_FILE", ROOT / "firebase" / "serviceAccountKey.json"))


def main():
    if not KEY.is_file():
        sys.exit(f"Key file not found: {KEY}\nFirebase console > Project settings > Service accounts > Generate new private key,\n"
                 "then save it at that path.")
    info = json.loads(KEY.read_text())
    pid = info.get("project_id")
    if info.get("type") != "service_account" or not pid:
        sys.exit("That file is not a Firebase service-account key.")
    rc = ROOT / "firebase" / ".firebaserc"
    rc.write_text(json.dumps({"projects": {"default": pid}}, indent=2) + "\n")
    print(f"Project: {pid}  (.firebaserc updated)")
    try:
        from backend.app import cloud
        st = cloud.store()
        st.write("_connection_test", {"ok": {"id": "ok"}}, [])
        assert st.load("_connection_test").get("ok")
        st.write("_connection_test", {}, ["ok"])
        print("Firestore: OK (read and write work)")
        if st.has_blobs:
            tmp = ROOT / "data" / ".conn_test"
            tmp.parent.mkdir(exist_ok=True)
            tmp.write_text("ok")
            st.upload("_connection_test.txt", tmp)
            st.delete_blob("_connection_test.txt")
            tmp.unlink()
            print("Storage: OK")
        else:
            print("Storage: not enabled (set FIREBASE_STORAGE_BUCKET to use it; needs the Blaze plan)")
    except Exception as e:
        sys.exit(f"Could not connect: {e}\nCheck that Firestore is created (Build > Firestore Database) and the key belongs to this project.")
    print("All connected. Start the app with:  python run.py")


if __name__ == "__main__":
    main()
