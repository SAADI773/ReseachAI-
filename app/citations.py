"""Citation formatting for ResearchAI (Member 1).

Turns a paper (the common dictionary format from search.py) into a
reference in BibTeX, APA or IEEE style, and saves citations in SQLite.

Main functions:
    format_citation(paper, style)                  -> one citation text
    export_bibliography(papers, style)             -> a whole reference list
    save_citation(paper_id, style, session_id)     -> format and save in the database
    get_bibliography(session_id, style)            -> reference list of a saved session
    remove_citation(paper_id, session_id)          -> remove a paper from a bibliography

Known limit: names arrive as "First Last". If a surname has two words
(for example "Espinosa Anke") the code cannot always know, except for
common particles like van, von, de, bin, al.
"""
import re
import unicodedata

try:  # when imported as part of the package (uvicorn app.main:app)
    from app.search import get_connection, get_paper, save_papers
except ImportError:  # when run directly: python app\citations.py
    from search import get_connection, get_paper, save_papers

SUPPORTED_STYLES = ("bibtex", "apa", "ieee")

# Small words that belong to the surname: "Ludwig van Beethoven"
NAME_PARTICLES = {
    "van", "von", "der", "den", "de", "del", "della", "di", "da", "do", "dos",
    "du", "la", "le", "bin", "ibn", "al", "el", "ter", "ten", "st", "saint",
}


# ---------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------
def _split_name(full_name):
    """Split 'Ada Lovelace' or 'Lovelace, Ada' into (last, [given names])."""
    full_name = " ".join((full_name or "").split())
    if not full_name:
        return "", []
    if "," in full_name:
        last, given = full_name.split(",", 1)
        return last.strip(), given.split()

    parts = full_name.split()
    index = len(parts) - 1
    while index > 0 and parts[index - 1].lower() in NAME_PARTICLES:
        index -= 1
    return " ".join(parts[index:]), parts[:index]


def _initials(given_names):
    """['Ada', 'Jean-Paul'] -> 'A. J.-P.'"""
    result = []
    for name in given_names:
        pieces = [p for p in name.replace(".", "").split("-") if p]
        if pieces:
            result.append("-".join(p[0].upper() + "." for p in pieces))
    return " ".join(result)


def _year(paper):
    return str(paper["year"]) if paper.get("year") else "n.d."


def _title(paper):
    return " ".join((paper.get("title") or "Untitled").split())


def _link(paper):
    """Best link: DOI link first, otherwise the paper URL."""
    doi = (paper.get("doi") or "").strip()
    if doi:
        if doi.lower().startswith("http"):
            return doi
        return "https://doi.org/" + doi
    return (paper.get("url") or "").strip()


def _arxiv_id(paper):
    """Return the arXiv id (like 2506.06962) or an empty text."""
    paper_id = paper.get("paper_id") or ""
    if paper_id.startswith("arxiv:"):
        return paper_id[len("arxiv:"):]
    return ""


def _end_with_period(text):
    text = text.strip()
    if text and text[-1] not in ".?!":
        return text + "."
    return text


def _ascii_lower(text):
    """'Müller' -> 'muller' (only letters and numbers are kept)."""
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", text.lower())


# ---------------------------------------------------------------
# APA
# ---------------------------------------------------------------
def _apa_author(name):
    last, given = _split_name(name)
    initials = _initials(given)
    return f"{last}, {initials}" if initials else last


def _apa_authors(authors):
    names = [_apa_author(a) for a in authors if a and a.strip()]
    if not names:
        return "Unknown author"
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]}, & {names[1]}"
    if len(names) > 20:
        return ", ".join(names[:19]) + ", . . . " + names[-1]
    return ", ".join(names[:-1]) + ", & " + names[-1]


def format_apa(paper):
    authors = _apa_authors(paper.get("authors") or [])
    parts = [_end_with_period(authors), f"({_year(paper)}).", _end_with_period(_title(paper))]
    if paper.get("source") == "arxiv":
        parts.append("arXiv.")
    link = _link(paper)
    if link:
        parts.append(link)
    return " ".join(parts)


# ---------------------------------------------------------------
# IEEE
# ---------------------------------------------------------------
def _ieee_author(name):
    last, given = _split_name(name)
    initials = _initials(given)
    return f"{initials} {last}" if initials else last


def _ieee_authors(authors):
    names = [_ieee_author(a) for a in authors if a and a.strip()]
    if not names:
        return "Unknown author"
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    if len(names) > 6:
        return f"{names[0]} et al."
    return ", ".join(names[:-1]) + ", and " + names[-1]


