from io import BytesIO
from unittest.mock import patch
import pymupdf
from docx import Document
from PIL import Image, ImageDraw, ImageFont
import pytest

from app.documents import extract_text
from app.models import AcademicImport, MODELS
from test_records import client, make_record


def test_real_ocr_when_installed():
    import pytesseract
    try:
        pytesseract.get_tesseract_version()
    except (pytesseract.TesseractNotFoundError, OSError):
        pytest.skip("Tesseract is not installed")
    image = Image.new("RGB", (900, 160), "white")
    ImageDraw.Draw(image).text((30, 40), "Calculus exam Friday", fill="black", font=ImageFont.load_default(size=48))
    data = BytesIO()
    image.save(data, format="PNG")
    assert "Calculus" in extract_text("scan.png", data.getvalue())
    pdf = pymupdf.open()
    page = pdf.new_page(width=450, height=80)
    page.insert_image(page.rect, stream=data.getvalue())
    content = pdf.tobytes()
    pdf.close()
    assert "Calculus" in extract_text("scan.pdf", content)


def test_text_pdf_docx_and_ocr():
    assert extract_text("a.txt", b"\xef\xbb\xbfUnit A") == "Unit A"
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Linear Algebra")
    content = pdf.tobytes()
    pdf.close()
    assert "Linear Algebra" in extract_text("a.pdf", content)
    doc = Document()
    doc.add_paragraph("Matrices")
    buffer = BytesIO()
    doc.save(buffer)
    assert "Matrices" in extract_text("a.docx", buffer.getvalue())
    image = BytesIO()
    Image.new("RGB", (32, 32), "white").save(image, format="PNG")
    with patch("app.documents.pytesseract.image_to_string", return_value="Exam A"):
        assert extract_text("scan.png", image.getvalue()) == "Exam A"
        scan = pymupdf.open()
        page = scan.new_page()
        page.insert_image(page.rect, stream=image.getvalue())
        scanned = scan.tobytes()
        scan.close()
        assert "Exam A" in extract_text("scan.pdf", scanned)


def test_document_review_approval_and_duplicate(client):
    user = make_record(client, "users")["id"]
    document = {"subjects": [{"label": "Math", "units": [
        {"label": "Unit I", "topics": [{"label": "Matrices"}], "marks": 20}],
        "exams": [{"label": "Final", "date": "2026-12-20"}, {"label": "Practical", "date": "TBD"}]}]}
    result = {"status": "proposed", "proposal": document, "attempts": []}
    with patch("app.document_routes.generate", return_value=result):
        response = client.post("/documents/extract", data={"user_id": user},
                               files={"file": ("syllabus.txt", b"Math Unit I Matrices")})
    assert response.status_code == 200, response.text
    review = response.json()
    assert client.get("/records/subjects", params={"user_id": user}).json() == []
    body = {k: review[k] for k in ("filename", "fingerprint", "document")}
    body["user_id"] = user
    assert client.post("/documents/approve", json=body).status_code == 422
    body["approved"] = True
    saved = client.post("/documents/approve", json=body)
    assert saved.status_code == 201, saved.text
    assert len(saved.json()["warnings"]) == 1
    assert len(client.get("/records/subjects", params={"user_id": user}).json()) == 1
    assert len(client.get("/records/topics", params={"user_id": user}).json()) == 1
    assert len(client.get("/records/exams", params={"user_id": user}).json()) == 1
    assert client.post("/documents/approve", json=body).status_code == 409
    assert client.post("/documents/extract", data={"user_id": user},
                       files={"file": ("syllabus.txt", b"Math Unit I Matrices")}).status_code == 409


def test_bad_document_and_provider_failure(client):
    user = make_record(client, "users")["id"]
    assert client.post("/documents/extract", data={"user_id": user},
                       files={"file": ("bad.pdf", b"invalid")}).status_code == 422
    with patch("app.document_routes.generate", return_value={"status": "failed", "attempts": [], "proposal": None}):
        assert client.post("/documents/extract", data={"user_id": user},
                           files={"file": ("a.txt", b"Math")}).status_code == 503
    assert client.get("/records/subjects", params={"user_id": user}).json() == []
