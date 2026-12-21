"""Paper search for ResearchAI (Member 1).

Part 1: Semantic Scholar search.
Part 2: arXiv search.
Part 3: remove repeats, rank, and the main search_papers function.
Part 4: save and read papers in SQLite (uses data/schema.sql).
Every paper is returned in one common format (a dictionary) so the
other modules can use it without caring where it came from.
"""
import json
import math
import os
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

TIMEOUT_SECONDS = 20
MAX_RETRIES = 4

# ---------------------------------------------------------------
# Semantic Scholar
# ---------------------------------------------------------------
SEMANTIC_SCHOLAR_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
SEMANTIC_SCHOLAR_FIELDS = "paperId,title,authors,year,abstract,url,externalIds,citationCount"


def _normalize_semantic_scholar(item):
    """Turn one Semantic Scholar result into our common paper format."""
    external_ids = item.get("externalIds") or {}
    authors = [a.get("name", "") for a in (item.get("authors") or []) if a.get("name")]
    return {
        "paper_id": "s2:" + str(item.get("paperId", "")),
        "title": (item.get("title") or "").strip(),
        "authors": authors,
        "year": item.get("year"),
        "abstract": (item.get("abstract") or "").strip(),
        "url": item.get("url") or "",
        "doi": external_ids.get("DOI") or "",
        "source": "semantic_scholar",
        "citation_count": item.get("citationCount") or 0,
    }


def search_semantic_scholar(query, limit=10):
    """Search Semantic Scholar. Returns a list of papers (can be empty)."""
    params = {
        "query": query,
        "limit": limit,
        "fields": SEMANTIC_SCHOLAR_FIELDS,
    }
    headers = {}
    api_key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY")
    if api_key:
        headers["x-api-key"] = api_key

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(
                SEMANTIC_SCHOLAR_URL,
                params=params,
                headers=headers,
                timeout=TIMEOUT_SECONDS,
            )
        except requests.RequestException as error:
            print(f"[search] Semantic Scholar connection problem: {error}")
            return []

        if response.status_code == 429:  # too many requests, wait and retry
            wait = 5 * attempt
            print(f"[search] Semantic Scholar is busy, waiting {wait}s...")
            time.sleep(wait)
            continue

        if response.status_code != 200:
            print(f"[search] Semantic Scholar error {response.status_code}")
            return []

        data = response.json().get("data") or []
        return [_normalize_semantic_scholar(item) for item in data]

    print("[search] Semantic Scholar did not answer after several tries.")
    return []


# ---------------------------------------------------------------
# arXiv
# ---------------------------------------------------------------
ARXIV_URL = "https://export.arxiv.org/api/query"
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"


def _normalize_arxiv(entry):
    """Turn one arXiv entry (XML) into our common paper format."""
    raw_id = (entry.findtext(ATOM + "id") or "").strip()
    short_id = raw_id.rsplit("/abs/", 1)[-1]
    short_id = re.sub(r"v\d+$", "", short_id)  # remove the version, e.g. v2

    title = " ".join((entry.findtext(ATOM + "title") or "").split())
    abstract = " ".join((entry.findtext(ATOM + "summary") or "").split())
    authors = [
        (a.findtext(ATOM + "name") or "").strip()
        for a in entry.findall(ATOM + "author")
    ]
    published = entry.findtext(ATOM + "published") or ""
    year = int(published[:4]) if published[:4].isdigit() else None

    return {
        "paper_id": "arxiv:" + short_id,
        "title": title,
        "authors": [a for a in authors if a],
        "year": year,
        "abstract": abstract,
        "url": "https://arxiv.org/abs/" + short_id,
        "doi": (entry.findtext(ARXIV_NS + "doi") or "").strip(),
        "source": "arxiv",
        "citation_count": 0,  # arXiv does not give citation counts
    }


