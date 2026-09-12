"""Resume file parsing (PDF/DOCX/TXT): bytes in, clean text out. Never executes
embedded content — text extraction only, then the standard health pipeline."""

from __future__ import annotations

import re
import zipfile
from io import BytesIO

from ..core.logging import log

MAX_BYTES = 5 * 1024 * 1024
MAX_CHARS = 40000
ALLOWED = {".pdf", ".docx", ".txt", ".md"}


class ParseError(ValueError):
    pass


def _clean(text: str) -> str:
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text or "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_CHARS]


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(BytesIO(data))
    except Exception as e:
        raise ParseError(f"unreadable PDF: {e}")
    if getattr(reader, "is_encrypted", False):
        raise ParseError("encrypted PDFs are not accepted")
    parts = []
    for pageno, page in enumerate(reader.pages):
        try:
            parts.append(page.extract_text() or "")
        except Exception as e:
            log.debug(f"pdf page {pageno} skipped: {e}")
            continue
    text = _clean("\n".join(parts))
    if len(text) < 50:
        raise ParseError("no extractable text (image-only scan?)")
    return text


def _docx(data: bytes) -> str:
    try:
        import docx
    except ImportError as e:
        raise ParseError(f"docx support not installed: {e}")
    try:
        doc = docx.Document(BytesIO(data))
    except (ValueError, zipfile.BadZipFile) as e:
        raise ParseError(f"unreadable DOCX: {e}")
    text = _clean("\n".join(p.text for p in doc.paragraphs))
    if len(text) < 50:
        raise ParseError("no extractable text")
    return text


def extract_text(filename: str, data: bytes) -> str:
    """Dispatch by extension. Raises ParseError on anything suspicious or empty."""
    if not data:
        raise ParseError("empty file")
    if len(data) > MAX_BYTES:
        raise ParseError(f"file over {MAX_BYTES // 1024 // 1024}MB limit")
    ext = (
        "." + (filename or "").rsplit(".", 1)[-1].lower()
        if "." in (filename or "")
        else ""
    )
    if ext not in ALLOWED:
        raise ParseError(f"unsupported type {ext or '(none)'} — PDF, DOCX or TXT only")
    if ext == ".pdf":
        return _pdf(data)
    if ext == ".docx":
        return _docx(data)
    try:
        text = _clean(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise ParseError("text file is not valid UTF-8")
    if len(text) < 50:
        raise ParseError("no extractable text")
    return text


def check_variant_key(key: str) -> str:
    """Variant slugs: lowercase letters, digits, underscore, max 40."""
    key = (key or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{1,40}", key):
        raise ParseError("variant key must match [a-z0-9_]{1,40}")
    return key
