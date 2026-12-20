"use client";

import { useState } from "react";
import type { EvalsResponse, MetricsResponse } from "@/lib/types";

interface BenchmarksViewProps {
  evals: EvalsResponse | null;
  metrics: MetricsResponse | null;
  loading: boolean;
  onRefresh: () => void;
}

interface BarMetricRow {
  label: string;
  subtitle: string;
  naivePct: number;
  agenticPct: number;
  naiveDisplay: string;
  agenticDisplay: string;
  deltaDisplay: string;
  positive: boolean;
}

function safeNum(val: number | undefined | null, fallback = 0): number {
  return typeof val === "number" && Number.isFinite(val) ? val : fallback;
}

export function BenchmarksView({
  evals,
  metrics,
  loading,
  onRefresh,
}: BenchmarksViewProps) {
  const [auditOpen, setAuditOpen] = useState(true);

  const summary = evals?.summary;
  const barRows: BarMetricRow[] = summary
    ? [
        {
          label: "Faithfulness",
          subtitle: "Claims grounded strictly in retrieved RBI text",
          naivePct: safeNum(summary.naive_rag?.faithfulness) * 100,
          agenticPct: safeNum(summary.agentic_rag?.faithfulness) * 100,
          naiveDisplay: safeNum(summary.naive_rag?.faithfulness).toFixed(4),
          agenticDisplay: safeNum(summary.agentic_rag?.faithfulness).toFixed(4),
          deltaDisplay: `${safeNum(summary.agentic_rag?.faithfulness) - safeNum(summary.naive_rag?.faithfulness) >= 0 ? "+" : ""}${(
            safeNum(summary.agentic_rag?.faithfulness) - safeNum(summary.naive_rag?.faithfulness)
          ).toFixed(4)}`,
          positive: safeNum(summary.agentic_rag?.faithfulness) >= safeNum(summary.naive_rag?.faithfulness),
        },
        {
          label: "Answer Relevancy",
          subtitle: "Alignment between generated response and user intent",
          naivePct: safeNum(summary.naive_rag?.answer_relevancy) * 100,
          agenticPct: safeNum(summary.agentic_rag?.answer_relevancy) * 100,
          naiveDisplay: safeNum(summary.naive_rag?.answer_relevancy).toFixed(4),
          agenticDisplay: safeNum(summary.agentic_rag?.answer_relevancy).toFixed(4),
          deltaDisplay: `${safeNum(summary.agentic_rag?.answer_relevancy) - safeNum(summary.naive_rag?.answer_relevancy) >= 0 ? "+" : ""}${(
            safeNum(summary.agentic_rag?.answer_relevancy) - safeNum(summary.naive_rag?.answer_relevancy)
          ).toFixed(4)}`,
          positive:
            safeNum(summary.agentic_rag?.answer_relevancy) >= safeNum(summary.naive_rag?.answer_relevancy),
        },
        {
          label: "Context Precision",
          subtitle: "Ranking quality of retrieved chunks against ground truth",
          naivePct: safeNum(summary.naive_rag?.context_precision) * 100,
          agenticPct: safeNum(summary.agentic_rag?.context_precision) * 100,
          naiveDisplay: safeNum(summary.naive_rag?.context_precision).toFixed(4),
          agenticDisplay: safeNum(summary.agentic_rag?.context_precision).toFixed(4),
          deltaDisplay: `${safeNum(summary.agentic_rag?.context_precision) - safeNum(summary.naive_rag?.context_precision) >= 0 ? "+" : ""}${(
            safeNum(summary.agentic_rag?.context_precision) - safeNum(summary.naive_rag?.context_precision)
          ).toFixed(4)}`,
          positive:
            safeNum(summary.agentic_rag?.context_precision) >= safeNum(summary.naive_rag?.context_precision),
        },
        {
          label: "Refusal Accuracy",
          subtitle: "Safe abstention on out-of-scope trap questions",
          naivePct: safeNum(summary.naive_rag?.refusal_accuracy_pct),
          agenticPct: safeNum(summary.agentic_rag?.refusal_accuracy_pct),
          naiveDisplay: `${safeNum(summary.naive_rag?.refusal_accuracy_pct).toFixed(1)}%`,
          agenticDisplay: `${safeNum(summary.agentic_rag?.refusal_accuracy_pct).toFixed(1)}%`,
          deltaDisplay: `${safeNum(summary.agentic_rag?.refusal_accuracy_pct) - safeNum(summary.naive_rag?.refusal_accuracy_pct) >= 0 ? "+" : ""}${(
            safeNum(summary.agentic_rag?.refusal_accuracy_pct) -
            safeNum(summary.naive_rag?.refusal_accuracy_pct)
          ).toFixed(1)} pp`,
          positive:
            safeNum(summary.agentic_rag?.refusal_accuracy_pct) >=
            safeNum(summary.naive_rag?.refusal_accuracy_pct),
        },
      ]
    : [];

  return (
    <div className="mx-auto max-w-[1600px] space-y-6 px-4 py-6 sm:px-6">
      {/* Header + Refresh */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[#0F172A]">
            Production Telemetry &amp; Ragas Benchmarks
          </h2>
          <p className="text-sm text-[#64748B]">
            Live Supabase query observability paired with Naive RAG vs. Agentic RAG evaluation results.
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="rounded-lg border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-medium text-[#0F172A] shadow-sm transition hover:bg-slate-50 disabled:opacity-50"
        >
          {loading ? "Refreshing..." : "Refresh Metrics"}
        </button>
      </div>

      {/* Top Row: 4 KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
          <p className="text-xs font-medium uppercase tracking-wider text-[#64748B]">
            Total Queries
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold text-[#0F172A]">
            {metrics ? metrics.total_queries : "—"}
          </p>
          <p className="mt-1 text-xs text-[#64748B]">
            {metrics ? `${metrics.citation_rate_pct.toFixed(1)}% cited responses` : "Logged in Supabase"}
          </p>
        </div>

        <div className="rounded-xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
          <p className="text-xs font-medium uppercase tracking-wider text-[#64748B]">
            Avg Latency
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold text-[#0F172A]">
            {metrics ? `${(metrics.avg_latency_ms / 1000).toFixed(2)}s` : "—"}
          </p>
          <p className="mt-1 font-mono text-xs text-[#64748B]">
            {metrics ? `${metrics.avg_latency_ms.toFixed(0)} ms mean` : "End-to-end graph"}
          </p>
        </div>

        <div className="rounded-xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
          <p className="text-xs font-medium uppercase tracking-wider text-[#64748B]">
            p95 Latency
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold text-[#0F172A]">
            {metrics ? `${(metrics.p95_latency_ms / 1000).toFixed(2)}s` : "—"}
          </p>
          <p className="mt-1 font-mono text-xs text-[#64748B]">
            {metrics ? `${metrics.p95_latency_ms.toFixed(0)} ms tail` : "95th percentile"}
          </p>
        </div>

        <div className="rounded-xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
          <p className="text-xs font-medium uppercase tracking-wider text-[#64748B]">
            Out-of-Scope Refusals
          </p>
          <p className="mt-2 font-mono text-2xl font-semibold text-[#D97706]">
            {metrics ? metrics.refusal_count : "—"}
          </p>
          <p className="mt-1 text-xs text-[#64748B]">
            Blocked ungrounded answers
          </p>
        </div>
      </div>

      {/* Main Comparison Card */}
      <div className="rounded-xl border border-[#E2E8F0] bg-white p-6 shadow-sm">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 pb-4">
          <div>
            <h3 className="text-base font-semibold text-[#0F172A]">
              Naive RAG vs. Agentic RAG (Ragas Benchmark)
            </h3>
            <p className="mt-0.5 text-xs text-[#64748B]">
              {evals?.available
                ? `${evals.dataset_size} golden queries evaluated with gemini-3.5-flash-lite & gemini-embedding-001 (768d)`
                : "Run .\\run_evals.ps1 to generate evals/results.json"}
            </p>
          </div>
          <div className="flex items-center gap-4 text-xs font-medium text-[#334155]">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-slate-300" />
              Naive RAG (Dense Top-5)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-[#0F172A]" />
              Agentic RAG (Hybrid + Self-Correction)
            </span>
          </div>
        </div>

        {loading && !summary ? (
          <p className="text-sm text-[#64748B]">Loading benchmark results...</p>
        ) : summary ? (
          <div className="space-y-6">
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              {barRows.map((row) => (
                <div
                  key={row.label}
                  className="rounded-lg border border-slate-200/80 bg-slate-50/50 p-4"
                >
                  <div className="mb-3 flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-semibold text-[#0F172A]">{row.label}</p>
                      <p className="text-xs text-[#64748B]">{row.subtitle}</p>
                    </div>
                    <span
                      className={`shrink-0 rounded-full border px-2.5 py-0.5 font-mono text-xs font-medium ${
                        row.positive
                          ? "border-emerald-200 bg-[#ECFDF5] text-[#059669]"
                          : "border-slate-200 bg-slate-100 text-[#64748B]"
                      }`}
                    >
                      {row.deltaDisplay}
                    </span>
                  </div>

                  <div className="space-y-2.5">
                    <div>
                      <div className="mb-1 flex justify-between text-xs">
                        <span className="text-[#64748B]">Naive RAG</span>
                        <span className="font-mono font-medium text-[#334155]">
                          {row.naiveDisplay}
                        </span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
                        <div
                          className="h-full rounded-full bg-slate-400 transition-all"
                          style={{ width: `${Math.min(100, Math.max(0, row.naivePct))}%` }}
                        />
                      </div>
                    </div>

                    <div>
                      <div className="mb-1 flex justify-between text-xs">
                        <span className="font-medium text-[#0F172A]">Agentic RAG</span>
                        <span className="font-mono font-semibold text-[#0F172A]">
                          {row.agenticDisplay}
                        </span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
                        <div
                          className="h-full rounded-full bg-[#0F172A] transition-all"
                          style={{ width: `${Math.min(100, Math.max(0, row.agenticPct))}%` }}
                        />
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            {/* Latency Summary Strip */}
            <div className="grid grid-cols-1 gap-4 border-t border-slate-100 pt-4 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50/60 px-4 py-3">
                <span className="text-xs font-medium text-[#64748B]">
                  Eval Avg Latency (Naive vs. Agentic)
                </span>
                <span className="font-mono text-xs font-semibold text-[#0F172A]">
                  {summary.naive_rag.avg_latency_s.toFixed(2)}s vs.{" "}
                  {summary.agentic_rag.avg_latency_s.toFixed(2)}s{" "}
                  <span className="ml-1 text-[#64748B]">
                    (+{(summary.agentic_rag.avg_latency_s - summary.naive_rag.avg_latency_s).toFixed(2)}s)
                  </span>
                </span>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50/60 px-4 py-3">
                <span className="text-xs font-medium text-[#64748B]">
                  Eval p95 Latency (Naive vs. Agentic)
                </span>
                <span className="font-mono text-xs font-semibold text-[#0F172A]">
                  {summary.naive_rag.p95_latency_s.toFixed(2)}s vs.{" "}
                  {summary.agentic_rag.p95_latency_s.toFixed(2)}s{" "}
                  <span className="ml-1 text-[#64748B]">
                    (+{(summary.agentic_rag.p95_latency_s - summary.naive_rag.p95_latency_s).toFixed(2)}s)
                  </span>
                </span>
              </div>
            </div>
          </div>
        ) : (
          <p className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-[#64748B]">
            {evals?.message || "Evaluation results not available yet."}
          </p>
        )}
      </div>

      {/* Collapsible Per-Question Audit Table */}
      {evals?.audit_rows && evals.audit_rows.length > 0 && (
        <div className="rounded-xl border border-[#E2E8F0] bg-white shadow-sm">
          <button
            type="button"
            onClick={() => setAuditOpen((prev) => !prev)}
            className="flex w-full items-center justify-between px-6 py-4 text-left transition hover:bg-slate-50"
          >
            <div>
              <h3 className="text-sm font-semibold text-[#0F172A]">
                Per-Question Audit Table ({evals.audit_rows.length} Golden Test Cases)
              </h3>
              <p className="text-xs text-[#64748B]">
                Individual Ragas scores (F=Faithfulness, R=Relevancy, CP=Context Precision) &amp; trap outcomes
              </p>
            </div>
            <span className="font-mono text-xs font-medium text-[#2563EB]">
              {auditOpen ? "Collapse ▲" : "Expand ▼"}
            </span>
          </button>

          {auditOpen && (
            <div className="overflow-x-auto border-t border-[#E2E8F0]">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[#64748B]">
                  <tr>
                    <th className="px-4 py-3 font-semibold">ID</th>
                    <th className="px-4 py-3 font-semibold">Question</th>
                    <th className="px-4 py-3 font-semibold">Type</th>
                    <th className="px-4 py-3 text-right font-semibold">Naive Latency</th>
                    <th className="px-4 py-3 text-right font-semibold">Agentic Latency</th>
                    <th className="px-4 py-3 font-semibold">Naive Outcome</th>
                    <th className="px-4 py-3 font-semibold">Agentic Outcome</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-[#334155]">
                  {evals.audit_rows.map((row) => (
                    <tr key={row.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3 font-mono font-medium text-[#0F172A]">
                        #{row.id}
                      </td>
                      <td className="max-w-md px-4 py-3 text-[#0F172A]">{row.question}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex rounded-full border px-2 py-0.5 font-mono text-[11px] font-medium ${
                            row.type === "trap"
                              ? "border-amber-200 bg-[#FFFBEB] text-[#D97706]"
                              : "border-slate-200 bg-slate-100 text-[#334155]"
                          }`}
                        >
                          {row.type}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right font-mono">
                        {row.naive_latency_s.toFixed(2)}s
                      </td>
                      <td className="px-4 py-3 text-right font-mono">
                        {row.agentic_latency_s.toFixed(2)}s
                      </td>
                      <td className="px-4 py-3 font-mono">
                        <span
                          className={
                            row.naive_outcome === "Hallucinated"
                              ? "font-semibold text-rose-600"
                              : "text-[#334155]"
                          }
                        >
                          {row.naive_outcome}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono">
                        <span
                          className={
                            row.agentic_outcome === "Refused"
                              ? "font-semibold text-[#059669]"
                              : "font-medium text-[#0F172A]"
                          }
                        >
                          {row.agentic_outcome}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
