"""Stage J: commercial opportunity assessment.

Scores are configurable weighted sums over components in [0, 1]. A component with no evidence is
``None``: it is excluded from the weighted average (weights renormalised) and lowers confidence,
instead of counting as zero. Each component is labelled ``observed`` (computed from what contributors
explicitly said) or ``judgment`` (model interpretation)."""
from __future__ import annotations

import math

from ..budget import BudgetExceeded, PaidCallNotApproved
from ..llm import LLMError
from ..models import Cluster, EvidenceRecord, Opportunity, ScoreComponent, Stance
from ..prompts import OpportunityCard, card_prompt
from .context import Context
from .dedup import person_key


def _members(ctx: Context, ids: list[str]) -> list[EvidenceRecord]:
    return [e for e in (ctx.store.get_evidence(i) for i in ids) if e and e.usable()]


def score_cluster(ctx: Context, c: Cluster, max_people: int) -> tuple[list[ScoreComponent], float | None, float]:
    w = ctx.cfg.scoring
    recs = _members(ctx, c.evidence_ids)
    contra = _members(ctx, c.contradicting_evidence_ids)
    n = len(recs) or 1
    people = {person_key(e.contributor_key or "") for e in recs}

    def share(pred) -> float:
        return len({person_key(e.contributor_key or "") for e in recs if pred(e)}) / (len(people) or 1)

    comps: list[ScoreComponent] = []
    # independent frequency: log-scaled against the largest cluster in this run
    freq = math.log1p(len(people)) / math.log1p(max_people) if max_people else None
    comps.append(ScoreComponent(name="independent_frequency", weight=w.independent_frequency, value=freq,
                                basis="observed", detail=f"{len(people)} independent contributors (max in run {max_people})"))
    # severity: explicit severity cues (observed) blended with inferred severity (judgment)
    explicit = share(lambda e: bool(e.severity_indicators or e.observed.stated_consequences))
    inferred = [e.interpretation.inferred_severity for e in recs if e.interpretation.inferred_severity]
    if explicit == 0 and not inferred:
        sev, basis, det = None, "observed", "no severity evidence"
    else:
        inf = (sum(inferred) / len(inferred) - 1) / 4 if inferred else None
        sev = explicit if inf is None else 0.5 * explicit + 0.5 * inf
        basis = "observed+judgment" if inferred else "observed"
        det = f"{explicit:.0%} of contributors gave explicit severity cues" + (
            f"; mean inferred severity {sum(inferred)/len(inferred):.1f}/5 (judgment)" if inferred else "")
    comps.append(ScoreComponent(name="severity", weight=w.severity, value=sev, basis=basis, detail=det))
    # spending: explicit spend / WTP statements only; "won't pay" counter-evidence subtracts
    spend_share = share(lambda e: bool(e.observed.stated_spending or e.observed.stated_willingness_to_pay))
    wont_pay = [e for e in contra if e.problem.startswith("[wont_pay]")]
    if spend_share == 0 and not wont_pay:
        sp, det = None, "no explicit spending or willingness-to-pay statements (missing, not negative)"
    else:
        sp = max(0.0, min(1.0, spend_share * 2) - 0.15 * len(wont_pay))
        det = f"{spend_share:.0%} of contributors stated spending/WTP; {len(wont_pay)} won't-pay counter-signals"
    comps.append(ScoreComponent(name="spending", weight=w.spending, value=sp, basis="observed", detail=det))
    # recurring
    stated_rec = share(lambda e: bool(e.observed.stated_frequency))
    inferred_rec = [e.interpretation.inferred_recurring for e in recs if e.interpretation.inferred_recurring is not None]
    if stated_rec == 0 and not inferred_rec:
        rec_v, basis, det = None, "observed", "no frequency evidence"
    elif stated_rec > 0:
        rec_v, basis, det = min(1.0, stated_rec * 1.5), "observed", f"{stated_rec:.0%} stated a frequency"
    else:
        rec_v = sum(inferred_rec) / len(inferred_rec)
        basis, det = "judgment", f"inferred recurring in {rec_v:.0%} of records (no explicit frequency)"
    comps.append(ScoreComponent(name="recurring", weight=w.recurring, value=rec_v, basis=basis, detail=det))
    # workaround effort
    effort = share(lambda e: bool(e.observed.stated_time_invested or len(e.attempted_solutions) >= 2
                                  or e.current_workaround))
    comps.append(ScoreComponent(name="workaround_effort", weight=w.workaround_effort,
                                value=effort if effort > 0 else None, basis="observed",
                                detail=f"{effort:.0%} of contributors describe workarounds, multiple attempts or time spent"))
    gap = c.competitive.gap_score if c.competitive else None
    comps.append(ScoreComponent(name="competitive_gap", weight=w.competitive_gap, value=gap, basis="judgment",
                                detail=(c.competitive.gap_assessment or "")[:300] if c.competitive else "not analysed"))

    known = [x for x in comps if x.value is not None]
    wsum = sum(x.weight for x in known)
    score = sum(x.weight * x.value for x in known) / wsum if wsum else None
    contra_people = {person_key(e.contributor_key or "") for e in contra}
    if score is not None and contra_people:
        # analyst adjustment, disclosed in the report
        score *= 1 - 0.3 * min(1.0, len(contra_people) / max(1, len(people)))
    # confidence: evidence coverage x contributor depth x source diversity
    coverage = wsum
    depth = min(1.0, len(people) / 10)
    diversity = min(1.0, len(c.platforms) / 3)
    concentration = max(c.platforms.values()) / max(1, sum(c.platforms.values())) if c.platforms else 1
    confidence = round(coverage * (0.4 + 0.6 * depth) * (0.6 + 0.4 * diversity) * (1 - 0.3 * max(0, concentration - 0.7)), 3)
    return comps, (round(score, 3) if score is not None else None), confidence


