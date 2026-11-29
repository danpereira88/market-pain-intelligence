"""Budget enforcement and usage accounting.

Every paid request goes through ``BudgetManager.guard`` *before* it is sent. The guard uses a
conservative worst-case estimate (full max_tokens output, ~3 chars per token input) so a single call
cannot push spend past a hard limit. Actual usage is then recorded from the provider response.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator, Optional

from .config import ProjectConfig
from .db import Store


class BudgetExceeded(Exception):
    def __init__(self, scope: str, limit: float, spent: float, needed: float):
        self.scope, self.limit, self.spent, self.needed = scope, limit, spent, needed
        super().__init__(
            f"budget limit reached for {scope}: limit ${limit:.2f}, spent ${spent:.4f}, next call needs up to ${needed:.4f}"
        )


class PaidCallNotApproved(Exception):
    pass


CHARS_PER_TOKEN_CONSERVATIVE = 3.0


def estimate_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN_CONSERVATIVE) + 1


@dataclass
class LLMPrice:
    input: float
    output: float
    exact: bool


class BudgetManager:
    def __init__(self, store: Store, config: ProjectConfig, run_id: str, approve_spend: bool = False):
        self.store = store
        self.config = config
        self.run_id = run_id
        self.approve_spend = approve_spend
        self.stage = "setup"

    # ------------------------------------------------------------ pricing
    def llm_price(self, model: str) -> LLMPrice:
        p = self.config.pricing.llm.get(model)
        if p:
            return LLMPrice(p["input"], p["output"], True)
        u = self.config.pricing.unknown_llm
        return LLMPrice(u["input"], u["output"], False)

    def llm_cost(self, model: str, input_tokens: int, output_tokens: int) -> tuple[float, bool]:
        p = self.llm_price(model)
        return (input_tokens * p.input + output_tokens * p.output) / 1_000_000, not p.exact

    def search_cost(self, provider: str, requests: int = 1) -> tuple[float, bool]:
        table = self.config.pricing.search_per_request
        if provider in table:
            return table[provider] * requests, False
        return 0.02 * requests, True

    def embedding_cost(self, model: str, tokens: int) -> tuple[float, bool]:
        table = self.config.pricing.embeddings_per_million
        if model in table:
            return table[model] * tokens / 1_000_000, False
        return 0.2 * tokens / 1_000_000, True

    # ------------------------------------------------------------ limits
    def remaining(self) -> float:
        return self.config.budget.total_usd - self.store.spent(self.run_id)

    def check(self, provider: str, needed: float) -> None:
        if needed <= 0:
            return
        if not self.approve_spend:
            raise PaidCallNotApproved(
                f"Refusing paid {provider} call (est. up to ${needed:.4f}) without explicit approval. "
                "Re-run with --approve-spend after reviewing `mpi estimate`."
            )
        b = self.config.budget
        spent_total = self.store.spent(self.run_id)
        if spent_total + needed > b.total_usd:
            raise BudgetExceeded("run total", b.total_usd, spent_total, needed)
        if self.stage in b.per_stage_usd:
            s = self.store.spent(self.run_id, stage=self.stage)
            if s + needed > b.per_stage_usd[self.stage]:
                raise BudgetExceeded(f"stage '{self.stage}'", b.per_stage_usd[self.stage], s, needed)
        if provider in b.per_provider_usd:
            s = self.store.spent(self.run_id, provider=provider)
            if s + needed > b.per_provider_usd[provider]:
                raise BudgetExceeded(f"provider '{provider}'", b.per_provider_usd[provider], s, needed)

    def guard_llm(self, provider: str, model: str, prompt_chars: int, max_tokens: int) -> None:
        cost, _ = self.llm_cost(model, int(prompt_chars / CHARS_PER_TOKEN_CONSERVATIVE) + 1, max_tokens)
        self.check(provider, cost)

    def record(self, provider: str, kind: str, cost: float, model: Optional[str] = None, input_tokens: int = 0,
               output_tokens: int = 0, requests: int = 1, estimated: bool = False, cached: bool = False) -> None:
        self.store.record_usage(run_id=self.run_id, stage=self.stage, provider=provider, model=model, kind=kind,
                                input_tokens=input_tokens, output_tokens=output_tokens, requests=requests,
                                cost_usd=cost, estimated=estimated, cached=cached)

    @contextmanager
    def in_stage(self, stage: str) -> Iterator[None]:
        prev = self.stage
        self.stage = stage
        try:
            yield
        finally:
            self.stage = prev


def pre_run_estimate(config: ProjectConfig) -> dict:
    """Conservative pre-run estimate derived from configured limits (no network)."""
    lim, m = config.limits, config.models
    bm = BudgetManager.__new__(BudgetManager)
    bm.config = config

    def llm(choice, calls, in_tokens, out_tokens):
        if choice.provider == "mock":
            return 0.0, False
        c, uncertain = bm.llm_cost(choice.model, in_tokens * calls, out_tokens * calls)
        return c, uncertain

    doc_tokens = min(lim.max_chars_per_document, 18000) / 3.5
    n_docs = lim.max_documents
    qualified_docs = int(n_docs * 0.5)  # assumption: about half survive the relevance + audience filters
    rounds = lim.max_research_rounds
    clusters = lim.max_clusters_to_expand
    rows = []

    def add(stage, provider, what, cost, uncertain=False):
        rows.append({"stage": stage, "provider": provider, "item": what, "usd": round(cost, 4), "uncertain": uncertain})

    c, u = llm(m.fast, 1, 3000, 3000)
    add("discovery", m.fast.provider, "query generation", c, u)
    # each query may fan out to up to 3 sources; only web-search requests are paid
    n_search = lim.max_queries_initial + rounds * clusters * lim.max_followup_queries_per_cluster \
        + clusters * (lim.max_counter_queries_per_cluster + lim.max_competitive_queries_per_cluster + 5)
    sc, su = bm.search_cost(config.search.provider, n_search) if config.search.provider not in ("none",) else (0, False)
    add("search", config.search.provider, f"{n_search} web searches (upper bound)", sc, su)
    c, u = llm(m.fast, n_docs, int(doc_tokens) + 1500, 900)
    add("qualification", m.fast.provider, f"{n_docs} documents", c, u)
    c, u = llm(m.extraction, qualified_docs, int(doc_tokens) + 2500, 3000)
    add("extraction", m.extraction.provider, f"~{qualified_docs} qualified documents", c, u)
    c, u = llm(m.synthesis, (clusters * 2 + 2) * (rounds + 1), 12000, 3000)
    add("clustering", m.synthesis.provider, f"cluster labelling, x{rounds + 1} re-clusterings", c, u)
    c, u = llm(m.synthesis, rounds + 1, 60000, 12000)
    add("clustering", m.synthesis.provider, "LLM cluster refinement passes", c, u)
    c, u = llm(m.fast, rounds * clusters, 4000, 1500)
    add("adaptive", m.fast.provider, "follow-up query generation", c, u)
    c, u = llm(m.fast, clusters, 3000, 1500)
    add("counter_evidence", m.fast.provider, "disconfirming query generation", c, u)
    counter_docs = clusters * lim.max_counter_queries_per_cluster * 3
    c, u = llm(m.extraction, counter_docs, int(doc_tokens) + 1500, 2000)
    add("counter_evidence", m.extraction.provider, f"~{counter_docs} contradiction assessments", c, u)
    c, u = llm(m.synthesis, clusters, 15000, 3000)
    add("competitive", m.synthesis.provider, "competitive gap analysis", c, u)
    c, u = llm(m.synthesis, clusters + 1, 15000, 4000)
    add("assessment", m.synthesis.provider, "opportunity cards + synthesis", c, u)
    if config.embeddings.provider == "openai":
        ec, eu = bm.embedding_cost(config.embeddings.model, n_docs * 400 + n_docs * 2000)
        add("embeddings", "openai", "embeddings", ec, eu)
    total = sum(r["usd"] for r in rows)
    return {
        "rows": rows,
        "total_usd": round(total, 2),
        "budget_usd": config.budget.total_usd,
        "assumptions": [
            f"up to {n_docs} documents, ~{int(doc_tokens)} tokens each after truncation",
            "about 50% of documents reach extraction (pre-filter + audience qualification)",
            "LLM output tokens near the per-call ceiling (upper bound)",
            "search priced at paid-tier rates; free credits would lower this",
            "Hacker News, GitHub, Reddit official API and Product Hunt API calls are free but rate limited",
        ],
        "any_uncertain": any(r["uncertain"] for r in rows),
    }
