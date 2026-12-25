# MedImaging: AI-assisted medical imaging and telemedicine platform

A student engineering and research prototype. One web application with three roles (patient, doctor, hospital), a protected case workflow, a modular AI service, and a doctor image-review workspace.

**It is not a clinically validated or certified medical device, and not for emergencies.**

## Run it

Requirements: Python 3.11+ with `starlette`, `uvicorn`, `pydantic`, `pillow`, `numpy`, `pypdf`, `reportlab`, `pyjwt`, `python-multipart`. No Node build step.

```bash
python run.py            # web app on :8000 + AI service on :8001
python run.py --no-ai    # web app only (AI panels then show "service not connected")
```

Open http://127.0.0.1:8000. The first start creates demo accounts (password `Demo#12345`):

| Role | Email |
|---|---|
| Patient | patient@demo.local |
| Doctors | dr.radiology@demo.local, dr.chest@demo.local, dr.neuro@demo.local |
| Hospital | hospital@demo.local |

Set `MEDIMAGING_SEED_DEMO=0` to skip demo accounts. No fake cases or fake AI results are ever created.

A synthetic test DICOM (a geometric phantom, not patient data): `python tools/make_sample_dicom.py phantom.dcm 6`

Tests: `python -m pytest tests` (API, permissions, workflow) and `node tests/ui_check.js <outdir> <dicom> <png>` (Playwright browser walk-through, needs the servers running).

## What is implemented and verified

| Area | Status |
|---|---|
| Register / login / logout / forgot + reset password / change password | Works (reset link is written to `data/outbox/` because no mail server is configured) |
| Role-based dashboards, routing, sidebar, notifications bell, breadcrumbs | Works |
| Patient: upload (drag-drop, validation, progress, multi-file), drafts, My Cases (search, filter, sort, pagination), case details, timeline, messages, doctor directory, report download | Works |
| Case workflow with enforced status transitions and audit log | Works |
| File validation: extension + magic bytes + size + structure; PDFs with scripts or embedded files rejected | Works |
| Access control: a patient or doctor cannot open another case by changing an ID; hospitals see summaries only, and only with patient consent | Works (tested) |
| AI pipeline: type detection, DICOM metadata, image quality heuristics, PDF text/image inspection, background processing, status updates | Works |
| AI models | **None are connected.** Diagnosis and urgency show an explicit "not currently available" state. No predictions or confidence values are ever invented |
| Doctor workspace: three panels, viewer (zoom, pan, rotate, window/level, slices, measurement, compare, full screen), assessment, request information, refer, report PDF, publish, complete | Works |
| AI output and physician assessment stored in separate tables and shown in separate visual boxes | Works |
| Hospital: doctors, invitations/approvals, departments, institutional cases, analytics from real stored data | Works |
| Web priority review | Physician flags, case timeline entries, audit records, and a dedicated filtered review page work without external hardware |

## Differences from the originally suggested stack (and why)

The build environment could not install packages, so the prototype uses what was available. Each swap is isolated.

| Suggested | Used | To upgrade |
|---|---|---|
| React + TypeScript + Vite + Tailwind + shadcn/ui | Vanilla JS modules + CSS, no build step | Port `frontend/js/*` page by page; the REST API is unchanged |
| FastAPI + SQLAlchemy + PostgreSQL | Starlette + sqlite3 (same normalized schema, `backend/app/db.py`) | Replace `db.py` with SQLAlchemy models; routes only use `db.one/all/run` |
| pydicom | `common/dicom_lite.py`: uncompressed DICOM only | Swap in pydicom for compressed transfer syntaxes (JPEG, JPEG2000, RLE) |
| Cornerstone3D / OHIF | Own viewer, DICOM frames rendered server-side | Replace `Pane.load()` in `frontend/js/viewer.js` |
| PyTorch inference service | FastAPI-style service with model registry and no models | Implement `BaseDiagnosisModel` / `BaseUrgencyModel` and register it in `ai_service/app/models/base.py` |
| Redis queue | Background thread | Replace `analysis.start()` |

## Nearby healthcare search (100% free)

The Doctor directory and the patient, doctor and hospital pages include a nearby-provider finder. It needs **no API key
and no billing**: the server asks OpenStreetMap's free Nominatim (place name to coordinates) and Overpass (healthcare
places) services, the browser draws the map with MapLibre and free OpenFreeMap tiles, and each result links to Google
Maps with an ordinary web link. The server is polite to the free services (per-visitor limit, one geocode per second,
15-minute cache, saved results if the servers are down). Data is volunteer-made, so it can be incomplete.
Tests use fake local servers (`tests/test_nearby.py`), so they need no internet.

## Known limits (read before demonstrating)

- **Compressed DICOM** (JPEG/JPEG2000/RLE) is accepted but only stored, not rendered or analyzed; the UI says so. Most real-world CT/MRI exports use compression, so install pydicom plus an image codec package for real studies.
- **PDF analysis** is inspection only (pages, text, embedded images). PDFs are shown to doctors in the browser's PDF viewer.
- DICOM tags are read only for non-identifying metadata. Burned-in identifiers in pixels are not detected.
- Rate limiting is in-memory per process. Sessions are an httpOnly JWT cookie; set `MEDIMAGING_HTTPS=1` behind HTTPS to mark it Secure.
- Files are stored on local disk under `data/storage/`, outside the web root, streamed only through authorized endpoints. They are not encrypted at rest.
- Messaging has no attachments (patients add files to the case instead). Notifications are in-app only; the event bus is where email would attach.
- Hospital "Add doctors" is invite/approve by email; hospitals cannot create doctor accounts.
- Nothing has been security-audited or load-tested. Do not use with real patient data.

## Layout

```
run.py                     start both services
common/                    settings, DICOM reader
backend/app/               API: auth, cases, doctor, hospital, workflow, events, reports
ai_service/app/            pipeline, model registry, API contract (schemas.py)
frontend/                  index.html, css/, js/ (public, patient, doctor, hospital, viewer)
tests/ tools/              API tests, browser check, sample DICOM generator
ARCHITECTURE.md            original design document
```

## Adding a trained model

1. Implement `BaseDiagnosisModel.predict(prepared_input) -> DiagnosisAnalysis` with the model's real labels, scores, version, task and limitations.
2. `registry.diagnosis = YourModel()` (same for urgency).
3. Nothing else changes. The UI renders what the contract returns. Only evaluate and show findings the model was actually trained and validated for.


## Website-only priority workflow

Doctors can flag and clear cases for priority review from the case workspace. A dedicated Priority Review page filters cases carrying a physician workflow flag. This is not an AI triage classification. AI diagnosis and urgency models remain unavailable until trained models are connected and evaluated.

## Hospital upload and sharing

Hospital accounts have a new **Upload & share** page. Staff can upload DICOM, JPG/JPEG, PNG, and PDF files for a registered patient, select an approved affiliated doctor, and choose whether to notify the patient and/or send the case to the doctor. The upload requires a patient-authorization checkbox. Optional AI processing is off by default. Uploaded cases appear in the patient's My Cases and the assigned doctor's queue.

The hospital's Sent cases list includes a case PDF bundle and per-file Original, PNG, and JPG exports (image conversion for supported DICOM and image files). PDF source files can be downloaded as Original; they are not rasterized into the bundle. Use only synthetic or properly de-identified test data; this student prototype is not clinically validated.
