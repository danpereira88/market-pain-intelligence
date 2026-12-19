import csv
import json

from mpi.models import AudienceLabel, ReviewStatus, Stance
from mpi.pipeline import analyze, collect, dedup
from mpi.pipeline.assess import score_cluster
from mpi.pipeline.cluster import build_clusters
from mpi.reports import write_outputs
from mpi.config import load_config
from tests.conftest import make_ctx, fixture_doc, write_corpus
from pathlib import Path


def practitioner_cfg(demo_cfg):
    cfg = load_config(Path(__file__).resolve().parents[1] / "examples/b2b-buyer-intelligence.yaml")
    cfg.search.provider = "mock"
    cfg.models = demo_cfg.models
    cfg.budget.total_usd = 0
    cfg.limits.min_relevance = 0
    return cfg


def collect_and_extract(ctx):
    collect.generate_discovery_queries(ctx)
    collect.execute_queries(ctx, "discovery", 0)
    collect.retrieve_pending(ctx)
    analyze.qualify(ctx, {"discovery"})
    return analyze.extract(ctx, {"discovery"})


def test_practitioner_and_positive_purchase_story(tmp_data, demo_cfg):
    cfg = practitioner_cfg(demo_cfg)
    quote = "We chose ResearchDesk because we needed interview evidence before launch."
    corpus = write_corpus(tmp_data, [fixture_doc("positive", [("marketer_one",
        f"I'm a senior product marketer at a B2B software firm. {quote} It saved our team a week.")],
        title="B2B product marketing customer research workflow")])
    ctx, provider = make_ctx(cfg, tmp_data, corpus)
    collect_and_extract(ctx)
    classes = ctx.store.classifications()
    assert classes[0].label == AudienceLabel.CONFIRMED_TARGET
    assert "do not assume everyone is a founder" in next(p for t, p in provider.calls if t == "qualification")
    buyers = [r for r in ctx.store.evidence(ctx.run_id) if r.buyer_category]
    assert buyers and all(r.stance == Stance.NEUTRAL for r in buyers)
    assert any(r.quote == quote and r.buyer_category == "decision" for r in buyers)
    dedup.deduplicate(ctx)
    build_clusters(ctx)
    assert all(not ctx.store.get_evidence(i).buyer_category for c in ctx.store.clusters(ctx.run_id) for i in c.evidence_ids)
    out = write_outputs(ctx, tmp_data / "out")
    rows = list(csv.DictReader((out / "message_bank.csv").open()))
    assert any(r["quote"] == quote and r["run_mode"] == "mock" for r in rows)
    journey = json.loads((out / "buyer_journey.json").read_text())
    assert journey["mode"] == "mock"
    assert journey["groups"]
    candidates = json.loads((out / "message_candidates.json").read_text())
    assert candidates["candidates"]
    assert all(c["evidence_ids"] for c in candidates["candidates"])
    assert ctx.store.spent(ctx.run_id) == 0


def test_invalid_buyer_quote_and_pending_excluded(tmp_data, demo_cfg):
    cfg = practitioner_cfg(demo_cfg)
    text = "I'm a product marketer. We chose the tool because it saved us time. Check out our site."
    corpus = write_corpus(tmp_data, [fixture_doc("promo", [("marketer_two", text)],
        title="B2B product marketing customer research workflow")])
    def extraction(c):
        pid = next(iter(c["post_ids"]))
        return {"signals": [], "buyer_signals": [
            {"post_id": pid, "category": "decision", "stage": "decision", "role": "unknown",
             "quote": "We chose the tool because it saved us time."},
            {"post_id": pid, "category": "decision", "stage": "decision", "role": "unknown",
             "quote": "We chose the tool because it saved us money."}]}
    ctx, _ = make_ctx(cfg, tmp_data, corpus, overrides={"extraction": extraction})
    stats = collect_and_extract(ctx)
    assert stats["rejected_fabricated"] == 1
    [r] = ctx.store.evidence(ctx.run_id)
    assert r.review_status == ReviewStatus.PENDING and not r.usable()
    assert dedup.deduplicate(ctx)["usable_records"] == 0
    out = write_outputs(ctx, tmp_data / "out")
    assert list(csv.DictReader((out / "message_bank.csv").open())) == []
    assert ctx.store.review_queue(ctx.run_id)


def test_literal_stated_claim_and_legacy_label():
    assert AudienceLabel("explicit_founder") == AudienceLabel.CONFIRMED_TARGET
    assert analyze._supported("$200 on research", "I paid $200 on travel.") is None
    assert analyze._supported("$200 on travel", "I paid $200 on travel.") == "$200 on travel"


def test_local_import_never_queries_web(tmp_data, demo_cfg):
    from mpi.ingest import load_passages, import_passages
    from mpi.pipeline.runner import run_pipeline
    cfg = practitioner_cfg(demo_cfg)
    cfg.local_only = True
    data = tmp_data / "local.jsonl"
    data.write_text(json.dumps({"source_id": "interview-1", "participant_id": "p001",
        "source_type": "interview", "text": "I'm a product marketer. We chose the tool because it saved us time."}) + "\n")
    rows = load_passages(data, cfg.limits.max_documents, cfg.limits.max_chars_per_document)
    ctx, provider = make_ctx(cfg, tmp_data)
    import_passages(ctx.store, cfg, ctx.run_id, rows)
    assert ctx.store.spent(ctx.run_id) == 0
    assert run_pipeline(ctx, out_dir=tmp_data / "local-out", progress=lambda _: None) == "completed"
    assert ctx.store.queries(ctx.run_id) == []
    assert not any(t.startswith(("discovery.", "adaptive.", "counter.", "competitive.")) for t, _ in provider.calls)
    assert any(e.buyer_category == "decision" for e in ctx.store.evidence(ctx.run_id))


def test_local_import_cli_requires_explicit_permission(tmp_data):
    from click.testing import CliRunner
    from mpi.cli import main
    path = tmp_data / "passages.jsonl"
    path.write_text("{}\n")
    cfg = Path(__file__).resolve().parents[1] / "examples/b2b-buyer-intelligence.yaml"
    result = CliRunner().invoke(main, ["import-local", "-c", str(cfg), "--input", str(path)])
    assert result.exit_code != 0
    assert "Confirm the source is authorised" in result.output
