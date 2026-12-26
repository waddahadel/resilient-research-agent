# Resilient Research Agent

A tool-calling AI research agent built with **Pydantic AI** featuring structured outputs, automatic tool error recovery (`ModelRetry`), strict execution guardrails (`UsageLimits`), JSONL observability traces, and an automated evaluation suite.

<!-- TODO (Phase 5): Replace with your 60-second demo GIF or Loom thumbnail -->
> **Demo:** `[Insert 60-second GIF / Loom walkthrough here]`

---

## Architecture

```text
User Prompt
    │
    ▼
Pydantic AI Agent (UsageLimits: max 8 steps / 15k tokens)
    ├──► web_search(query)        ──► DuckDuckGo top 5 results
    ├──► fetch_webpage(url)       ──► httpx (5s timeout) + BeautifulSoup
    │        └── On 404/Timeout ──► ModelRetry (agent selects fallback URL)
    └──► save_report(file, text)  ──► Sandboxed ./outputs/ writer
    │
    ▼
Validated ResearchReport (Pydantic) + traces.jsonl
```

---

## Evaluation Metrics

Benchmarked across **20 test prompts** (15 standard queries + 5 fault-injection edge cases) via `python evals.py`:

| Metric | Result |
| :--- | :--- |
| **Task Completion Rate** | `[TODO: e.g., 90.0% (18/20)]` |
| **Average Latency** | `[TODO: e.g., 4.8s]` |
| **Tool Error Recovery Rate** | `[TODO: e.g., 100.0% (5/5)]` |
| **Estimated Cost / Run** | `[TODO: e.g., $0.002]` |

---

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env       # Add your API key

# Run the Streamlit UI
streamlit run app.py

# Run the evaluation suite
python evals.py
```

---

## Engineering Trade-offs

* **Pydantic AI over heavier frameworks:** Chosen for strict type validation on tool arguments and structured outputs without opaque abstraction layers.
* **4,000-character page truncation:** Prevents context-window bloat and keeps latency/token costs predictable, at the trade-off of missing details deep in very long pages.
* **JSONL trace logging:** Zero-dependency local observability that can be easily swapped for OpenTelemetry or Logfire in production.
