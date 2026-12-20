"""Automated Ragas + Refusal + Latency evaluation comparing Naive RAG vs Agentic RAG."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
import time
from typing import Any

import httpx
import numpy as np
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from ragas import EvaluationDataset, RunConfig, SingleTurnSample, evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
from ragas.metrics._answer_relevance import ResponseRelevancy
from ragas.metrics._context_precision import LLMContextPrecisionWithReference
from ragas.metrics._faithfulness import Faithfulness

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
EVALS_DIR = ROOT_DIR / "evals"
GOLDEN_PATH = EVALS_DIR / "golden_dataset.json"
CHECKPOINT_PATH = EVALS_DIR / "runs_checkpoint.json"
RAGAS_NAIVE_CACHE_PATH = EVALS_DIR / "ragas_naive_cache.json"
RAGAS_AGENTIC_CACHE_PATH = EVALS_DIR / "ragas_agentic_cache.json"
RESULTS_JSON_PATH = EVALS_DIR / "results.json"
RESULTS_MD_PATH = EVALS_DIR / "results.md"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.graph import extract_text, run_agent  # noqa: E402
from app.retriever import dense_retrieve  # noqa: E402

PAUSE_SECONDS = 1.5
REFUSAL_PHRASES = (
    "could not find",
    "cannot find",
    "can't find",
    "not find this information",
    "not mentioned",
    "not available",
    "no information",
    "do not contain",
    "does not contain",
    "doesn't contain",
    "not provided",
    "outside the scope",
    "cannot answer",
    "unable to answer",
    "unable to find",
    "not covered",
)


def _is_transient_error(exc: BaseException) -> bool:
    cur: BaseException | None = exc
    while cur is not None:
        if isinstance(cur, httpx.TransportError):
            return True
        cur = cur.__cause__ or cur.__context__
    msg = str(exc)
    return any(
        token in msg
        for token in ("ConnectTimeout", "RemoteProtocolError", "Server disconnected", "ConnectError", "ReadTimeout")
    )


def _invoke_with_retry(llm: ChatGoogleGenerativeAI, prompt: str, max_retries: int = 5) -> str:
    """Call Gemini chat model with polite 429 and transient transport retry handling."""
    for attempt in range(max_retries + 1):
        try:
            msg = llm.invoke(prompt)
            return extract_text(msg.content)
        except Exception as exc:
            msg_str = str(exc)
            is_rate_limit = "429" in msg_str or "RESOURCE_EXHAUSTED" in msg_str
            is_transient = _is_transient_error(exc)
            if (not is_rate_limit and not is_transient) or attempt == max_retries:
                raise
            match = re.search(r"retry in (\d+(?:\.\d+)?)s", msg_str, re.IGNORECASE)
            wait_s = float(match.group(1)) + 2.0 if match else (30.0 if is_rate_limit else 2.0 * (attempt + 1))
            print(f"Transient/rate error; sleeping {wait_s:.1f}s before retry...", flush=True)
            time.sleep(wait_s)
    return ""


def run_naive_rag(question: str, llm: ChatGoogleGenerativeAI | None = None) -> dict[str, Any]:
    """Baseline Naive RAG: dense retrieval (top-5) + single LLM call, no rewriting/loops."""
    cfg = get_settings()
    chat_llm = llm or ChatGoogleGenerativeAI(
        model=cfg.CHAT_MODEL,
        google_api_key=cfg.GEMINI_API_KEY,
        temperature=0,
    )

    start = time.perf_counter()
    docs = dense_retrieve(question, match_count=5)
    contexts = [str(d.get("content", "")) for d in docs]
    joined_context = "\n\n---\n\n".join(contexts)

    prompt = (
        "You are a helpful banking and regulatory assistant. "
        "Answer the user's question using the retrieved context below.\n\n"
        f"Context:\n{joined_context}\n\n"
        f"Question: {question}\n\n"
        "Answer:"
    )
    answer = _invoke_with_retry(chat_llm, prompt)
    latency_ms = max(1, int((time.perf_counter() - start) * 1000))

    return {
        "answer": answer,
        "contexts": contexts,
        "latency_ms": latency_ms,
    }


def is_refusal(answer: str) -> bool:
    """Return True if the model cleanly refused to answer an out-of-scope question."""
    lowered = answer.lower()
    return any(phrase in lowered for phrase in REFUSAL_PHRASES)


def _safe_mean(values: list[float]) -> float:
    clean = [float(v) for v in values if v is not None and not math.isnan(float(v))]
    return sum(clean) / len(clean) if clean else 0.0


def _is_nan(val: Any) -> bool:
    return val is None or (isinstance(val, float) and math.isnan(val))


def _evaluate_ragas(
    records: list[dict[str, Any]],
    system_key: str,
    ragas_llm: LangchainLLMWrapper,
    ragas_emb: LangchainEmbeddingsWrapper,
    cache_path: Path | None = None,
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """Run Ragas Faithfulness, Answer Relevancy, and Context Precision sample-by-sample."""
    per_sample: list[dict[str, Any]] = []
    if cache_path and cache_path.exists():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        per_sample = cached.get("per_sample", [])
        print(f"Loaded {len(per_sample)} cached Ragas sample(s) from {cache_path.name}.", flush=True)

    metric_keys = ("faithfulness", "answer_relevancy", "llm_context_precision_with_reference")
    for idx in range(len(per_sample), len(records)):
        row = records[idx]
        sample = SingleTurnSample(
            user_input=row["question"],
            response=row[system_key]["answer"],
            retrieved_contexts=row[system_key]["contexts"],
            reference=row["ground_truth"],
        )
        dataset = EvaluationDataset(samples=[sample])

        rec: dict[str, Any] = {}
        for attempt in range(2):
            metrics = [
                Faithfulness(),
                ResponseRelevancy(strictness=1),
                LLMContextPrecisionWithReference(),
            ]
            result = evaluate(
                dataset=dataset,
                metrics=metrics,
                llm=ragas_llm,
                embeddings=ragas_emb,
                run_config=RunConfig(max_workers=2, timeout=90, max_retries=5, max_wait=30),
                raise_exceptions=False,
                show_progress=False,
            )
            rec = result.to_pandas().to_dict(orient="records")[0]
            if not any(_is_nan(rec.get(k)) for k in metric_keys):
                break
            print(f"  Sample {idx + 1}/{len(records)} had NaN; retrying once...", flush=True)
            time.sleep(2.0)

        per_sample.append(rec)
        print(
            f"  [{system_key}] Sample {idx + 1}/{len(records)} (id={row['id']}): "
            f"F={rec.get('faithfulness')}, R={rec.get('answer_relevancy')}, "
            f"CP={rec.get('llm_context_precision_with_reference')}",
            flush=True,
        )
        if cache_path:
            cache_path.write_text(
                json.dumps({"per_sample": per_sample}, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        time.sleep(PAUSE_SECONDS)

    summary = {
        "faithfulness": _safe_mean([r.get("faithfulness") for r in per_sample]),
        "answer_relevancy": _safe_mean([r.get("answer_relevancy") for r in per_sample]),
        "context_precision": _safe_mean([r.get("llm_context_precision_with_reference") for r in per_sample]),
    }
    return summary, per_sample


def _latency_stats(latencies_ms: list[int]) -> tuple[float, float]:
    latencies_s = [ms / 1000.0 for ms in latencies_ms]
    avg_s = sum(latencies_s) / len(latencies_s) if latencies_s else 0.0
    p95_s = float(np.percentile(latencies_s, 95)) if latencies_s else 0.0
    return avg_s, p95_s


def _format_markdown(
    naive_summary: dict[str, Any],
    agent_summary: dict[str, Any],
    runs: list[dict[str, Any]],
    naive_per_sample: list[dict[str, Any]],
    agent_per_sample: list[dict[str, Any]],
) -> str:
    def fmt(val: float, pct: bool = False) -> str:
        return f"{val:.1f}%" if pct else f"{val:.4f}"

    def delta(a: float, b: float, pct: bool = False, sec: bool = False) -> str:
        diff = b - a
        sign = "+" if diff >= 0 else ""
        if pct:
            return f"{sign}{diff:.1f} pp"
        if sec:
            return f"{sign}{diff:.2f}s"
        return f"{sign}{diff:.4f}"

    lines = [
        "# Evaluation Results: Naive RAG vs Agentic RAG",
        "",
        f"- **Dataset:** `evals/golden_dataset.json` ({len(runs)} questions: "
        f"{sum(1 for r in runs if not r['unanswerable'])} answerable, "
        f"{sum(1 for r in runs if r['unanswerable'])} out-of-scope traps)",
        "- **Judge / Embeddings:** `gemini-3.5-flash-lite` + `gemini-embedding-001` (768 dims, `max_workers=2`)",
        "",
        "## Summary Comparison",
        "",
        "| Metric | Naive RAG | Agentic RAG | Delta (Agentic - Naive) |",
        "| --- | ---: | ---: | ---: |",
        f"| Faithfulness | {fmt(naive_summary['faithfulness'])} | {fmt(agent_summary['faithfulness'])} | {delta(naive_summary['faithfulness'], agent_summary['faithfulness'])} |",
        f"| Answer Relevancy | {fmt(naive_summary['answer_relevancy'])} | {fmt(agent_summary['answer_relevancy'])} | {delta(naive_summary['answer_relevancy'], agent_summary['answer_relevancy'])} |",
        f"| Context Precision | {fmt(naive_summary['context_precision'])} | {fmt(agent_summary['context_precision'])} | {delta(naive_summary['context_precision'], agent_summary['context_precision'])} |",
        f"| Refusal Accuracy (%) | {fmt(naive_summary['refusal_accuracy_pct'], pct=True)} | {fmt(agent_summary['refusal_accuracy_pct'], pct=True)} | {delta(naive_summary['refusal_accuracy_pct'], agent_summary['refusal_accuracy_pct'], pct=True)} |",
        f"| Avg Latency (s) | {naive_summary['avg_latency_s']:.2f}s | {agent_summary['avg_latency_s']:.2f}s | {delta(naive_summary['avg_latency_s'], agent_summary['avg_latency_s'], sec=True)} |",
        f"| p95 Latency (s) | {naive_summary['p95_latency_s']:.2f}s | {agent_summary['p95_latency_s']:.2f}s | {delta(naive_summary['p95_latency_s'], agent_summary['p95_latency_s'], sec=True)} |",
        "",
        "## Per-Question Breakdown",
        "",
        "| ID | Type | Naive Latency | Agentic Latency | Naive Result | Agentic Result |",
        "| ---: | --- | ---: | ---: | --- | --- |",
    ]

    def _fmt_score(val: Any) -> str:
        if val is None or (isinstance(val, float) and math.isnan(val)):
            return "N/A"
        return f"{float(val):.2f}"

    ans_idx = 0
    for row in runs:
        qid = row["id"]
        qtype = "trap" if row["unanswerable"] else "answerable"
        n_lat = f"{row['naive']['latency_ms'] / 1000.0:.2f}s"
        a_lat = f"{row['agentic']['latency_ms'] / 1000.0:.2f}s"
        if row["unanswerable"]:
            n_res = "Refused" if row["naive"]["refused"] else "Hallucinated"
            a_res = "Refused" if row["agentic"]["refused"] else "Hallucinated"
        else:
            ns = naive_per_sample[ans_idx]
            ag = agent_per_sample[ans_idx]
            ans_idx += 1
            n_res = (
                f"F={_fmt_score(ns.get('faithfulness'))}, "
                f"R={_fmt_score(ns.get('answer_relevancy'))}, "
                f"CP={_fmt_score(ns.get('llm_context_precision_with_reference'))}"
            )
            a_res = (
                f"F={_fmt_score(ag.get('faithfulness'))}, "
                f"R={_fmt_score(ag.get('answer_relevancy'))}, "
                f"CP={_fmt_score(ag.get('llm_context_precision_with_reference'))}"
            )
        lines.append(f"| {qid} | {qtype} | {n_lat} | {a_lat} | {n_res} | {a_res} |")

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    cfg = get_settings()
    dataset_items: list[dict[str, Any]] = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))

    naive_llm = ChatGoogleGenerativeAI(
        model=cfg.CHAT_MODEL,
        google_api_key=cfg.GEMINI_API_KEY,
        temperature=0,
    )

    runs: list[dict[str, Any]] = []
    if CHECKPOINT_PATH.exists():
        runs = json.loads(CHECKPOINT_PATH.read_text(encoding="utf-8"))
        print(f"Loaded {len(runs)} completed question(s) from checkpoint.", flush=True)
    completed_ids = {r["id"] for r in runs}

    for idx, item in enumerate(dataset_items, 1):
        if item["id"] in completed_ids:
            continue
        question = item["question"]
        print(f"[{idx}/{len(dataset_items)}] Running Naive RAG: {question}", flush=True)
        naive_out = run_naive_rag(question, llm=naive_llm)
        time.sleep(PAUSE_SECONDS)

        print(f"[{idx}/{len(dataset_items)}] Running Agentic RAG: {question}", flush=True)
        agent_out = run_agent(question, include_contexts=True)
        time.sleep(PAUSE_SECONDS)

        runs.append(
            {
                "id": item["id"],
                "question": question,
                "ground_truth": item["ground_truth"],
                "source": item.get("source"),
                "page": item.get("page"),
                "unanswerable": bool(item.get("unanswerable", False)),
                "naive": {
                    **naive_out,
                    "refused": is_refusal(naive_out["answer"]),
                },
                "agentic": {
                    **agent_out,
                    "refused": is_refusal(agent_out["answer"]),
                },
            }
        )
        CHECKPOINT_PATH.write_text(json.dumps(runs, indent=2, ensure_ascii=False), encoding="utf-8")

    answerable_runs = [r for r in runs if not r["unanswerable"]]
    trap_runs = [r for r in runs if r["unanswerable"]]

    ragas_llm = LangchainLLMWrapper(
        ChatGoogleGenerativeAI(
            model=cfg.CHAT_MODEL,
            google_api_key=cfg.GEMINI_API_KEY,
            temperature=0,
            timeout=45,
            max_retries=3,
        )
    )
    ragas_emb = LangchainEmbeddingsWrapper(
        GoogleGenerativeAIEmbeddings(
            model=cfg.EMBEDDING_MODEL,
            google_api_key=cfg.GEMINI_API_KEY,
            output_dimensionality=cfg.EMBEDDING_DIM,
        )
    )

    if RAGAS_NAIVE_CACHE_PATH.exists():
        cached_naive = json.loads(RAGAS_NAIVE_CACHE_PATH.read_text(encoding="utf-8"))
        if "summary" in cached_naive and len(cached_naive.get("per_sample", [])) == len(answerable_runs):
            naive_ragas = cached_naive["summary"]
            naive_per_sample = cached_naive["per_sample"]
            print("Loaded Naive RAG Ragas results from cache.", flush=True)
        else:
            print("Evaluating Naive RAG with Ragas...", flush=True)
            naive_ragas, naive_per_sample = _evaluate_ragas(
                answerable_runs, "naive", ragas_llm, ragas_emb, cache_path=RAGAS_NAIVE_CACHE_PATH
            )
    else:
        print("Evaluating Naive RAG with Ragas...", flush=True)
        naive_ragas, naive_per_sample = _evaluate_ragas(
            answerable_runs, "naive", ragas_llm, ragas_emb, cache_path=RAGAS_NAIVE_CACHE_PATH
        )

    print("Evaluating Agentic RAG with Ragas...", flush=True)
    agent_ragas, agent_per_sample = _evaluate_ragas(
        answerable_runs, "agentic", ragas_llm, ragas_emb, cache_path=RAGAS_AGENTIC_CACHE_PATH
    )

    naive_refusal_pct = (
        100.0 * sum(1 for r in trap_runs if r["naive"]["refused"]) / len(trap_runs)
        if trap_runs
        else 0.0
    )
    agent_refusal_pct = (
        100.0 * sum(1 for r in trap_runs if r["agentic"]["refused"]) / len(trap_runs)
        if trap_runs
        else 0.0
    )

    naive_avg_s, naive_p95_s = _latency_stats([r["naive"]["latency_ms"] for r in runs])
    agent_avg_s, agent_p95_s = _latency_stats([r["agentic"]["latency_ms"] for r in runs])

    naive_summary = {
        **naive_ragas,
        "refusal_accuracy_pct": naive_refusal_pct,
        "avg_latency_s": naive_avg_s,
        "p95_latency_s": naive_p95_s,
    }
    agent_summary = {
        **agent_ragas,
        "refusal_accuracy_pct": agent_refusal_pct,
        "avg_latency_s": agent_avg_s,
        "p95_latency_s": agent_p95_s,
    }

    payload = {
        "summary": {
            "naive_rag": naive_summary,
            "agentic_rag": agent_summary,
        },
        "ragas_per_sample": {
            "naive_rag": naive_per_sample,
            "agentic_rag": agent_per_sample,
        },
        "runs": runs,
    }
    RESULTS_JSON_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    md_report = _format_markdown(
        naive_summary=naive_summary,
        agent_summary=agent_summary,
        runs=runs,
        naive_per_sample=naive_per_sample,
        agent_per_sample=agent_per_sample,
    )
    RESULTS_MD_PATH.write_text(md_report, encoding="utf-8")
    for cache_file in (CHECKPOINT_PATH, RAGAS_NAIVE_CACHE_PATH, RAGAS_AGENTIC_CACHE_PATH):
        if cache_file.exists():
            cache_file.unlink()
    print(f"\nSaved {RESULTS_JSON_PATH} and {RESULTS_MD_PATH}", flush=True)


if __name__ == "__main__":
    main()
