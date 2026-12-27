import json
import os
import time
from pathlib import Path

import httpx
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from ddgs import DDGS
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.usage import UsageLimits

from schemas import ResearchReport

load_dotenv()

OUTPUTS_DIR = Path("outputs").resolve()
OUTPUTS_DIR.mkdir(exist_ok=True)
TRACES_FILE = Path("traces.jsonl")

MODEL_NAME = os.getenv("AGENT_MODEL", "google:gemini-3.5-flash-lite")

agent = Agent(
    MODEL_NAME,
    output_type=ResearchReport,
    system_prompt=(
        "You are a technical research agent. Use your tools to gather verified facts. "
        "Run at most 2 web_search calls per question, then call fetch_webpage on 1-2 "
        "relevant URLs from the results before writing the report. Never invent URLs "
        "or statistics. If a webpage fails to load, try a different source URL instead "
        "of guessing. When finished, return a structured ResearchReport."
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
def web_search(ctx: RunContext[object], query: str) -> str:
    """Search the web and return the top 5 results (title, URL, snippet)."""
    start = time.perf_counter()
    try:
        with DDGS() as ddgs:
            raw = list(ddgs.text(query, region="wt-wt", max_results=5))

        results = [r for r in raw if r.get("href") and r.get("title")]

        if not results:
            log_trace(
                "web_search",
                {"query": query, "result_count": 0},
                "empty",
                time.perf_counter() - start,
            )
            raise ModelRetry(
                f"No usable search results found for '{query}'. Try a broader or rephrased query."
            )

        formatted = []
        for i, item in enumerate(results, start=1):
            title = item["title"]
            url = item["href"]
            snippet = (item.get("body") or "")[:200]
            formatted.append(f"{i}. {title}\n   URL: {url}\n   Snippet: {snippet}")

        log_trace(
            "web_search",
            {
                "query": query,
                "result_count": len(results),
                "top_url": results[0]["href"],
            },
            "success",
            time.perf_counter() - start,
        )
        return "\n\n".join(formatted)
    except ModelRetry:
        raise
    except Exception as e:
        log_trace(
            "web_search",
            {"query": query},
            f"error: {type(e).__name__}",
            time.perf_counter() - start,
        )
        raise ModelRetry(f"Search failed for '{query}' ({e}). Try a simpler query.")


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
        log_trace(
            "fetch_webpage",
            {"url": url},
            f"error: {type(e).__name__}",
            time.perf_counter() - start,
        )
        # Return actionable feedback so the LLM self-corrects instead of crashing
        raise ModelRetry(f"Failed to fetch {url} ({e}). Pick a different source URL.")


@agent.tool
def save_report(ctx: RunContext[object], filename: str, markdown_content: str) -> str:
    """Save a Markdown report inside the sandboxed ./outputs/ directory."""
    start = time.perf_counter()
    try:
        raw_name = filename.strip()
        if not raw_name:
            raise ValueError("Filename cannot be empty.")

        # Block subdirectories, null bytes, and drive prefixes
        if (
            "/" in raw_name
            or "\\" in raw_name
            or "\x00" in raw_name
            or Path(raw_name).name != raw_name
        ):
            raise ValueError(
                "Invalid filename: provide a plain filename with no directory paths."
            )

        safe_name = raw_name if raw_name.lower().endswith(".md") else f"{raw_name}.md"
        if safe_name in {".", ".."} or safe_name.lower() == ".md":
            raise ValueError("Invalid filename.")

        # Resolve symlinks/relative segments and enforce sandbox boundary
        target = (OUTPUTS_DIR / safe_name).resolve()
        if target.parent != OUTPUTS_DIR:
            raise ValueError("Path traversal blocked: cannot write outside ./outputs/.")

        target.write_text(markdown_content, encoding="utf-8")
        log_trace(
            "save_report",
            {"filename": safe_name},
            "success",
            time.perf_counter() - start,
        )
        return f"Report saved successfully to outputs/{safe_name}"
    except (ValueError, OSError) as e:
        log_trace(
            "save_report",
            {"filename": filename},
            f"error: {type(e).__name__}",
            time.perf_counter() - start,
        )
        raise ModelRetry(
            f"Failed to save report '{filename}' ({e}). "
            "Use a simple filename like 'research_report.md'."
        )


def run_agent_with_usage(prompt: str) -> tuple[ResearchReport, object]:
    """Execute the agent with guardrails and return both output and usage stats."""
    result = agent.run_sync(
        prompt,
        usage_limits=UsageLimits(
            request_limit=8,
            total_tokens_limit=15000,
        ),
    )
    return result.output, result.usage


def run_agent(prompt: str) -> ResearchReport:
    """Execute the agent with strict step and token guardrails."""
    report, _ = run_agent_with_usage(prompt)
    return report


if __name__ == "__main__":
    sample_prompt = "Summarize the key differences between REST and GraphQL with sources."
    report = run_agent(sample_prompt)
    print(report.model_dump_json(indent=2))