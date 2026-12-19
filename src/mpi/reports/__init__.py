"""Report generation: executive Markdown report, opportunity cards, JSON/CSV/Markdown exports.

Every number in the report is computed from the database at write time; every quote links to its
evidence ID and source URL."""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Optional

from ..config import data_dir
from ..models import EvidenceRecord, ReviewStatus, Stance
from ..pipeline.dedup import independent_signals, person_key


def _md_escape(s: Optional[str]) -> str:
    return (s or "").replace("|", "\\|").replace("\n", " ").strip()


def _quote(s: str, n: int = 400) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def collect_metrics(store, run_id: str) -> dict:
    docs = store.documents(run_id)
    ev = store.evidence(run_id)
    status = Counter(d.status.value for d in docs)
    plat_disc = Counter(d.platform for d in docs)
    plat_ret = Counter(d.platform for d in docs if d.status.value == "retrieved")
    cls_by_doc = {}
    qualified_people, label_counts = set(), Counter()
    for d in docs:
        for c in store.classifications(d.doc_id):
            cls_by_doc.setdefault(d.doc_id, []).append(c)
    seen_people = {}
    for cs in cls_by_doc.values():
        for c in cs:
            from ..pipeline.analyze import contributor_key

            pk = person_key(contributor_key(c.platform, c.author, c.doc_id))
            # strongest label per person
            order = ["confirmed_target", "likely_target", "unverified", "not_target"]
            prev = seen_people.get(pk)
            if prev is None or order.index(c.label.value) < order.index(prev):
                seen_people[pk] = c.label.value
    label_counts = Counter(seen_people.values())
    qualified_people = {p for p, l in seen_people.items() if l in ("confirmed_target", "likely_target")}
    usable = [e for e in ev if e.usable()]
    supports = [e for e in usable if e.stance == Stance.SUPPORTS]
    contra = [e for e in usable if e.stance == Stance.CONTRADICTS]
    qprocessing = store.processing_counts(run_id, "qualification")
    prefilter = store.processing_counts(run_id, "prefilter")
    q = store.queries(run_id)
    return {
        "documents_discovered": len(docs),
        "documents_retrieved": status.get("retrieved", 0),
        "retrieval_status": dict(status),
        "platform_discovered": dict(plat_disc),
        "platform_retrieved": dict(plat_ret),
        "duplicate_documents": sum(1 for d in docs if d.duplicate_of),
        "documents_with_injection_flags": sum(1 for d in docs if d.injection_flags),
        "prefilter": prefilter,
        "qualification": qprocessing,
        "contributor_labels": dict(label_counts),
        "qualified_contributors": len(qualified_people),
        "evidence_records_total": len(ev),
        "evidence_usable": len(usable),
        "verified_buyer_observations": sum(e.buyer_category is not None for e in usable),
        "evidence_duplicates": sum(1 for e in ev if e.duplicate_of),
        "evidence_rejected_in_review": sum(1 for e in ev if e.review_status == ReviewStatus.REJECTED),
        "evidence_pending_review": sum(1 for e in ev if e.review_status == ReviewStatus.PENDING),
        "supporting_records": len(supports),
        "contradicting_records": len(contra),
        "independent_supporting_contributors": len({person_key(e.contributor_key or "") for e in supports}),
        "independent_pain_signals": independent_signals(ev),
        "queries_executed": sum(1 for r in q if r["status"] == "done"),
        "queries_failed": sum(1 for r in q if r["status"] == "failed"),
        "queries_by_purpose": dict(Counter(r["purpose"] for r in q)),
        "auto_rejected_fabricated_quotes": store.conn.execute(
            "SELECT COUNT(*) FROM review_log WHERE action='auto_rejected'").fetchone()[0],
    }


def usage_table(store, run_id: str) -> tuple[list[dict], float, bool]:
    rows = [dict(r) for r in store.usage_summary(run_id)]
    total = sum(r["cost_usd"] or 0 for r in rows)
    uncertain = any(r["any_estimated"] for r in rows)
    return rows, total, uncertain


