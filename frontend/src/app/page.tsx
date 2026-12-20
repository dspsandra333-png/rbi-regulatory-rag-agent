"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { AnswerMarkdown } from "@/components/AnswerMarkdown";
import { BenchmarksView } from "@/components/BenchmarksView";
import { HistoryDrawer } from "@/components/HistoryDrawer";
import {
  API_BASE_URL,
  askQuestionStream,
  getEvals,
  getHealth,
  getHistory,
  getMetrics,
  getPdfs,
} from "@/lib/api";
import { FALLBACK_PDFS } from "@/lib/documents";
import type {
  AskResponse,
  Citation,
  EvalsResponse,
  HealthResponse,
  HistoryItem,
  MetricsResponse,
  PdfInfo,
  TraceStep,
} from "@/lib/types";

const DEMO_QUESTIONS = [
  "bro if bank delays my govt pension do they pay extra interest?",
  "What is the contactless card limit without PIN and debit card MDR cap for small merchants?",
  "How many free ATM transactions per month and what is the max fee beyond that?",
  "What is the GST rate on electric cars in India?",
];

const PIPELINE_STAGES = [
  { key: "rewrite_query", label: "Rewrite" },
  { key: "retrieve", label: "Hybrid Search" },
  { key: "grade_context", label: "Grade" },
  { key: "generate_answer", label: "Generate" },
  { key: "verify_citations", label: "Verify" },
] as const;

