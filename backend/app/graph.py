"""LangGraph self-correcting Agentic RAG graph with retrieval grading and citation verification."""

from collections.abc import Iterator
from functools import lru_cache
import json
import re
import time
from typing import Any, Literal, TypedDict

import httpx
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, StateGraph
from supabase import Client, ClientOptions, create_client

from app.config import get_settings
from app.retriever import hybrid_retrieve

REFUSAL_MESSAGE = "I could not find this information in the provided RBI Master Directions."
CITATION_PATTERN = re.compile(r"\[([^,\[\]]+?\.pdf),\s*p\.?\s*(\d+)\]", re.IGNORECASE)


class AgentState(TypedDict):
    """State carried across the self-correcting RAG graph."""

    question: str
    rewritten_query: str
    docs: list[dict[str, Any]]
    context_relevant: bool
    retrieval_retries: int
    draft_answer: str
    citations: list[dict[str, Any]]
    citations_valid: bool
    verification_feedback: str
    draft_retries: int
    trace: list[dict[str, Any]]


def extract_text(content: Any) -> str:
    """Normalize Gemini AIMessage.content (string or list of typed blocks) to plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text")
                if text is not None:
                    parts.append(str(text))
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(part for part in parts if part).strip()
    return str(content).strip()


_FAST_LLM_ENABLED = True


@lru_cache
def _get_llm() -> ChatGoogleGenerativeAI:
    cfg = get_settings()
    return ChatGoogleGenerativeAI(
        model=cfg.CHAT_MODEL,
        google_api_key=cfg.GEMINI_API_KEY,
        temperature=0,
    )


@lru_cache
def _get_fast_llm() -> ChatGoogleGenerativeAI:
    """Return a low-thinking fast LLM for lightweight routing/grading/verifying nodes."""
    cfg = get_settings()
    try:
        return ChatGoogleGenerativeAI(
            model=cfg.CHAT_MODEL,
            google_api_key=cfg.GEMINI_API_KEY,
            temperature=0,
            thinking_budget=0,
        )
    except Exception:
        return _get_llm()


@lru_cache
def _get_supabase() -> Client:
    cfg = get_settings()
    options = ClientOptions(
        httpx_client=httpx.Client(
            http2=False,
            timeout=httpx.Timeout(15.0, connect=10.0),
        ),
        postgrest_client_timeout=15,
    )
    return create_client(cfg.SUPABASE_URL, cfg.SUPABASE_SERVICE_ROLE_KEY, options=options)


def _is_transient_error(exc: BaseException) -> bool:
    """Check exception and its cause chain for transient network/transport failures."""
    msg = str(exc)
    if "getaddrinfo failed" in msg:
        return False
    cur: BaseException | None = exc
    while cur is not None:
        if isinstance(cur, httpx.TransportError) and "getaddrinfo failed" not in str(cur):
            return True
        cur = cur.__cause__ or cur.__context__
    return any(
        token in msg
        for token in ("ConnectTimeout", "RemoteProtocolError", "Server disconnected", "ReadTimeout")
    )


def _invoke_llm_text(prompt: str, fast: bool = False, max_retries: int = 5) -> str:
    """Invoke Gemini chat model with rate-limit/transient retry and safe fast-LLM fallback."""
    global _FAST_LLM_ENABLED
    use_fast = fast and _FAST_LLM_ENABLED

    for attempt in range(max_retries + 1):
        try:
            client = _get_fast_llm() if use_fast else _get_llm()
            msg = client.invoke(prompt)
            return extract_text(msg.content)
        except Exception as exc:
            msg_str = str(exc)
            if use_fast and (
                "INVALID_ARGUMENT" in msg_str
                or "thinking" in msg_str.lower()
                or "budget" in msg_str.lower()
            ):
                _FAST_LLM_ENABLED = False
                use_fast = False
                continue

            is_rate_limit = "429" in msg_str or "RESOURCE_EXHAUSTED" in msg_str
            is_transient = _is_transient_error(exc)
            if (not is_rate_limit and not is_transient) or attempt == max_retries:
                raise
            if is_transient:
                _get_llm.cache_clear()
                _get_fast_llm.cache_clear()
            match = re.search(r"retry in (\d+(?:\.\d+)?)s", msg_str, re.IGNORECASE)
            wait_s = float(match.group(1)) + 2.0 if match else (30.0 if is_rate_limit else 2.0 * (attempt + 1))
            time.sleep(wait_s)
    return ""


def _parse_json_dict(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from LLM output, stripping optional markdown fences."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed
    raise ValueError(f"Could not parse JSON object from LLM response: {raw_text!r}")


def _format_docs_for_prompt(docs: list[dict[str, Any]]) -> str:
    """Format retrieved chunks with explicit source and page labels."""
    blocks: list[str] = []
    for idx, doc in enumerate(docs, 1):
        meta = doc.get("metadata") or {}
        source = meta.get("source", "unknown")
        page = meta.get("page", "?")
        blocks.append(f"[{idx}] [{source}, p.{page}]\n{doc.get('content', '')}")
    return "\n\n".join(blocks)


def _extract_used_citations(answer: str, docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build deduplicated {source, page, snippet} citations referenced in answer."""
    doc_lookup: dict[tuple[str, int], str] = {}
    for doc in docs:
        meta = doc.get("metadata") or {}
        source = str(meta.get("source", ""))
        page = meta.get("page")
        if source and isinstance(page, int) and (source, page) not in doc_lookup:
            snippet = " ".join(str(doc.get("content", "")).split())[:200]
            doc_lookup[(source, page)] = snippet

    seen: set[tuple[str, int]] = set()
    citations: list[dict[str, Any]] = []
    for src, page_str in CITATION_PATTERN.findall(answer):
        key = (src.strip(), int(page_str))
        if key in doc_lookup and key not in seen:
            seen.add(key)
            citations.append(
                {
                    "source": key[0],
                    "page": key[1],
                    "snippet": doc_lookup[key],
                }
            )
    return citations


