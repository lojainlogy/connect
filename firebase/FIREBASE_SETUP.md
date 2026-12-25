# MedImaging on Firebase: setup (about 15 minutes)

## What goes where
| Part | Where it lives | Cost |
|---|---|---|
| All records (users, cases, messages, reports, audit log...) | **Firestore** (this folder) | Free on the Spark plan |
| Medical image files and avatars | **Cloud Storage for Firebase** | Needs the Blaze plan (card on file); small usage stays at no charge |
| The server (Python, `run.py`) | Render free plan (or Cloud Run) | Free on Render, but sleeps |

Why files are separate: since Feb 2026 Firebase Storage no longer works on the no-cost Spark plan, and
Firestore documents are limited to about 1 MB, so scans cannot be stored there. If you do not want to
add a card, the server can keep files on Render's temporary disk (they vanish on restart, records stay).

## Steps
1. Go to console.firebase.google.com, **Add project**, name it, skip Analytics.
2. **Build > Firestore Database > Create database**. Pick a region close to your users, start in **production mode**.
3. Install the CLI once: `npm install -g firebase-tools`, then `firebase login`.
4. Edit `.firebaserc` and replace `YOUR-FIREBASE-PROJECT-ID` with your project ID (Project settings).
5. From the `medimaging` folder run: `firebase deploy --only firestore`
   This publishes the locked-down rules and the indexes.
6. (Optional, needs Blaze) **Build > Storage > Get started**, then `firebase deploy --only storage`.
7. **Project settings > Service accounts > Generate new private key**. A JSON file downloads.
   Never put it in GitHub. On Render, add it as the environment variable `FIREBASE_SERVICE_ACCOUNT`
   (paste the whole JSON). Also add `FIREBASE_PROJECT_ID` and, if you use Storage, `FIREBASE_STORAGE_BUCKET`.

## Security model
Browsers never connect to Firebase. Only the server does, through the Admin SDK, so the rules deny all
direct access. Login, roles and permission checks stay in the server code you already have.

## Data model (Firestore collection = old SQL table, same names)
users, patient_profiles, doctor_profiles, hospital_profiles, hospital_departments,
doctor_hospital_affiliations, cases, case_assignments, case_events, hospital_uploaded_cases,
medical_files (metadata only; the file itself goes to Storage), ai_model_versions,
ai_analysis_results, doctor_assessments, medical_reports, messages, notifications, audit_logs,
password_reset_tokens, contact_messages.

Document ID = the old numeric id as text, so the frontend keeps working unchanged.
A `counters` collection hands out the next numeric id inside a transaction.

## Limits to know
Firestore has no JOIN or GROUP BY. The server code that uses them (doctor lists, open-case counts,
event feeds) must be rewritten as several small reads. That is the main job of the server step.
Free Firestore quota is about 50,000 reads and 20,000 writes per day, plenty for a demo.
