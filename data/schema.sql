-- ResearchAI database schema (SQLite)
-- Draft by Member 1. Shared with Member 2 and Member 3.
-- Rule: you may ADD columns or tables after telling the group.
--       Never rename or delete an existing one without everyone agreeing.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------
-- sessions: one chat / research session (main user: Member 3)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sessions (
    session_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL DEFAULT 'New session',
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------
-- papers: papers found by search (main user: Member 1)
-- paper_id looks like 's2:abc123' or 'arxiv:2309.15217'
-- authors is a JSON list of names, for example ["Ada Lovelace", "Alan Turing"]
-- source is 'semantic_scholar' or 'arxiv'
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS papers (
    paper_id        TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    authors         TEXT NOT NULL DEFAULT '[]',
    year            INTEGER,
    abstract        TEXT NOT NULL DEFAULT '',
    url             TEXT NOT NULL DEFAULT '',
    doi             TEXT NOT NULL DEFAULT '',
    source          TEXT NOT NULL DEFAULT '',
    citation_count  INTEGER NOT NULL DEFAULT 0,
    saved_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_papers_doi  ON papers(doi);
CREATE INDEX IF NOT EXISTS idx_papers_year ON papers(year);

-- ---------------------------------------------------------------
-- documents: uploaded PDFs (main user: Member 2)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS documents (
    document_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   INTEGER REFERENCES sessions(session_id) ON DELETE SET NULL,
    filename     TEXT NOT NULL,
    page_count   INTEGER NOT NULL DEFAULT 0,
    uploaded_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    file_hash    TEXT NOT NULL DEFAULT ''  -- SHA-256, stops duplicate uploads
);

-- ---------------------------------------------------------------
-- chunks: small pieces of PDF text with page number (main user: Member 2)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id  INTEGER NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    chunk_index  INTEGER NOT NULL,
    page_number  INTEGER,
    text         TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);

-- ---------------------------------------------------------------
-- reviews: generated literature reviews (main user: Member 3)
-- paper_ids is a JSON list of the paper_id values used in the review
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reviews (
    review_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER REFERENCES sessions(session_id) ON DELETE SET NULL,
    topic       TEXT NOT NULL DEFAULT '',
    content     TEXT NOT NULL,
    paper_ids   TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------
-- citations: bibliography entries (main user: Member 1)
-- style is 'bibtex', 'apa' or 'ieee'
-- one paper can have one saved citation per style in a session
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS citations (
    citation_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id     INTEGER REFERENCES sessions(session_id) ON DELETE CASCADE,
    paper_id       TEXT NOT NULL REFERENCES papers(paper_id) ON DELETE CASCADE,
    style          TEXT NOT NULL CHECK (style IN ('bibtex', 'apa', 'ieee')),
    citation_text  TEXT NOT NULL,
    created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (session_id, paper_id, style)
);

CREATE INDEX IF NOT EXISTS idx_citations_session ON citations(session_id);