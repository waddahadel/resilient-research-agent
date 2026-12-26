import json
from pathlib import Path

import streamlit as st

from agent import TRACES_FILE, run_agent

st.set_page_config(page_title="Resilient Research Agent", page_icon="🔎", layout="wide")
st.title("🔎 Resilient Research Agent")
st.caption("Tool-calling AI agent with automatic error recovery, guardrails, and trace logging.")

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

            st.markdown("### Key Findings")
            for finding in report.key_findings:
                st.markdown(f"- {finding}")

            st.markdown("### Verified Sources")
            for src in report.sources:
                st.markdown(f"- {src}")
        except Exception as e:
            st.error(f"Agent stopped with guardrail/error: {e}")

    # TODO (Phase 3 - Task 8): Enhance the trace viewer (color-code errors vs retries,
    # show total latency and tool call count).
    with st.expander("Tool Execution Trace", expanded=True):
        if Path(TRACES_FILE).exists():
            lines = Path(TRACES_FILE).read_text(encoding="utf-8").strip().splitlines()
            traces = [json.loads(line) for line in lines if line.strip()]
            st.json(traces)
        else:
            st.info("No tool traces recorded for this run.")