def assess(ctx: Context) -> dict:
    clusters = ctx.store.clusters(ctx.run_id)
    if not clusters:
        return {"opportunities": 0}
    max_people = max(c.independent_contributors for c in clusters)
    ops: list[Opportunity] = []
    for c in clusters:
        comps, score, conf = score_cluster(ctx, c, max_people)
        recs = _members(ctx, c.evidence_ids)
        contra = _members(ctx, c.contradicting_evidence_ids)
        strongest = sorted(recs, key=lambda e: (
            -(bool(e.observed.stated_spending) + bool(e.severity_indicators) + bool(e.observed.stated_time_invested)),
            e.quote_status.value != "exact", -e.extraction_confidence))
        op = Opportunity(cluster_id=c.cluster_id, score=score, confidence=conf, components=comps,
                         strongest_support_ids=[e.evidence_id for e in strongest[:3]],
                         strongest_contradiction_ids=[e.evidence_id for e in
                                                      sorted(contra, key=lambda e: -e.extraction_confidence)[:3]])
        payload = {
            "cluster": {"label": c.label, "problem": c.problem_description, "need": c.underlying_need,
                        "segments": c.segments, "independent_contributors": c.independent_contributors,
                        "platforms": c.platforms, "confidence": c.confidence},
            "score_components": [x.model_dump() for x in comps],
            "supporting_evidence": [{"id": e.evidence_id, "segment": e.customer_segment, "job": e.job_to_be_done,
                                     "problem": e.problem, "workaround": e.current_workaround,
                                     "why_failed": e.why_solutions_failed, "stated_spending": e.observed.stated_spending,
                                     "quote": e.quote[:300]} for e in strongest[:15]],
            "contradicting_evidence": [{"id": e.evidence_id, "explanation": e.problem, "quote": e.quote[:300]}
                                       for e in contra[:8]],
            "competitive": c.competitive.model_dump() if c.competitive else None,
        }
        try:
            system, user = card_prompt(ctx.cfg, payload)
            card = ctx.llm.structured(task="assessment.card", choice=ctx.cfg.models.synthesis, system=system,
                                      user=user, schema=OpportunityCard, context=payload)
            for k, v in card.model_dump().items():
                setattr(op, k, v)
        except (BudgetExceeded, PaidCallNotApproved):
            ops.append(op)
            _save(ctx, ops)
            raise
        except LLMError as e:
            ctx.note(f"opportunity card failed for '{c.label}': {e}")
            op.problem_statement = c.problem_description
        ops.append(op)
    _save(ctx, ops)
    return {"opportunities": len(ops)}


def _save(ctx: Context, ops: list[Opportunity]) -> None:
    ranked = sorted(ops, key=lambda o: (-(o.score or 0), -o.confidence))
    for i, o in enumerate(ranked, 1):
        o.rank = i
        ctx.store.save_opportunity(ctx.run_id, o)


def score_only(ctx: Context) -> None:
    """Recompute scores (e.g. after changing weights or reviewing evidence) without new LLM calls."""
    clusters = {c.cluster_id: c for c in ctx.store.clusters(ctx.run_id)}
    ops = ctx.store.opportunities(ctx.run_id)
    if not clusters or not ops:
        return
    max_people = max(c.independent_contributors for c in clusters.values())
    for o in ops:
        c = clusters.get(o.cluster_id)
        if c:
            o.components, o.score, o.confidence = score_cluster(ctx, c, max_people)
    _save(ctx, ops)
