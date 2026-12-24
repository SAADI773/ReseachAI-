"""Tests for app/pdf_qa.py (Member 2). No internet or LLM needed."""
import io
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import pdf_qa, search  # noqa: E402


def make_pdf(pages):
    """Build a tiny real PDF: one page per string ('' = page without text)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 10 Tf 20 700 Td ({text}) Tj ET" if text else ""
        number = len(objects) + 1
        kids.append(f"{number} 0 R")
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {number + 1} 0 R >>")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"

    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


SAMPLE = make_pdf(["Transformers use self attention to model sequences.",
                   "We evaluate on the SQuAD dataset and report F1 scores."])


@pytest.fixture
def db():
    connection = search.get_connection(":memory:")
    connection.execute("INSERT INTO sessions (title) VALUES ('One')")
    connection.execute("INSERT INTO sessions (title) VALUES ('Two')")
    connection.commit()
    yield connection
    connection.close()


def count(db, table):
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_extract_pages():
    pages = pdf_qa.extract_pages(SAMPLE)
    assert len(pages) == 2
    assert "self attention" in pages[0] and "SQuAD" in pages[1]


def test_chunking_overlaps_and_keeps_pages():
    words = [f"word{i:03d}" for i in range(100)]
    chunks = pdf_qa.chunk_pages([" ".join(words), "", "last page"], chunk_size=100, overlap=30)
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))
    assert all(len(c["text"]) <= 100 for c in chunks)
    assert chunks[-1]["page_number"] == 3
    first_page = [c["text"].split() for c in chunks if c["page_number"] == 1]
    assert all(set(a) & set(b) for a, b in zip(first_page, first_page[1:]))
    assert {w for piece in first_page for w in piece} == set(words)  # no cut words, none lost


def test_chunking_long_word_and_bad_settings():
    assert len(pdf_qa.chunk_pages(["x" * 250], chunk_size=100, overlap=20)) == 3
    with pytest.raises(ValueError):
        pdf_qa.chunk_pages(["text"], chunk_size=100, overlap=100)


def test_ingest_saves_rows_and_skips_duplicates(db, tmp_path):
    path = tmp_path / "paper.pdf"
    path.write_bytes(SAMPLE)
    first = pdf_qa.ingest_pdf(path, session_id=1, connection=db)
    again = pdf_qa.ingest_pdf(io.BytesIO(SAMPLE), session_id=1, connection=db)
    assert first["filename"] == "paper.pdf" and first["page_count"] == 2
    assert again["duplicate"] and again["document_id"] == first["document_id"]
    assert count(db, "documents") == 1 and count(db, "chunks") == first["chunk_count"] == 2


def test_partly_scanned_pdf_reports_empty_pages(db):
    info = pdf_qa.ingest_pdf(make_pdf(["", "Some real text"]), session_id=1, connection=db)
    assert info["empty_page_count"] == 1


@pytest.mark.parametrize("data, error", [
    (b"", pdf_qa.InvalidPDFError),
    (b"hello, not a pdf", pdf_qa.InvalidPDFError),
    (b"%PDF-1.4\nbroken", pdf_qa.InvalidPDFError),
    (make_pdf([""]), pdf_qa.NoTextError),
])
def test_bad_pdfs_save_nothing(db, data, error):
    with pytest.raises(error):
        pdf_qa.ingest_pdf(data, connection=db)
    assert count(db, "documents") == 0


def test_password_protected_pdf(db):
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(SAMPLE)))
    writer.encrypt("secret", algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    with pytest.raises(pdf_qa.EncryptedPDFError):
        pdf_qa.ingest_pdf(out.getvalue(), connection=db)


def test_unknown_session(db):
    with pytest.raises(ValueError):
        pdf_qa.ingest_pdf(SAMPLE, session_id=99, connection=db)


def test_ranking_puts_best_chunk_first():
    chunks = [{"text": "Cooking pasta needs boiling water."},
              {"text": "Attention is used in many models."},
              {"text": "Self attention layers: attention weights every token."}]
    ranked = pdf_qa.rank_chunks("How do self attention layers work?", chunks)
    assert ranked[0]["text"].startswith("Self attention")
    assert len(ranked) == 2


def test_answer_has_traceable_citations(db):
    info = pdf_qa.ingest_pdf(SAMPLE, "p.pdf", session_id=1, connection=db)
    result = pdf_qa.answer_pdf_question(1, "Which dataset do they evaluate on?", connection=db)
    top = result["citations"][0]
    assert result["status"] == "context_ready" and result["answer"] is None
    assert top["document_id"] == info["document_id"] and top["page"] == 2
    row = db.execute("SELECT text FROM chunks WHERE chunk_id = ?", (top["chunk_id"],)).fetchone()
    assert "SQuAD" in row["text"] and "SQuAD" in result["prompt"][1]["content"]


def test_llm_function_is_used(db):
    pdf_qa.ingest_pdf(SAMPLE, session_id=1, connection=db)
    result = pdf_qa.answer_pdf_question(1, "self attention", llm=lambda m: "Yes [1]", connection=db)
    assert result["status"] == "answered" and result["answer"] == "Yes [1]"


def test_no_match_no_documents_and_session_isolation(db):
    info = pdf_qa.ingest_pdf(SAMPLE, session_id=1, connection=db)

    def ask(session, question, **extra):
        return pdf_qa.answer_pdf_question(session, question, connection=db, **extra)["status"]

    assert ask(1, "quantum chromodynamics gluons") == "no_match"
    assert ask(2, "self attention") == "no_documents"
    assert ask(2, "self attention", doc_ids=[info["document_id"]]) == "no_documents"
    assert ask(1, "self attention", doc_ids=[]) == "no_documents"
    with pytest.raises(ValueError):
        ask(1, "   ")


def test_old_database_is_upgraded(db):
    db.execute("ALTER TABLE documents DROP COLUMN file_hash")
    assert pdf_qa.ingest_pdf(SAMPLE, connection=db)["chunk_count"] == 2