def format_ieee(paper, number=None):
    authors = _ieee_authors(paper.get("authors") or [])
    title = _title(paper)
    arxiv_id = _arxiv_id(paper)

    text = f'{authors}, "{title},"'
    if arxiv_id:
        text += f" arXiv:{arxiv_id},"
    text += " " + _end_with_period(_year(paper))  # "2023." or "n.d." (no double dot)
    link = _link(paper)
    if link:
        text += f" [Online]. Available: {link}"

    if number is not None:
        text = f"[{number}] {text}"
    return text


# ---------------------------------------------------------------
# BibTeX
# ---------------------------------------------------------------
def _bibtex_escape(text):
    """Escape characters that have a special meaning in BibTeX."""
    for char in ("&", "%", "$", "#", "_"):
        text = text.replace(char, "\\" + char)
    return text


def make_bibtex_key(paper):
    """Make a key like 'lewis2020retrieval' from author, year and title."""
    authors = paper.get("authors") or []
    last = _ascii_lower(_split_name(authors[0])[0]) if authors else "unknown"
    year = str(paper["year"]) if paper.get("year") else "nd"
    skip = {"a", "an", "the", "on", "of", "for", "and", "in", "to"}
    words = [w for w in re.findall(r"[A-Za-z0-9]+", _title(paper)) if w.lower() not in skip]
    first_word = _ascii_lower(words[0]) if words else "paper"
    return f"{last or 'unknown'}{year}{first_word}"


def format_bibtex(paper, key=None):
    key = key or make_bibtex_key(paper)
    authors = [a for a in (paper.get("authors") or []) if a and a.strip()]

    bib_authors = []
    for name in authors:
        last, given = _split_name(name)
        bib_authors.append(f"{last}, {' '.join(given)}" if given else last)

    lines = [f"@misc{{{key},"]
    lines.append(f"  title = {{{{{_bibtex_escape(_title(paper))}}}}},")
    if bib_authors:
        lines.append(f"  author = {{{_bibtex_escape(' and '.join(bib_authors))}}},")
    if paper.get("year"):
        lines.append(f"  year = {{{paper['year']}}},")
    doi = (paper.get("doi") or "").strip()
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    url = (paper.get("url") or "").strip()
    if url:
        lines.append(f"  url = {{{url}}},")
    arxiv_id = _arxiv_id(paper)
    if arxiv_id:
        lines.append(f"  eprint = {{{arxiv_id}}},")
        lines.append("  archivePrefix = {arXiv},")
    lines.append("}")
    return "\n".join(lines)


# ---------------------------------------------------------------
# Main functions used by other members
# ---------------------------------------------------------------
def _check_style(style):
    style = (style or "").lower().strip()
    if style not in SUPPORTED_STYLES:
        raise ValueError(
            f"Unknown citation style '{style}'. Use one of: {', '.join(SUPPORTED_STYLES)}"
        )
    return style


def format_citation(paper, style="apa"):
    """Return one citation text for `paper` in the chosen style."""
    style = _check_style(style)
    if style == "apa":
        return format_apa(paper)
    if style == "ieee":
        return format_ieee(paper)
    return format_bibtex(paper)


def export_bibliography(papers, style="apa"):
    """Return a whole reference list (one text) for a list of papers."""
    style = _check_style(style)
    if not papers:
        return ""

    if style == "apa":
        entries = sorted((format_apa(p) for p in papers), key=str.lower)
        return "\n\n".join(entries)

    if style == "ieee":
        entries = [format_ieee(p, number=i) for i, p in enumerate(papers, start=1)]
        return "\n\n".join(entries)

    # BibTeX: make sure every key is unique (add a, b, c ... if repeated)
    used = set()
    entries = []
    for paper in papers:
        base = make_bibtex_key(paper)
        key = base
        letter = 0
        while key in used:
            key = base + chr(ord("a") + letter)
            letter += 1
        used.add(key)
        entries.append(format_bibtex(paper, key=key))
    return "\n\n".join(entries)


# ---------------------------------------------------------------
# SQLite: save and read citations (the table `citations` in schema.sql)
# session_id can be None (a bibliography that is not tied to a session).
# If session_id is a number, that session must exist in `sessions`.
# ---------------------------------------------------------------
def save_citation(paper_id, style="apa", session_id=None, connection=None):
    """Format the saved paper and save its citation. Saving again updates it.

    The paper must already be saved (save_papers in search.py).
    Returns the citation text, or None if the paper is not in the database.
    """
    style = _check_style(style)
    own_connection = connection is None
    connection = connection or get_connection()
    try:
        paper = get_paper(paper_id, connection)
        if paper is None:
            return None
        text = format_citation(paper, style)

        existing = connection.execute(
            "SELECT citation_id FROM citations WHERE paper_id = ? AND style = ? AND session_id IS ?",
            (paper_id, style, session_id),
        ).fetchone()
        if existing:
            connection.execute(
                "UPDATE citations SET citation_text = ? WHERE citation_id = ?",
                (text, existing["citation_id"]),
            )
        else:
            connection.execute(
                "INSERT INTO citations (session_id, paper_id, style, citation_text) VALUES (?, ?, ?, ?)",
                (session_id, paper_id, style, text),
            )
        connection.commit()
        return text
    finally:
        if own_connection:
            connection.close()