def rewrite_query(state: AgentState) -> dict[str, Any]:
    """Rewrite user question into a crisp RBI regulatory search query."""
    is_retry = bool(state.get("rewritten_query"))
    new_retries = state["retrieval_retries"] + 1 if is_retry else state["retrieval_retries"]

    if not is_retry:
        prompt = (
            "You are a search query rewriter for Reserve Bank of India (RBI) Master Directions "
            "(covering agency commission, government pension disbursement, relief/savings bonds, "
            "branch authorisation, PPIs, card transactions, ATM/PoS withdrawals, note sorting, "
            "currency distribution penalties, and LEI/UTI unique identifiers).\n"
            "Rewrite the user's question into a concise, keyword-rich regulatory search query "
            "expanding casual phrasing and abbreviations into formal RBI terminology.\n"
            "Return ONLY the search query text, with no quotes or explanation.\n\n"
            f"User question: {state['question']}"
        )
    else:
        prompt = (
            "You are a search query rewriter for Reserve Bank of India (RBI) Master Directions.\n"
            f"Previous search query '{state['rewritten_query']}' did not retrieve sufficient relevant evidence.\n"
            "Generate an alternative search query using broader synonyms, official RBI terms, or "
            "different keywords to locate relevant clauses.\n"
            "Return ONLY the new search query text, with no quotes or explanation.\n\n"
            f"Original user question: {state['question']}\n"
            f"Retry attempt: {new_retries}"
        )

    rewritten = _invoke_llm_text(prompt, fast=True).strip().strip('"').strip("'")
    trace = list(state.get("trace", []))
    trace.append(
        {
            "node": "rewrite_query",
            "status": "retry" if is_retry else "ok",
            "detail": f"Attempt {new_retries + 1}: {rewritten}",
        }
    )
    return {
        "rewritten_query": rewritten,
        "retrieval_retries": new_retries,
        "trace": trace,
    }