def search_arxiv(query, limit=10):
    """Search arXiv. Returns a list of papers (can be empty)."""
    words = query.split()
    if not words:
        return []
    params = {
        "search_query": " AND ".join("all:" + w for w in words),
        "start": 0,
        "max_results": limit,
    }

    try:
        response = requests.get(ARXIV_URL, params=params, timeout=TIMEOUT_SECONDS)
    except requests.RequestException as error:
        print(f"[search] arXiv connection problem: {error}")
        return []

    if response.status_code != 200:
        print(f"[search] arXiv error {response.status_code}")
        return []

    try:
        root = ET.fromstring(response.content)
    except ET.ParseError:
        print("[search] arXiv sent an answer we could not read.")
        return []

    return [_normalize_arxiv(entry) for entry in root.findall(ATOM + "entry")]


# ---------------------------------------------------------------
# Remove repeats, rank, and the main search function
# ---------------------------------------------------------------
def _words(text):
    """Split text into lowercase words."""
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _title_key(title):
    """A simple version of the title used to spot the same paper."""
    return "".join(_words(title))


def _merge_into(keep, other):
    """Fill missing details of `keep` using the duplicate `other`."""
    if other["citation_count"] > keep["citation_count"]:
        keep["citation_count"] = other["citation_count"]
    for field in ("abstract", "doi", "url", "year"):
        if not keep[field] and other[field]:
            keep[field] = other[field]


def remove_duplicates(papers):
    """Keep one copy of each paper (same DOI or same title)."""
    result = []
    by_doi = {}
    by_title = {}

    for paper in papers:
        doi = (paper.get("doi") or "").lower().strip()
        title = _title_key(paper.get("title"))

        index = None
        if doi and doi in by_doi:
            index = by_doi[doi]
        elif title and title in by_title:
            index = by_title[title]

        if index is not None:
            _merge_into(result[index], paper)
            continue

        result.append(dict(paper))
        if doi:
            by_doi[doi] = len(result) - 1
        if title:
            by_title[title] = len(result) - 1

    return result


def rank_papers(papers, query):
    """Sort papers: best match to the query first, more citations helps."""
    query_words = set(_words(query))

    def score(paper):
        if query_words:
            in_title = len(query_words & set(_words(paper["title"])))
            in_abstract = len(query_words & set(_words(paper["abstract"])))
            relevance = (2 * in_title + in_abstract) / (3 * len(query_words))
        else:
            relevance = 0
        popularity = math.log10(1 + paper["citation_count"])
        return relevance + 0.15 * popularity

    return sorted(papers, key=score, reverse=True)


def search_papers(query, limit=10, use_semantic_scholar=True):
    """Main function: search both sources, remove repeats, rank, return top papers.

    If one source fails, the other source still gives results.
    """
    if not query or not query.strip():
        return []

    from_s2 = search_semantic_scholar(query, limit) if use_semantic_scholar else []
    from_arxiv = search_arxiv(query, limit)

    # Semantic Scholar first, because it has citation counts we want to keep.
    combined = remove_duplicates(from_s2 + from_arxiv)
    return rank_papers(combined, query)[:limit]


# ---------------------------------------------------------------
# SQLite: save and read papers
# The database file is data/researchai.db (not uploaded to GitHub).
# Use the environment variable RESEARCHAI_DB to choose another file.
# ---------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
SCHEMA_PATH = BASE_DIR / "data" / "schema.sql"
DEFAULT_DB_PATH = BASE_DIR / "data" / "researchai.db"


def get_connection(db_path=None):
    """Open the database and make sure all tables exist.

    db_path can be a file path or ":memory:" (a temporary database for tests).
    """
    path = str(db_path or os.environ.get("RESEARCHAI_DB") or DEFAULT_DB_PATH)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _row_to_paper(row):
    """Turn a database row back into our common paper format."""
    paper = dict(row)
    paper.pop("saved_at", None)
    try:
        paper["authors"] = json.loads(paper.get("authors") or "[]")
    except json.JSONDecodeError:
        paper["authors"] = []
    return paper


