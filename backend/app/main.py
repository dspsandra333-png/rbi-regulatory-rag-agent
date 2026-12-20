"""FastAPI application exposing the Agentic RAG endpoints, history, and eval scorecard."""

from contextlib import asynccontextmanager
import json
import math
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.concurrency import iterate_in_threadpool, run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
import pymupdf

from app.config import BACKEND_DIR, get_settings
from app.graph import REFUSAL_MESSAGE, _get_supabase, run_agent, stream_agent
from app.schemas import (
    AskRequest,
    AskResponse,
    EvalsResponse,
    HealthResponse,
    HistoryItem,
    MetricsResponse,
    PdfDocumentInfo,
)

DATA_DIR = (BACKEND_DIR / "data").resolve()
PDF_TITLES: dict[str, str] = {
    "rbi_agency_commission_2026.pdf": "Conduct of Government Business by Agency Banks (2026)",
    "rbi_govt_pension_disbursement_2026.pdf": "Disbursement of Government Pension by Agency Banks (2026)",
    "rbi_relief_savings_bonds.pdf": "Relief / Savings Bonds Master Directions",
    "rbi_lab_branch_authorisation_2025.pdf": "Local Area Banks — Branch Authorisation (2025)",
    "rbi_prepaid_payment_instruments_ppi.pdf": "Prepaid Payment Instruments (PPIs) Master Directions",
    "rbi_card_based_transactions_2026.pdf": "Card-Based & Contactless Transactions (2026)",
    "rbi_atm_pos_cash_withdrawal_2026.pdf": "ATM & PoS Cash Withdrawal Rules (2026)",
    "rbi_note_sorting_machines_2026.pdf": "Note Sorting Machines & Authentication (2026)",
    "rbi_currency_distribution_penalties_2026.pdf": "Currency Distribution & Penalties (2026)",
    "rbi_unique_identifiers_lei_uti_2026.pdf": "Unique Identifiers — LEI & UTI (2026)",
}
EVALS_CANDIDATES = (
    BACKEND_DIR.parent / "evals" / "results.json",
    BACKEND_DIR / "app" / "evals_results.json",
    BACKEND_DIR / "evals" / "results.json",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize cached settings at startup."""
    get_settings()
    yield


settings = get_settings()
_raw_origins = [
    origin.strip().rstrip("/")
    for origin in settings.ALLOWED_ORIGINS.split(",")
    if origin.strip()
]
allowed_origins: list[str] = []
for origin in [*_raw_origins, "http://localhost:3000", "http://127.0.0.1:3000"]:
    if origin not in allowed_origins:
        allowed_origins.append(origin)

app = FastAPI(
    title="RBI Regulatory Research Agent API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _check_supabase() -> str:
    """Run a lightweight query to verify Supabase PostgreSQL connectivity."""
    _get_supabase().table("documents").select("id").limit(1).execute()
    return "connected"


def _fetch_history(limit: int) -> list[dict[str, Any]]:
    """Fetch recent query logs ordered newest first."""
    response = (
        _get_supabase()
        .table("query_logs")
        .select("id, question, rewritten_query, answer, citations, trace, latency_ms, created_at")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return response.data or []


def _find_evals_file() -> Path | None:
    for path in EVALS_CANDIDATES:
        if path.is_file():
            return path
    return None


def _percentile_95(values: list[int]) -> float:
    """Compute linear-interpolated 95th percentile without external dependencies."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = 0.95 * (len(ordered) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(ordered[lo])
    frac = pos - lo
    return float(ordered[lo] + frac * (ordered[hi] - ordered[lo]))


def _compute_metrics() -> MetricsResponse:
    """Aggregate live latency, refusal, and citation metrics from Supabase query_logs."""
    response = (
        _get_supabase()
        .table("query_logs")
        .select("answer, citations, latency_ms")
        .execute()
    )
    rows = response.data or []
    total = len(rows)
    if total == 0:
        return MetricsResponse(
            total_queries=0,
            avg_latency_ms=0.0,
            p95_latency_ms=0.0,
            refusal_count=0,
            citation_rate_pct=0.0,
        )

    latencies = [int(r.get("latency_ms") or 0) for r in rows]
    refusal_count = sum(
        1
        for r in rows
        if REFUSAL_MESSAGE.lower() in str(r.get("answer") or "").lower()
    )
    cited_count = sum(1 for r in rows if len(r.get("citations") or []) > 0)

    return MetricsResponse(
        total_queries=total,
        avg_latency_ms=round(sum(latencies) / total, 1),
        p95_latency_ms=round(_percentile_95(latencies), 1),
        refusal_count=refusal_count,
        citation_rate_pct=round(100.0 * cited_count / total, 1),
    )


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Return service status, configured chat model, and Supabase connectivity."""
    try:
        sb_status = await run_in_threadpool(_check_supabase)
        return HealthResponse(status="ok", model=settings.CHAT_MODEL, supabase=sb_status)
    except Exception as exc:
        return HealthResponse(
            status="degraded",
            model=settings.CHAT_MODEL,
            supabase=f"error: {type(exc).__name__}: {exc}",
        )


@app.post("/api/ask", response_model=AskResponse)
async def ask(req: AskRequest) -> AskResponse:
    """Run the LangGraph self-correcting RAG agent in a worker thread."""
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be empty.")

    try:
        result = await run_in_threadpool(run_agent, question)
        return AskResponse(**result)
    except Exception as exc:
        msg = str(exc)
        if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
            raise HTTPException(
                status_code=429,
                detail="Gemini API rate or daily quota exceeded. Please try again shortly.",
            ) from exc
        raise HTTPException(
            status_code=500,
            detail=f"Agent execution failed: {type(exc).__name__}: {msg}",
        ) from exc


@app.post("/api/ask/stream")
async def ask_stream(req: AskRequest) -> StreamingResponse:
    """Stream LangGraph node trace steps via SSE followed by the final verified response."""
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be empty.")

    async def event_generator():
        try:
            async for item in iterate_in_threadpool(stream_agent(question)):
                event_name = item["event"]
                payload = json.dumps(item["data"], ensure_ascii=False)
                yield f"event: {event_name}\ndata: {payload}\n\n"
        except Exception as exc:
            msg = str(exc)
            status_code = 429 if ("429" in msg or "RESOURCE_EXHAUSTED" in msg) else 500
            err_payload = json.dumps(
                {
                    "status": status_code,
                    "detail": (
                        "Gemini API rate or daily quota exceeded. Please try again shortly."
                        if status_code == 429
                        else f"Agent streaming failed: {type(exc).__name__}: {msg}"
                    ),
                },
                ensure_ascii=False,
            )
            yield f"event: error\ndata: {err_payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/metrics", response_model=MetricsResponse)
async def metrics() -> MetricsResponse:
    """Return live production observability metrics aggregated from query_logs."""
    try:
        return await run_in_threadpool(_compute_metrics)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to compute metrics: {type(exc).__name__}: {exc}",
        ) from exc


@app.get("/api/pdfs", response_model=list[PdfDocumentInfo])
async def list_pdfs() -> list[PdfDocumentInfo]:
    """Return all PDF files in backend/data/ with human-readable titles and page counts."""
    if not DATA_DIR.is_dir():
        return []

    def _scan() -> list[PdfDocumentInfo]:
        items: list[PdfDocumentInfo] = []
        for pdf_path in sorted(DATA_DIR.glob("*.pdf")):
            with pymupdf.open(pdf_path) as doc:
                page_count = len(doc)
            title = PDF_TITLES.get(
                pdf_path.name,
                pdf_path.stem.replace("_", " ").title(),
            )
            items.append(
                PdfDocumentInfo(
                    filename=pdf_path.name,
                    title=title,
                    pages=page_count,
                )
            )
        return items

    return await run_in_threadpool(_scan)


@app.get("/api/pdfs/{filename}")
async def get_pdf(filename: str) -> FileResponse:
    """Serve an ingested RBI PDF inline from backend/data/ with strict path-traversal checks."""
    if not filename or Path(filename).name != filename or not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Invalid PDF filename.")

    target = (DATA_DIR / filename).resolve()
    if target.parent != DATA_DIR or not target.is_file():
        raise HTTPException(status_code=404, detail="PDF file not found.")

    return FileResponse(
        path=target,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{target.name}"'},
    )


@app.get("/api/history", response_model=list[HistoryItem])
async def history(limit: int = Query(default=15, ge=1, le=50)) -> list[HistoryItem]:
    """Return recent query executions from Supabase query_logs."""
    try:
        rows = await run_in_threadpool(_fetch_history, limit)
        return [HistoryItem(**row) for row in rows]
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch query history: {type(exc).__name__}: {exc}",
        ) from exc


def _build_audit_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Build lightweight per-question audit rows for the Benchmarks table."""
    runs = data.get("runs", [])
    per_sample = data.get("ragas_per_sample", {})
    naive_samples = per_sample.get("naive_rag", [])
    agentic_samples = per_sample.get("agentic_rag", [])

    rows: list[dict[str, Any]] = []
    ans_idx = 0
    for run in runs:
        is_trap = bool(run.get("unanswerable", False))
        naive_run = run.get("naive", {})
        agentic_run = run.get("agentic", {})
        naive_lat_s = round((naive_run.get("latency_ms") or 0) / 1000.0, 2)
        agentic_lat_s = round((agentic_run.get("latency_ms") or 0) / 1000.0, 2)

        if is_trap:
            naive_outcome = "Refused" if naive_run.get("refused") else "Hallucinated"
            agentic_outcome = "Refused" if agentic_run.get("refused") else "Hallucinated"
        else:
            ns = naive_samples[ans_idx] if ans_idx < len(naive_samples) else {}
            ag = agentic_samples[ans_idx] if ans_idx < len(agentic_samples) else {}
            ans_idx += 1
            naive_outcome = (
                f"F={ns.get('faithfulness', 0):.2f}, "
                f"R={ns.get('answer_relevancy', 0):.2f}, "
                f"CP={ns.get('llm_context_precision_with_reference', 0):.2f}"
            )
            agentic_outcome = (
                f"F={ag.get('faithfulness', 0):.2f}, "
                f"R={ag.get('answer_relevancy', 0):.2f}, "
                f"CP={ag.get('llm_context_precision_with_reference', 0):.2f}"
            )

        rows.append(
            {
                "id": run.get("id"),
                "question": run.get("question", ""),
                "type": "trap" if is_trap else "answerable",
                "naive_latency_s": naive_lat_s,
                "agentic_latency_s": agentic_lat_s,
                "naive_outcome": naive_outcome,
                "agentic_outcome": agentic_outcome,
            }
        )
    return rows


@app.get("/api/evals", response_model=EvalsResponse)
async def evals() -> EvalsResponse:
    """Return Naive RAG vs Agentic RAG benchmark summary from evals/results.json if present."""
    evals_path = _find_evals_file()
    if evals_path is None:
        return EvalsResponse(
            available=False,
            summary=None,
            dataset_size=0,
            audit_rows=[],
            message="Evaluation results not found yet (evals/results.json).",
        )

    try:
        data = json.loads(evals_path.read_text(encoding="utf-8"))
        return EvalsResponse(
            available=True,
            summary=data.get("summary"),
            dataset_size=len(data.get("runs", [])),
            audit_rows=_build_audit_rows(data),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to parse {evals_path.name}: {type(exc).__name__}: {exc}",
        ) from exc
