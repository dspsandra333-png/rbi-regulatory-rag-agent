export interface Citation {
  source: string;
  page: number;
  snippet: string;
}

export interface TraceStep {
  node: string;
  status: string;
  detail: string;
}

export interface AskResponse {
  answer: string;
  rewritten_query: string;
  citations: Citation[];
  trace: TraceStep[];
  latency_ms: number;
}

export interface HistoryItem extends AskResponse {
  id: string;
  question: string;
  created_at: string;
}

export interface HealthResponse {
  status: string;
  model: string;
  supabase: string;
}

export interface EvalSystemMetrics {
  faithfulness: number;
  answer_relevancy: number;
  context_precision: number;
  refusal_accuracy_pct: number;
  avg_latency_s: number;
  p95_latency_s: number;
}

export interface EvalAuditRow {
  id: number;
  question: string;
  type: "answerable" | "trap";
  naive_latency_s: number;
  agentic_latency_s: number;
  naive_outcome: string;
  agentic_outcome: string;
}

export interface EvalsResponse {
  available: boolean;
  summary: {
    naive_rag: EvalSystemMetrics;
    agentic_rag: EvalSystemMetrics;
  } | null;
  dataset_size: number;
  audit_rows?: EvalAuditRow[];
  message?: string | null;
}

export interface MetricsResponse {
  total_queries: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  refusal_count: number;
  citation_rate_pct: number;
}

export interface StreamTraceEvent {
  node: string;
  step: TraceStep;
  rewritten_query: string;
  elapsed_ms: number;
}

export interface PdfInfo {
  filename: string;
  title: string;
  pages: number;
}
