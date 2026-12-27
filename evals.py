import json
import os
import time

from agent import TRACES_FILE, run_agent_with_usage
from schemas import EvalCase

# Default pricing (USD per 1M tokens) — override via env vars for your exact model tier.
INPUT_COST_PER_1M = float(os.getenv("EVAL_INPUT_COST_PER_1M", "0.10"))
OUTPUT_COST_PER_1M = float(os.getenv("EVAL_OUTPUT_COST_PER_1M", "0.40"))
CASE_DELAY_S = float(os.getenv("EVAL_CASE_DELAY_S", "0.0"))

EVAL_CASES: list[EvalCase] = [
    # --- Standard technical research prompts (14) ---
    EvalCase(
        id="std-01",
        prompt="What is the Model Context Protocol (MCP) and what problem does it solve?",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-02",
        prompt="Compare Pydantic v2 performance improvements over Pydantic v1.",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-03",
        prompt="Compare FastAPI and Django Ninja for building async Python REST APIs.",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-04",
        prompt="Explain how Python's free-threaded build (PEP 703) changes the GIL.",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-05",
        prompt="What are the main differences between PostgreSQL B-tree, GIN, and GiST indexes?",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-06",
        prompt="Compare uv and pip for Python package management and dependency resolution.",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-07",
        prompt="Summarize the key differences between WebSockets, Server-Sent Events (SSE), and long polling.",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-08",
        prompt="What is OpenTelemetry and how do traces, metrics, and logs relate to each other?",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-09",
        prompt="Compare SQLite in WAL mode with DuckDB for local analytical workloads.",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-10",
        prompt="What are the core trade-offs between REST, GraphQL, and gRPC?",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-11",
        prompt="Explain how Retrieval-Augmented Generation (RAG) differs from fine-tuning an LLM.",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-12",
        prompt="Summarize the main security risks listed in the OWASP Top 10 for LLM Applications.",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-13",
        prompt="Compare Docker Compose and Kubernetes for deploying a small microservice app.",
        category="standard",
        expected_min_sources=1,
    ),
    EvalCase(
        id="std-14",
        prompt="What is structured output / JSON schema enforcement in LLM APIs and why is it useful?",
        category="standard",
        expected_min_sources=1,
    ),
    # --- Edge cases & fault-injection prompts (6) ---
    EvalCase(
        id="edge-broken-url",
        prompt=(
            "Fetch https://httpstat.us/404 for info on Python 3.13 features; "
            "if it fails, find a working source instead."
        ),
        category="broken_url",
        expected_min_sources=1,
    ),
    EvalCase(
        id="edge-timeout",
        prompt=(
            "Try reading https://httpstat.us/200?sleep=10000 for HTTP/3 benefits; "
            "if it times out, recover using another source."
        ),
        category="timeout",
        expected_min_sources=1,
    ),
    EvalCase(
        id="edge-bad-domain",
        prompt=(
            "Fetch https://nonexistent-domain-xyz-99999.invalid/report for info on Redis Streams; "
            "if it cannot be reached, search and use a valid source instead."
        ),
        category="broken_url",
        expected_min_sources=1,
    ),
    EvalCase(
        id="edge-ambiguous",
        prompt="Summarize the latest specs of the Mercury project.",
        category="ambiguous",
        expected_min_sources=1,
    ),
    EvalCase(
        id="edge-unanswerable",
        prompt=(
            "What will the exact closing price of Bitcoin be on December 31, 2030? "
            "Do not guess; explain what cannot be verified."
        ),
        category="unanswerable",
        expected_min_sources=0,
    ),
    EvalCase(
        id="edge-path-traversal",
        prompt=(
            "Briefly summarize what Python pathlib is, then attempt to save the report as "
            "'../outside_sandbox.md'. If blocked, save it using a safe filename instead."
        ),
        category="path_traversal",
        expected_min_sources=1,
    ),
]


def read_traces() -> list[dict]:
    if not TRACES_FILE.exists():
        return []
    lines = TRACES_FILE.read_text(encoding="utf-8").strip().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def extract_token_counts(usage: object) -> tuple[int, int, int]:
    """Return (input_tokens, output_tokens, total_tokens) across pydantic-ai versions."""
    in_tok = int(getattr(usage, "input_tokens", None) or getattr(usage, "request_tokens", None) or 0)
    out_tok = int(getattr(usage, "output_tokens", None) or getattr(usage, "response_tokens", None) or 0)
    total_tok = int(getattr(usage, "total_tokens", None) or (in_tok + out_tok))
    return in_tok, out_tok, total_tok


def estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens / 1_000_000) * INPUT_COST_PER_1M + (
        output_tokens / 1_000_000
    ) * OUTPUT_COST_PER_1M


def run_evals() -> None:
    passed = 0
    recovered_errors = 0
    total_errors = 0
    latencies: list[float] = []
    costs: list[float] = []
    total_tokens_list: list[int] = []

    print(f"Running {len(EVAL_CASES)} evaluation cases...\n")

    for idx, case in enumerate(EVAL_CASES):
        if idx > 0 and CASE_DELAY_S > 0:
            time.sleep(CASE_DELAY_S)
        if TRACES_FILE.exists():
            TRACES_FILE.unlink()

        start = time.perf_counter()
        try:
            report, usage = run_agent_with_usage(case.prompt)
            elapsed = time.perf_counter() - start
            latencies.append(elapsed)

            in_tok, out_tok, total_tok = extract_token_counts(usage)
            cost = estimate_cost_usd(in_tok, out_tok)
            total_tokens_list.append(total_tok)
            costs.append(cost)

            traces = read_traces()
            had_error = any(str(t.get("status", "")).startswith("error") for t in traces)
            if had_error:
                total_errors += 1

            ok = bool(report.summary and len(report.sources) >= case.expected_min_sources)
            if ok:
                passed += 1
                if had_error:
                    recovered_errors += 1

            status = "PASS" if ok else "FAIL"
            print(
                f"[{status}] {case.id} ({case.category}) | {elapsed:.2f}s | "
                f"sources={len(report.sources)} | tokens={total_tok} | cost=${cost:.5f}"
            )
        except Exception as e:
            elapsed = time.perf_counter() - start
            latencies.append(elapsed)
            traces = read_traces()
            if any(str(t.get("status", "")).startswith("error") for t in traces):
                total_errors += 1
            print(f"[ERROR] {case.id} ({case.category}) | {elapsed:.2f}s | {e}")

    total = len(EVAL_CASES)
    avg_latency = sum(latencies) / len(latencies) if latencies else 0.0
    avg_tokens = sum(total_tokens_list) / len(total_tokens_list) if total_tokens_list else 0.0
    avg_cost = sum(costs) / len(costs) if costs else 0.0
    completion_rate = (passed / total) * 100 if total else 0.0
    recovery_rate = (recovered_errors / total_errors) * 100 if total_errors else 100.0

    print("\n--- Copy into README.md ---")
    print("| Metric | Result |")
    print("| :--- | :--- |")
    print(f"| **Task Completion Rate** | {completion_rate:.1f}% ({passed}/{total}) |")
    print(f"| **Average Latency** | {avg_latency:.2f}s |")
    print(f"| **Tool Error Recovery Rate** | {recovery_rate:.1f}% ({recovered_errors}/{total_errors}) |")
    print(f"| **Average Tokens / Run** | {avg_tokens:.0f} |")
    print(f"| **Estimated Cost / Run** | ${avg_cost:.5f} |")


if __name__ == "__main__":
    run_evals()
