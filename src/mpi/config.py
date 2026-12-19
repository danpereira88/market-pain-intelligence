"""Project configuration. Everything market-specific lives in a YAML file, not in code."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator


class Audience(BaseModel):
    description: str
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)


class SourceConfig(BaseModel):
    enabled: bool = True
    max_results_per_query: int = 20
    options: dict = Field(default_factory=dict)


class ModelChoice(BaseModel):
    provider: str = "anthropic"  # anthropic | openai | mock
    model: str
    effort: Optional[str] = None  # anthropic output_config.effort
    max_tokens: int = 4096


class ModelsConfig(BaseModel):
    # cheap model for filtering / qualification / query generation
    fast: ModelChoice = ModelChoice(model="claude-haiku-5-5", effort="low", max_tokens=4096)
    # extraction: quality-sensitive but high volume
    extraction: ModelChoice = ModelChoice(model="claude-sonnet-5-5", effort="medium", max_tokens=8192)
    # synthesis: clustering labels, counter-evidence judgments, opportunity cards
    synthesis: ModelChoice = ModelChoice(model="claude-opus-5-5", effort="high", max_tokens=16000)


class EmbeddingConfig(BaseModel):
    provider: str = "local"  # local (free hashing embeddings) | openai
    model: str = "text-embedding-3-small"
    dimensions: int = 512


class SearchConfig(BaseModel):
    provider: str = "tavily"  # tavily | brave | none | mock
    max_results: int = 10
    blocked_domains: list[str] = Field(default_factory=list)


class Budget(BaseModel):
    total_usd: float = 20.0
    per_stage_usd: dict[str, float] = Field(
        default_factory=lambda: {
            "discovery": 1.5,
            "qualification": 3.0,
            "extraction": 6.0,
            "clustering": 3.0,
            "adaptive": 3.0,
            "counter_evidence": 2.0,
            "competitive": 1.5,
            "assessment": 2.0,
        }
    )
    per_provider_usd: dict[str, float] = Field(
        default_factory=lambda: {"anthropic": 18.0, "openai": 18.0, "tavily": 3.0, "brave": 3.0}
    )


class Limits(BaseModel):
    max_queries_initial: int = 30
    max_documents: int = 300
    max_comments_per_document: int = 60
    max_chars_per_document: int = 24000
    max_research_rounds: int = 2
    max_followup_queries_per_cluster: int = 6
    max_clusters_to_expand: int = 6
    min_marginal_discovery_rate: float = 0.15  # new independent contributors per query
    max_counter_queries_per_cluster: int = 5
    max_competitive_queries_per_cluster: int = 3
    min_relevance: float = 0.05  # pre-LLM relevance filter (cosine to thesis)
    cluster_similarity_threshold: float = 0.55
    llm_cluster_refinement: bool = True  # one synthesis-model pass to regroup by underlying need
    max_records_for_refinement: int = 600
    min_cluster_contributors: int = 2
    minority_severity_threshold: int = 4  # keep singleton clusters with severity >= this or spending evidence


class ScoringWeights(BaseModel):
    independent_frequency: float = 0.25
    severity: float = 0.20
    spending: float = 0.20
    recurring: float = 0.15
    workaround_effort: float = 0.10
    competitive_gap: float = 0.10

    @model_validator(mode="after")
    def _sum_check(self):
        total = sum(self.model_dump().values())
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"scoring weights must sum to 1.0 (got {total:.3f})")
        return self


class Pricing(BaseModel):
    """USD per million tokens / per request. Unknown models fall back to conservative defaults."""

    llm: dict[str, dict[str, float]] = Field(
        default_factory=lambda: {
            # Anthropic first-party list prices (per 1M tokens), cached 2026-11.
            "claude-haiku-5-5": {"input": 0.10, "output": 0.50},
            "claude-sonnet-5-5": {"input": 2.00, "output": 10.00},
            "claude-opus-5-5": {"input": 4.00, "output": 20.00},
            "claude-fable-5-2": {"input": 8.00, "output": 40.00},
        }
    )
    unknown_llm: dict[str, float] = Field(default_factory=lambda: {"input": 15.0, "output": 75.0})
    embeddings_per_million: dict[str, float] = Field(
        default_factory=lambda: {"text-embedding-3-small": 0.02, "local": 0.0}
    )
    search_per_request: dict[str, float] = Field(
        # Conservative: assumes paid tier, no free credits.
        default_factory=lambda: {"tavily": 0.016, "brave": 0.009, "mock": 0.0, "none": 0.0}
    )


class ProjectConfig(BaseModel):
    name: str
    thesis: str
    research_question: str
    context: str = ""
    research_mode: Literal["pain", "buyer"] = "pain"
    local_only: bool = False  # set by import-local; never issue public discovery queries
    audience: Audience
    exclusions: list[str] = Field(default_factory=list)
    seed_topics: list[str] = Field(
        default_factory=list,
        description="Neutral areas of activity to explore; NOT hypotheses about problems.",
    )
    communities: dict[str, list[str]] = Field(default_factory=dict)  # e.g. reddit: [SaaS, startups]
    sources: dict[str, SourceConfig] = Field(default_factory=dict)
    models: ModelsConfig = ModelsConfig()
    embeddings: EmbeddingConfig = EmbeddingConfig()
    search: SearchConfig = SearchConfig()
    budget: Budget = Budget()
    limits: Limits = Limits()
    scoring: ScoringWeights = ScoringWeights()
    pricing: Pricing = Pricing()

    @field_validator("name")
    @classmethod
    def _slug(cls, v: str) -> str:
        import re

        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,63}", v):
            raise ValueError("project name must be a lowercase slug (a-z, 0-9, -, _)")
        return v

    def source_enabled(self, name: str) -> bool:
        sc = self.sources.get(name)
        return bool(sc and sc.enabled)


def load_config(path: str | Path) -> ProjectConfig:
    with open(path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return ProjectConfig.model_validate(raw)


def data_dir() -> Path:
    p = Path(os.environ.get("MPI_DATA_DIR", "./data"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_dotenv(path: str | Path = ".env") -> None:
    """Minimal .env loader (no dependency). Existing environment variables win."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if v and k not in os.environ:
            os.environ[k] = v
