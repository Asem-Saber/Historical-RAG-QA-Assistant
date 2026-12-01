import pymupdf
import pytest

from src.ingestion.elements import ElementKind
from src.ingestion.parser import (
    UnsupportedDocument,
    content_hash,
    inspect_pdf,
    validate,
)


def make_pdf(pages: int = 1, text: str = "Hello world") -> bytes:
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page(width=600, height=800)
        page.insert_textbox(pymupdf.Rect(40, 40, 560, 200), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def test_content_hash_is_sha256_hex():
    digest = content_hash(b"abc")
    assert len(digest) == 64
    assert digest == content_hash(b"abc")
    assert digest != content_hash(b"abd")


def test_validate_accepts_a_small_pdf():
    pages, rtl = validate(make_pdf(2), "sample.pdf")
    assert pages == 2
    assert rtl is False


def test_validate_passes_through_rtl_detection(monkeypatch):
    # PyMuPDF's built-in fonts cannot embed Arabic, so a synthetic RTL PDF
    # extracts as empty. is_rtl itself is covered in test_text_cleaner.
    monkeypatch.setattr("src.ingestion.parser.inspect_pdf", lambda data: (7, True))
    assert validate(make_pdf(1), "ar.pdf") == (7, True)


def test_validate_rejects_empty():
    with pytest.raises(UnsupportedDocument, match="empty"):
        validate(b"", "empty.pdf")


def test_validate_rejects_non_pdf():
    with pytest.raises(UnsupportedDocument, match="not a PDF"):
        validate(b"MZ\x90\x00 this is an exe", "payload.pdf")


def test_validate_rejects_oversized(monkeypatch):
    monkeypatch.setattr("src.ingestion.parser.MAX_UPLOAD_BYTES", 10)
    with pytest.raises(UnsupportedDocument, match="over the"):
        validate(make_pdf(1), "big.pdf")


def test_validate_rejects_too_many_pages(monkeypatch):
    monkeypatch.setattr("src.ingestion.parser.MAX_PDF_PAGES", 1)
    with pytest.raises(UnsupportedDocument, match="pages"):
        validate(make_pdf(3), "long.pdf")


def test_inspect_pdf_reports_pages():
    pages, rtl = inspect_pdf(make_pdf(4))
    assert pages == 4
    assert rtl is False


@pytest.mark.docling
def test_parse_produces_elements_and_markdown():
    from src.ingestion.parser import parse

    parsed = parse(
        make_pdf(1, "Attention is all you need. " * 20),
        source="sample.pdf",
        document_id="doc1",
        user_id="user1",
        describe_pictures=False,
    )

    assert parsed.n_pages == 1
    assert parsed.rtl is False
    assert parsed.elements
    assert any(e.kind is ElementKind.TEXT and e.text for e in parsed.elements)
    assert "<!--e:" in parsed.markdown
    assert all(e.self_ref for e in parsed.elements)