def get_bibliography(session_id=None, style="apa", connection=None):
    """Return the reference list of a session in the chosen style (text).

    All papers cited in this session are included, in the order they were added.
    """
    style = _check_style(style)
    own_connection = connection is None
    connection = connection or get_connection()
    try:
        rows = connection.execute(
            "SELECT paper_id FROM citations WHERE session_id IS ? "
            "GROUP BY paper_id ORDER BY MIN(citation_id)",
            (session_id,),
        ).fetchall()
        papers = [get_paper(row["paper_id"], connection) for row in rows]
    finally:
        if own_connection:
            connection.close()
    return export_bibliography([p for p in papers if p], style)


def remove_citation(paper_id, session_id=None, connection=None):
    """Remove a paper from a session's bibliography. Returns how many rows were removed."""
    own_connection = connection is None
    connection = connection or get_connection()
    try:
        cursor = connection.execute(
            "DELETE FROM citations WHERE paper_id = ? AND session_id IS ?",
            (paper_id, session_id),
        )
        connection.commit()
        return cursor.rowcount
    finally:
        if own_connection:
            connection.close()


# ---------------------------------------------------------------
# Quick manual test: python app\citations.py
# ---------------------------------------------------------------
if __name__ == "__main__":
    sample_papers = [
        {
            "paper_id": "arxiv:2309.15217",
            "title": "Ragas: Automated Evaluation of Retrieval Augmented Generation",
            "authors": ["Shahul Es", "Jithin James", "Luis Espinosa Anke", "Steven Schockaert"],
            "year": 2023,
            "abstract": "",
            "url": "https://arxiv.org/abs/2309.15217",
            "doi": "",
            "source": "arxiv",
            "citation_count": 0,
        },
        {
            "paper_id": "s2:abc123",
            "title": "Attention Is All You Need",
            "authors": ["Ashish Vaswani", "Noam Shazeer"],
            "year": 2017,
            "abstract": "",
            "url": "https://www.semanticscholar.org/paper/abc123",
            "doi": "10.5555/3295222.3295349",
            "source": "semantic_scholar",
            "citation_count": 100000,
        },
        {
            "paper_id": "s2:nodata",
            "title": "A paper with missing details",
            "authors": [],
            "year": None,
            "abstract": "",
            "url": "",
            "doi": "",
            "source": "semantic_scholar",
            "citation_count": 0,
        },
        {
            "paper_id": "s2:particle",
            "title": "A test of surname particles",
            "authors": ["Ludwig van Beethoven"],
            "year": 1824,
            "abstract": "",
            "url": "",
            "doi": "",
            "source": "semantic_scholar",
            "citation_count": 0,
        },
    ]

    # Test 1: formatting (no database, no internet)
    for style in SUPPORTED_STYLES:
        print(f"===== {style.upper()} (first paper) =====")
        print(format_citation(sample_papers[0], style))
        print()

    print("===== APA bibliography (all papers, sorted) =====")
    print(export_bibliography(sample_papers, "apa"))
    print()
    print("===== IEEE bibliography (numbered) =====")
    print(export_bibliography(sample_papers, "ieee"))
    print()

    try:
        format_citation(sample_papers[0], "mla")
    except ValueError as error:
        print("Wrong style test OK:", error)

    # Test 2: database (temporary database in memory, no internet)
    test_db = get_connection(":memory:")
    save_papers(sample_papers, test_db)
    test_db.execute("INSERT INTO sessions (title) VALUES ('Test session')")
    test_db.commit()
    session = 1

    print("\n===== DATABASE TEST =====")
    save_citation("arxiv:2309.15217", "apa", session, test_db)
    save_citation("s2:abc123", "apa", session, test_db)
    save_citation("s2:abc123", "ieee", session, test_db)
    save_citation("s2:abc123", "apa", session, test_db)  # again: must NOT create a copy
    print("Unknown paper returns:", save_citation("nope:0", "apa", session, test_db))
    count = test_db.execute("SELECT COUNT(*) FROM citations").fetchone()[0]
    print(f"Rows in citations: {count} (expected 3)")
    print("\nBibliography of session 1 (IEEE):")
    print(get_bibliography(session, "ieee", test_db))
    print("\nRemoved:", remove_citation("s2:abc123", session, test_db), "rows (expected 2)")
    print("Papers left in bibliography:", get_bibliography(session, "apa", test_db).count("(20"), "(expected 1)")
    test_db.close()