def write_outputs(ctx, out_dir: Optional[Path] = None) -> Path:
    store, rid, cfg = ctx.store, ctx.run_id, ctx.cfg
    out = Path(out_dir) if out_dir else data_dir() / cfg.name / "runs" / rid
    out.mkdir(parents=True, exist_ok=True)
    metrics = collect_metrics(store, rid)
    clusters = store.clusters(rid)
    ops = store.opportunities(rid)
    ev = store.evidence(rid)
    ev_by_id = {e.evidence_id: e for e in ev}
    usage, total_cost, uncertain = usage_table(store, rid)
    run = store.get_run(rid)

    # ---------------- exports
    (out / "evidence.json").write_text(json.dumps([e.model_dump() for e in ev], indent=1, default=str))
    (out / "clusters.json").write_text(json.dumps([c.model_dump() for c in clusters], indent=1, default=str))
    (out / "opportunities.json").write_text(json.dumps([o.model_dump() for o in ops], indent=1, default=str))
    (out / "metrics.json").write_text(json.dumps({"metrics": metrics, "usage": usage, "total_cost_usd": total_cost,
                                                  "cost_uncertain": uncertain}, indent=1, default=str))
    _csv(out / "evidence.csv", [_flat_evidence(e) for e in ev])
    _csv(out / "clusters.csv", [{"cluster_id": c.cluster_id, "label": c.label, "independent_contributors":
                                 c.independent_contributors, "evidence_count": c.evidence_count,
                                 "contradicting": len(c.contradicting_evidence_ids),
                                 "platforms": json.dumps(c.platforms), "confidence": c.confidence,
                                 "minority_preserved": c.minority_preserved,
                                 "problem_description": c.problem_description} for c in clusters])
    _csv(out / "opportunities.csv", [{"rank": o.rank, "cluster_id": o.cluster_id, "score": o.score,
                                      "confidence": o.confidence, "problem_statement": o.problem_statement,
                                      **{f"c_{x.name}": x.value for x in o.components}} for o in ops])
    from .buyer import write_buyer_outputs
    write_buyer_outputs(out, ev, cfg.research_mode, ctx.mode, store.stage_status(rid, "dedup") == "completed")
    _csv(out / "review_queue.csv", [_flat_evidence(e) for e in ev if e.review_status == ReviewStatus.PENDING])
    _csv(out / "usage.csv", usage)

    cl_by_id = {c.cluster_id: c for c in clusters}
    cards_md = render_cards(ops, cl_by_id, ev_by_id)
    (out / "opportunity_cards.md").write_text(cards_md)
    report = render_report(ctx, run, metrics, clusters, ops, ev_by_id, usage, total_cost, uncertain, cards_md)
    (out / "report.md").write_text(report)
    return out


def _flat_evidence(e: EvidenceRecord) -> dict:
    return {
        "evidence_id": e.evidence_id, "platform": e.platform, "url": e.url, "published_at": e.published_at,
        "retrieved_at": e.retrieved_at, "author": e.author, "segment": e.customer_segment,
        "audience_label": e.audience_label.value, "audience_evidence": e.audience_evidence, "stance": e.stance.value,
        "buyer_category": e.buyer_category, "buyer_stage": e.buyer_stage, "buyer_role": e.buyer_role, "buyer_theme": e.buyer_theme,
        "job_to_be_done": e.job_to_be_done, "problem": e.problem, "trigger": e.trigger_circumstances,
        "workaround": e.current_workaround, "attempted_solutions": "; ".join(e.attempted_solutions),
        "why_failed": e.why_solutions_failed, "consequences": e.consequences,
        "stated_frequency": e.observed.stated_frequency, "stated_time_invested": e.observed.stated_time_invested,
        "stated_spending": e.observed.stated_spending, "stated_wtp": e.observed.stated_willingness_to_pay,
        "severity_indicators": "; ".join(e.severity_indicators),
        "products_mentioned": "; ".join(e.observed.products_mentioned),
        "inferred_severity": e.interpretation.inferred_severity,
        "inferred_wtp": e.interpretation.inferred_willingness_to_pay, "quote": e.quote,
        "quote_status": e.quote_status.value, "promotional_indicators": "; ".join(e.promotional_indicators),
        "confidence": e.extraction_confidence, "purpose": e.purpose, "round": e.round,
        "duplicate_of": e.duplicate_of, "dedup_reason": e.dedup_reason, "cluster_id": e.cluster_id,
        "review_status": e.review_status.value, "review_reasons": "; ".join(e.review_reasons),
    }


def _csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        if not rows:
            fh.write("")
            return
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _ev_line(e: EvidenceRecord) -> str:
    who = e.author or "unknown author"
    flag = "" if e.quote_status.value == "exact" else f" _(quote {e.quote_status.value})_"
    return f"> \"{_quote(e.quote)}\"{flag}  \n> — {who}, {e.platform}, [{e.evidence_id}]({e.url})"


