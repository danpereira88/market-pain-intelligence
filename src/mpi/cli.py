"""Command-line interface: `mpi --help`."""
from __future__ import annotations

import json
import logging
import shutil
import sys
from pathlib import Path
from typing import Optional

import click

from .budget import pre_run_estimate
from .config import ProjectConfig, load_config, load_dotenv
from .db import Store
from .models import ReviewStatus

DEMO_DIR = Path(__file__).parent / "demo"


def _open(cfg: ProjectConfig) -> Store:
    from .pipeline.runner import project_db_path

    return Store(project_db_path(cfg))


def _print_estimate(cfg: ProjectConfig) -> dict:
    est = pre_run_estimate(cfg)
    click.echo(f"\nPre-run cost estimate (upper bound) for project '{cfg.name}':")
    for r in est["rows"]:
        click.echo(f"  {r['stage']:<17} {r['provider']:<10} ${r['usd']:>7.3f}  {r['item']}" + ("  (uncertain)" if r["uncertain"] else ""))
    click.echo(f"  {'TOTAL':<28} ${est['total_usd']:>7.2f}   (hard budget ${est['budget_usd']:.2f})")
    click.echo("  Assumptions: " + "; ".join(est["assumptions"]))
    return est


@click.group()
@click.option("-v", "--verbose", is_flag=True)
def main(verbose: bool) -> None:
    """Market Pain Intelligence: evidence-first customer discovery engine."""
    load_dotenv()
    logging.basicConfig(level=logging.INFO if verbose else logging.WARNING, format="%(levelname)s %(message)s")


@main.command()
@click.argument("name")
@click.option("--from-example", default="ai-marketing-founders", show_default=True)
def init(name: str, from_example: str) -> None:
    """Create projects/<NAME>.yaml from an example config."""
    src = Path(__file__).resolve().parents[2] / "examples" / f"{from_example}.yaml"
    if not src.exists():
        raise click.ClickException(f"example not found: {src}")
    dst = Path("projects") / f"{name}.yaml"
    dst.parent.mkdir(exist_ok=True)
    if dst.exists():
        raise click.ClickException(f"{dst} already exists")
    text = src.read_text().replace(f"name: {from_example}", f"name: {name}", 1)
    dst.write_text(text)
    click.echo(f"created {dst}")


@main.command()
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
def estimate(config_path: str) -> None:
    """Show a conservative pre-run cost estimate. Makes no network calls."""
    _print_estimate(load_config(config_path))


@main.command()
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.option("--approve-spend", is_flag=True, help="Explicitly allow paid API calls up to the budget.")
@click.option("--dry-run", is_flag=True, help="Show the plan and estimate; make no calls.")
@click.option("--mock", "fixtures", type=click.Path(exists=True), help="Run offline against a fixture corpus.")
@click.option("--budget", type=float, help="Override the hard budget (USD) for this run.")
@click.option("--max-documents", type=int, help="Override limits.max_documents (e.g. for a small pilot).")
@click.option("--until", type=click.Choice(["discovery", "retrieval", "qualification", "extraction", "dedup",
                                            "clustering", "adaptive", "counter_evidence", "competitive", "assessment"]),
              help="Stop after this stage (resume later).")