def retrieve(state: AgentState) -> dict[str, Any]:
    """Run hybrid retrieval (FTS + vector similarity) for the rewritten query."""
    docs = hybrid_retrieve(state["rewritten_query"], match_count=5)
    summary = ", ".join(
        f"{(d.get('metadata') or {}).get('source', '?')}:p{(d.get('metadata') or {}).get('page', '?')}"
        for d in docs[:3]
    )
    trace = list(state.get("trace", []))
    trace.append(
        {
            "node": "retrieve",
            "status": "ok" if docs else "empty",
            "detail": f"Retrieved {len(docs)} chunks (top: {summary or 'none'})",
        }
    )
    return {"docs": docs, "trace": trace}


def grade_context(state: AgentState) -> dict[str, Any]:
    """Grade whether retrieved chunks contain sufficient evidence to answer the question."""
    docs = state.get("docs", [])
    if not docs:
        relevant = False
        reason = "No document chunks retrieved."
    else:
        prompt = (
            "You are a strict relevance grader for an RBI regulatory RAG system.\n"
            "Determine whether the retrieved document chunks contain sufficient factual evidence "
            "to directly answer the user's question.\n"
            "If the question asks about a topic NOT covered in the chunks (for example, unrelated "
            "taxes or topics absent from the provided text), mark relevant=false.\n"
            'Respond ONLY with valid JSON: {"relevant": true/false, "reason": "short explanation"}\n\n'
            f"Question: {state['question']}\n\n"
            f"Retrieved chunks:\n{_format_docs_for_prompt(docs)}"
        )
        raw = _invoke_llm_text(prompt, fast=True)
        try:
            parsed = _parse_json_dict(raw)
            relevant = bool(parsed.get("relevant", False))
            reason = str(parsed.get("reason", "")).strip() or (
                "Relevant evidence found." if relevant else "Insufficient evidence."
            )
        except Exception as exc:
            relevant = False
            reason = f"Grader parse fallback ({exc})"

    trace = list(state.get("trace", []))
    trace.append(
        {
            "node": "grade_context",
            "status": "relevant" if relevant else "not_relevant",
            "detail": reason,
        }
    )
    return {"context_relevant": relevant, "trace": trace}


def route_after_grade(state: AgentState) -> Literal["rewrite_query", "generate_answer"]:
    """Retry query rewriting up to 2 times if retrieved context is not relevant."""
    if not state["context_relevant"] and state["retrieval_retries"] < 2:
        return "rewrite_query"
    return "generate_answer"


def generate_answer(state: AgentState) -> dict[str, Any]:
    """Draft a grounded answer with inline citations, or refuse if no relevant context exists."""
    is_retry = bool(state.get("verification_feedback"))
    new_draft_retries = state["draft_retries"] + 1 if is_retry else state["draft_retries"]
    trace = list(state.get("trace", []))

    if not state["context_relevant"]:
        trace.append(
            {
                "node": "generate_answer",
                "status": "refused",
                "detail": "Exhausted retrieval attempts without relevant RBI context.",
            }
        )
        return {
            "draft_answer": REFUSAL_MESSAGE,
            "citations": [],
            "draft_retries": new_draft_retries,
            "trace": trace,
        }

    feedback_section = ""
    if is_retry:
        feedback_section = (
            "\n\nYour previous draft failed citation verification with this feedback:\n"
            f"{state['verification_feedback']}\n"
            "Fix every issue listed above. Do not include any unsupported numbers, facts, or citations."
        )

    prompt = (
        "You are an RBI regulatory assistant. Answer the user's question clearly and concisely "
        "using ONLY facts explicitly stated in the retrieved chunks below.\n"
        "Every factual claim or rate MUST include an inline citation in the exact format "
        "[filename.pdf, p.X] matching the chunk header (for example: [rbi_govt_pension_disbursement_2026.pdf, p.13]).\n"
        "If a sub-part of the question is not stated in the chunks, explicitly say so rather than guessing."
        f"{feedback_section}\n\n"
        f"Question: {state['question']}\n\n"
        f"Retrieved chunks:\n{_format_docs_for_prompt(state['docs'])}"
    )

    draft = _invoke_llm_text(prompt)
    citations = _extract_used_citations(draft, state["docs"])

    trace.append(
        {
            "node": "generate_answer",
            "status": "retry" if is_retry else "ok",
            "detail": f"Generated draft with {len(citations)} verified source-page citation(s).",
        }
    )
    return {
        "draft_answer": draft,
        "citations": citations,
        "draft_retries": new_draft_retries,
        "trace": trace,
    }


