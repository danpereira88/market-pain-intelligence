"""Budget enforcement, spend approval, caching and resumability."""
import pytest

from mpi.budget import BudgetExceeded, BudgetManager, PaidCallNotApproved, pre_run_estimate
from mpi.config import ModelChoice
from mpi.pipeline.runner import STAGES, build_context, run_pipeline
from mpi.prompts import QueryList
from tests.conftest import make_ctx


def _paid_cfg(cfg, budget=0.05):
    for m in (cfg.models.fast, cfg.models.extraction, cfg.models.synthesis):
        m.provider, m.model, m.max_tokens = "anthropic", "claude-sonnet-5-5", 2000
    cfg.budget.total_usd = budget
    cfg.budget.per_stage_usd = {}
    cfg.budget.per_provider_usd = {}
    return cfg


def test_paid_calls_refused_without_approval(tmp_data, demo_cfg):
    ctx, prov = make_ctx(_paid_cfg(demo_cfg, 5), tmp_data, paid=True, approve=False)
    status = run_pipeline(ctx, progress=lambda m: None)
    assert status == "interrupted"
    assert prov.calls == []  # nothing was sent
    assert ctx.store.spent(ctx.run_id) == 0


def test_budget_exhaustion_stops_gracefully_and_reports(tmp_data, demo_cfg):
    ctx, prov = make_ctx(_paid_cfg(demo_cfg, 0.12), tmp_data, paid=True)
    out = tmp_data / "out"
    status = run_pipeline(ctx, out_dir=out, progress=lambda m: None)
    assert status == "stopped_budget"
    assert ctx.store.spent(ctx.run_id) <= 0.12 + 1e-9
    assert (out / "report.md").exists()
    assert "stopped at its budget limit" in (out / "report.md").read_text()
    stopped = [s for s in ctx.store.stages(ctx.run_id) if s["status"] == "stopped_budget"]
    assert stopped


def test_budget_guard_uses_worst_case_before_calling(tmp_data, demo_cfg):
    cfg = _paid_cfg(demo_cfg, 0.01)
    ctx, prov = make_ctx(cfg, tmp_data, paid=True)
    choice = ModelChoice(provider="anthropic", model="claude-sonnet-5-5", max_tokens=5000)  # 5000*$10/M = $0.05
    with pytest.raises(BudgetExceeded):
        ctx.llm.structured(task="discovery.queries", choice=choice, system="s", user="u", schema=QueryList,
                           context={"cfg": cfg})
    assert prov.calls == []


def test_per_stage_budget(tmp_data, demo_cfg):
    cfg = _paid_cfg(demo_cfg, 10)
    cfg.budget.per_stage_usd = {"discovery": 0.0001}
    ctx, _ = make_ctx(cfg, tmp_data, paid=True)
    with ctx.budget.in_stage("discovery"):
        with pytest.raises(BudgetExceeded) as e:
            ctx.budget.check("anthropic", 0.001)
    assert "stage 'discovery'" in str(e.value)


def test_llm_cache_avoids_repeat_spend(tmp_data, demo_cfg):
    cfg = _paid_cfg(demo_cfg, 5)
    ctx, prov = make_ctx(cfg, tmp_data, paid=True)
    for _ in range(2):
        ctx.llm.structured(task="discovery.queries", choice=cfg.models.fast, system="s", user="u", schema=QueryList,
                           context={"cfg": cfg})
    assert len(prov.calls) == 1
    rows = ctx.store.conn.execute("SELECT cost_usd, cached FROM usage").fetchall()
    assert [r["cached"] for r in rows] == [0, 1] and rows[1]["cost_usd"] == 0


def test_resume_after_interruption_does_not_repeat_work(tmp_data, demo_cfg):
    ctx, prov = make_ctx(demo_cfg, tmp_data)
    assert run_pipeline(ctx, until="extraction", progress=lambda m: None) == "paused"
    n_calls = len(prov.calls)
    n_ev = len(ctx.store.evidence(ctx.run_id))
    assert n_ev > 0
    done_urls = {d.url for d in ctx.store.documents(ctx.run_id)
                 if ctx.store.processed(ctx.run_id, d.doc_id, "qualification")}
    # new process: rebuild context on the same database and run id
    ctx2, prov2 = make_ctx(demo_cfg, tmp_data)
    ctx2.store.close()
    from mpi.db import Store

    ctx2.store = ctx.store
    ctx2.run_id = ctx.run_id
    ctx2.budget.store, ctx2.budget.run_id = ctx.store, ctx.run_id
    ctx2.llm.store = ctx.store
    status = run_pipeline(ctx2, progress=lambda m: None)
    assert status == "completed"
    assert not any(t == "discovery.queries" for t, _ in prov2.calls)
    # documents processed before the interruption are never sent to the model again
    for t, prompt in prov2.calls:
        if t in ("qualification", "extraction"):
            assert not any(f"({u})" in prompt for u in done_urls)
    done = {s["stage"] for s in ctx.store.stages(ctx.run_id) if s["status"] == "completed"}
    assert set(STAGES) <= done
    assert len(ctx.store.evidence(ctx.run_id)) >= n_ev


def test_pre_run_estimate_is_within_default_budget_for_pilot():
    from mpi.config import load_config
    from pathlib import Path

    cfg = load_config(Path(__file__).resolve().parents[1] / "examples" / "ai-marketing-founders.yaml")
    cfg.limits.max_documents = 150
    est = pre_run_estimate(cfg)
    assert 0 < est["total_usd"] <= cfg.budget.total_usd
