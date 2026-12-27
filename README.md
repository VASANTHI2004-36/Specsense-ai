# SpecSense AI — Citation-Grounded RAG Assistant

A medium-level, full-stack **Retrieval-Augmented Generation (RAG)** application built for querying technical manuals and IoT datasheets (e.g., ESP32, DHT22, PIR, ACS712) with **page-level source citations**, **hybrid search**, **JWT multi-user isolation**, **SHA-256 deduplication**, and an **offline evaluation harness**.

---

## Architecture

```text
React.js + Vite UI  ──(JWT + REST API)──▶  FastAPI Backend (Python)
  • Upload PDF/MD/TXT                        ├─ Auth: HS256 JWT + PBKDF2-SHA256
  • Filter by selected docs                  ├─ Storage: Local Disk  or  Amazon S3 (boto3)
  • Inline [file, p.X] citations             ├─ Ingestion: Page-aware chunking + SHA-256 dedup
  • Source verification drawer               ├─ Retrieval: BM25 + Cosine Vector + RRF Fusion
                                             ├─ Guardrail: Raw similarity threshold (refuses OOS)
                                             └─ Generation: Gemini / OpenAI-compat / Local fallback
```

## Project Structure

```text
specsense-ai/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI routes (auth, docs, query, history, health)
│   │   ├── config.py        # Env-driven settings
│   │   ├── auth.py          # PBKDF2 password hashing + HS256 JWT
│   │   ├── db.py            # SQLite schema & tenant-scoped queries
│   │   ├── storage.py       # Local / Amazon S3 storage abstraction
│   │   ├── ingestion.py     # PDF/MD/TXT extraction, SHA-256 hash, overlapping chunker
│   │   ├── retrieval.py     # Hybrid BM25 + Vector Cosine + Reciprocal Rank Fusion
│   │   ├── llm.py           # Gemini / OpenAI-compatible / Local extractive fallback
│   │   └── schemas.py       # Pydantic v2 models
│   ├── tests/
│   │   └── test_pipeline.py # Stdlib unittest suite (auth, isolation, dedup, RAG, refusal)
│   ├── requirements.txt
│   └── .env.example
├── frontend/                # React 18 + Vite UI
├── sample_docs/             # ESP32 & DHT22/PIR/ACS712 multi-page reference docs
└── eval/
    ├── benchmark.json       # 12 Q&A pairs (10 in-scope + 2 out-of-scope refusals)
    └── eval.py              # Computes Recall@k, MRR, Term Hit %, Refusal %, p50/p95 latency
```

## Quick Start

### 1. Run Unit Tests & RAG Evaluation (zero extra installs needed)
```bash
cd specsense-ai
python3 -m unittest discover -s backend/tests -v
python3 eval/eval.py
```

### 2. Start Backend API (FastAPI)
```bash
cd specsense-ai/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # Optional: add GEMINI_API_KEY or S3_BUCKET
uvicorn app.main:app --reload --port 8000
```

API docs will be live at `http://127.0.0.1:8000/docs`.

### 3. Start Frontend (React + Vite)
```bash
cd specsense-ai/frontend
npm install
npm run dev
```

Open `http://localhost:5173`, create an account, upload the files in `sample_docs/`, and ask questions!

## Key Engineering Highlights (Interview Talking Points)
1. **Why Hybrid Search (BM25 + Vector + RRF)?** Pure semantic embeddings can miss exact hardware identifiers (`DHT22`, `ACS712-05B`, `GPIO34`), while pure keyword search misses paraphrases. Fusing both ranks with **Reciprocal Rank Fusion** captures both.
2. **Why Raw Similarity Gating instead of thresholding RRF?** RRF scores are rank-based (`1 / (60 + rank)`), so even irrelevant queries receive positive RRF scores. Gating on raw vector cosine similarity + positive BM25 overlap ensures out-of-scope queries cleanly trigger the **refusal guardrail**.
3. **Why SHA-256 Deduplication?** Uploading the same datasheet twice for a user skips re-parsing and re-chunking, saving compute and preventing duplicate retrieval hits.
4. **Upgrade Path:** Swap `LocalStorage` → `S3Storage` (`STORAGE_BACKEND=s3` + `boto3`), add `sentence-transformers` for dense embeddings (`all-MiniLM-L6-v2`), and migrate SQLite → PostgreSQL (`pgvector`).

## Resume Bullet Ideas (Use Your Actual `eval.py` Output!)
* *Built a full-stack **RAG assistant** using **FastAPI**, **React.js**, and **JWT** auth for querying multi-page IoT datasheets with per-user document isolation, **SHA-256** upload deduplication, and pluggable **Amazon S3** storage.*
* *Implemented **hybrid search** (**Okapi BM25** + vector cosine similarity via **Reciprocal Rank Fusion**) with page-level citations and a similarity-threshold refusal guardrail to curb hallucinations.*
* *Created an automated evaluation harness (`eval.py`) measuring **Recall@3**, **MRR**, refusal accuracy, and **p95** query latency on a 12-query hardware datasheet benchmark.*
