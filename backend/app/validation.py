"""Upload validation: extension whitelist, magic bytes, size, structural checks, active-content scan for PDFs."""
from pathlib import Path

from PIL import Image

from common import dicom_lite
from common.settings import MAX_FILE_MB

ALLOWED = {".dcm": "dicom", ".jpg": "image", ".jpeg": "image", ".png": "image", ".pdf": "pdf"}
MIME = {"dicom": "application/dicom", "pdf": "application/pdf"}


class ValidationError(Exception):
    pass


def sniff(head: bytes):
    if len(head) >= 132 and head[128:132] == b"DICM":
        return "dicom", "application/dicom"
    if head[:3] == b"\xff\xd8\xff":
        return "image", "image/jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image", "image/png"
    if head[:5] == b"%PDF-":
        return "pdf", "application/pdf"
    return None, None


def validate_file(path: Path, filename: str, size: int):
    """Returns (kind, mime, status, note). Raises ValidationError when the file must be rejected."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise ValidationError(f"'{filename}': unsupported type. Allowed: DICOM (.dcm), JPG, JPEG, PNG, PDF.")
    if size == 0:
        raise ValidationError(f"'{filename}': file is empty.")
    if size > MAX_FILE_MB * 1024 * 1024:
        raise ValidationError(f"'{filename}': larger than the {MAX_FILE_MB} MB limit.")
    with open(path, "rb") as f:
        kind, mime = sniff(f.read(256))
    if kind is None or kind != ALLOWED[ext]:
        raise ValidationError(f"'{filename}': contents do not match the file extension.")
    status, note = "valid", None
    if kind == "image":
        try:
            with Image.open(path) as im:
                im.verify()
            with Image.open(path) as im:
                if im.width * im.height > 100_000_000:
                    raise ValidationError(f"'{filename}': image dimensions are too large.")
        except ValidationError:
            raise
        except Exception:
            raise ValidationError(f"'{filename}': not a readable image.")
    elif kind == "pdf":
        raw = path.read_bytes()
        if any(tok in raw for tok in (b"/JavaScript", b"/JS ", b"/Launch", b"/EmbeddedFile")):
            raise ValidationError(f"'{filename}': PDFs with scripts, launch actions or embedded files are not accepted.")
        try:
            from pypdf import PdfReader
            r = PdfReader(str(path))
            if r.is_encrypted:
                status, note = "limited", "Encrypted PDF: cannot be previewed or analyzed."
            else:
                len(r.pages)
        except Exception:
            raise ValidationError(f"'{filename}': not a readable PDF.")
    elif kind == "dicom":
        try:
            dicom_lite.parse(path)
        except dicom_lite.UnsupportedDicom as e:
            status, note = "limited", str(e)
        except dicom_lite.DicomError as e:
            raise ValidationError(f"'{filename}': invalid DICOM ({e})")
    return kind, mime, status, note
