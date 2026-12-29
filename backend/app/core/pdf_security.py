"""PDF upload security: filename sanitization, magic bytes, encryption, JS & bomb checks."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF

from app.config import get_settings
from app.core.exceptions import AppError

_PDF_MAGIC = b"%PDF-"
_ALLOWED_MIMES = {"application/pdf", "application/x-pdf"}
_DANGEROUS_PDF_TOKENS = (b"/JavaScript", b"/JS ", b"/Launch", b"/OpenAction", b"/EmbeddedFile")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class VerifiedPdfMetadata:
    sha256_hash: str
    file_size_bytes: int
    page_count: int
    verified_mime_type: str


def sanitize_pdf_filename(raw_name: str) -> str:
    base = Path(raw_name.replace("\\", "/")).name
    base = base.replace("\x00", "").strip()
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._-")
    if not cleaned:
        cleaned = "syllabus.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:200]


def validate_declared_upload(
    *, filename: str, declared_mime: str, file_size_bytes: int
) -> tuple[str, str]:
    settings = get_settings()
    safe_name = sanitize_pdf_filename(filename)
    normalized_mime = declared_mime.strip().lower().split(";")[0]
    if normalized_mime not in _ALLOWED_MIMES:
        raise AppError(
            code="INVALID_FILE_TYPE",
            message="Only PDF files (application/pdf) are allowed.",
            status_code=400,
        )
    if file_size_bytes <= 0 or file_size_bytes > settings.max_pdf_upload_bytes:
        max_mb = settings.max_pdf_upload_bytes // (1024 * 1024)
        raise AppError(
            code="INVALID_FILE_SIZE",
            message=f"PDF file size must be between 1 byte and {max_mb} MB.",
            status_code=400,
        )
    return safe_name, normalized_mime


def compute_file_sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_pdf_file(file_path: Path) -> VerifiedPdfMetadata:
    """Inspect real file bytes to reject non-PDFs, encrypted, oversized, or malicious PDFs."""
    settings = get_settings()
    if not file_path.exists():
        raise AppError(
            code="FILE_NOT_FOUND", message="Uploaded PDF file not found.", status_code=404
        )

    file_size = file_path.stat().st_size
    if file_size <= 0 or file_size > settings.max_pdf_upload_bytes:
        raise AppError(
            code="INVALID_FILE_SIZE",
            message="Uploaded PDF exceeds the allowed size limit.",
            status_code=400,
        )

    with file_path.open("rb") as fh:
        header = fh.read(1024)
        if not header.startswith(_PDF_MAGIC):
            raise AppError(
                code="INVALID_PDF_SIGNATURE",
                message="File signature does not match a valid PDF document.",
                status_code=400,
            )
        fh.seek(0)
        raw_head_tail = fh.read(min(file_size, 512_000))

    # Reject active/executable PDF constructs
    for token in _DANGEROUS_PDF_TOKENS:
        if token in raw_head_tail:
            raise AppError(
                code="UNSAFE_PDF_CONTENT",
                message="PDF contains disallowed active content (scripts, launches, or embeds).",
                status_code=400,
            )

    try:
        doc = fitz.open(str(file_path))
    except Exception as exc:
        raise AppError(
            code="CORRUPTED_PDF",
            message="Uploaded file could not be parsed as a valid PDF.",
            status_code=400,
        ) from exc

    try:
        if doc.is_encrypted or doc.needs_pass:
            raise AppError(
                code="ENCRYPTED_PDF",
                message="Password-protected or encrypted PDFs are not supported.",
                status_code=400,
            )
        page_count = doc.page_count
        if page_count <= 0 or page_count > settings.max_pdf_pages:
            raise AppError(
                code="INVALID_PAGE_COUNT",
                message=f"PDF must contain between 1 and {settings.max_pdf_pages} pages.",
                status_code=400,
            )
        # Decompression-bomb / absurd raster geometry check
        scale = settings.ocr_dpi / 72.0
        for page_index in range(page_count):
            rect = doc[page_index].rect
            est_w = rect.width * scale
            est_h = rect.height * scale
            if est_w <= 0 or est_h <= 0 or (est_w * est_h) > settings.ocr_max_page_pixels:
                raise AppError(
                    code="PDF_PAGE_TOO_LARGE",
                    message=(
                        f"Page {page_index + 1} dimensions exceed safe OCR processing limits."
                    ),
                    status_code=400,
                )
    finally:
        doc.close()

    return VerifiedPdfMetadata(
        sha256_hash=compute_file_sha256(file_path),
        file_size_bytes=file_size,
        page_count=page_count,
        verified_mime_type="application/pdf",
    )
