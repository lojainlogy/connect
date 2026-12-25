# Steps to run MedImaging (everything is free)

No API keys, no billing, no accounts needed.

## On your computer
1. Install **Python 3.10 or newer** from python.org (tick "Add Python to PATH" on Windows).
2. Unzip `medimaging.zip` and open a terminal inside the `medimaging` folder.
3. Install the libraries (once):
   `pip install -r requirements.txt`
4. Start the website (this also starts the AI service):
   `python run.py`
5. Open **http://127.0.0.1:8000** in your browser.
6. Sign in with a demo account, password `Demo#12345`:
   `patient@demo.local`, `dr.radiology@demo.local`, `hospital@demo.local`
   (if a login is rejected, check the exact emails printed in the terminal when the app starts).
7. Optional: run the automated tests with `pip install pytest` then `python -m pytest -q tests`.

## Save data in Firebase (optional, free)
1. Follow `firebase/FIREBASE_SETUP.md` steps 1 to 5 (create project and Firestore, deploy rules).
2. Save the key you download as `firebase/serviceAccountKey.json` (never share or upload it).
3. Run `pip install -r requirements.txt` again, then `python tools/connect_firebase.py` to check the connection.
4. `python run.py` now saves everything in Firebase automatically. Delete the key file to go back to local-only.

## Put it on the web for free
Follow `DEPLOY.md` (GitHub + Render free plan, about 10 minutes).

## Nearby healthcare map
Works with no setup: OpenStreetMap search + OpenFreeMap map, free. It needs an internet connection and can take up to
a minute on busy free servers. If the map picture does not load, the list of results still works.

## Not included (be honest in your report)
No trained AI model is installed, so the AI shows "unavailable" instead of inventing results. Do not upload real patient data.