def verify_citations(state: AgentState) -> dict[str, Any]:
    """Verify every claim, number, and inline citation in draft_answer against retrieved chunks."""
    trace = list(state.get("trace", []))

    if not state["context_relevant"]:
        trace.append(
            {
                "node": "verify_citations",
                "status": "skipped",
                "detail": "Refusal response returned; no grounded claims to verify.",
            }
        )
        return {
            "citations_valid": True,
            "verification_feedback": "",
            "trace": trace,
        }

    docs = state.get("docs", [])
    available_keys = {
        (str((d.get("metadata") or {}).get("source", "")), (d.get("metadata") or {}).get("page"))
        for d in docs
    }
    cited_matches = CITATION_PATTERN.findall(state["draft_answer"])
    missing_refs = [
        f"[{src.strip()}, p.{pg}]"
        for src, pg in cited_matches
        if (src.strip(), int(pg)) not in available_keys
    ]

    prompt = (
        "You are a strict fact-checker and citation auditor.\n"
        "Check EVERY factual claim, percentage/amount, condition, and [source, p.X] citation in the draft answer "
        "against the retrieved chunks.\n"
        "Mark valid=false if ANY claim or number is unsupported, distorted, or attributed to the wrong source/page, "
        "or if the answer makes factual claims without citations.\n"
        'Respond ONLY with valid JSON: {"valid": true/false, "feedback": "specific issues if invalid, else empty string"}\n\n'
        f"Question: {state['question']}\n\n"
        f"Draft answer:\n{state['draft_answer']}\n\n"
        f"Retrieved chunks:\n{_format_docs_for_prompt(docs)}"
    )

    raw = _invoke_llm_text(prompt, fast=True)
    try:
        parsed = _parse_json_dict(raw)
        valid = bool(parsed.get("valid", False))
        feedback = str(parsed.get("feedback", "")).strip()
    except Exception as exc:
        valid = False
        feedback = f"Verifier parse error ({exc})"

    if missing_refs:
        valid = False
        ref_msg = f"Citations not present in retrieved chunks: {', '.join(missing_refs)}"
        feedback = f"{feedback}; {ref_msg}".strip("; ") if feedback else ref_msg

    if not cited_matches:
        valid = False
        no_cit_msg = "Draft answer contains no [filename.pdf, p.X] inline citations."
        feedback = f"{feedback}; {no_cit_msg}".strip("; ") if feedback else no_cit_msg

    trace.append(
        {
            "node": "verify_citations",
            "status": "valid" if valid else "invalid",
            "detail": feedback or "All claims, numbers, and citations verified.",
        }
    )
    return {
        "citations_valid": valid,
        "verification_feedback": "" if valid else feedback,
        "trace": trace,
    }


def route_after_verify(state: AgentState) -> Literal["generate_answer", "__end__"]:
    """Regenerate answer once if citation verification fails."""
    if not state["citations_valid"] and state["draft_retries"] < 1:
        return "generate_answer"
    return END


