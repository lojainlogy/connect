# MedImaging Platform: Architecture Proposal

Status: design + scaffold. Nothing here has been executed yet (see "Verification status").

## 1. Principles
- One web app, three roles. A shared design system, role-gated routes and API.
- AI output and physician output are stored in separate tables and rendered with separate visual treatments.
- No trained model exists yet. The AI service returns an explicit `unavailable` state. It never returns simulated predictions.
- Authorization is enforced server-side on every case/file/report access. Case IDs in URLs grant nothing by themselves.
- The web app uses an internal event bus for case workflow events and in-app notifications.

## 2. Folder structure
```
medimaging/
├─ frontend/                    React + TS + Vite + Tailwind + shadcn/ui
│  └─ src/
│     ├─ app/                   router, providers, route guards (RequireRole)
│     ├─ components/ui/         shadcn primitives
│     ├─ components/shared/     StatusBadge, CaseTimeline, AIDisclaimer, FileDropzone
│     ├─ features/
│     │  ├─ auth/  landing/  patient/  doctor/  hospital/
│     │  ├─ viewer/             DicomViewer (Cornerstone3D), ImageViewer, PdfViewer
│     │  ├─ ai/                 DiagnosisPanel, UrgencyPanel, PreprocessingPanel
│     │  ├─ reports/  messages/  notifications/
│     ├─ lib/                   api client, query hooks, formatters
│     └─ styles/                tokens (navy/teal palette)
├─ backend/                     FastAPI app (API + auth + workflow)
│  └─ app/
│     ├─ main.py  config.py  db.py  security.py
│     ├─ models/                SQLAlchemy models
│     ├─ schemas/               Pydantic schemas (incl. ai.py = AI contract)
│     ├─ routers/               auth, patients, doctors, hospitals, cases, files, ai, reports, messages, notifications
│     ├─ services/              case_workflow, storage, file_validation, audit, notifications, report_pdf
│     ├─ events/                domain event bus + in-app notifications
│     └─ workers/               background task runner (FastAPI BackgroundTasks → Redis/RQ later)
├─ ai_service/                  separate FastAPI inference service
│  └─ app/
│     ├─ main.py                POST /v1/analyze, GET /v1/health, GET /v1/models
│     ├─ pipeline/              detect → extract → preprocess → prepare
│     ├─ models/                base.py (interface), registry.py, diagnosis/, urgency/
│     └─ schemas.py
├─ storage/                     protected local file store (not web-served)
├─ docker-compose.yml           postgres, backend, ai_service, (redis, orthanc optional)
└─ docs/
```

## 3. Roles and navigation
| Role | Sidebar |
|---|---|
| Patient | Overview · Upload Case · My Cases · Doctor Directory · Messages · Notifications · Profile/Privacy |
| Doctor | Overview · Case Queue · Review Workspace (per case) · Reports · Messages · Notifications · Profile · Statistics |
| Hospital | Overview · Doctors · Institutional Cases · Departments · Analytics · Notifications · Profile |

Public: Landing, About, How it works, Features, Specialties, Doctor directory (public fields only), Hospitals directory, Contact, Login, Register.

## 4. Case workflow
```
Draft → Uploaded → Processing → AI Analysis Completed → Awaiting Doctor → Under Review
   Under Review ⇄ Additional Information Requested
   Under Review → Report Ready → Completed
   Processing → Processing Failed (retry allowed; case still routable to a doctor)
```
- Processing failure or an unavailable model does not block doctor review. The case proceeds to Awaiting Doctor with the AI panel showing why.
- Transitions are enforced in one service (`case_workflow.py`) with a permitted-transition table. Each transition writes an audit log row and emits a domain event (notification).
- Only a doctor can move a case to Report Ready/Completed, and only a doctor assigned to the case.

