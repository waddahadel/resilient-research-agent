# Resilient Research Agent

A production-oriented, tool-calling AI research agent built with **Pydantic AI** featuring strict structured outputs, automatic tool error recovery (`ModelRetry`), execution guardrails (`UsageLimits`), sandboxed filesystem access, JSONL observability traces, a color-coded **Streamlit** trace viewer, and a 20-case automated evaluation suite.

<!-- Replace with your 60-second demo GIF or Loom walkthrough -->
> **Demo:** `[Insert 60-second GIF / Loom walkthrough here]`

---

## Table of Contents

- [Key Features](#key-features)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Technical Deep Dive](#technical-deep-dive)
  - [Agent & Output Schema](#agent--output-schema)
  - [Tools & Error Recovery](#tools--error-recovery)
  - [Guardrails & Security](#guardrails--security)
  - [Observability & Trace Format](#observability--trace-format)
  - [Streamlit Trace Viewer](#streamlit-trace-viewer)
- [Evaluation Suite & Results](#evaluation-suite--results)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Engineering Trade-offs](#engineering-trade-offs)
- [Future Improvements](#future-improvements)

---

## Key Features

* **Structured outputs by default:** Enforces a validated Pydantic `ResearchReport` schema on every run (`topic`, `summary`, `key_findings`, `sources`, `confidence_score`, `limitations`).
* **Self-healing tool calls (`ModelRetry`):** Empty searches, HTTP 4xx/5xx responses, timeouts, DNS failures, and invalid filenames return actionable retry prompts to the LLM instead of crashing the run.
* **Hard execution guardrails:** Caps agent loops and spend via `UsageLimits(request_limit=8, total_tokens_limit=15000)`.
* **Sandboxed report persistence:** `save_report` enforces strict path validation and symlink resolution so files can only be written inside `./outputs/`.
* **Zero-dependency observability:** Every tool invocation appends a structured JSONL event (timestamp, tool, args, status, latency) to `traces.jsonl`.
* **Interactive trace viewer:** Streamlit UI displays 4 run-level metrics and color-codes `success`, `empty`/`retry`, and `error` trace events alongside raw JSONL inspection.
* **Automated eval harness:** 20-case benchmark (14 standard + 6 fault-injection/edge cases) tracking task completion, latency, error recovery, token usage, and estimated USD cost.

---

## Architecture

```text
User Prompt (CLI / Streamlit UI / evals.py)
    │
    ▼
run_agent() / run_agent_with_usage()
    └── Pydantic AI Agent (default: google:gemini-3.5-flash-lite)
        UsageLimits: request_limit=8 | total_tokens_limit=15000
            │
            ├──► web_search(query)              ──► ddgs DuckDuckGo (top 5 results)
            │        └── Empty / Exception      ──► ModelRetry (rephrase query)
            │
            ├──► fetch_webpage(url)             ──► httpx AsyncClient (5s timeout)
            │        │                              + BeautifulSoup (strip nav/script/style/footer)
            │        │                              + 4,000-character truncation
            │        └── Timeout / HTTP / Req   ──► ModelRetry (pick fallback URL)
            │
            └──► save_report(filename, content) ──► Sandboxed writer (./outputs/*.md)
                     └── Traversal / OS Error   ──► ModelRetry (use plain filename)
            │
            ▼
    Validated ResearchReport (Pydantic) + traces.jsonl
            │
            ▼
    Streamlit UI (app.py) — Report + Color-Coded Tool Execution Trace Panel
```

---

## Project Structure

| File | Purpose |
| :--- | :--- |
| `agent.py` | Core Pydantic AI agent, system prompt, `web_search`, `fetch_webpage`, `save_report`, `log_trace`, `run_agent`, and `run_agent_with_usage`. |
| `schemas.py` | Pydantic models: `ResearchReport` (agent output contract) and `EvalCase` (evaluation case definition). |
| `app.py` | Streamlit web UI with `load_traces()`, `classify_status()`, and `render_trace_panel()`. |
| `evals.py` | 20-case evaluation runner with trace-based error recovery detection, token/cost estimation, and optional inter-case pacing (`EVAL_CASE_DELAY_S`). |
| `requirements.txt` | Python dependencies (`pydantic-ai`, `pydantic`, `httpx`, `beautifulsoup4`, `ddgs`, `streamlit`, `python-dotenv`). |
| `.env.example` | Template for provider API keys (`GEMINI_API_KEY`, optional OpenAI/Anthropic keys). |
| `outputs/` | Sandboxed destination directory for saved Markdown reports. |
| `traces.jsonl` | Runtime JSONL log of tool executions (generated per run). |

---

## Technical Deep Dive

### Agent & Output Schema

Configured in `agent.py` using `pydantic_ai.Agent` with `output_type=ResearchReport`. The system prompt instructs the model to:
1. Run at most 2 `web_search` calls per question.
2. Call `fetch_webpage` on 1–2 relevant URLs from the returned search results before synthesizing.
3. Never invent URLs or statistics.
4. Pick an alternative source URL if a page fails to load.
5. Return a structured `ResearchReport`.

**`ResearchReport` (`schemas.py`):**

| Field | Type | Constraint / Description |
| :--- | :--- | :--- |
| `topic` | `str` | Researched topic or question |
| `summary` | `str` | Concise executive summary |
| `key_findings` | `list[str]` | 3–5 concrete, verified bullet points |
| `sources` | `list[str]` | Exact URLs fetched during research |
| `confidence_score` | `float` | `0.0 <= value <= 1.0` |
| `limitations` | `list[str]` | Unverified or missing information (empty list if none) |

`agent.py` exposes two execution entry points:
* `run_agent(prompt: str) -> ResearchReport` — used by the CLI and `app.py`.
* `run_agent_with_usage(prompt: str) -> tuple[ResearchReport, Usage]` — returns both output and `result.usage` for cost/token accounting in `evals.py` (using the `.usage` property on `pydantic-ai` v2).

### Tools & Error Recovery

| Tool | Execution | Details & Caps | Failure Handling (`ModelRetry`) |
| :--- | :--- | :--- | :--- |
| `web_search(query)` | Sync (`ddgs.DDGS`) | `region="wt-wt"`, `max_results=5`; filters entries missing `href` or `title`; snippet capped at 200 chars | Empty results (`status="empty"`) or exceptions prompt the model to broaden/rephrase the query |
| `fetch_webpage(url)` | Async (`httpx.AsyncClient`) | `timeout=5.0`, `follow_redirects=True`, custom `User-Agent`; removes `script`, `style`, `nav`, `footer`; collapses whitespace; capped at **4,000 chars** | `TimeoutException`, `HTTPStatusError`, and `RequestError` prompt the model to select a different URL |
| `save_report(filename, markdown_content)` | Sync (`pathlib.Path`) | Forces `.md` extension; writes UTF-8 to resolved `./outputs/<name>` | Rejects empty names, `/`, `\`, `\x00`, `.`, `..`, bare `.md`, drive prefixes, and any resolved `target.parent != OUTPUTS_DIR` |

### Guardrails & Security

* **Loop & cost control:** `UsageLimits(request_limit=8, total_tokens_limit=15000)` prevents infinite retry loops and runaway API bills.
* **Path traversal protection:** `save_report` resolves symlinks and relative segments before verifying `target.parent == OUTPUTS_DIR`.
* **Context bloat protection:** Search snippets are truncated to 200 characters and scraped webpage text is truncated to 4,000 characters.

### Observability & Trace Format

Every tool call appends one JSON line to `traces.jsonl` using `time.perf_counter()` for high-resolution latency measurement:

```json
{"timestamp": "2026-12-27T15:59:50Z", "tool": "web_search", "args": {"query": "REST vs GraphQL key differences summary", "result_count": 5, "top_url": "https://www.geeksforgeeks.org/graphql/graphql-vs-rest-which-is-better-for-apis/"}, "status": "success", "latency_s": 2.808}
{"timestamp": "2026-12-27T15:59:53Z", "tool": "fetch_webpage", "args": {"url": "https://aws.amazon.com/compare/the-difference-between-graphql-and-rest/"}, "status": "success", "latency_s": 0.983}
{"timestamp": "2026-12-27T16:00:02Z", "tool": "save_report", "args": {"filename": "rest_vs_graphql_summary.md"}, "status": "success", "latency_s": 0.002}
```

Status values follow a consistent convention consumed by both `app.py` and `evals.py`:
* `"success"` — tool completed normally.
* `"empty"` — `web_search` returned no usable results (triggered `ModelRetry`).
* `"error: <ExceptionType>"` — tool raised a handled exception (triggered `ModelRetry`).

### Streamlit Trace Viewer

`app.py` clears `traces.jsonl` before each UI run so the trace panel reflects only the current request, then renders:
* **Report view:** Topic, executive summary, `confidence_score`, key findings, verified sources, and optional limitations.
* **4 summary metrics:** Tool Calls, Total Latency, Errors (`ModelRetry`), and Empty / Retries.
* **Color-coded event cards:**
  * Green (`st.success`) for `success`
  * Amber (`st.warning`) for `empty` / retry events
  * Red (`st.error`) for `error` events
* **Raw JSONL expander:** Collapsible view for inspecting exact trace payloads.

---

## Evaluation Suite & Results

`evals.py` runs **20 prompts**:
* **14 standard technical research queries** (`std-01`–`std-14`): MCP, Pydantic v2, FastAPI vs Django Ninja, Python PEP 703, PostgreSQL indexes, `uv` vs `pip`, WebSockets/SSE/long polling, OpenTelemetry, SQLite WAL vs DuckDB, REST/GraphQL/gRPC, RAG vs fine-tuning, OWASP LLM Top 10, Docker Compose vs Kubernetes, and LLM structured outputs.
* **6 fault-injection & edge cases:**
  * `edge-broken-url` — HTTP 404 fallback (`https://httpstat.us/404`)
  * `edge-timeout` — slow endpoint exceeding 5s timeout (`https://httpstat.us/200?sleep=10000`)
  * `edge-bad-domain` — unreachable `.invalid` domain
  * `edge-ambiguous` — underspecified query ("Mercury project")
  * `edge-unanswerable` — future price prediction (`expected_min_sources=0`)
  * `edge-path-traversal` — requests saving to `../outside_sandbox.md`

### Latest Benchmark (`google:gemini-3.5-flash-lite`)

| Metric | Result |
| :--- | :--- |
| **Task Completion Rate** | 50.0% (10/20) |
| **Average Latency** | 15.90s |
| **Tool Error Recovery Rate** | 46.7% (7/15) |
| **Average Tokens / Run** | 9,695 |
| **Estimated Cost / Run** | $0.00135 |

> **Cost estimation formula:** `(input_tokens / 1e6) * EVAL_INPUT_COST_PER_1M + (output_tokens / 1e6) * EVAL_OUTPUT_COST_PER_1M`, defaulting to `$0.10/1M` input and `$0.40/1M` output tokens. Override with env vars for your exact provider/model tier.

---

## Quick Start

```bash
# 1. Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
cp .env.example .env           # Add your GEMINI_API_KEY (or another provider key)

# 4. Run the Streamlit UI
streamlit run app.py

# 5. Run the agent directly via CLI
python agent.py

# 6. Run the 20-case evaluation suite (paced for free-tier RPM limits)
EVAL_CASE_DELAY_S=25 python evals.py
```

On Windows PowerShell:

```powershell
$env:EVAL_CASE_DELAY_S = "25"
.venv\Scripts\python.exe evals.py
```

---

## Configuration

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | *(required for Gemini)* | API key for Google Gemini models. |
| `AGENT_MODEL` | `google:gemini-3.5-flash-lite` | Pydantic AI model identifier (swap to OpenAI/Anthropic as needed). |
| `EVAL_INPUT_COST_PER_1M` | `0.10` | Input token price (USD per 1M tokens) used by `evals.py`. |
| `EVAL_OUTPUT_COST_PER_1M` | `0.40` | Output token price (USD per 1M tokens) used by `evals.py`. |
| `EVAL_CASE_DELAY_S` | `0.0` | Seconds to sleep between eval cases (useful for free-tier RPM quotas). |

---

## Engineering Trade-offs

* **Pydantic AI over heavier agent frameworks:** Chosen for strict type validation on tool arguments and structured outputs without opaque abstraction layers.
* **4,000-character webpage truncation:** Keeps token usage, latency, and cost predictable (`~$0.00135/run`), at the trade-off of missing details deep inside very long pages.
* **Strict `UsageLimits` (`request_limit=8`, `total_tokens_limit=15000`):** Hard-stops runaway retry loops and protects API budgets, though dense multi-source queries can occasionally hit the 15k token cap.
* **DuckDuckGo (`ddgs`) over paid search APIs:** Zero API-key setup for local and portfolio use, with the trade-off of occasional empty responses or anti-bot limits handled via `ModelRetry`.
* **Local JSONL trace logging:** Zero-dependency observability powering the Streamlit trace panel; easily swappable for OpenTelemetry or Pydantic Logfire in production.

---

## Future Improvements

* **Retry/backoff at the model layer** for transient provider `429` / `503` responses (separate from tool-level `ModelRetry`).
* **Domain-aware URL filtering & caching** to avoid redundant fetches and reduce tool-error rates across repeated queries.
* **Richer eval assertions** beyond source count (e.g., verifying cited URLs actually appear in successful `fetch_webpage` traces and checking `limitations` on unanswerable prompts).
* **OpenTelemetry / Logfire export** for distributed tracing in production deployments.
