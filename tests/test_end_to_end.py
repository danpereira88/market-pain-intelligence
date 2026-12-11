"""Mocked end-to-end research run over the bundled fictional fixture corpus."""
import csv
import json

from mpi.models import QuoteStatus
from mpi.pipeline.runner import run_pipeline
from mpi.safety import verify_quote
from tests.conftest import make_ctx


def test_full_mock_run_is_traceable(tmp_data, demo_cfg):
    ctx, _ = make_ctx(demo_cfg, tmp_data)
    out = tmp_data / "out"
    assert run_pipeline(ctx, out_dir=out, progress=lambda m: None) == "completed"

    # multiple independent sources discovered and retrieved
    docs = ctx.store.documents(ctx.run_id)
    assert len({d.platform for d in docs if d.status.value == "retrieved"}) >= 4

    # every usable evidence record traces to a stored post and its quote is in that post
    ev = ctx.store.evidence(ctx.run_id)
    assert ev
    for e in ev:
        d = ctx.store.get_document(e.doc_id)
        post = next(p for p in d.posts if p.post_id == e.post_id)
        assert verify_quote(e.quote, post.text) != QuoteStatus.NOT_FOUND
        assert e.url.startswith(d.url)

    clusters = ctx.store.clusters(ctx.run_id)
    assert clusters, "emergent clusters"
    for c in clusters:
        ids = {x.evidence_id for x in ev}
        assert set(c.evidence_ids) <= ids
        assert c.independent_contributors <= c.evidence_count

    # follow-up research and counter-evidence happened
    purposes = {q["purpose"] for q in ctx.store.queries(ctx.run_id)}
    assert {"discovery", "adaptive", "counter", "competitive"} <= purposes
    assert any(e.stance.value == "contradicts" for e in ev)

    # outputs
    report = (out / "report.md").read_text()
    for section in ["Research objective", "Methodology", "Actual source coverage", "Independent pain signals",
                    "Major problem clusters", "Strongest behavioural evidence", "Existing workarounds",
                    "Competitive gaps", "Counter-evidence", "Commercial opportunity ranking",
                    "interview questions", "Product hypotheses", "Research limitations", "Actual API expenditure",
                    "MOCK RUN"]:
        assert section in report, section
    assert json.loads((out / "evidence.json").read_text())
    with open(out / "evidence.csv") as fh:
        assert list(csv.DictReader(fh))
    assert (out / "opportunity_cards.md").read_text().count("Strongest contradictory evidence") == len(clusters)

    # prompt-injection fixture and promotional campaign were flagged for review
    assert any(d.injection_flags for d in docs)
    assert ctx.store.review_queue(ctx.run_id)


def test_projects_do_not_share_data(tmp_data, demo_cfg):
    from mpi.pipeline.runner import project_db_path

    other = demo_cfg.model_copy(update={"name": "another-project"})
    assert project_db_path(demo_cfg) != project_db_path(other)


def test_cli_demo_and_review(tmp_path, monkeypatch):
    from click.testing import CliRunner

    from mpi.cli import main

    monkeypatch.chdir(tmp_path)
    r = CliRunner().invoke(main, ["demo", "--out", str(tmp_path / "demo")])
    assert r.exit_code == 0, r.output
    assert "status: completed" in r.output
    assert (tmp_path / "demo" / "report.md").exists()


def test_cli_dry_run_makes_no_calls(tmp_path, monkeypatch):
    from pathlib import Path

    from click.testing import CliRunner

    from mpi.cli import main

    monkeypatch.setenv("MPI_DATA_DIR", str(tmp_path / "d"))
    cfg = Path(__file__).resolve().parents[1] / "examples" / "ai-marketing-founders.yaml"
    r = CliRunner().invoke(main, ["run", "-c", str(cfg), "--dry-run"])
    assert r.exit_code == 0, r.output
    assert "Dry run" in r.output and not (tmp_path / "d" / "ai-marketing-founders").exists()