type ActiveTab = "research" | "benchmarks";

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("research");

  const [question, setQuestion] = useState("");
  const [activeQuestion, setActiveQuestion] = useState("");
  const [result, setResult] = useState<AskResponse | null>(null);
  const [liveTrace, setLiveTrace] = useState<TraceStep[]>([]);
  const [liveRewrittenQuery, setLiveRewrittenQuery] = useState("");
  const [liveElapsedMs, setLiveElapsedMs] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [coldStartNotice, setColdStartNotice] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [traceExpanded, setTraceExpanded] = useState(false);
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);
  const [pdfs, setPdfs] = useState<PdfInfo[]>(FALLBACK_PDFS);
  const [activeDoc, setActiveDoc] = useState<string>(FALLBACK_PDFS[0].filename);
  const [activePage, setActivePage] = useState<number>(1);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);

  const [evals, setEvals] = useState<EvalsResponse | null>(null);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [benchmarksLoading, setBenchmarksLoading] = useState(false);

  const [showHistoryDrawer, setShowHistoryDrawer] = useState(false);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [selectedHistoryId, setSelectedHistoryId] = useState<string | null>(null);

  const loadHealth = useCallback(async () => {
    try {
      const data = await getHealth();
      setHealth(data);
      setHealthError(false);
    } catch {
      setHealth(null);
      setHealthError(true);
    }
  }, []);

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    try {
      const items = await getHistory(15);
      setHistory(items);
    } catch {
      // Keep existing history if backend is offline
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  const loadBenchmarks = useCallback(async () => {
    setBenchmarksLoading(true);
    try {
      const [evalRes, metricsRes] = await Promise.allSettled([
        getEvals(),
        getMetrics(),
      ]);
      if (evalRes.status === "fulfilled") {
        setEvals(evalRes.value);
      } else {
        setEvals({
          available: false,
          summary: null,
          dataset_size: 0,
          audit_rows: [],
          message: "Unable to reach /api/evals on backend.",
        });
      }
      if (metricsRes.status === "fulfilled") {
        setMetrics(metricsRes.value);
      }
    } finally {
      setBenchmarksLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    void getHealth()
      .then((data) => {
        if (!active) return;
        setHealth(data);
        setHealthError(false);
      })
      .catch(() => {
        if (!active) return;
        setHealth(null);
        setHealthError(true);
      });

    void getHistory(15)
      .then((items) => {
        if (!active) return;
        setHistory(items);
      })
      .catch(() => {
        // Keep existing history if backend is offline
      })
      .finally(() => {
        if (active) setHistoryLoading(false);
      });

    void getPdfs()
      .then((items) => {
        if (!active || items.length === 0) return;
        setPdfs(items);
        setActiveDoc((curr) =>
          items.some((item) => item.filename === curr) ? curr : items[0].filename
        );
      })
      .catch(() => {
        // Retain fallback list if backend is offline
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!loading) return;
    const timer = setTimeout(() => {
      setColdStartNotice(true);
    }, 6000);
    return () => clearTimeout(timer);
  }, [loading]);

  const handleOpenPdf = useCallback(
    (source: string, page: number, explicitSnippet?: string) => {
      setActiveDoc(source);
      setActivePage(page);
      if (explicitSnippet !== undefined) {
        setSelectedCitation(
          explicitSnippet ? { source, page, snippet: explicitSnippet } : null
        );
        return;
      }
      const match = result?.citations.find(
        (c) => c.source === source && c.page === page
      );
      setSelectedCitation(match ?? null);
    },
    [result]
  );

  const submitQuery = async (rawQuestion: string) => {
    const trimmed = rawQuestion.trim();
    if (!trimmed || loading) return;

    setActiveTab("research");
    setQuestion(trimmed);
    setActiveQuestion(trimmed);
    setSelectedHistoryId(null);
    setSelectedCitation(null);
    setResult(null);
    setLiveTrace([]);
    setLiveRewrittenQuery("");
    setLiveElapsedMs(null);
    setColdStartNotice(false);
    setError(null);
    setLoading(true);

    try {
      await askQuestionStream(trimmed, {
        onTrace: (ev) => {
          setLiveTrace((prev) => [...prev, ev.step]);
          if (ev.rewritten_query) {
            setLiveRewrittenQuery(ev.rewritten_query);
          }
          setLiveElapsedMs(ev.elapsed_ms);
        },
        onFinal: (data) => {
          setResult(data);
          setLiveTrace(data.trace);
          setLiveRewrittenQuery(data.rewritten_query);
          setLiveElapsedMs(data.latency_ms);
          if (data.citations.length > 0) {
            const first = data.citations[0];
            setSelectedCitation(first);
            setActiveDoc(first.source);
            setActivePage(first.page);
          } else {
            setSelectedCitation(null);
          }
          void loadHistory();
          if (activeTab === "benchmarks" || evals !== null) {
            void loadBenchmarks();
          }
        },
      });
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Failed to get response from backend.";
      setError(message);
    } finally {
      setColdStartNotice(false);
      setLoading(false);
    }
  };

  const handleFormSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    void submitQuery(question);
  };

  const handleSelectHistory = (item: HistoryItem) => {
    setActiveTab("research");
    setSelectedHistoryId(item.id);
    setQuestion(item.question);
    setActiveQuestion(item.question);
    setError(null);
    const loaded: AskResponse = {
      answer: item.answer,
      rewritten_query: item.rewritten_query ?? "",
      citations: item.citations ?? [],
      trace: item.trace ?? [],
      latency_ms: item.latency_ms,
    };
    setResult(loaded);
    setLiveTrace(loaded.trace);
    setLiveRewrittenQuery(loaded.rewritten_query);
    setLiveElapsedMs(loaded.latency_ms);
    if (loaded.citations.length > 0) {
      const first = loaded.citations[0];
      setSelectedCitation(first);
      setActiveDoc(first.source);
      setActivePage(first.page);
    } else {
      setSelectedCitation(null);
    }
    setShowHistoryDrawer(false);
  };

  const activeTrace = result ? result.trace : liveTrace;
  const activeRewritten = result?.rewritten_query || liveRewrittenQuery;
  const activeLatency = result?.latency_ms ?? liveElapsedMs;
  const isRefusal =
    !!result &&
    (result.citations.length === 0 ||
      result.answer.toLowerCase().includes("could not find this information"));

  const getStageState = (stageKey: string, stageIdx: number) => {
    const matching = activeTrace.filter((s) => s.node === stageKey);
    if (matching.length > 0) {
      const latest = matching[matching.length - 1];
      return {
        done: true,
        active: false,
        status: latest.status,
        runs: matching.length,
      };
    }
    if (loading) {
      const lastCompletedIdx =
        activeTrace.length > 0
          ? PIPELINE_STAGES.findIndex(
              (st) => st.key === activeTrace[activeTrace.length - 1].node
            )
          : -1;
      const isCurrent = stageIdx === lastCompletedIdx + 1;
      return {
        done: false,
        active: isCurrent,
        status: isCurrent ? "running" : "pending",
        runs: 0,
      };
    }
    return { done: false, active: false, status: "pending", runs: 0 };
  };

  const pdfUrl = `${API_BASE_URL}/api/pdfs/${encodeURIComponent(activeDoc)}#page=${activePage}`;

  return (
    <div className="min-h-screen overflow-x-hidden bg-[#F8FAFC] text-[#0F172A]">
      {/* 56px Sticky Institutional Header */}
      <header className="sticky top-0 z-30 h-14 border-b border-[#E2E8F0] bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-full max-w-[1600px] items-center justify-between gap-3 px-4 sm:px-6">
          {/* Left: Geometric Mark + Title + Status Pill */}
          <div className="flex min-w-0 items-center gap-3">
            <div
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#0F172A] text-white shadow-sm"
              aria-hidden="true"
            >
              <svg
                className="h-4 w-4"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              >
                <path d="M12 3L4 7.5v9L12 21l8-4.5v-9L12 3z" />
                <path d="M12 12l8-4.5M12 12v9M12 12L4 7.5" />
              </svg>
            </div>
            <span className="truncate text-sm font-semibold tracking-tight text-[#0F172A] sm:text-[15px]">
              RBI Regulatory Agent
            </span>
            <button
              type="button"
              onClick={() => void loadHealth()}
              title="Refresh backend connectivity"
              className="hidden items-center gap-1.5 rounded-full border border-[#E2E8F0] bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-[#334155] transition hover:bg-slate-100 md:inline-flex"
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  healthError
                    ? "bg-rose-500"
                    : health?.status === "ok"
                      ? "bg-[#059669]"
                      : health
                        ? "bg-[#D97706]"
                        : "bg-slate-400"
                }`}
              />
              <span className="font-mono">
                {healthError
                  ? "Offline"
                  : health?.status === "ok"
                    ? `Online · ${health.model}`
                    : health
                      ? "Degraded"
                      : "Checking..."}
              </span>
            </button>
          </div>

          {/* Center: Segmented Tab Bar */}
          <nav
            aria-label="Primary sections"
            className="flex items-center rounded-lg border border-[#E2E8F0] bg-slate-100/80 p-0.5"
          >
            <button
              type="button"
              onClick={() => setActiveTab("research")}
              className={`rounded-md px-3 py-1 text-xs font-medium transition sm:px-4 ${
                activeTab === "research"
                  ? "bg-white text-[#0F172A] shadow-sm"
                  : "text-[#64748B] hover:text-[#0F172A]"
              }`}
            >
              Research
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveTab("benchmarks");
                if (!evals && !benchmarksLoading) {
                  void loadBenchmarks();
                }
              }}
              className={`rounded-md px-3 py-1 text-xs font-medium transition sm:px-4 ${
                activeTab === "benchmarks"
                  ? "bg-white text-[#0F172A] shadow-sm"
                  : "text-[#64748B] hover:text-[#0F172A]"
              }`}
            >
              Benchmarks
            </button>
          </nav>

          {/* Right: History Drawer Trigger */}
          <button
            type="button"
            onClick={() => {
              setShowHistoryDrawer(true);
              void loadHistory();
            }}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] shadow-sm transition hover:bg-slate-50"
          >
            <span>History</span>
            <span className="rounded-full bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#334155]">
              {history.length}
            </span>
          </button>
        </div>
      </header>

      {/* Main Views */}
      {activeTab === "benchmarks" ? (
        <BenchmarksView
          evals={evals}
          metrics={metrics}
          loading={benchmarksLoading}
          onRefresh={() => void loadBenchmarks()}
        />
      ) : (
        <main className="mx-auto grid max-w-[1600px] grid-cols-1 gap-5 px-4 py-4 sm:px-6 lg:grid-cols-12">
          {/* Left Pane (6 cols, scrollable) */}
          <section className="space-y-4 lg:col-span-6 lg:h-[calc(100vh-88px)] lg:overflow-y-auto lg:pr-1">
            {/* Search Card */}
            <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 shadow-sm sm:p-5">
              <form onSubmit={handleFormSubmit} className="space-y-2.5">
                <label
                  htmlFor="question-input"
                  className="block text-xs font-semibold uppercase tracking-wider text-[#64748B]"
                >
                  Regulatory Query
                </label>
                <div className="flex flex-col gap-2 sm:flex-row">
                  <input
                    id="question-input"
                    type="text"
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder="Ask about RBI agency commission, pension compensation, or savings bonds..."
                    className="min-w-0 flex-1 rounded-lg border border-[#E2E8F0] bg-white px-3.5 py-2.5 text-sm text-[#0F172A] placeholder-slate-400 transition focus:border-[#0F172A] focus:outline-none focus:ring-2 focus:ring-slate-900/10"
                  />
                  <button
                    type="submit"
                    disabled={loading || !question.trim()}
                    className="shrink-0 rounded-lg bg-[#0F172A] px-5 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {loading ? "Running..." : "Ask"}
                  </button>
                </div>
              </form>

              <div className="mt-3.5 flex flex-wrap gap-1.5">
                {DEMO_QUESTIONS.map((demo) => (
                  <button
                    key={demo}
                    type="button"
                    disabled={loading}
                    onClick={() => void submitQuery(demo)}
                    title={demo}
                    className="max-w-full truncate rounded-full border border-[#E2E8F0] bg-slate-50 px-3 py-1 text-xs text-[#334155] transition hover:border-slate-300 hover:bg-slate-100 hover:text-[#0F172A] disabled:opacity-50"
                  >
                    {demo}
                  </button>
                ))}
              </div>
            </div>

            {/* Error Banner */}
            {error && (
              <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
                {error}
              </div>
            )}

            {/* Compact Live 5-Stage Pipeline Bar */}
            {(loading || result) && (
              <div className="rounded-xl border border-[#E2E8F0] bg-white p-3.5 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-[#0F172A]">
                      Agent Pipeline
                    </span>
                    {loading && (
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-[#2563EB]">
                        <span className="h-2 w-2 animate-spin rounded-full border border-[#2563EB] border-t-transparent" />
                        {coldStartNotice
                          ? "Waking up server & verifying..."
                          : "Streaming"}
                      </span>
                    )}
                    {activeLatency !== null && (
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-medium text-[#334155]">
                        {(activeLatency / 1000).toFixed(2)}s
                      </span>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => setTraceExpanded((prev) => !prev)}
                    className="text-xs font-medium text-[#2563EB] hover:underline"
                  >
                    {traceExpanded ? "Hide trace" : "Inspect trace"}
                  </button>
                </div>

                {/* Single Sleek Horizontal Row */}
                <div className="mt-2.5 grid grid-cols-5 gap-1.5">
                  {PIPELINE_STAGES.map((stage, idx) => {
                    const st = getStageState(stage.key, idx);
                    const isFailedOrWarn =
                      st.status === "not_relevant" ||
                      st.status === "invalid" ||
                      st.status === "refused";
                    return (
                      <div
                        key={stage.key}
                        className={`flex items-center justify-between gap-1 rounded-lg border px-2 py-1.5 text-[11px] transition ${
                          st.active
                            ? "border-blue-300 bg-blue-50/70 text-[#2563EB]"
                            : st.done
                              ? isFailedOrWarn
                                ? "border-amber-200 bg-[#FFFBEB] text-[#D97706]"
                                : "border-emerald-200 bg-[#ECFDF5] text-[#059669]"
                              : "border-slate-200 bg-slate-50 text-[#64748B]"
                        }`}
                      >
                        <span className="truncate font-medium">{stage.label}</span>
                        <span className="shrink-0">
                          {st.active ? (
                            <span className="inline-block h-2.5 w-2.5 animate-spin rounded-full border-[1.5px] border-current border-t-transparent" />
                          ) : st.done ? (
                            st.runs > 1 ? (
                              <span className="font-mono text-[10px]">×{st.runs}</span>
                            ) : (
                              "✓"
                            )
                          ) : (
                            "·"
                          )}
                        </span>
                      </div>
                    );
                  })}
                </div>

                {traceExpanded && (
                  <div className="mt-3 space-y-2 border-t border-slate-100 pt-3">
                    {activeRewritten && (
                      <div className="rounded-lg border border-[#E2E8F0] bg-slate-50 px-3 py-2 text-xs">
                        <span className="font-semibold text-[#64748B]">
                          Rewritten Query:{" "}
                        </span>
                        <span className="font-mono text-[#0F172A]">
                          {activeRewritten}
                        </span>
                      </div>
                    )}
                    <ol className="space-y-1.5">
                      {activeTrace.map((step, idx) => (
                        <li
                          key={`${step.node}-${idx}`}
                          className="rounded-lg border border-slate-200/80 bg-slate-50/60 px-3 py-2 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-semibold text-[#0F172A]">
                              {idx + 1}. {step.node}
                            </span>
                            <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-[#334155] ring-1 ring-slate-200">
                              {step.status}
                            </span>
                          </div>
                          <p className="mt-1 leading-relaxed text-[#334155]">
                            {step.detail}
                          </p>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </div>
            )}

            {/* Verified Answer Card */}
            {result && !loading && (
              <>
                <div className="rounded-xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                        isRefusal
                          ? "border-amber-200 bg-[#FFFBEB] text-[#D97706]"
                          : "border-emerald-200 bg-[#ECFDF5] text-[#059669]"
                      }`}
                    >
                      <span>{isRefusal ? "⚠" : "✓"}</span>
                      <span>
                        {isRefusal
                          ? "Safely Refused · Out of Scope"
                          : `Verified & Grounded (${result.citations.length} citation${
                              result.citations.length === 1 ? "" : "s"
                            })`}
                      </span>
                    </span>
                    <span className="font-mono text-xs text-[#64748B]">
                      {(result.latency_ms / 1000).toFixed(2)}s
                    </span>
                  </div>

                  {activeQuestion && (
                    <p className="mb-3 text-xs font-medium text-[#64748B]">
                      Question:{" "}
                      <span className="text-[#0F172A]">{activeQuestion}</span>
                    </p>
                  )}

                  <AnswerMarkdown
                    answer={result.answer}
                    onCitationClick={(src, pg) => handleOpenPdf(src, pg)}
                  />
                </div>

                {/* Evidence Citations Strip */}
                {result.citations.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[#64748B]">
                      Evidence Citations ({result.citations.length})
                    </h3>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      {result.citations.map((cit, idx) => {
                        const isActive =
                          activeDoc === cit.source && activePage === cit.page;
                        return (
                          <button
                            key={`${cit.source}-${cit.page}-${idx}`}
                            type="button"
                            onClick={() =>
                              handleOpenPdf(cit.source, cit.page, cit.snippet)
                            }
                            className={`rounded-xl border bg-white p-3.5 text-left shadow-sm transition ${
                              isActive
                                ? "border-[#2563EB] border-l-4 border-l-[#2563EB] ring-1 ring-blue-200"
                                : "border-[#E2E8F0] hover:border-slate-300"
                            }`}
                          >
                            <div className="mb-1.5 flex items-center justify-between gap-2">
                              <span className="truncate font-mono text-xs font-semibold text-[#0F172A]">
                                {cit.source}
                              </span>
                              <span className="shrink-0 rounded bg-blue-50 px-2 py-0.5 font-mono text-[11px] font-medium text-[#2563EB]">
                                Page {cit.page}
                              </span>
                            </div>
                            <p className="line-clamp-2 text-xs leading-relaxed text-[#64748B]">
                              {cit.snippet}
                            </p>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </>
            )}

            {!result && !loading && !error && (
              <div className="rounded-xl border border-dashed border-[#E2E8F0] bg-white/70 p-8 text-center">
                <p className="text-sm font-medium text-[#0F172A]">
                  Ask a question across the {pdfs.length} RBI Master Directions
                </p>
                <p className="mt-1 text-xs text-[#64748B]">
                  Every answer is graded for relevance, verified claim-by-claim, and linked directly
                  to the source PDF page on the right.
                </p>
              </div>
            )}
          </section>

          {/* Right Pane (6 cols, sticky full-height Live PDF Workbench) */}
          <aside className="lg:col-span-6 lg:sticky lg:top-[72px] lg:h-[calc(100vh-88px)]">
            <div className="flex h-full flex-col overflow-hidden rounded-xl border border-[#E2E8F0] bg-white shadow-sm">
              {/* Dynamic Document Selector Dropdown */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] bg-slate-50/80 px-3.5 py-2.5">
                <div className="flex min-w-0 flex-1 items-center gap-2">
                  <span className="shrink-0 rounded-full border border-[#E2E8F0] bg-white px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#334155]">
                    {pdfs.length} Indexed RBI Master Directions
                  </span>
                  <select
                    aria-label="Select RBI Master Direction PDF"
                    value={activeDoc}
                    onChange={(e) => handleOpenPdf(e.target.value, 1, "")}
                    className="min-w-0 flex-1 truncate rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#0F172A] shadow-sm transition focus:border-[#0F172A] focus:outline-none"
                  >
                    {pdfs.map((pdf) => (
                      <option key={pdf.filename} value={pdf.filename}>
                        {pdf.title}
                        {pdf.pages > 0 ? ` (${pdf.pages}p)` : ""}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Active File & Page Header */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] px-4 py-2.5">
                <div className="flex min-w-0 items-center gap-2">
                  <span className="truncate font-mono text-xs font-semibold text-[#0F172A]">
                    {activeDoc}
                  </span>
                  <span className="shrink-0 rounded-full bg-blue-50 px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#2563EB]">
                    Page {activePage}
                    {(() => {
                      const info = pdfs.find((p) => p.filename === activeDoc);
                      return info && info.pages > 0 ? ` / ${info.pages}` : "";
                    })()}
                  </span>
                </div>
                <a
                  href={pdfUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="shrink-0 text-xs font-medium text-[#2563EB] hover:underline"
                >
                  Open in new tab ↗
                </a>
              </div>

              {/* Warm Matched Excerpt Bar when a citation is selected */}
              {selectedCitation && selectedCitation.snippet && (
                <div className="border-b border-amber-200 bg-amber-50/70 px-4 py-2.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#D97706]">
                    Matched Excerpt · Page {selectedCitation.page}
                  </p>
                  <p className="mt-0.5 line-clamp-3 text-xs leading-relaxed text-[#334155]">
                    &ldquo;{selectedCitation.snippet}&rdquo;
                  </p>
                </div>
              )}

              {/* Full-Height Embedded PDF Viewer */}
              <iframe
                key={`${activeDoc}-${activePage}`}
                src={pdfUrl}
                title={`${activeDoc} page ${activePage}`}
                className="min-h-[520px] w-full flex-1 bg-white"
              />
            </div>
          </aside>
        </main>
      )}

      {/* Slide-Over History Drawer */}
      <HistoryDrawer
        open={showHistoryDrawer}
        items={history}
        loading={historyLoading}
        selectedId={selectedHistoryId}
        onClose={() => setShowHistoryDrawer(false)}
        onRefresh={() => void loadHistory()}
        onSelect={handleSelectHistory}
      />
    </div>
  );
}
