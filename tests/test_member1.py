"""Tests for Member 1's files: app/search.py and app/citations.py.

Run from the project folder:  pytest tests/test_member1.py -v
No internet is needed: web requests are replaced with fake answers,
and the database is a temporary one in memory.
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import citations, search  # noqa: E402


def make_paper(**changes):
    """A complete paper dictionary. Change any field you need."""
    paper = {
        "paper_id": "arxiv:2309.15217",
        "title": "Ragas: Automated Evaluation of Retrieval Augmented Generation",
        "authors": ["Shahul Es", "Jithin James"],
        "year": 2023,
        "abstract": "We evaluate retrieval augmented generation.",
        "url": "https://arxiv.org/abs/2309.15217",
        "doi": "",
        "source": "arxiv",
        "citation_count": 0,
    }
    paper.update(changes)
    return paper


@pytest.fixture
def db():
    """A temporary database in memory with a session (id 1)."""
    connection = search.get_connection(":memory:")
    connection.execute("INSERT INTO sessions (title) VALUES ('Test session')")
    connection.commit()
    yield connection
    connection.close()


# ---------------------------------------------------------------
# search.py: normalizing
# ---------------------------------------------------------------
def test_normalize_semantic_scholar_handles_missing_fields():
    item = {"paperId": "abc", "title": " A title ", "authors": [{"name": "Ada Lovelace"}, {}],
            "year": None, "abstract": None, "url": None, "externalIds": None, "citationCount": None}
    paper = search._normalize_semantic_scholar(item)
    assert paper["paper_id"] == "s2:abc"
    assert paper["title"] == "A title"
    assert paper["authors"] == ["Ada Lovelace"]
    assert paper["doi"] == ""
    assert paper["citation_count"] == 0
    assert paper["source"] == "semantic_scholar"


def test_normalize_arxiv_removes_version_and_cleans_text():
    xml = (
        '<entry xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">'
        "<id>http://arxiv.org/abs/2309.15217v2</id>"
        "<title>Ragas:\n  Automated   Evaluation</title>"
        "<summary>Short\n summary.</summary>"
        "<published>2023-09-26T10:00:00Z</published>"
        "<author><name>Shahul Es</name></author>"
        "</entry>"
    )
    paper = search._normalize_arxiv(ET.fromstring(xml))
    assert paper["paper_id"] == "arxiv:2309.15217"
    assert paper["title"] == "Ragas: Automated Evaluation"
    assert paper["abstract"] == "Short summary."
    assert paper["year"] == 2023
    assert paper["authors"] == ["Shahul Es"]
    assert paper["url"] == "https://arxiv.org/abs/2309.15217"


# ---------------------------------------------------------------
# search.py: duplicates, ranking, main search
# ---------------------------------------------------------------
def test_remove_duplicates_same_title_merges_details():
    a = make_paper(paper_id="s2:1", title="Attention Is All You Need", doi="10.1/abc",
                   abstract="", citation_count=100, source="semantic_scholar")
    b = make_paper(paper_id="arxiv:1", title="Attention is all you need!", doi="",
                   abstract="Transformers.", citation_count=0)
    result = search.remove_duplicates([a, b])
    assert len(result) == 1
    assert result[0]["abstract"] == "Transformers."
    assert result[0]["citation_count"] == 100


def test_remove_duplicates_same_doi():
    a = make_paper(paper_id="s2:1", title="First title", doi="10.1/ABC")
    b = make_paper(paper_id="arxiv:1", title="Completely different title", doi="10.1/abc")
    assert len(search.remove_duplicates([a, b])) == 1


def test_remove_duplicates_keeps_different_papers():
    a = make_paper(paper_id="a", title="One paper")
    b = make_paper(paper_id="b", title="Another paper")
    assert len(search.remove_duplicates([a, b])) == 2


def test_rank_puts_best_match_first():
    off_topic = make_paper(paper_id="x", title="Cooking pasta", abstract="Boil water.")
    on_topic = make_paper(paper_id="y", title="Retrieval augmented generation survey",
                          abstract="retrieval augmented generation methods")
    ranked = search.rank_papers([off_topic, on_topic], "retrieval augmented generation")
    assert ranked[0]["paper_id"] == "y"


def test_search_papers_empty_query_returns_empty():
    assert search.search_papers("   ") == []


def test_search_papers_works_when_semantic_scholar_fails(monkeypatch):
    monkeypatch.setattr(search, "search_semantic_scholar", lambda query, limit: [])
    monkeypatch.setattr(search, "search_arxiv", lambda query, limit: [make_paper()])
    result = search.search_papers("retrieval augmented generation", limit=5)
    assert [p["paper_id"] for p in result] == ["arxiv:2309.15217"]


def test_search_papers_respects_limit(monkeypatch):
    many = [make_paper(paper_id=f"arxiv:{i}", title=f"Paper number {i}") for i in range(8)]
    monkeypatch.setattr(search, "search_semantic_scholar", lambda query, limit: [])
    monkeypatch.setattr(search, "search_arxiv", lambda query, limit: many)
    assert len(search.search_papers("paper", limit=3)) == 3


# ---------------------------------------------------------------
# search.py: database
# ---------------------------------------------------------------
def test_save_papers_twice_makes_no_copies(db):
    paper = make_paper()
    assert search.save_papers([paper], db) == 1
    search.save_papers([paper], db)
    assert len(search.list_saved_papers(connection=db)) == 1


def test_get_paper_returns_authors_as_list(db):
    search.save_papers([make_paper()], db)
    loaded = search.get_paper("arxiv:2309.15217", db)
    assert loaded["authors"] == ["Shahul Es", "Jithin James"]
    assert loaded["year"] == 2023
    assert "saved_at" not in loaded


def test_get_paper_missing_returns_none(db):
    assert search.get_paper("nope:0", db) is None


def test_save_papers_skips_paper_without_id_or_title(db):
    bad = [make_paper(paper_id=""), make_paper(paper_id="arxiv:9", title="")]
    assert search.save_papers(bad, db) == 0


def test_saving_again_keeps_old_details_and_higher_citations(db):
    search.save_papers([make_paper(abstract="Old abstract", citation_count=50)], db)
    search.save_papers([make_paper(abstract="", citation_count=0)], db)
    loaded = search.get_paper("arxiv:2309.15217", db)
    assert loaded["abstract"] == "Old abstract"
    assert loaded["citation_count"] == 50


# ---------------------------------------------------------------
# citations.py: formatting
# ---------------------------------------------------------------
def test_apa_format():
    text = citations.format_citation(make_paper(), "apa")
    assert text.startswith("Es, S., & James, J. (2023).")
    assert "arXiv." in text and text.endswith("https://arxiv.org/abs/2309.15217")


def test_ieee_format_and_missing_year_has_no_double_dot():
    text = citations.format_citation(make_paper(year=None, url=""), "ieee")
    assert text.startswith('S. Es and J. James, "Ragas')
    assert text.endswith("n.d.") and not text.endswith("..")


def test_bibtex_format_and_key():
    text = citations.format_citation(make_paper(), "bibtex")
    assert text.startswith("@misc{es2023ragas,")
    assert "eprint = {2309.15217}" in text


def test_missing_authors_and_year_do_not_crash():
    paper = make_paper(authors=[], year=None)
    assert "Unknown author" in citations.format_citation(paper, "apa")
    assert "n.d." in citations.format_citation(paper, "apa")


def test_surname_particle():
    paper = make_paper(authors=["Ludwig van Beethoven"])
    assert citations.format_citation(paper, "apa").startswith("van Beethoven, L.")


def test_wrong_style_raises_value_error():
    with pytest.raises(ValueError):
        citations.format_citation(make_paper(), "mla")


def test_export_bibliography_ieee_is_numbered():
    papers = [make_paper(), make_paper(paper_id="arxiv:2", title="Second paper")]
    text = citations.export_bibliography(papers, "ieee")
    assert "[1] " in text and "[2] " in text


def test_export_bibliography_bibtex_keys_are_unique():
    papers = [make_paper(), make_paper(paper_id="arxiv:2")]
    text = citations.export_bibliography(papers, "bibtex")
    assert "@misc{es2023ragas," in text and "@misc{es2023ragasa," in text


# ---------------------------------------------------------------
# citations.py: database
# ---------------------------------------------------------------
def test_save_citation_needs_saved_paper(db):
    assert citations.save_citation("nope:0", "apa", 1, db) is None


def test_save_citation_twice_makes_no_copy(db):
    search.save_papers([make_paper()], db)
    citations.save_citation("arxiv:2309.15217", "apa", 1, db)
    citations.save_citation("arxiv:2309.15217", "apa", 1, db)
    assert db.execute("SELECT COUNT(*) FROM citations").fetchone()[0] == 1


def test_save_citation_without_session_makes_no_copy(db):
    search.save_papers([make_paper()], db)
    citations.save_citation("arxiv:2309.15217", "apa", None, db)
    citations.save_citation("arxiv:2309.15217", "apa", None, db)
    assert db.execute("SELECT COUNT(*) FROM citations").fetchone()[0] == 1


def test_get_bibliography_and_remove(db):
    search.save_papers([make_paper(), make_paper(paper_id="arxiv:2", title="Second paper")], db)
    citations.save_citation("arxiv:2309.15217", "apa", 1, db)
    citations.save_citation("arxiv:2", "ieee", 1, db)
    text = citations.get_bibliography(1, "ieee", db)
    assert "[1] " in text and "[2] " in text
    assert citations.remove_citation("arxiv:2", 1, db) == 1
    assert "Second paper" not in citations.get_bibliography(1, "apa", db)


def test_bibliographies_of_different_sessions_are_separate(db):
    db.execute("INSERT INTO sessions (title) VALUES ('Second session')")
    db.commit()
    search.save_papers([make_paper()], db)
    citations.save_citation("arxiv:2309.15217", "apa", 1, db)
    assert citations.get_bibliography(2, "apa", db) == ""