def _build_graph():
    builder = StateGraph(AgentState)
    builder.add_node("rewrite_query", rewrite_query)
    builder.add_node("retrieve", retrieve)
    builder.add_node("grade_context", grade_context)
    builder.add_node("generate_answer", generate_answer)
    builder.add_node("verify_citations", verify_citations)

    builder.set_entry_point("rewrite_query")
    builder.add_edge("rewrite_query", "retrieve")
    builder.add_edge("retrieve", "grade_context")
    builder.add_conditional_edges(
        "grade_context",
        route_after_grade,
        {
            "rewrite_query": "rewrite_query",
            "generate_answer": "generate_answer",
        },
    )
    builder.add_edge("generate_answer", "verify_citations")
    builder.add_conditional_edges(
        "verify_citations",
        route_after_verify,
        {
            "generate_answer": "generate_answer",
            END: END,
        },
    )
    return builder.compile()


_COMPILED_GRAPH = _build_graph()


def _build_initial_state(question: str) -> AgentState:
    """Create a fresh initial AgentState for a user query."""
    return {
        "question": question,
        "rewritten_query": "",
        "docs": [],
        "context_relevant": False,
        "retrieval_retries": 0,
        "draft_answer": "",
        "citations": [],
        "citations_valid": False,
        "verification_feedback": "",
        "draft_retries": 0,
        "trace": [],
    }


def _log_query_run(question: str, result: dict[str, Any]) -> None:
    """Persist completed run metadata to Supabase query_logs with transport retries."""
    log_row = {
        "question": question,
        "rewritten_query": result["rewritten_query"],
        "answer": result["answer"],
        "citations": result["citations"],
        "trace": result["trace"],
        "latency_ms": result["latency_ms"],
    }
    for attempt in range(5):
        try:
            _get_supabase().table("query_logs").insert(log_row).execute()
            break
        except httpx.TransportError:
            _get_supabase.cache_clear()
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)


def run_agent(question: str, include_contexts: bool = False) -> dict[str, Any]:
    """Run the self-correcting RAG graph, log the run to query_logs, and return the result."""
    start = time.perf_counter()
    final_state = _COMPILED_GRAPH.invoke(_build_initial_state(question))
    latency_ms = max(1, int((time.perf_counter() - start) * 1000))

    result = {
        "answer": final_state["draft_answer"],
        "rewritten_query": final_state["rewritten_query"],
        "citations": final_state["citations"],
        "trace": final_state["trace"],
        "latency_ms": latency_ms,
    }
    if include_contexts:
        result["contexts"] = [str(d.get("content", "")) for d in final_state.get("docs", [])]

    _log_query_run(question, result)
    return result


def stream_agent(question: str) -> Iterator[dict[str, Any]]:
    """Stream node-level trace updates as they execute, then emit and log the final payload."""
    start = time.perf_counter()
    rewritten_query = ""
    answer = ""
    citations: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []

    for chunk in _COMPILED_GRAPH.stream(_build_initial_state(question), stream_mode="updates"):
        for node_name, update in chunk.items():
            if not isinstance(update, dict):
                continue
            if "rewritten_query" in update:
                rewritten_query = str(update["rewritten_query"])
            if "draft_answer" in update:
                answer = str(update["draft_answer"])
            if "citations" in update:
                citations = list(update["citations"])
            if "trace" in update and update["trace"]:
                trace = list(update["trace"])
                latest_step = trace[-1]
                elapsed_ms = max(1, int((time.perf_counter() - start) * 1000))
                yield {
                    "event": "trace",
                    "data": {
                        "node": node_name,
                        "step": latest_step,
                        "rewritten_query": rewritten_query,
                        "elapsed_ms": elapsed_ms,
                    },
                }

    latency_ms = max(1, int((time.perf_counter() - start) * 1000))
    result = {
        "answer": answer,
        "rewritten_query": rewritten_query,
        "citations": citations,
        "trace": trace,
        "latency_ms": latency_ms,
    }
    _log_query_run(question, result)
    yield {"event": "final", "data": result}
