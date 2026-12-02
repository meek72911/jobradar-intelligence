"""File upload and per-job variant creator tests with synthetic documents."""

import io

import pytest
from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import app.routes.product as product_mod
from app.lib.parsedocs import ParseError, check_variant_key, extract_text
from app.main import app
from tests.support import MiniDB

AUTH = {"Authorization": "Bearer dev:u"}
SYNTHETIC_TEXT = (
    "At fictional Acme, built a realtime inference pipeline for a sample project."
)


@pytest.fixture
def pdf_bytes():
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {
                    NameObject("/F1"): DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/Type1"),
                            NameObject("/BaseFont"): NameObject("/Helvetica"),
                        }
                    )
                }
            )
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 72 720 Td ({SYNTHETIC_TEXT}) Tj ET".encode())
    page.replace_contents(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_pdf_extracts_real_text(pdf_bytes):
    text = extract_text("resume.pdf", pdf_bytes)
    assert "realtime inference pipeline" in text and "Acme" in text


def test_docx_extracts_real_text():
    document = Document()
    document.add_paragraph(SYNTHETIC_TEXT)
    output = io.BytesIO()
    document.save(output)
    assert "realtime inference pipeline" in extract_text("cv.docx", output.getvalue())


def test_rejections():
    with pytest.raises(ParseError):
        extract_text("notes.txt", b"")
    with pytest.raises(ParseError):
        extract_text("photo.png", b"\x89PNG" + b"x" * 100)
    with pytest.raises(ParseError):
        extract_text("evil.exe", b"MZ" + b"x" * 100)
    with pytest.raises(ParseError):
        extract_text("big.pdf", b"x" * (6 * 1024 * 1024))
    with pytest.raises(ParseError):
        extract_text("empty.pdf", b"%PDF-1.4 empty")
    with pytest.raises(ParseError):
        check_variant_key("Has Spaces!")
    assert check_variant_key(" AI_Eng2 ") == "ai_eng2"


def _db():
    return MiniDB(
        seed={
            "matches": [
                {
                    "id": "m1",
                    "user_id": "u",
                    "posting_id": "p1",
                    "tailored_diff_json": {
                        "diff": {
                            "summary": "Senior AI Engineer",
                            "bullets": [
                                "Built realtime inference pipeline serving 10k rps"
                            ],
                        }
                    },
                }
            ],
        }
    )


def test_upload_file_route(pdf_bytes):
    product_mod.supabase = lambda: _db()
    c = TestClient(app, raise_server_exceptions=False)
    r = c.post(
        "/resumes/u/upload-file",
        files={"file": ("resume.pdf", pdf_bytes, "application/pdf")},
        data={"variant_key": "ai_eng"},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    assert r.json()["variant_key"] == "ai_eng" and r.json()["version"] == 1
    r = c.post(
        "/resumes/u/upload-file",
        files={"file": ("x.exe", pdf_bytes, "application/octet-stream")},
        headers=AUTH,
    )
    assert r.status_code == 400
    r = c.post(
        "/resumes/u/upload-file",
        files={"file": ("r.pdf", io.BytesIO(b"x"), "application/pdf")},
        headers=AUTH,
    )
    assert r.status_code == 400


def test_from_tailored_flow():
    db = _db()
    product_mod.supabase = lambda: db
    c = TestClient(app, raise_server_exceptions=False)
    r = c.post(
        "/resumes/u/from-tailored",
        json={"match_id": "m1", "variant_key": "frontend_acme"},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    assert r.json()["variant_key"] == "frontend_acme"
    row = db.tables["resumes"][0]
    assert "realtime inference pipeline" in row["source_text"]
    assert (
        c.post(
            "/resumes/u/from-tailored",
            json={"match_id": "nope", "variant_key": "x"},
            headers=AUTH,
        ).status_code
        == 404
    )
    assert (
        c.post(
            "/resumes/u/from-tailored",
            json={"match_id": "m1", "variant_key": "BAD KEY!"},
            headers=AUTH,
        ).status_code
        == 400
    )
    assert (
        c.post(
            "/resumes/u/from-tailored",
            json={"match_id": "m1", "variant_key": "x"},
            headers={"Authorization": "Bearer dev:intruder"},
        ).status_code
        == 403
    )


def test_from_tailored_requires_diff():
    db = MiniDB(
        seed={"matches": [{"id": "m9", "user_id": "u", "tailored_diff_json": None}]}
    )
    product_mod.supabase = lambda: db
    c = TestClient(app, raise_server_exceptions=False)
    assert (
        c.post(
            "/resumes/u/from-tailored",
            json={"match_id": "m9", "variant_key": "x"},
            headers=AUTH,
        ).status_code
        == 409
    )