@click.option("--out", type=click.Path(), help="Output directory for the report and exports.")
def run(config_path, approve_spend, dry_run, fixtures, budget, max_documents, until, out):
    """Start a new research run."""
    from .pipeline.runner import build_context, new_run_id, run_pipeline

    cfg = load_config(config_path)
    if cfg.local_only:
        raise click.ClickException("Use mpi import-local and then resume for local-only projects.")
    if budget is not None:
        cfg.budget.total_usd = budget
    if max_documents is not None:
        cfg.limits.max_documents = max_documents
    est = _print_estimate(cfg)
    if dry_run:
        click.echo("\nDry run: stages that would execute: discovery → retrieval → qualification → extraction → "
                   "dedup → clustering → adaptive → counter_evidence → competitive → assessment → report")
        click.echo(f"Enabled sources: {', '.join(k for k, v in cfg.sources.items() if v.enabled)}; "
                   f"web search: {cfg.search.provider}; embeddings: {cfg.embeddings.provider}")
        return
    mode = "mock" if fixtures else "live"
    if mode == "live" and not approve_spend:
        click.echo("\nPaid calls are disabled. Free sources will be used, and the run will stop at the first paid "
                   "call. Re-run with --approve-spend to allow spending up to the budget.")
    if mode == "live" and est["total_usd"] > cfg.budget.total_usd:
        click.echo(f"\nNote: the upper-bound estimate exceeds the budget; the run will stop gracefully at "
                   f"${cfg.budget.total_usd:.2f} and report what it found.")
    store = _open(cfg)
    if any(ProjectConfig.model_validate_json(r["config_json"]).local_only for r in store.list_runs()):
        raise click.ClickException("This project contains local-only research; choose a different public project name.")
    rid = new_run_id()
    store.create_run(rid, cfg.name, mode, cfg.model_dump_json())
    ctx = build_context(cfg, store, rid, mode, approve_spend=approve_spend or mode == "mock", fixtures=fixtures)
    click.echo(f"\nrun id: {rid}")
    status = run_pipeline(ctx, until=until, out_dir=Path(out) if out else None, progress=click.echo)
    _summary(ctx, status)


