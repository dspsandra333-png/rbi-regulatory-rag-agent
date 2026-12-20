$ErrorActionPreference = "Stop"

$RootDir = $PSScriptRoot
$BackendPython = Join-Path $RootDir "backend\.venv\Scripts\python.exe"
$EvalScript = Join-Path $RootDir "evals\run_eval.py"
$ResultsJson = Join-Path $RootDir "evals\results.json"
$BackendEvalsJson = Join-Path $RootDir "backend\app\evals_results.json"

if (-not (Test-Path $BackendPython)) {
    Write-Error "Backend virtual environment not found at $BackendPython."
    exit 1
}

Write-Host "Running Ragas evaluation harness (Naive RAG vs Agentic RAG)..." -ForegroundColor Cyan
Push-Location $RootDir
try {
    & $BackendPython $EvalScript
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    if (-not (Test-Path $ResultsJson)) {
        Write-Error "Expected evaluation output not found at $ResultsJson"
        exit 1
    }

    Copy-Item -Path $ResultsJson -Destination $BackendEvalsJson -Force
    Write-Host "Copied evals/results.json -> backend/app/evals_results.json" -ForegroundColor Green

    @'
import json
import re
from pathlib import Path

root = Path.cwd()
results = json.loads((root / "evals" / "results.json").read_text(encoding="utf-8"))
naive = results["summary"]["naive_rag"]
agentic = results["summary"]["agentic_rag"]
runs = results.get("runs", [])
n_total = len(runs)
n_ans = sum(1 for r in runs if not r.get("unanswerable"))
n_trap = n_total - n_ans


def fmt_delta(diff: float, suffix: str = "", decimals: int = 4) -> str:
    sign = "+" if diff >= 0 else ""
    return f"{sign}{diff:.{decimals}f}{suffix}"


table = "\n".join(
    [
        f"*Evaluated on {n_total} queries ({n_ans} answerable RBI questions, {n_trap} out-of-scope traps) using `gemini-3.5-flash-lite` + `gemini-embedding-001` (768 dims, `max_workers=2`).*",
        "",
        "| Metric | Naive RAG | Agentic RAG | Delta (Agentic - Naive) |",
        "| --- | ---: | ---: | ---: |",
        f"| Faithfulness | {naive['faithfulness']:.4f} | {agentic['faithfulness']:.4f} | {fmt_delta(agentic['faithfulness'] - naive['faithfulness'])} |",
        f"| Answer Relevancy | {naive['answer_relevancy']:.4f} | {agentic['answer_relevancy']:.4f} | {fmt_delta(agentic['answer_relevancy'] - naive['answer_relevancy'])} |",
        f"| Context Precision | {naive['context_precision']:.4f} | {agentic['context_precision']:.4f} | {fmt_delta(agentic['context_precision'] - naive['context_precision'])} |",
        f"| Refusal Accuracy (%) | {naive['refusal_accuracy_pct']:.1f}% | {agentic['refusal_accuracy_pct']:.1f}% | {fmt_delta(agentic['refusal_accuracy_pct'] - naive['refusal_accuracy_pct'], ' pp', 1)} |",
        f"| Avg Latency (s) | {naive['avg_latency_s']:.2f}s | {agentic['avg_latency_s']:.2f}s | {fmt_delta(agentic['avg_latency_s'] - naive['avg_latency_s'], 's', 2)} |",
        f"| p95 Latency (s) | {naive['p95_latency_s']:.2f}s | {agentic['p95_latency_s']:.2f}s | {fmt_delta(agentic['p95_latency_s'] - naive['p95_latency_s'], 's', 2)} |",
    ]
)

readme_path = root / "README.md"
text = readme_path.read_text(encoding="utf-8")
pattern = r"<!-- EVAL_RESULTS_START -->.*?<!-- EVAL_RESULTS_END -->"
replacement = f"<!-- EVAL_RESULTS_START -->\n{table}\n<!-- EVAL_RESULTS_END -->"
updated, count = re.subn(pattern, replacement, text, flags=re.DOTALL)
if count != 1:
    raise RuntimeError("Could not locate EVAL_RESULTS markers in README.md")
readme_path.write_text(updated, encoding="utf-8")
print("Updated README.md with evaluation results table.")
'@ | & $BackendPython -
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}
finally {
    Pop-Location
}