def render_cards(ops, cl_by_id, ev_by_id) -> str:
    parts = ["# Opportunity cards\n"]
    for o in ops:
        c = cl_by_id.get(o.cluster_id)
        if not c:
            continue
        parts.append(f"## {o.rank}. {c.label}\n")
        parts.append(f"**Score:** {o.score if o.score is not None else 'n/a'} · **Confidence:** {o.confidence:.2f} "
                     f"({c.confidence}: {c.confidence_rationale})\n")
        parts.append(f"- **Customer segment:** {o.customer_segment or 'n/a'}")
        parts.append(f"- **Job to be done:** {o.job_to_be_done or 'n/a'}")
        parts.append(f"- **Problem statement:** {o.problem_statement or c.problem_description}")
        parts.append(f"- **Why existing solutions are insufficient** _(analyst judgment)_: {o.why_existing_insufficient or 'n/a'}")
        parts.append(f"- **Commercial potential** _(analyst judgment)_: {o.commercial_potential or 'n/a'}\n")
        parts.append("**Strongest supporting evidence**\n")
        for i in o.strongest_support_ids:
            if i in ev_by_id and ev_by_id[i].usable():
                parts.append(_ev_line(ev_by_id[i]) + "\n")
        parts.append("**Strongest contradictory evidence**\n")
        if o.strongest_contradiction_ids:
            for i in o.strongest_contradiction_ids:
                if i in ev_by_id and ev_by_id[i].usable():
                    e = ev_by_id[i]
                    parts.append(f"- {_md_escape(e.problem)}\n" + _ev_line(e) + "\n")
        else:
            parts.append("_None found. Absence of counter-evidence in this sample is not proof the problem is real._\n")
        parts.append("**Score components**\n")
        parts.append("| Component | Weight | Value | Basis | Detail |\n|---|---|---|---|---|")
        for x in o.components:
            v = "missing" if x.value is None else f"{x.value:.2f}"
            parts.append(f"| {x.name} | {x.weight:.2f} | {v} | {x.basis} | {_md_escape(x.detail)} |")
        parts.append("\n**Additional evidence needed:** " + ("; ".join(o.additional_evidence_needed) or "n/a"))
        parts.append(f"\n**Recommended validation experiment:** {o.validation_experiment or 'n/a'}\n")
        if o.interview_questions:
            parts.append("**Interview questions**\n" + "\n".join(f"1. {q}" for q in o.interview_questions) + "\n")
        parts.append("---\n")
    return "\n".join(parts)