@main.command("import-local")
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.option("--input", "input_path", required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--authorised-redacted", is_flag=True, help="Confirm you have permission and removed personal/confidential details.")
def import_local(config_path, input_path, authorised_redacted):
    """Import private first-party passages locally; does not send anything to providers."""
    from .ingest import load_passages, import_passages
    from .pipeline.runner import new_run_id
    if not authorised_redacted:
        raise click.ClickException("Confirm the source is authorised and redacted first.")
    cfg = load_config(config_path)
    if not cfg.local_only or cfg.research_mode != "buyer":
        raise click.ClickException("Use a separate, uniquely named config with local_only: true and research_mode: buyer.")
    try:
        rows = load_passages(input_path, cfg.limits.max_documents, cfg.limits.max_chars_per_document)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    store = _open(cfg)
    # Never mix local and public data in one project database.
    for run in store.list_runs():
        if not ProjectConfig.model_validate_json(run["config_json"]).local_only:
            raise click.ClickException("This project already has public research. Use a separate project name.")
    rid = new_run_id()
    store.create_run(rid, cfg.name, "live", cfg.model_dump_json())
    import_passages(store, cfg, rid, rows)
    click.echo(f"Imported {len(rows)} passages locally; run id: {rid}. No API calls.")
    click.echo("To process, use mpi resume with --approve-spend --allow-private-processing after checking provider terms.")
    click.echo("Local-only research never uses public web search.")


@main.command()
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.option("--run-id", help="Defaults to the latest run.")
@click.option("--approve-spend", is_flag=True)
@click.option("--budget", type=float, help="Raise the budget for the resumed run.")
@click.option("--from-stage", help="Re-run from this stage (cached responses are reused).")
@click.option("--allow-private-processing", is_flag=True, help="Authorise sending redacted private text to configured model providers.")
@click.option("--mock", "fixtures", type=click.Path(exists=True))
@click.option("--out", type=click.Path())
def resume(config_path, run_id, approve_spend, budget, from_stage, allow_private_processing, fixtures, out):
    """Resume an interrupted or budget-stopped run without repeating completed work."""
    from .pipeline.runner import build_context, run_pipeline

    cfg = load_config(config_path)
    store = _open(cfg)
    row = store.get_run(run_id) if run_id else store.latest_run()
    if row is None:
        raise click.ClickException("no run found")
    saved = ProjectConfig.model_validate_json(row["config_json"])
    if saved.local_only and not (allow_private_processing and approve_spend):
        raise click.ClickException("Local source processing needs --approve-spend and --allow-private-processing.")
    if budget is not None:
        saved.budget.total_usd = budget
        store._exec("UPDATE runs SET config_json=? WHERE run_id=?", (saved.model_dump_json(), row["run_id"]))
    mode = row["mode"]
    ctx = build_context(saved, store, row["run_id"], mode, approve_spend=approve_spend or mode == "mock",
                        fixtures=fixtures)
    click.echo(f"resuming {row['run_id']} (status {row['status']})")
    status = run_pipeline(ctx, from_stage=from_stage, out_dir=Path(out) if out else None, progress=click.echo)
    _summary(ctx, status)


def _summary(ctx, status: str) -> None:
    from .reports import collect_metrics, usage_table

    m = collect_metrics(ctx.store, ctx.run_id)
    _, total, unc = usage_table(ctx.store, ctx.run_id)
    click.echo(f"\nstatus: {status}")
    click.echo(f"documents: {m['documents_discovered']} discovered, {m['documents_retrieved']} retrieved; "
               f"qualified contributors: {m['qualified_contributors']}; independent pain signals: "
               f"{m['independent_pain_signals']}; clusters: {len(ctx.store.clusters(ctx.run_id))}; "
               f"pending review: {m['evidence_pending_review']}")
    click.echo(f"spend: ${total:.4f}{' (includes estimates)' if unc else ''}")
    for r in ctx.store.stages(ctx.run_id):
        if r["stage"] == "report" and r["detail_json"]:
            click.echo("report: " + json.loads(r["detail_json"]).get("output_dir", "") + "/report.md")


@main.command()
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.option("--run-id")
def status(config_path, run_id):
    """Show runs, stage status and spend."""
    cfg = load_config(config_path)
    store = _open(cfg)
    rows = [store.get_run(run_id)] if run_id else store.list_runs()
    for r in rows:
        if r is None:
            continue
        click.echo(f"{r['run_id']}  {r['status']:<15} {r['mode']:<6} spent ${store.spent(r['run_id']):.4f}")
        if run_id or r is rows[0]:
            for s in store.stages(r["run_id"]):
                click.echo(f"    {s['stage']:<20} r{s['round']} {s['status']}")


@main.group()
def review() -> None:
    """Human review of questionable evidence records."""


def _store_and_run(config_path, run_id):
    cfg = load_config(config_path)
    store = _open(cfg)
    row = store.get_run(run_id) if run_id else store.latest_run()
    if row is None:
        raise click.ClickException("no run found")
    return cfg, store, row["run_id"]


@review.command("list")
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.option("--run-id")
def review_list(config_path, run_id):
    _, store, rid = _store_and_run(config_path, run_id)
    q = store.review_queue(rid)
    for e in q:
        click.echo(f"{e.evidence_id}  [{e.stance.value}] {e.platform} {e.author or '?'}: {e.problem[:80]}")
        click.echo(f"    reasons: {'; '.join(e.review_reasons)}")
    click.echo(f"{len(q)} records pending review")


@review.command("show")
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.argument("evidence_id")
def review_show(config_path, evidence_id):
    _, store, _ = _store_and_run(config_path, None)
    e = store.get_evidence(evidence_id)
    if not e:
        raise click.ClickException("not found")
    doc = store.get_document(e.doc_id)
    post = next((p for p in doc.posts if p.post_id == e.post_id), None) if doc else None
    click.echo(e.model_dump_json(indent=1))
    click.echo("\n--- source post (untrusted content) ---")
    click.echo(post.text if post else "(source not found)")


def _decide(config_path, ids, action, note):
    _, store, _ = _store_and_run(config_path, None)
    for i in ids:
        e = store.get_evidence(i)
        if not e:
            click.echo(f"not found: {i}")
            continue
        if action == "approve" and e.quote_status.value != "exact":
            click.echo(f"cannot approve {i}: quote is not exact; re-extract from the original source")
            continue
        e.review_status = ReviewStatus.APPROVED if action == "approve" else ReviewStatus.REJECTED
        e.reviewer_note = note or e.reviewer_note
        store.save_evidence(e)
        store.log_review(i, action, note or "")
        click.echo(f"{action}d {i}")
    click.echo("Re-run analysis with: mpi resume -c <config> --from-stage dedup")


@review.command("approve")
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.argument("evidence_ids", nargs=-1, required=True)
@click.option("--note", default="")
def review_approve(config_path, evidence_ids, note):
    _decide(config_path, evidence_ids, "approve", note)


@review.command("reject")
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.argument("evidence_ids", nargs=-1, required=True)
@click.option("--note", default="")
def review_reject(config_path, evidence_ids, note):
    _decide(config_path, evidence_ids, "reject", note)


@main.command()
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.argument("text")
@click.option("--limit", default=20)
def search(config_path, text, limit):
    """Full-text search over the evidence database (SQLite FTS5 syntax)."""
    _, store, _ = _store_and_run(config_path, None)
    for e in store.search_evidence(text, limit):
        click.echo(f"{e.evidence_id} [{e.stance.value}] {e.platform} {e.url}\n    \"{e.quote[:200]}\"")


@main.command()
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.option("--run-id")
@click.option("--out", type=click.Path())
def export(config_path, run_id, out):
    """Regenerate the report and JSON/CSV/Markdown exports (no API calls)."""
    from types import SimpleNamespace

    from .reports import write_outputs

    cfg, store, rid = _store_and_run(config_path, run_id)
    row = store.get_run(rid)
    notes = json.loads(row["notes"]) if row["notes"] else []
    ctx = SimpleNamespace(store=store, run_id=rid, cfg=ProjectConfig.model_validate_json(row["config_json"]),
                          notes=notes, mode=row["mode"], unavailable={})
    path = write_outputs(ctx, Path(out) if out else None)
    click.echo(f"wrote {path}")


@main.command("eval-sample")
@click.option("-c", "--config", "config_path", required=True, type=click.Path(exists=True))
@click.option("-n", "--size", default=30, show_default=True)
@click.option("--out", default="extraction_eval.csv", show_default=True)
@click.option("--seed", default=7)
def eval_sample(config_path, size, out, seed):
    """Write a random sample of evidence records with their source posts for manual accuracy grading.
    Fill the *_correct columns with y/n, then run `mpi eval-score`."""
    import csv
    import random

    _, store, rid = _store_and_run(config_path, None)
    ev = [e for e in store.evidence(rid) if e.duplicate_of is None]
    random.Random(seed).shuffle(ev)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["evidence_id", "url", "author", "audience_label", "audience_evidence", "stance", "problem",
                    "job_to_be_done", "stated_spending", "stated_time_invested", "quote", "source_post",
                    "audience_correct", "problem_correct", "stance_correct", "stated_fields_correct", "notes"])
        for e in ev[:size]:
            doc = store.get_document(e.doc_id)
            post = next((p.text for p in doc.posts if p.post_id == e.post_id), "") if doc else ""
            w.writerow([e.evidence_id, e.url, e.author, e.audience_label.value, e.audience_evidence, e.stance.value,
                        e.problem, e.job_to_be_done, e.observed.stated_spending, e.observed.stated_time_invested,
                        e.quote, post[:4000], "", "", "", "", ""])
    click.echo(f"wrote {min(size, len(ev))} records to {out}")