def save_papers(papers, connection=None):
    """Save papers in the database. If a paper already exists, update it.

    Returns how many papers were saved.
    """
    own_connection = connection is None
    connection = connection or get_connection()
    saved = 0
    try:
        for paper in papers:
            if not paper.get("paper_id") or not paper.get("title"):
                continue  # cannot save a paper without an id or a title
            connection.execute(
                """
                INSERT INTO papers
                    (paper_id, title, authors, year, abstract, url, doi, source, citation_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(paper_id) DO UPDATE SET
                    title = excluded.title,
                    authors = excluded.authors,
                    year = COALESCE(excluded.year, papers.year),
                    abstract = CASE WHEN excluded.abstract != '' THEN excluded.abstract ELSE papers.abstract END,
                    url = CASE WHEN excluded.url != '' THEN excluded.url ELSE papers.url END,
                    doi = CASE WHEN excluded.doi != '' THEN excluded.doi ELSE papers.doi END,
                    source = excluded.source,
                    citation_count = MAX(papers.citation_count, excluded.citation_count)
                """,
                (
                    paper["paper_id"],
                    paper["title"],
                    json.dumps(paper.get("authors") or [], ensure_ascii=False),
                    paper.get("year"),
                    paper.get("abstract") or "",
                    paper.get("url") or "",
                    paper.get("doi") or "",
                    paper.get("source") or "",
                    paper.get("citation_count") or 0,
                ),
            )
            saved += 1
        connection.commit()
    finally:
        if own_connection:
            connection.close()
    return saved


def get_paper(paper_id, connection=None):
    """Return one saved paper (common format), or None if it is not saved."""
    own_connection = connection is None
    connection = connection or get_connection()
    try:
        row = connection.execute(
            "SELECT * FROM papers WHERE paper_id = ?", (paper_id,)
        ).fetchone()
    finally:
        if own_connection:
            connection.close()
    return _row_to_paper(row) if row else None


def list_saved_papers(limit=50, connection=None):
    """Return the newest saved papers (a list in the common format)."""
    own_connection = connection is None
    connection = connection or get_connection()
    try:
        rows = connection.execute(
            "SELECT * FROM papers ORDER BY saved_at DESC, rowid DESC LIMIT ?", (limit,)
        ).fetchall()
    finally:
        if own_connection:
            connection.close()
    return [_row_to_paper(row) for row in rows]


# ---------------------------------------------------------------
# Quick manual test: python app\search.py
# ---------------------------------------------------------------
if __name__ == "__main__":
    # Test 1: duplicate removal with fake data (no internet needed)
    fake = [
        {"paper_id": "s2:1", "title": "Attention Is All You Need", "authors": [], "year": 2017,
         "abstract": "", "url": "", "doi": "10.1/abc", "source": "semantic_scholar", "citation_count": 100},
        {"paper_id": "arxiv:1", "title": "Attention is all you need!", "authors": [], "year": 2017,
         "abstract": "Transformers.", "url": "https://arxiv.org/abs/1", "doi": "", "source": "arxiv", "citation_count": 0},
        {"paper_id": "arxiv:2", "title": "Another paper", "authors": [], "year": 2020,
         "abstract": "", "url": "", "doi": "", "source": "arxiv", "citation_count": 0},
    ]
    unique = remove_duplicates(fake)
    print(f"Dedupe test: 3 papers in, {len(unique)} out (expected 2)")
    print(f"Merged paper kept abstract: {unique[0]['abstract']!r}, citations: {unique[0]['citation_count']}")

    # Test 2: save and read papers (temporary database in memory, no internet needed)
    test_db = get_connection(":memory:")
    count = save_papers(unique, test_db)
    save_papers(unique, test_db)  # saving again must NOT create copies
    total = len(list_saved_papers(connection=test_db))
    print(f"\nDatabase test: saved {count} papers, {total} rows after saving twice (expected 2)")
    loaded = get_paper("arxiv:2", test_db)
    print(f"Read back: {loaded['title']!r} authors={loaded['authors']} year={loaded['year']}")
    print(f"Missing paper returns: {get_paper('nope:0', test_db)}")
    test_db.close()

    # Test 3: real search (arXiv only, fast)
    print("\n--- search_papers (arXiv only) ---")
    papers = search_papers("retrieval augmented generation", limit=5, use_semantic_scholar=False)
    for paper in papers:
        print(f"- {paper['title']} ({paper['year']}) | {paper['source']} | cited {paper['citation_count']}")

    # Test 4: save the real results in the real database file
    if papers:
        print(f"\nSaved {save_papers(papers)} real papers in {DEFAULT_DB_PATH.name}")