## 5. Database schema (PostgreSQL)
- users(id, email, password_hash, role, is_active, created_at)
- patient_profiles(user_id PK/FK, full_name, dob, sex, phone, consent_version, consented_at)
- doctor_profiles(user_id PK/FK, full_name, specialty, qualifications, bio, photo_path, contact, availability, verified)
- hospital_profiles(user_id PK/FK, name, address, contact, description)
- hospital_departments(id, hospital_id FK, name, specialty)
- doctor_hospital_affiliations(id, doctor_id FK, hospital_id FK, department_id FK, status[pending|approved|removed])
- cases(id, case_code UNIQUE, patient_id FK, title, specialty, modality, imaging_date, symptoms, history, notes, preferred_doctor_id, status, created_at, updated_at)
- case_assignments(id, case_id FK, doctor_id FK, hospital_id FK null, assigned_by, status, created_at)
- medical_files(id, case_id FK, original_name, stored_key, mime, kind[dicom|image|pdf], size, sha256, validation_status, uploaded_at)
- ai_model_versions(id, name, task[diagnosis|urgency|preprocessing], version, trained_on, limitations, active)
- ai_analysis_results(id, case_id FK, model_version_id FK null, processing_status, result_json, errors_json, created_at)  ← AI only
- doctor_assessments(id, case_id FK, doctor_id FK, findings, assessment, recommendations, ai_review[confirmed|rejected|modified|not_reviewed], status[draft|final], created_at)  ← physician only
- medical_reports(id, case_id FK, doctor_id FK, assessment_id FK, body_json, pdf_key, status[draft|published], published_at)
- messages(id, case_id FK, sender_id FK, body, attachment_file_id null, created_at, read_at)
- notifications(id, user_id FK, type, case_id null, title, body, created_at, read_at)
- audit_logs(id, actor_id, action, entity, entity_id, ip, created_at)
- password_reset_tokens(id, user_id FK, token_hash, expires_at, used_at)

Access rule for hospitals: a hospital can see a case only through case_assignments where the assigned doctor has an approved affiliation with that hospital and the patient consented to institutional access.

## 6. AI integration architecture
1. Backend stores files, validates (extension + magic bytes + size), creates the case, and queues an analysis job.
2. The worker calls `ai_service` over HTTP (`POST /v1/analyze`) with a short-lived internal token. Files are read from the local protected store and never sent to third-party services.
3. `ai_service` runs the pipeline: type detection → extraction (DICOM via pydicom, PDF text/images via pypdf/pdf rendering) → preprocessing → input preparation → registry lookup.
4. The registry holds model adapters implementing `BaseModel.predict()`. With no registered trained model, the adapter reports `available: false` with a reason string.
5. The backend stores the structured result in `ai_analysis_results`, updates the status, and emits a notification event.
6. The UI renders only what the contract contains. `available:false` renders "Urgency classification model is not currently available." (and an equivalent message for diagnosis).

Contract: `backend/app/schemas/ai.py` (Pydantic version of the JSON schema in the spec, with an added `modules.preprocessing` block and per-module `reason` fields).

Swapping in a real model means adding one adapter class and registering it, with no change to the website.

## 7. Dependencies
Frontend: react, react-router-dom, typescript, vite, tailwindcss, shadcn/ui, @tanstack/react-query, react-hook-form + zod, recharts, @cornerstonejs/core + tools + dicom-image-loader, react-pdf, lucide-react.
Backend: fastapi, uvicorn, sqlalchemy 2, alembic, psycopg, pydantic 2, pyjwt, bcrypt, python-multipart, slowapi (rate limiting), reportlab (PDF), httpx.
AI service: fastapi, pydicom, numpy, pillow, pypdf, torch (only needed when a real model is added).
Optional later: redis + rq, orthanc, paho-mqtt.

Local demo: SQLite is acceptable for development through SQLAlchemy. Docker Compose provides PostgreSQL for the real setup.

## 8. Security checklist (backend-enforced)
bcrypt hashing; short-lived JWT in httpOnly cookie; role dependency on every router; per-object ownership checks (patient owns case / doctor assigned / hospital via affiliation + consent); files stored outside the web root under random keys and streamed only through an authorized endpoint; extension + magic-byte + size checks; rate limiting on auth; audit log on views of medical files and every status change; consent captured at registration and per case.

## 9. Hardware readiness
The event module records in-app notifications for real workflow events. Physician priority flags are shown in a dedicated web queue and are not AI triage decisions.

## 10. Build order
1. Backend core: models, auth, RBAC, case workflow, file storage (testable without a frontend).
2. AI service with the explicit unavailable state and the pipeline.
3. Frontend shell + design system + patient flow.
4. Doctor workspace + viewers + reports.
5. Hospital dashboard + analytics from real queries.
6. Notifications/messages, website priority-review queue, hardening and tests.

## 11. Verification status
Written in an environment where FastAPI, SQLAlchemy, torch, pydicom and the Node toolchain for Vite/Tailwind could not be installed. Code files delivered so far have not been executed. Run `pytest` after installing dependencies and treat first run failures as expected.
