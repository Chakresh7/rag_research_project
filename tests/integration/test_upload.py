from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pymupdf

from app.main import app
from app.db.database import engine
from app.db.models import Document, IngestionJob, OutboxEvent
from sqlmodel import Session, select


client = TestClient(app)


def make_pdf(text: str = "A research paper") -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


def test_upload_accepts_pdf_and_creates_records():
    user_id = uuid4()
    response = client.post(
        "/api/v1/documents/upload",
        headers={"X-User-ID": str(user_id)},
        files=[("files", ("paper.pdf", make_pdf(), "application/pdf"))],
    )
    assert response.status_code == 202
    body = response.json()
    assert body["rejected_files"] == []
    assert len(body["documents"]) == 1
    document_id = body["documents"][0]["document_id"]
    job_id = body["documents"][0]["job_id"]

    with Session(engine) as session:
        assert session.get(Document, UUID(document_id)) is not None
        assert session.get(IngestionJob, UUID(job_id)) is not None
        events = session.exec(select(OutboxEvent).where(OutboxEvent.dispatched == False)).all()
        assert events


def test_upload_rejects_bad_file_without_rejecting_valid_file():
    response = client.post(
        "/api/v1/documents/upload",
        headers={"X-User-ID": str(uuid4())},
        files=[
            ("files", ("good.pdf", make_pdf(), "application/pdf")),
            ("files", ("bad.txt", b"not a PDF", "text/plain")),
        ],
    )

    assert response.status_code == 202
    body = response.json()
    assert len(body["documents"]) == 1
    assert body["rejected_files"][0]["reason_code"] == "INVALID_MIME_TYPE"


def test_upload_requires_tenant_header():
    response = client.post(
        "/api/v1/documents/upload",
        files=[("files", ("paper.pdf", make_pdf(), "application/pdf"))],
    )

    assert response.status_code == 401
