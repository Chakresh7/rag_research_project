from pathlib import Path

import pymupdf

MAX_FILENAME_LENGTH = 255


def sanitize_filename(filename: str) -> str:
    return Path(filename or "document.pdf").name.replace("\\", "_").replace("/", "_").strip()[:MAX_FILENAME_LENGTH] or "document.pdf"


def validate_pdf_bytes(data: bytes, filename: str, max_size_bytes: int) -> tuple[bool, str | None, str | None]:
    clean_name = sanitize_filename(filename)
    if not data:
        return False, "EMPTY_FILE", "The uploaded file is empty"
    if len(data) > max_size_bytes:
        return False, "FILE_TOO_LARGE", "The uploaded file exceeds the configured size limit"
    if not clean_name.lower().endswith(".pdf"):
        return False, "INVALID_EXTENSION", "Only PDF files are supported"
    if not data.startswith(b"%PDF-"):
        return False, "INVALID_PDF_SIGNATURE", "The file does not contain a valid PDF signature"
    try:
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass:
                return False, "ENCRYPTED_PDF", "Encrypted or password-protected PDFs are not supported"
            if pdf.page_count <= 0:
                return False, "EMPTY_PDF", "The PDF contains no pages"
        return True, None, None
    except Exception:
        return False, "CORRUPTED_PDF", "The PDF could not be opened"
