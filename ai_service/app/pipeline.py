"""Real input pipeline: type detection -> metadata extraction -> preprocessing -> input preparation -> models.

Everything here is real computation on the uploaded files. The model step goes through the
registry; with no trained model registered, the diagnosis and urgency modules report
"unavailable". Image-quality notes are simple heuristics about the image (resolution,
contrast, exposure, sharpness). They are NOT medical findings.
"""
from pathlib import Path

import numpy as np
from PIL import Image

from common import dicom_lite
from common.settings import STORAGE_DIR

from .models.base import registry
from .schemas import (AnalysisResult, FileReport, PreprocessingInfo,
                      ProcessingStatus)

MODEL_INPUT_SIZE = 224  # placeholder; each real model adapter should declare its own


def _quality(gray: np.ndarray) -> list[str]:
    """gray: 2-D float array scaled to 0-255."""
    notes = []
    h, w = gray.shape
    if min(h, w) < 256:
        notes.append(f"Low resolution ({w}x{h} px).")
    if gray.std() < 12:
        notes.append("Very low contrast.")
    m = gray.mean()
    if m < 25:
        notes.append("Image appears very dark.")
    elif m > 230:
        notes.append("Image appears very bright / overexposed.")
    if h > 2 and w > 2:
        lap = (gray[1:-1, 2:] + gray[1:-1, :-2] + gray[2:, 1:-1] + gray[:-2, 1:-1] - 4 * gray[1:-1, 1:-1])
        if lap.var() < 20:
            notes.append("Low sharpness (possible blur or very smooth image).")
    return notes or ["No obvious technical quality issues detected by simple heuristics."]


def _to_unit(gray: np.ndarray) -> np.ndarray:
    lo, hi = float(gray.min()), float(gray.max())
    return (gray - lo) / (hi - lo) * 255.0 if hi > lo else np.zeros_like(gray)


def _prepare(gray255: np.ndarray) -> np.ndarray:
    """Resize + normalize to [0,1]. A real model adapter may re-prepare with its own training-consistent settings."""
    img = Image.fromarray(gray255.astype(np.uint8), "L").resize((MODEL_INPUT_SIZE, MODEL_INPUT_SIZE))
    return np.asarray(img, dtype=np.float32) / 255.0


def _inspect_dicom(path, rep: FileReport, prepared: list):
    try:
        d, _, _ = dicom_lite.parse(path)
    except dicom_lite.UnsupportedDicom as e:
        rep.status, rep.notes = "unsupported", [str(e), "File is stored for physician review but was not analyzed."]
        return
    rep.details = {k: d[k] for k in ("modality", "rows", "columns", "frames", "bits_allocated", "body_part", "study_date")
                   if d.get(k) is not None}
    mid = d["frames"] // 2
    gray, _ = dicom_lite.frame_gray(path, mid)
    g = _to_unit(gray)
    rep.quality_notes = _quality(g)
    rep.details["quality_frame"] = mid
    prepared.append({"file_id": rep.file_id, "kind": "dicom", "array": _prepare(g), "modality": d.get("modality")})
    rep.status = "inspected"
    if d["frames"] > 1:
        rep.notes.append(f"Multi-frame/multi-slice study with {d['frames']} frames; quality metrics use the middle frame.")


def _inspect_image(path, rep: FileReport, prepared: list):
    with Image.open(path) as im:
        rep.details = {"width": im.width, "height": im.height, "mode": im.mode, "format": im.format}
        g = np.asarray(im.convert("L"), dtype=np.float32)
    rep.quality_notes = _quality(g)
    prepared.append({"file_id": rep.file_id, "kind": "image", "array": _prepare(g), "modality": None})
    rep.status = "inspected"
    if rep.details["mode"] not in ("L", "RGB", "RGBA", "P"):
        rep.notes.append(f"Converted from mode {rep.details['mode']} to grayscale for analysis.")


def _inspect_pdf(path, rep: FileReport):
    from pypdf import PdfReader
    r = PdfReader(str(path))
    if r.is_encrypted:
        rep.status, rep.notes = "unsupported", ["PDF is encrypted; content was not analyzed."]
        return
    text_chars, images = 0, 0
    for page in r.pages:
        text_chars += len((page.extract_text() or "").strip())
        try:
            images += len(page.images)
        except Exception:
            pass
    if text_chars > 200 and images == 0:
        content = "text"
    elif text_chars > 200:
        content = "mixed"
    elif images:
        content = "scanned"
    else:
        content = "empty"
    rep.details = {"pages": len(r.pages), "text_characters": text_chars, "embedded_images": images, "content_type": content}
    rep.status = "inspected"
    rep.notes.append("PDF content was inspected (text / images detected). Automated model analysis of PDF content is not performed in this version; "
                     "the physician reviews the document directly.")
    if content == "empty":
        rep.notes.append("No extractable text or images found.")


def analyze(case_id: str, files: list[dict], case_context: dict | None = None) -> AnalysisResult:
    reports, errors, prepared = [], [], []
    root = STORAGE_DIR.resolve()
    for f in files:
        rep = FileReport(file_id=f["id"], name=f.get("name", ""), kind=f["kind"], status="error")
        try:
            p = Path(f["path"]).resolve()
            if root not in p.parents:
                raise ValueError("file path outside protected storage")
            if f["kind"] == "dicom":
                _inspect_dicom(p, rep, prepared)
            elif f["kind"] == "image":
                _inspect_image(p, rep, prepared)
            elif f["kind"] == "pdf":
                _inspect_pdf(p, rep)
            else:
                rep.status, rep.notes = "unsupported", ["Unsupported file type."]
        except Exception as exc:  # report, never hide
            rep.status = "error"
            rep.notes = [f"Processing error: {exc}"]
            errors.append(f"{rep.name or rep.file_id}: {exc}")
        reports.append(rep)

    n_ok = sum(1 for r in reports if r.status == "inspected" and r.kind != "pdf")
    pre = PreprocessingInfo(
        available=True,
        status=f"{n_ok} image(s) preprocessed" if n_ok else "No images could be preprocessed",
        quality_notes=[f"{r.name}: {n}" for r in reports for n in r.quality_notes],
    )
    ctx = case_context or {}
    diag = registry.run_diagnosis(prepared, ctx)
    urg = registry.run_urgency(prepared, ctx)
    version = None
    if diag.available and diag.model_version:
        version = diag.model_version
    return AnalysisResult(
        case_id=case_id, processing_status=ProcessingStatus.completed, files=reports,
        model_version=version, diagnosis_analysis=diag, urgency_classification=urg,
        preprocessing=pre, processing_errors=errors,
    )


from .models.onnx_classifier import register_trained  # noqa: E402
register_trained(registry)   # picks up anything saved in ai_service/trained/ by tools/train_model.py
