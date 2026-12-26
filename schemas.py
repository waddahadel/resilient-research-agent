from pydantic import BaseModel, Field


class ResearchReport(BaseModel):
    """Structured final output returned by the research agent."""

    topic: str = Field(description="The researched topic or question")
    summary: str = Field(description="Concise executive summary of the findings")
    key_findings: list[str] = Field(
        description="3-5 concrete, verified bullet points"
    )
    sources: list[str] = Field(
        description="Exact URLs successfully fetched during research"
    )
    confidence_score: float = Field(
        ge=0.0,
        le=1.0,
        description="Confidence in the result, from 0.0 to 1.0",
    )
    limitations: list[str] = Field(
        description="Unverified or missing information (empty list if none)"
    )


class EvalCase(BaseModel):
    """Single test case for the evaluation suite."""

    id: str
    prompt: str
    category: str  # e.g., "standard", "broken_url", "ambiguous", "unanswerable"
    expected_min_sources: int = 1
