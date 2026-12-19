"""Persistent, resumable stage runner."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from ..budget import BudgetExceeded, BudgetManager, PaidCallNotApproved
from ..config import ProjectConfig, data_dir
from ..db import Store
from ..embeddings import LocalHashEmbedder, OpenAIEmbedder
from ..http import HttpClient, HttpError
from ..llm import LLMClient
from ..sources.base import SourceUnavailable
from . import analyze, assess, cluster, collect, dedup, research
from .context import Context, log

STAGES = ["discovery", "retrieval", "qualification", "extraction", "dedup", "clustering", "adaptive",
          "counter_evidence", "competitive", "assessment", "report"]


def project_db_path(cfg: ProjectConfig) -> Path:
    return data_dir() / cfg.name / "research.sqlite"


def build_context(cfg: ProjectConfig, store: Store, run_id: str, mode: str, approve_spend: bool,
                  fixtures: Optional[str] = None) -> Context:
    budget = BudgetManager(store, cfg, run_id, approve_spend=approve_spend)
    http = HttpClient(store)
    unavailable: dict[str, str] = {}
    providers = {}
    sources = {}
    search = None
    web = None
    if mode == "mock":
        from ..llm.mock import MockProvider
        from ..sources.fixture import FixtureCorpus, FixtureSearch, FixtureSource

        corpus = FixtureCorpus(fixtures)
        providers = {"anthropic": MockProvider(), "openai": MockProvider(), "mock": MockProvider()}
        platforms = sorted({i["platform"] for i in corpus.items})
        sources = {p: FixtureSource(corpus, p) for p in platforms if p in ("hackernews", "reddit", "github")}
        for p in platforms:
            sources.setdefault(p, FixtureSource(corpus, p))
        # the mock "web" retriever is the fixture corpus too, so restricted/inaccessible fixtures are exercised
        web = FixtureSource(corpus, "web")
        search = FixtureSearch(corpus)
        embedder = LocalHashEmbedder(cfg.embeddings.dimensions)
    else:
        needed = {cfg.models.fast.provider, cfg.models.extraction.provider, cfg.models.synthesis.provider}
        if "anthropic" in needed:
            from ..llm.anthropic_provider import AnthropicProvider

            providers["anthropic"] = AnthropicProvider()
        if "openai" in needed:
            from ..llm.openai_provider import OpenAIProvider

            providers["openai"] = OpenAIProvider()
        from ..sources.github import GitHubSource
        from ..sources.hackernews import HackerNewsSource
        from ..sources.producthunt import ProductHuntSource
        from ..sources.reddit import RedditSource
        from ..sources.web import WebPageSource

        factories = {"hackernews": lambda: HackerNewsSource(http), "github": lambda: GitHubSource(http),
                     "reddit": lambda: RedditSource(http), "producthunt": lambda: ProductHuntSource(http)}
        for name, make in factories.items():
            if cfg.local_only or not cfg.source_enabled(name):
                continue
            try:
                sources[name] = make()
            except SourceUnavailable as e:
                unavailable[name] = str(e)
        if "reddit" not in sources:
            unavailable.setdefault("reddit", "Reddit content is only accessed through the official API (not configured)")
        if "producthunt" not in sources:
            unavailable.setdefault("producthunt", "Product Hunt content is only accessed through the official API (not configured)")
        if not cfg.local_only and cfg.source_enabled("web"):
            web = WebPageSource(http)
        try:
            if not cfg.local_only and cfg.search.provider == "tavily":
                from ..search import TavilySearch

                search = TavilySearch(http, budget)
            elif not cfg.local_only and cfg.search.provider == "brave":
                from ..search import BraveSearch

                search = BraveSearch(http, budget)
        except HttpError as e:
            unavailable["web_search"] = str(e)
        if not cfg.local_only and cfg.embeddings.provider == "openai":
            embedder = OpenAIEmbedder(store, budget, cfg.embeddings.model, cfg.embeddings.dimensions)
        else:
            embedder = LocalHashEmbedder(cfg.embeddings.dimensions)
    llm = LLMClient(store, budget, providers)
    return Context(cfg=cfg, store=store, run_id=run_id, budget=budget, llm=llm, embedder=embedder, sources=sources,
                   web=web, search=search, mode=mode, unavailable=unavailable)


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]


def run_pipeline(ctx: Context, from_stage: Optional[str] = None, until: Optional[str] = None,
                 out_dir: Optional[Path] = None, progress: Callable[[str], None] = print) -> str:
    """Run (or resume) all stages. Completed stages are skipped unless ``from_stage`` forces a re-run
    from that point (cached LLM/search/fetch responses make re-runs nearly free)."""
    store, rid = ctx.store, ctx.run_id
    if from_stage:
        start = STAGES.index(from_stage)
        for s in STAGES[start:]:
            store.conn.execute("DELETE FROM stages WHERE run_id=? AND stage=?", (rid, s))
        store.conn.commit()
    store.set_run_status(rid, "running")
    if ctx.unavailable:
        for k, v in ctx.unavailable.items():
            ctx.note(f"source unavailable: {k}: {v}")
    final_status = "completed"
    try:
        for stage in STAGES:
            if store.stage_status(rid, stage) == "completed":
                continue
            if stage == "report":
                store.set_run_status(rid, "completed")
            progress(f"[{stage}] running")
            store.set_stage(rid, stage, "running")
            with ctx.budget.in_stage(stage):
                detail = _run_stage(ctx, stage, out_dir)
            store.set_stage(rid, stage, "completed", detail=detail)
            progress(f"[{stage}] done {json.dumps(detail, default=str)[:300]}")
            if until and stage == until:
                final_status = "paused"
                break
    except BudgetExceeded as e:
        final_status = "stopped_budget"
        store.set_stage(rid, ctx.budget.stage, "stopped_budget", detail={"error": str(e)})
        ctx.note(f"stopped gracefully: {e}")
        progress(f"budget reached: {e}. Generating report from evidence collected so far.")
        store.set_run_status(rid, "stopped_budget")
        with ctx.budget.in_stage("report"):
            _run_stage(ctx, "report", out_dir)
    except PaidCallNotApproved as e:
        final_status = "interrupted"
        store.set_stage(rid, ctx.budget.stage, "failed", detail={"error": str(e)})
        progress(str(e))
    except KeyboardInterrupt:
        final_status = "interrupted"
        progress("interrupted; resume with `mpi resume`")
    store.set_run_status(rid, final_status, notes=json.dumps(ctx.notes[-50:]))
    return final_status


def _run_stage(ctx: Context, stage: str, out_dir: Optional[Path]) -> dict:
    lim = ctx.cfg.limits
    if ctx.cfg.local_only and stage in {"discovery", "retrieval", "adaptive", "counter_evidence", "competitive"}:
        return {"skipped": "local-only first-party research; no public queries"}
    if stage == "discovery":
        added = collect.generate_discovery_queries(ctx)
        new = collect.execute_queries(ctx, "discovery", 0, max_new_docs=lim.max_documents)
        return {"query_executions": added, "new_documents": new}
    if stage == "retrieval":
        return collect.retrieve_pending(ctx)
    if stage == "qualification":
        return analyze.qualify(ctx, {"discovery"})
    if stage == "extraction":
        return analyze.extract(ctx, {"discovery"})
    if stage == "dedup":
        return dedup.deduplicate(ctx)
    if stage == "clustering":
        return cluster.build_clusters(ctx)
    if stage == "adaptive":
        logs, state = [], _load_state(ctx)
        for r in range(1, lim.max_research_rounds + 1):
            key = f"adaptive_round_{r}"
            if ctx.store.stage_status(ctx.run_id, key, r) == "completed":
                continue
            ctx.store.set_stage(ctx.run_id, key, "running", round_=r)
            lg = research.adaptive_round(ctx, r, state)
            logs.append(lg)
            ctx.store.set_stage(ctx.run_id, key, "completed", round_=r, detail={"log": lg, "state": state})
            if not lg.get("directions") or all(d.get("stopped") for d in lg["directions"]):
                break
        return {"rounds": logs, "stopped_directions": state.get("stopped", {})}
    if stage == "counter_evidence":
        return research.counter_evidence(ctx)
    if stage == "competitive":
        return research.competitive_analysis(ctx)
    if stage == "assessment":
        return assess.assess(ctx)
    if stage == "report":
        from ..reports import write_outputs

        path = write_outputs(ctx, out_dir)
        return {"output_dir": str(path)}
    raise ValueError(stage)


def _load_state(ctx: Context) -> dict:
    rows = [r for r in ctx.store.stages(ctx.run_id) if r["stage"].startswith("adaptive_round_")]
    state: dict = {}
    for r in rows:
        if r["detail_json"]:
            state = json.loads(r["detail_json"]).get("state", state)
    return state