def render_report(ctx, run, m, clusters, ops, ev_by_id, usage, total_cost, uncertain, cards_md) -> str:
    cfg = ctx.cfg
    L: list[str] = []
    mode = run["mode"] if run else ctx.mode
    L.append(f"# Market Pain Intelligence report: {cfg.name}\n")
    L.append(f"Run `{ctx.run_id}` · status **{run['status'] if run else 'n/a'}** · mode **{mode}**\n")
    if mode == "mock":
        L.append("> **MOCK RUN.** Sources are offline fixtures and the LLM is a deterministic heuristic stand-in. "
                 "Nothing in this report is market evidence; it demonstrates the pipeline only.\n")
    L.append("## 1. Research objective\n")
    L.append(f"**Research question:** {cfg.research_question}\n\n**Thesis under investigation:** {cfg.thesis}\n")
    L.append(f"**Target audience:** {cfg.audience.description}\n")
    if cfg.exclusions:
        L.append("**Excluded:** " + "; ".join(cfg.exclusions) + "\n")
    L.append("## 2. Methodology\n")
    L.append(
        "Stages: broad discovery with non-leading queries (seed topics + LLM-generated) → retrieval of original "
        "discussions and comments → embedding relevance pre-filter → audience qualification per contributor "
        "(explicit / likely / unverified / not target, with verbatim evidence) → structured evidence extraction "
        "with automatic verification that every quotation appears in the stored source → exact and semantic "
        "deduplication (repeat contributors, copied content, campaigns) → emergent clustering (embeddings + LLM "
        "labelling + merge review, no predefined categories) → bounded adaptive research rounds with marginal "
        "discovery tracking → active counter-evidence search → competitive scan → weighted opportunity scoring "
        "with missing evidence lowering confidence rather than score.\n")
    w = cfg.scoring
    L.append(f"Scoring weights (initial, not validated): independent frequency {w.independent_frequency:.0%}, "
             f"severity {w.severity:.0%}, spending/WTP {w.spending:.0%}, recurring {w.recurring:.0%}, "
             f"workaround effort {w.workaround_effort:.0%}, competitive gap {w.competitive_gap:.0%}. "
             "Counter-evidence applies a disclosed reduction of up to 30%.\n")
    adaptive = next((r for r in ctx.store.stages(ctx.run_id) if r["stage"] == "adaptive"), None)
    if adaptive and adaptive["detail_json"]:
        d = json.loads(adaptive["detail_json"])
        L.append("**Adaptive research rounds**\n")
        L.append("| Round | Direction | Queries | New independent contributors | Marginal rate | Stopped |\n|---|---|---|---|---|---|")
        for r in d.get("rounds", []):
            for x in r.get("directions", []):
                L.append(f"| {r['round']} | {_md_escape(x['label'])} | {x['queries']} | "
                         f"{x.get('new_independent_contributors', 0)} | {x.get('marginal_discovery_rate', 0)} | "
                         f"{_md_escape(x.get('stopped', ''))} |")
        L.append("")

    L.append("## 3. Actual source coverage\n")
    L.append("| Platform | Discovered | Retrieved |\n|---|---|---|")
    for p, n in sorted(m["platform_discovered"].items(), key=lambda x: -x[1]):
        L.append(f"| {p} | {n} | {m['platform_retrieved'].get(p, 0)} |")
    L.append("")
    tot_ret = sum(m["platform_retrieved"].values()) or 1
    top = max(m["platform_retrieved"].items(), key=lambda x: x[1]) if m["platform_retrieved"] else None
    if top and top[1] / tot_ret > 0.6:
        L.append(f"**Source concentration warning:** {top[1] / tot_ret:.0%} of retrieved documents come from "
                 f"{top[0]}. Findings may reflect that community's demographics and norms.\n")
    if ctx.unavailable:
        L.append("**Unavailable sources:** " + "; ".join(f"{k} ({v})" for k, v in ctx.unavailable.items()) + "\n")

    L.append("## 4. Collection funnel\n")
    rs = m["retrieval_status"]
    L.append(f"- Documents discovered: **{m['documents_discovered']}**")
    L.append(f"- Successfully retrieved (full text): **{m['documents_retrieved']}** · failed {rs.get('failed', 0)} · "
             f"restricted by terms/robots {rs.get('restricted', 0)} · search-snippet only {rs.get('snippet_only', 0)}")
    L.append(f"- Cross-posted/copied documents skipped: {m['duplicate_documents']}")
    L.append(f"- Documents with possible prompt-injection content (treated as data, flagged): {m['documents_with_injection_flags']}")
    L.append(f"- Relevance pre-filter: {m['prefilter'].get('pass', 0)} passed, {m['prefilter'].get('irrelevant', 0)} filtered out before any LLM call")
    L.append(f"- Audience qualification: {m['qualification'].get('qualified', 0)} documents with qualified contributors, "
             f"{m['qualification'].get('not_qualified', 0)} without")
    lab = m["contributor_labels"]
    L.append(f"- Contributors: {lab.get('confirmed_target', 0)} confirmed target contributors, {lab.get('likely_target', 0)} likely "
             f"target contributors, {lab.get('unverified', 0)} unverified, {lab.get('not_target', 0)} not target. "
             f"**Qualified contributors: {m['qualified_contributors']}**")
    L.append(f"- Evidence records: {m['evidence_records_total']} extracted · {m['evidence_duplicates']} duplicates · "
             f"{m['auto_rejected_fabricated_quotes']} auto-rejected because the quote was not in the source · "
             f"{m['evidence_rejected_in_review']} rejected in human review · {m['evidence_pending_review']} awaiting review")
    L.append(f"- **Independent pain signals: {m['independent_pain_signals']}** from "
             f"{m['independent_supporting_contributors']} independent contributors "
             f"({m['supporting_records']} supporting records, {m['contradicting_records']} contradicting)\n")
    if cfg.local_only:
        L.append("Local-only first-party research: public discovery, follow-up, and competitive searches were disabled. "
                 "Do not publish this report or quotes without permission.")
    if cfg.research_mode == "buyer":
        L.append(f"- Verified buyer observations: {m['verified_buyer_observations']}. See message_bank.csv and "
                 "buyer_journey.json and message_candidates.json for source-linked language and stage/role/theme tags (analyst classifications, "
                 "not a reconstructed individual purchase sequence or market prevalence estimate).")
    if m["evidence_pending_review"]:
        L.append(f"> {m['evidence_pending_review']} records are awaiting human review (`mpi review list`). They are "
                 "excluded from verified counts, ranking and the message bank until resolved.\n")

    L.append("## 5. Major problem clusters\n")
    if not clusters:
        L.append("_No clusters met the minimum independent-contributor threshold._\n")
    for c in clusters:
        L.append(f"### {c.label}\n")
        L.append(f"{c.problem_description}\n")
        L.append(f"- Independent contributors: **{c.independent_contributors}** · supporting records: {c.evidence_count} · "
                 f"contradicting records: {len(c.contradicting_evidence_ids)}")
        L.append(f"- Source diversity: {', '.join(f'{k} ({v})' for k, v in c.platforms.items())}")
        L.append(f"- Segments: {', '.join(f'{k} ({v})' for k, v in list(c.segments.items())[:6])}")
        L.append(f"- Confidence: **{c.confidence}** ({c.confidence_rationale})")
        if c.minority_preserved:
            L.append("- _Minority problem preserved: few contributors but strong severity or spending signals._")
        if c.common_workarounds:
            L.append("- Workarounds: " + "; ".join(_md_escape(x) for x in c.common_workarounds[:4]))
        if c.consequences:
            L.append("- Consequences: " + "; ".join(_md_escape(x) for x in c.consequences[:4]))
        if c.spending_evidence_ids:
            L.append(f"- Spending evidence: {len(c.spending_evidence_ids)} records ("
                     + ", ".join(f"[{i}]({ev_by_id[i].url})" for i in c.spending_evidence_ids[:4] if i in ev_by_id) + ")")
        L.append("\nRepresentative quotations:\n")
        for q in c.representative_quotes[:3]:
            e = ev_by_id.get(q["evidence_id"])
            if e:
                L.append(_ev_line(e) + "\n")
        contra = [ev_by_id[i] for i in c.contradicting_evidence_ids if i in ev_by_id]
        if contra:
            L.append("**Contradictory evidence:**\n")
            for e in contra[:3]:
                L.append(f"- {_md_escape(e.problem)}\n" + _ev_line(e) + "\n")
        L.append("")

    L.append("## 6. Strongest behavioural evidence\n")
    beh = [e for e in ev_by_id.values() if e.usable() and e.stance == Stance.SUPPORTS and
           (e.observed.stated_spending or e.observed.stated_time_invested or e.attempted_solutions)]
    beh.sort(key=lambda e: (-(bool(e.observed.stated_spending) * 2 + bool(e.observed.stated_time_invested)
                              + min(len(e.attempted_solutions), 3)), -e.extraction_confidence))
    if not beh:
        L.append("_No records with explicit spending, time invested or attempted solutions._\n")
    for e in beh[:8]:
        facts = [f"spent: {e.observed.stated_spending}" if e.observed.stated_spending else None,
                 f"time: {e.observed.stated_time_invested}" if e.observed.stated_time_invested else None,
                 f"tried: {', '.join(e.attempted_solutions)}" if e.attempted_solutions else None]
        L.append(f"- **{_md_escape(e.problem)}** ({'; '.join(f for f in facts if f)})\n" + _ev_line(e) + "\n")

    L.append("## 7. Existing workarounds\n")
    wk = Counter(e.current_workaround for e in ev_by_id.values() if e.usable() and e.current_workaround)
    for wtxt, n in wk.most_common(10):
        L.append(f"- {_md_escape(wtxt)} ({n})")
    if not wk:
        L.append("_None recorded._")
    L.append("")

    L.append("## 8. Competitive gaps\n")
    for c in clusters:
        if not c.competitive:
            continue
        comp = c.competitive
        L.append(f"### {c.label}\n")
        for p in comp.products[:8]:
            price = f" · pricing: {p.pricing} ([source]({p.pricing_source_url}))" if p.pricing else ""
            L.append(f"- **{p.name}** ({p.kind}){price}" + (f" · complaints: {'; '.join(p.complaints[:2])}" if p.complaints else ""))
        if comp.missing_capabilities:
            L.append("- Missing capabilities: " + "; ".join(comp.missing_capabilities[:5]))
        if comp.adoption_barriers:
            L.append("- Adoption barriers: " + "; ".join(comp.adoption_barriers[:5]))
        if comp.switching_costs:
            L.append("- Switching costs: " + "; ".join(comp.switching_costs[:5]))
        L.append(f"- Gap assessment _(analyst judgment, {comp.gap_score:.2f})_: {comp.gap_assessment}\n")

    L.append("## 9. Counter-evidence\n")
    contra_all = [e for e in ev_by_id.values() if e.usable() and e.stance == Stance.CONTRADICTS]
    if not contra_all:
        L.append("_No contradicting evidence was found. Treat this as a coverage gap, not as confirmation._\n")
    for e in contra_all[:12]:
        L.append(f"- {_md_escape(e.problem)}\n" + _ev_line(e) + "\n")

    L.append("## 10. Commercial opportunity ranking\n")
    L.append("| Rank | Opportunity | Score | Confidence | Indep. contributors | Missing components |\n|---|---|---|---|---|---|")
    cl_by_id = {c.cluster_id: c for c in clusters}
    for o in ops:
        c = cl_by_id.get(o.cluster_id)
        if not c:
            continue
        missing = ", ".join(x.name for x in o.components if x.value is None) or "none"
        L.append(f"| {o.rank} | {_md_escape(c.label)} | {o.score if o.score is not None else 'n/a'} | "
                 f"{o.confidence:.2f} | {c.independent_contributors} | {missing} |")
    L.append("\nScores combine observed metrics and analyst judgment (see component bases in the opportunity cards). "
             "They are a prioritisation aid for further validation, not a measurement of market size.\n")

    L.append("## 11. Recommended customer interview questions\n")
    qs = [q for o in ops[:5] for q in o.interview_questions[:4]]
    L.extend(f"1. {q}" for q in qs) if qs else L.append("_None generated._")
    L.append("")
    L.append("## 12. Product hypotheses worth testing\n")
    hs = [(o, h) for o in ops[:5] for h in o.hypotheses[:3]]
    for o, h in hs:
        L.append(f"- ({cl_by_id[o.cluster_id].label if o.cluster_id in cl_by_id else o.cluster_id}) {h}")
    if not hs:
        L.append("_None generated._")
    L.append("")

    L.append("## 13. Research limitations\n")
    lims = [
        "Public online discussions over-represent vocal, technical and English-speaking contributors; silent majorities "
        "and people who never post are invisible.",
        "Engagement metrics (votes, stars) were not treated as demand evidence.",
        "Audience classification relies on self-description; 'likely target' labels are inferences.",
        "Inferred severity, recurrence and willingness to pay are model judgments and are labelled as such.",
    ]
    if m["retrieval_status"].get("snippet_only") or m["retrieval_status"].get("restricted"):
        lims.append(f"{m['retrieval_status'].get('snippet_only', 0) + m['retrieval_status'].get('restricted', 0)} "
                    "documents could not be retrieved under platform terms or robots.txt and contribute no quoted evidence.")
    if ctx.unavailable:
        lims.append("Some planned sources were unavailable: " + ", ".join(ctx.unavailable))
    if m["evidence_pending_review"]:
        lims.append(f"{m['evidence_pending_review']} evidence records have not yet been human-reviewed.")
    if run and run["status"] == "stopped_budget":
        lims.append("The run stopped at its budget limit; later stages may be incomplete.")
    for n in ctx.notes[-10:]:
        lims.append(f"Run note: {n}")
    L.extend(f"- {x}" for x in lims)
    L.append("")

    L.append("## 14. Actual API expenditure\n")
    L.append("| Stage | Provider | Kind | Model | Requests | Cached | Input tok | Output tok | USD |\n|---|---|---|---|---|---|---|---|---|")
    for r in usage:
        L.append(f"| {r['stage']} | {r['provider']} | {r['kind']} | {r['model'] or ''} | {r['requests']} | {r['cached']} | "
                 f"{r['input_tokens']} | {r['output_tokens']} | {r['cost_usd']:.4f}{' (est.)' if r['any_estimated'] else ''} |")
    L.append(f"\n**Total: ${total_cost:.4f}** of ${cfg.budget.total_usd:.2f} budget."
             + (" Some costs are estimates (search requests are priced at conservative list rates; unknown models "
                "use conservative fallback prices)." if uncertain else "") + "\n")
    L.append("\n---\nDetailed opportunity cards: `opportunity_cards.md`. Exports: `evidence.csv/json`, "
             "`clusters.csv/json`, `opportunities.csv/json`, `review_queue.csv`, `usage.csv`.\n")
    return "\n".join(L)
