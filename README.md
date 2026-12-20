# RBI Regulatory Research Agent — Agentic RAG with Self-Correction & Ragas Eval Harness

A domain-specific **Agentic RAG** research workbench built on **LangGraph**, **Supabase (pgvector + PostgreSQL Full-Text Search)**, **Gemini**, **Ragas**, **FastAPI**, and **Next.js**. It answers Reserve Bank of India (RBI) regulatory queries across **10 Official RBI Master Direction PDFs (223 pages, 602 chunks)** using **Reciprocal Rank Fusion (RRF) hybrid search**, **LLM context grading with query-rewrite retries**, **claim-level citation verification**, **live SSE node streaming**, and **explicit out-of-scope refusal**.

---

## Live Demo & Architecture

- **Frontend (Vercel):** _Coming Soon — Add your Vercel URL here after deployment_
- **Backend API (Render):** _Coming Soon — Add your Render service URL here after deployment_

```mermaid
flowchart TD
    UI["Next.js Split-Screen Workbench (Vercel)"] -->|"POST /api/ask/stream (SSE)"| API["FastAPI Backend (Render)"]
    API --> RW["1. rewrite_query (Gemini)"]
    RW --> RET["2. retrieve (Supabase hybrid_search: pgvector + FTS RRF)"]
    RET --> GR["3. grade_context (Strict Relevance Judge)"]
    GR -->|"Not relevant & retries < 2"| RW
    GR -->|"Relevant or retries exhausted"| GEN["4. generate_answer (Grounded Draft / Refusal)"]
    GEN --> VER["5. verify_citations (Claim & Source-Page Auditor)"]
    VER -->|"Unsupported claims & retries < 1"| GEN
    VER -->|"Verified or max retries"| LOG["Log trace & citations to Supabase query_logs"]
    LOG --> API
    API -->|"GET /api/pdfs/{filename}"| PDF["Embedded Live Source PDF Viewer"]
```

---

## Indexed Corpus: 10 Official RBI Master Direction PDFs (223 pages, 602 chunks)

| Filename | Short Title | Pages |
| --- | --- | ---: |
| `rbi_agency_commission_2026.pdf` | Conduct of Government Business by Agency Banks (2026) | 35 |
| `rbi_atm_pos_cash_withdrawal_2026.pdf` | ATM & PoS Cash Withdrawal Rules (2026) | 8 |
| `rbi_card_based_transactions_2026.pdf` | Card-Based & Contactless Transactions (2026) | 17 |
| `rbi_currency_distribution_penalties_2026.pdf` | Currency Distribution & Penalties (2026) | 22 |
| `rbi_govt_pension_disbursement_2026.pdf` | Disbursement of Government Pension by Agency Banks (2026) | 21 |
| `rbi_lab_branch_authorisation_2025.pdf` | Local Area Banks — Branch Authorisation (2025) | 57 |
| `rbi_note_sorting_machines_2026.pdf` | Note Sorting Machines & Authentication (2026) | 10 |
| `rbi_prepaid_payment_instruments_ppi.pdf` | Prepaid Payment Instruments (PPIs) Master Directions | 40 |
| `rbi_relief_savings_bonds.pdf` | Relief / Savings Bonds Master Directions | 6 |
| `rbi_unique_identifiers_lei_uti_2026.pdf` | Unique Identifiers — LEI & UTI (2026) | 7 |
| **Total** | **10 Official RBI Master Direction PDFs** | **223** |

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| **Agent Orchestration** | LangGraph (`StateGraph` with conditional self-correction & citation loops, live SSE streaming) |
| **LLM & Embeddings** | Google Gemini (`gemini-3.5-flash-lite`, `gemini-embedding-001` at 768 dims) |
| **Vector + FTS Store** | Supabase PostgreSQL (`pgvector` HNSW cosine index + GIN `tsvector` FTS + RRF RPC) |
| **PDF Ingestion** | PyMuPDF (`pymupdf`) page-by-page chunking (~900 chars, ~150 overlap, idempotent upsert) |
| **Evaluation Harness** | Ragas (`Faithfulness`, `ResponseRelevancy`, `LLMContextPrecisionWithReference`) + Refusal & Latency benchmarks |
| **Backend API** | FastAPI + Uvicorn + Pydantic v2 (`backend/Dockerfile` ready for Render) |
| **Frontend UI** | Next.js (App Router, TypeScript) + Tailwind CSS (2-pane split-screen workbench, live PDF viewer, Benchmarks tab, History drawer) |

