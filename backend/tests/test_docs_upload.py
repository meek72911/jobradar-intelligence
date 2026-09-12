"""File upload + per-job variant creator tests (binary fixtures committed)."""

import io

import pytest
from fastapi.testclient import TestClient

import app.routes.product as product_mod
from app.lib.parsedocs import ParseError, check_variant_key, extract_text
from app.main import app
from tests.support import MiniDB

AUTH = {"Authorization": "Bearer dev:u"}
FX = "tests/fixtures/"


def test_pdf_extracts_real_text():
    with open(FX + "resume.pdf", "rb") as f:
        text = extract_text("resume.pdf", f.read())
    assert "realtime inference pipeline" in text and "Acme" in text


def test_docx_extracts_real_text():
    with open(FX + "resume.docx", "rb") as f:
        text = extract_text("cv.docx", f.read())
    assert "realtime inference pipeline" in text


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


def test_upload_file_route():
    product_mod.supabase = lambda: _db()
    c = TestClient(app, raise_server_exceptions=False)
    with open(FX + "resume.pdf", "rb") as f:
        r = c.post(
            "/resumes/u/upload-file",
            files={"file": ("resume.pdf", f, "application/pdf")},
            data={"variant_key": "ai_eng"},
            headers=AUTH,
        )
    assert r.status_code == 200, r.text
    assert r.json()["variant_key"] == "ai_eng" and r.json()["version"] == 1
    with open(FX + "resume.pdf", "rb") as f:
        r = c.post(
            "/resumes/u/upload-file",
            files={"file": ("x.exe", f, "application/octet-stream")},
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
