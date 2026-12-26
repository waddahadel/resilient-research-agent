import json
import time
from pathlib import Path

from agent import TRACES_FILE, run_agent
from schemas import EvalCase

# TODO (Phase 4 - Task 9): Expand this list to 15-20 prompts, including at least 5 edge cases
# (e.g., broken URLs, ambiguous prompts, unanswerable/future questions).
EVAL_CASES: list[EvalCase] = [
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
        id="edge-ambiguous",
        prompt="Summarize the latest specs of the Mercury project.",
        category="ambiguous",
        expected_min_sources=1,
    ),
]


def read_traces() -> list[dict]:
    if not TRACES_FILE.exists():
        return []
    lines = TRACES_FILE.read_text(encoding="utf-8").strip().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def run_evals() -> None:
    passed = 0
    recovered_errors = 0
    total_errors = 0
    latencies: list[float] = []

    print(f"Running {len(EVAL_CASES)} evaluation cases...\n")

    for case in EVAL_CASES:
        if TRACES_FILE.exists():
            TRACES_FILE.unlink()

        start = time.perf_counter()
        try:
            report = run_agent(case.prompt)
            elapsed = time.perf_counter() - start
            latencies.append(elapsed)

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
            print(f"[{status}] {case.id} ({case.category}) | {elapsed:.2f}s | sources={len(report.sources)}")
        except Exception as e:
            elapsed = time.perf_counter() - start
            latencies.append(elapsed)
            print(f"[ERROR] {case.id} ({case.category}) | {elapsed:.2f}s | {e}")

    # TODO (Phase 4 - Task 10): Log token usage & estimated USD cost per run,
    # then paste the summary table below into README.md.
    total = len(EVAL_CASES)
    avg_latency = sum(latencies) / len(latencies) if latencies else 0.0
    completion_rate = (passed / total) * 100 if total else 0.0
    recovery_rate = (recovered_errors / total_errors) * 100 if total_errors else 100.0

    print("\n--- Copy into README.md ---")
    print("| Metric | Result |")
    print("| :--- | :--- |")
    print(f"| Task Completion Rate | {completion_rate:.1f}% ({passed}/{total}) |")
    print(f"| Average Latency | {avg_latency:.2f}s |")
    print(f"| Tool Error Recovery Rate | {recovery_rate:.1f}% ({recovered_errors}/{total_errors}) |")


if __name__ == "__main__":
    run_evals()