---

## Naive RAG vs. Agentic RAG Evaluation (Ragas)

Evaluated via [`evals/run_eval.py`](evals/run_eval.py) on [`evals/golden_dataset.json`](evals/golden_dataset.json) (12 grounded RBI questions + 3 out-of-scope refusal traps). Run `.\run_evals.ps1` to execute the full benchmark, copy `evals/results.json` into `backend/app/evals_results.json`, and refresh the table below:

<!-- EVAL_RESULTS_START -->
*Evaluated on 15 queries (12 answerable RBI questions, 3 out-of-scope traps) using `gemini-3.5-flash-lite` + `gemini-embedding-001` (768 dims, `max_workers=2`).*

| Metric | Naive RAG | Agentic RAG | Delta (Agentic - Naive) |
| --- | ---: | ---: | ---: |
| Faithfulness | 0.9528 | 1.0000 | +0.0472 |
| Answer Relevancy | 0.8356 | 0.8504 | +0.0147 |
| Context Precision | 0.8750 | 0.7778 | -0.0972 |
| Refusal Accuracy (%) | 66.7% | 100.0% | +33.3 pp |
| Avg Latency (s) | 7.37s | 12.43s | +5.06s |
| p95 Latency (s) | 21.54s | 27.59s | +6.04s |
<!-- EVAL_RESULTS_END -->

> *Note: Baseline scores above were measured on the initial 3-PDF corpus (15 golden questions).*

---

## Quick Start (1-Click Local Launch)

### Prerequisites
1. Configure `backend/.env` (see [`backend/.env.example`](backend/.env.example)) with `GEMINI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `ALLOWED_ORIGINS=http://localhost:3000`.
2. Run [`backend/supabase_schema.sql`](backend/supabase_schema.sql) in the Supabase SQL Editor.
3. Ingest the PDFs in `backend/data/` once:
   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   python app/ingest.py
   ```

### Launch Full Stack (`run_app.ps1`)
From the repository root (`final_project_demo/`):
```powershell
.\run_app.ps1
```
This script stops any stale listeners on ports 8000/3000, installs `frontend/node_modules` if missing, starts FastAPI (`uvicorn app.main:app --port 8000`) in a background window, starts Next.js (`npm run dev`), and prints `Open http://localhost:3000`.

### Run Benchmark Suite (`run_evals.ps1`)
From the repository root:
```powershell
.\run_evals.ps1
```
This runs `evals/run_eval.py`, copies `evals/results.json` to `backend/app/evals_results.json` (used by `GET /api/evals`), and updates this `README.md` with the exact comparison table.

---

## Deployment (Render + Vercel)

### 1. Backend on Render (Docker)
1. Create a new **Web Service** on Render connected to this repository.
2. Set **Root Directory** to `backend` and **Language/Runtime** to **Docker** (uses `backend/Dockerfile`).
3. Add environment variables:
   - `GEMINI_API_KEY`
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY`
   - `ALLOWED_ORIGINS=https://your-vercel-app.vercel.app,http://localhost:3000`
4. Deploy and verify `GET https://your-render-service.onrender.com/api/health`.

### 2. Frontend on Vercel
1. Import the repository into Vercel and set **Root Directory** to `frontend`.
2. Add environment variable:
   - `NEXT_PUBLIC_API_URL=https://your-render-service.onrender.com`
3. Deploy and paste your live Vercel/Render URLs at the top of this `README.md`.
