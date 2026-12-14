# ResearchAI

An AI-powered research assistant that streamlines academic literature review. Combines multi-source paper search, PDF question answering, automated literature review generation, and citation management.

---

## Overview

Academic research faces three compounding problems: the exponential growth of publications makes staying current impossible, literature review remains labor-intensive, and researchers juggle multiple disconnected tools that reduce overall productivity [citation:6]. ResearchAI addresses these gaps by integrating paper discovery, document analysis, and synthesis into a single workflow.

The system is designed as a modular client-server platform. It integrates external academic databases (Semantic Scholar, arXiv) for paper search, processes uploaded PDFs for question answering, and uses large language models to generate structured literature reviews with accurate citations.

---

## Problem

- **Information overload**: The volume of published research makes manual tracking infeasible.
- **Fragmented toolchain**: Researchers switch between search engines, PDF readers, note-taking apps, and citation managers, losing context at each step.
- **Manual synthesis**: Literature review is labor-intensive, particularly the synthesis phase where findings across papers must be compared and reconciled.
- **Privacy concerns**: Cloud-based AI tools raise data privacy issues for unpublished research [citation:6].

---

## Solution

ResearchAI provides four integrated capabilities:

1. **Multi-source paper search** — queries Semantic Scholar and arXiv simultaneously, deduplicates results, and ranks by relevance and citation count.
2. **PDF document Q&A** — users upload papers and ask natural-language questions; the system retrieves relevant passages and generates grounded answers with source citations.
3. **Automated literature review** — synthesizes selected papers into a structured review with sections for methodology, key findings, contradictions, and research gaps.
4. **Citation management** — generates formatted citations and maintains a persistent knowledge base across sessions.

---

## Features

- Multi-source academic paper search (Semantic Scholar, arXiv)
- PDF upload and document-grounded question answering
- Automated structured literature review generation
- Citation formatting and bibliography management
- Persistent chat sessions and knowledge base (SQLite)
- Modular architecture with RESTful API endpoints
- Self-hostable, open-source deployment

---

## Architecture

```
┌──────────────────┐     ┌──────────────────────┐     ┌─────────────────────┐
│  Frontend        │────▶│  Flask/FastAPI       │────▶│  LLM Inference      │
│  (HTML/CSS/JS    │     │  Backend             │     │  (Groq LLaMA /      │
│   or React)      │◀────│  - 12 REST endpoints │◀────│   OpenAI-compatible)│
└──────────────────┘     └──────────┬───────────┘     └─────────────────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
          ┌─────────────┐  ┌─────────────┐  ┌─────────────┐
          │ Semantic    │  │ arXiv API   │  │ SQLite      │
          │ Scholar API │  │             │  │ (sessions,  │
          └─────────────┘  └─────────────┘  │  knowledge) │
                                            └─────────────┘
```

**Components:**

- **Frontend** — chat interface, paper search, PDF upload, review viewer
- **Backend** — Flask/FastAPI service handling document processing, search orchestration, and LLM communication
- **LLM Layer** — Groq LLaMA-3.3-70B (or any OpenAI-compatible endpoint) for chat and review generation
- **Storage** — SQLite for chat sessions, uploaded documents, and the knowledge base
- **External APIs** — Semantic Scholar and arXiv for paper discovery; PyPDF2 for PDF text extraction

---

## Quick Start

```bash
git clone https://github.com/<your-username>/researchai.git
cd researchai
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Add your API keys to `.env` (Groq or OpenAI-compatible endpoint), then run:

```bash
uvicorn app.main:app --reload
```

Open `http://localhost:8000/docs` for the API interface, or launch the frontend:

```bash
streamlit run frontend/app.py
```

---

## Project Structure

```
researchai/
├── app/
│   ├── main.py              # FastAPI/Flask entrypoint
│   ├── search.py            # Semantic Scholar + arXiv integration
│   ├── pdf_qa.py            # PDF parsing, chunking, retrieval
│   ├── review.py            # Literature review generation
│   └── citations.py         # Citation formatting
├── frontend/
│   └── app.py               # Streamlit interface
├── data/
│   └── schema.sql           # SQLite schema
├── tests/
│   └── test_api.py
├── requirements.txt
├── .env.example
└── README.md
```

---

## Evaluation Metrics

| Metric | Description |
|--------|-------------|
| Answer correctness | Fraction of Q&A responses verified as accurate against source documents |
| Citation accuracy | Fraction of generated citations that match the referenced paper |
| Time saved | Reduction in literature review time compared to manual workflow |
| User satisfaction | System Usability Scale (SUS) and Net Promoter Score (NPS) |

Reference benchmarks from a similar implementation report 86.3 average answer correctness, 78.5% time saved across common research tasks, and a SUS score of 81.3 [citation:6].

---

## Roadmap

- [x] v0.1 — paper search via Semantic Scholar and arXiv
- [x] v0.2 — PDF upload and document-grounded Q&A
- [ ] v0.3 — automated literature review generation with citations
- [ ] v0.4 — citation management and bibliography export
- [ ] v0.5 — OCR support for scanned PDFs and semantic chunking
- [ ] v1.0 — multi-user collaboration and paper recommendation engine

---

## Limitations

- PDF processing quality is limited for scanned documents, figures, and equations [citation:6].
- Context window constraints limit LLM interactions for very long documents.
- Requires an active internet connection and valid API key; no offline mode by default.
- Designed for single-user use; batch processing and collaboration features are not yet implemented.

---

## Testing

```bash
pytest tests/ -v
```

---

## License

MIT License. See `LICENSE` for details.

---

## Acknowledgements

- Semantic Scholar and arXiv for academic paper APIs
- Groq for LLM inference
- The open-source research community
