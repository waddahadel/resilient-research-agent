import json
from pathlib import Path

import streamlit as st

from agent import TRACES_FILE, run_agent

st.set_page_config(page_title="Resilient Research Agent", page_icon="🔎", layout="wide")
st.title("🔎 Resilient Research Agent")
st.caption("Tool-calling AI agent with automatic error recovery, guardrails, and trace logging.")


def load_traces(path: Path) -> list[dict]:
    """Load valid JSONL trace records from disk."""
    if not path.exists():
        return []
    records: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def classify_status(status: str) -> str:
    """Classify a trace status into success, retry, or error."""
    normalized = status.lower()
    if normalized == "success":
        return "success"
    if normalized == "empty" or "retry" in normalized:
        return "retry"
    return "error"


def render_trace_panel(traces: list[dict]) -> None:
    """Render color-coded tool execution traces with summary metrics."""
    if not traces:
        st.info("No tool traces recorded for this run.")
        return

    total_calls = len(traces)
    total_latency = sum(float(t.get("latency_s", 0.0)) for t in traces)
    error_count = sum(1 for t in traces if classify_status(str(t.get("status", ""))) == "error")
    retry_count = sum(1 for t in traces if classify_status(str(t.get("status", ""))) == "retry")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Tool Calls", total_calls)
    col2.metric("Total Latency", f"{total_latency:.2f}s")
    col3.metric("Errors (ModelRetry)", error_count)
    col4.metric("Empty / Retries", retry_count)

    st.divider()

    for idx, trace in enumerate(traces, start=1):
        tool = trace.get("tool", "unknown")
        status = str(trace.get("status", "unknown"))
        latency = float(trace.get("latency_s", 0.0))
        timestamp = trace.get("timestamp", "")
        args = trace.get("args", {})
        kind = classify_status(status)

        header = f"#{idx} · `{tool}` · **{status}** · `{latency:.3f}s`"
        if timestamp:
            header += f" · `{timestamp}`"
        detail = json.dumps(args, ensure_ascii=False)
        message = f"{header}\n\n`{detail}`"

        if kind == "success":
            st.success(message, icon="✅")
        elif kind == "retry":
            st.warning(message, icon="🔄")
        else:
            st.error(message, icon="⚠️")

    with st.expander("Raw JSONL Traces", expanded=False):
        st.json(traces)


prompt = st.text_input(
    "Research Topic",
    placeholder="e.g., Compare FastAPI and Django Ninja for async Python APIs",
)

if st.button("Run Agent", type="primary") and prompt.strip():
    # Clear previous traces for a clean per-run view
    if TRACES_FILE.exists():
        TRACES_FILE.unlink()

    with st.spinner("Researching and verifying sources..."):
        try:
            report = run_agent(prompt.strip())
            st.subheader(report.topic)
            st.write(report.summary)

            st.caption(f"Confidence Score: {report.confidence_score:.2f}")

            st.markdown("### Key Findings")
            for finding in report.key_findings:
                st.markdown(f"- {finding}")

            st.markdown("### Verified Sources")
            for src in report.sources:
                st.markdown(f"- {src}")

            if report.limitations:
                st.markdown("### Limitations")
                for item in report.limitations:
                    st.markdown(f"- {item}")
        except Exception as e:
            st.error(f"Agent stopped with guardrail/error: {e}")

    with st.expander("Tool Execution Trace", expanded=True):
        render_trace_panel(load_traces(Path(TRACES_FILE)))