@main.command("eval-score")
@click.argument("graded_csv", type=click.Path(exists=True))
def eval_score(graded_csv):
    """Summarise a graded eval-sample CSV."""
    import csv

    rows = list(csv.DictReader(open(graded_csv, encoding="utf-8")))
    for col in ["audience_correct", "problem_correct", "stance_correct", "stated_fields_correct"]:
        vals = [r[col].strip().lower() for r in rows if r[col].strip()]
        ok = sum(v in ("y", "yes", "1", "true") for v in vals)
        click.echo(f"{col:<24} {ok}/{len(vals)} = {ok / len(vals):.0%}" if vals else f"{col:<24} not graded")


@main.command()
@click.option("--out", default="demo-output", show_default=True, type=click.Path())
def demo(out):
    """Run the full pipeline offline on bundled fixtures with the mock LLM (no network, no cost)."""
    import os
    import tempfile

    from .pipeline.runner import build_context, new_run_id, run_pipeline

    tmp = tempfile.mkdtemp(prefix="mpi-demo-")
    os.environ["MPI_DATA_DIR"] = tmp
    cfg = load_config(DEMO_DIR / "demo_config.yaml")
    store = _open(cfg)
    rid = new_run_id()
    store.create_run(rid, cfg.name, "mock", cfg.model_dump_json())
    ctx = build_context(cfg, store, rid, "mock", approve_spend=True, fixtures=str(DEMO_DIR / "fixtures.json"))
    status = run_pipeline(ctx, out_dir=Path(out), progress=click.echo)
    _summary(ctx, status)
    click.echo(f"\nDemo database: {tmp}. Report: {Path(out) / 'report.md'}")


if __name__ == "__main__":  # pragma: no cover
    main()
