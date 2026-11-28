import pymupdf

from app.utils.file_validator import validate_pdf_bytes


def make_pdf(text: str = "A research paper") -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


def test_accepts_valid_pdf():
    valid, code, message = validate_pdf_bytes(make_pdf(), "paper.pdf", 25 * 1024 * 1024)
    assert valid
    assert code is None
    assert message is None


def test_rejects_empty_file():
    valid, code, _ = validate_pdf_bytes(b"", "paper.pdf", 25 * 1024 * 1024)
    assert not valid
    assert code == "EMPTY_FILE"


def test_rejects_invalid_signature():
    valid, code, _ = validate_pdf_bytes(b"not a pdf", "paper.pdf", 25 * 1024 * 1024)
    assert not valid
    assert code == "INVALID_PDF_SIGNATURE"
