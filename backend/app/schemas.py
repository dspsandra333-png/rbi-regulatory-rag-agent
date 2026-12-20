"""Pydantic request and response schemas for the FastAPI backend."""

from typing import Any

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    """Incoming user question payload."""

    question: str = Field(..., min_length=1, max_length=2000)


class Citation(BaseModel):
    """Verified source document citation."""

    source: str
    page: int
    snippet: str


class TraceStep(BaseModel):
    """Single node execution step from the LangGraph agent trace."""

    node: str
    status: str
    detail: str


class AskResponse(BaseModel):
    """Grounded answer response with citations, agent trace, and latency."""

    answer: str
    rewritten_query: str
    citations: list[Citation]
    trace: list[TraceStep]
    latency_ms: int


class HistoryItem(BaseModel):
    """Persisted query log record from Supabase query_logs."""

    id: str
    question: str
    rewritten_query: str | None = None
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)
    latency_ms: int
    created_at: str


class HealthResponse(BaseModel):
    """Service and Supabase connectivity health payload."""

    status: str
    model: str
    supabase: str


class EvalsResponse(BaseModel):
    """Benchmark comparison summary and per-question audit rows from evals/results.json."""

    available: bool
    summary: dict[str, Any] | None = None
    dataset_size: int = 0
    audit_rows: list[dict[str, Any]] = Field(default_factory=list)
    message: str | None = None


class MetricsResponse(BaseModel):
    """Live production observability metrics aggregated from Supabase query_logs."""

    total_queries: int
    avg_latency_ms: float
    p95_latency_ms: float
    refusal_count: int
    citation_rate_pct: float


class PdfDocumentInfo(BaseModel):
    """Metadata for an indexed RBI PDF served from backend/data/."""

    filename: str
    title: str
    pages: int
