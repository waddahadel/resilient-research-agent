import json
import os
import time
from pathlib import Path

import httpx
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.usage import UsageLimits

from schemas import ResearchReport

load_dotenv()

OUTPUTS_DIR = Path("outputs").resolve()
OUTPUTS_DIR.mkdir(exist_ok=True)
TRACES_FILE = Path("traces.jsonl")

# Swap to 'openai:gpt-4o-mini' or 'anthropic:claude-3-5-haiku-latest' if preferred
MODEL_NAME = os.getenv("AGENT_MODEL", "google-gla:gemini-2.5-flash")

agent = Agent(
    MODEL_NAME,
    output_type=ResearchReport,
    system_prompt=(
        "You are a technical research agent. Use your tools to gather verified facts. "
        "Never invent URLs or statistics. If a webpage fails to load, try a different "
        "source URL instead of guessing. When finished, return a structured ResearchReport."
    ),
)


def log_trace(tool: str, args: dict, status: str, latency_s: float) -> None:
    """Append a structured tool execution event to traces.jsonl."""
    record = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tool": tool,
        "args": args,
        "status": status,
        "latency_s": round(latency_s, 3),
    }
    with TRACES_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


@agent.tool
async def web_search(ctx: RunContext[object], query: str) -> str:
    """Search the web and return the top 5 results (title, URL, snippet)."""
    start = time.perf_counter()
    # TODO (Phase 2 - Task 3): Implement live web search using `duckduckgo_search` (DDGS).
    # Steps:
    #   1. Import DDGS from duckduckgo_search
    #   2. Fetch max_results=5 for `query`
    #   3. Format each result cleanly: title, href, body (truncate body to ~200 chars)
    #   4. Wrap in try/except: log_trace(...) on success or error, and raise ModelRetry on failure
    log_trace("web_search", {"query": query}, "not_implemented", time.perf_counter() - start)
    raise ModelRetry("web_search is not implemented yet. Complete TODO in agent.py.")


@agent.tool
async def fetch_webpage(ctx: RunContext[object], url: str) -> str:
    """Fetch and extract plain text from a URL with timeout and error recovery."""
    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(
            timeout=5.0,
            follow_redirects=True,
            headers={"User-Agent": "ResilientResearchAgent/1.0"},
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer"]):
                tag.decompose()
            text = " ".join(soup.get_text().split())[:4000]  # Cap token bloat
            log_trace("fetch_webpage", {"url": url}, "success", time.perf_counter() - start)
            return text
    except (httpx.TimeoutException, httpx.HTTPStatusError, httpx.RequestError) as e:
        log_trace("fetch_webpage", {"url": url}, f"error: {type(e).__name__}", time.perf_counter() - start)
        # Return actionable feedback so the LLM self-corrects instead of crashing
        raise ModelRetry(f"Failed to fetch {url} ({e}). Pick a different source URL.")


@agent.tool
def save_report(ctx: RunContext[object], filename: str, markdown_content: str) -> str:
    """Save a Markdown report inside the sandboxed ./outputs/ directory."""
    start = time.perf_counter()
    # TODO (Phase 2 - Task 5): Implement sandboxed file writing.
    # Security requirements:
    #   1. Strip path separators / prevent path traversal (e.g., reject '../')
    #   2. Ensure filename ends with '.md'
    #   3. Resolve target path and verify `target.parent == OUTPUTS_DIR`
    #   4. Write `markdown_content` to target, call log_trace(...), and return confirmation string
    log_trace("save_report", {"filename": filename}, "not_implemented", time.perf_counter() - start)
    raise ModelRetry("save_report is not implemented yet. Complete TODO in agent.py.")


def run_agent(prompt: str) -> ResearchReport:
    """Execute the agent with strict step and token guardrails."""
    # TODO (Phase 2 - Task 6): Tune request_limit and total_tokens_limit for your model/budget.
    result = agent.run_sync(
        prompt,
        usage_limits=UsageLimits(
            request_limit=8,
            total_tokens_limit=15000,
        ),
    )
    return result.output


if __name__ == "__main__":
    sample_prompt = "Summarize the key differences between REST and GraphQL with sources."
    report = run_agent(sample_prompt)
    print(report.model_dump_json(indent=2))
