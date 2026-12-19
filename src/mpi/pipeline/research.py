"""Stages G (adaptive research), H (counter-evidence) and I (competitive gap analysis)."""
from __future__ import annotations

import json

from ..budget import BudgetExceeded, PaidCallNotApproved
from ..llm import LLMError
from ..models import (
    AudienceLabel,
    CompetitiveAnalysis,
    EvidenceRecord,
    ProductMention,
    QuoteStatus,
    RetrievalStatus,
    ReviewStatus,
    Stance,
    stable_id,
)
from ..prompts import (
    CompetitiveResult,
    CounterAssessment,
    CounterPlan,
    FollowUpPlan,
    competitive_prompt,
    counter_assess_prompt,
    counter_plan_prompt,
    followup_prompt,
)
from ..safety import verify_quote
from . import analyze, cluster as clustering, collect, dedup
from .context import Context


def cluster_brief(c) -> dict:
    return {"cluster_id": c.cluster_id, "label": c.label, "problem": c.problem_description,
            "underlying_need": c.underlying_need, "independent_contributors": c.independent_contributors,
            "platforms": c.platforms, "sample_quotes": [q["quote"][:240] for q in c.representative_quotes[:4]],
            "workarounds": c.common_workarounds[:4], "has_spending_evidence": bool(c.spending_evidence_ids)}


def remaining_doc_capacity(ctx: Context) -> int:
    return max(0, ctx.cfg.limits.max_documents - len(ctx.store.documents(ctx.run_id)))


# ---------------------------------------------------------------- G. adaptive research


def adaptive_round(ctx: Context, round_: int, state: dict) -> dict:
    """One bounded round: follow-up queries for promising clusters, then collect/qualify/extract,
    then measure marginal discovery per direction. Returns round log."""
    lim = ctx.cfg.limits
    clusters = ctx.store.clusters(ctx.run_id)
    stopped: dict = state.setdefault("stopped", {})
    directions = [c for c in clusters if c.label not in stopped][: lim.max_clusters_to_expand]
    prev_queries = [q["text"] for q in ctx.store.queries(ctx.run_id)]
    log = {"round": round_, "directions": []}
    if not directions:
        log["stop_reason"] = "no open research directions"
        return log
    before_people = _people_by_label(ctx, clusters)
    for c in directions:
        try:
            system, user = followup_prompt(ctx.cfg, cluster_brief(c), prev_queries, lim.max_followup_queries_per_cluster)
            plan = ctx.llm.structured(task="adaptive.queries", choice=ctx.cfg.models.fast, system=system, user=user,
                                      schema=FollowUpPlan, context={"cluster": cluster_brief(c), "round": round_})
        except (BudgetExceeded, PaidCallNotApproved):
            raise
        except LLMError as e:
            ctx.note(f"follow-up planning failed for '{c.label}': {e}")
            continue
        n = 0
        for q in plan.queries[: lim.max_followup_queries_per_cluster]:
            n += collect.route_query(ctx, q.query, "adaptive", round_, q.platform_hint, cluster_id=c.cluster_id,
                                     rationale=f"{q.purpose} for '{c.label}'")
        log["directions"].append({"cluster_id": c.cluster_id, "label": c.label, "queries": n,
                                  "missing_evidence": plan.missing_evidence})
    collect.execute_queries(ctx, "adaptive", round_, max_new_docs=remaining_doc_capacity(ctx))
    collect.retrieve_pending(ctx)
    analyze.qualify(ctx, {"adaptive"})
    analyze.extract(ctx, {"adaptive"})
    dedup.deduplicate(ctx)
    # attribute new evidence to directions by nearest existing cluster, before re-clustering
    new_recs = [e for e in ctx.store.evidence(ctx.run_id) if e.round == round_ and e.usable()
                and e.stance == Stance.SUPPORTS]
    gained = _attribute(ctx, clusters, new_recs, before_people)
    for d in log["directions"]:
        g = gained.get(d["cluster_id"], 0)
        rate = g / d["queries"] if d["queries"] else 0.0
        d["new_independent_contributors"] = g
        d["marginal_discovery_rate"] = round(rate, 3)
        if rate < lim.min_marginal_discovery_rate:
            stopped[d["label"]] = f"marginal discovery rate {rate:.2f} < {lim.min_marginal_discovery_rate} in round {round_}"
            d["stopped"] = stopped[d["label"]]
    clustering.build_clusters(ctx)
    return log


def _people_by_label(ctx, clusters) -> dict:
    out = {}
    for c in clusters:
        recs = [ctx.store.get_evidence(i) for i in c.evidence_ids]
        out[c.cluster_id] = {dedup.person_key(e.contributor_key or "") for e in recs if e}
    return out


def _attribute(ctx: Context, clusters, new_recs, before_people) -> dict:
    if not clusters or not new_recs:
        return {}
    cv = ctx.embedder.embed([c.problem_description or c.label for c in clusters])
    ev = ctx.embedder.embed([dedup.evidence_text(e) for e in new_recs])
    sims = ev @ cv.T
    gained: dict[str, set] = {}
    thr = ctx.cfg.limits.cluster_similarity_threshold * 0.6
    for k, e in enumerate(new_recs):
        j = int(sims[k].argmax())
        if sims[k, j] < thr:
            continue
        cid = clusters[j].cluster_id
        pk = dedup.person_key(e.contributor_key or "")
        if pk not in before_people.get(cid, set()):
            gained.setdefault(cid, set()).add(pk)
    return {k: len(v) for k, v in gained.items()}


# ---------------------------------------------------------------- H. counter-evidence


def counter_evidence(ctx: Context) -> dict:
    lim = ctx.cfg.limits
    clusters = ctx.store.clusters(ctx.run_id)[: lim.max_clusters_to_expand]
    stats = {"queries": 0, "docs_assessed": 0, "contradicting_records": 0, "supporting_records": 0}
    for c in clusters:
        try:
            system, user = counter_plan_prompt(ctx.cfg, cluster_brief(c), lim.max_counter_queries_per_cluster)
            plan = ctx.llm.structured(task="counter.queries", choice=ctx.cfg.models.fast, system=system, user=user,
                                      schema=CounterPlan, context={"cluster": cluster_brief(c)})
        except (BudgetExceeded, PaidCallNotApproved):
            raise
        except LLMError as e:
            ctx.note(f"counter-evidence planning failed for '{c.label}': {e}")
            continue
        for q in plan.queries[: lim.max_counter_queries_per_cluster]:
            stats["queries"] += collect.route_query(ctx, q.query, "counter", 0, "any", cluster_id=c.cluster_id,
                                                    rationale=f"disprove '{c.label}': {q.angle}")
    collect.execute_queries(ctx, "counter", 0, max_new_docs=max(remaining_doc_capacity(ctx), 0) + 40)
    collect.retrieve_pending(ctx)
    analyze.qualify(ctx, {"counter"})
    by_cluster = {c.cluster_id: c for c in clusters}
    cluster_of_query = {q["text"]: q["cluster_id"] for q in ctx.store.queries(ctx.run_id, purpose="counter")}
    # include documents first found earlier in the run that the counter queries surfaced again
    candidates = [d for d in analyze.eligible_docs(ctx, {"discovery", "adaptive", "counter"})
                  if any(q in cluster_of_query for q in d.discovered_by_queries)
                  and ctx.store.processed(ctx.run_id, d.doc_id, "qualification")]
    for d in candidates:
        if ctx.store.processed(ctx.run_id, d.doc_id, "counter_assessment"):
            continue
        targets = {cluster_of_query.get(q) for q in d.discovered_by_queries} & set(by_cluster)
        for cid in targets:
            c = by_cluster[cid]
            system, user = counter_assess_prompt(ctx.cfg, cluster_brief(c), d, lim.max_chars_per_document)
            try:
                res = ctx.llm.structured(task="counter.assess", choice=ctx.cfg.models.extraction, system=system,
                                         user=user, schema=CounterAssessment,
                                         context={"cluster": cluster_brief(c), "doc": d})
            except (BudgetExceeded, PaidCallNotApproved):
                raise
            except LLMError as e:
                ctx.note(f"counter assessment failed: {e}")
                continue
            cls = {x.post_id: x for x in ctx.store.classifications(d.doc_id)}
            for j in res.judgments:
                if j.stance == "neutral":
                    continue
                rec = _counter_record(ctx, d, c, j, cls)
                if rec is None:
                    continue
                ctx.store.save_evidence(rec)
                stats["contradicting_records" if rec.stance == Stance.CONTRADICTS else "supporting_records"] += 1
        stats["docs_assessed"] += 1
        ctx.store.mark_processed(ctx.run_id, d.doc_id, "counter_assessment", "done")
    dedup.deduplicate(ctx)
    # attach contradicting records to their clusters (without re-clustering supporting evidence)
    clusters = ctx.store.clusters(ctx.run_id)
    all_ev = ctx.store.evidence(ctx.run_id)
    for c in clusters:
        ids = {e.evidence_id for e in all_ev if e.stance == Stance.CONTRADICTS
               and e.cluster_id == c.cluster_id and e.usable()}
        c.contradicting_evidence_ids = sorted(set(c.contradicting_evidence_ids) | ids)
        # supporting evidence found while trying to disprove the cluster also counts for it
        extra = [e for e in all_ev if e.stance == Stance.SUPPORTS and e.purpose == "counter"
                 and e.cluster_id == c.cluster_id and e.usable() and e.evidence_id not in c.evidence_ids]
        if extra:
            c.evidence_ids += [e.evidence_id for e in extra]
            members = [e for e in all_ev if e.evidence_id in set(c.evidence_ids)]
            c.evidence_count = len(members)
            c.independent_contributors = len({dedup.person_key(e.contributor_key or "") for e in members})
            plats: dict = {}
            for e in members:
                plats[e.platform] = plats.get(e.platform, 0) + 1
            c.platforms = plats
        ctx.store.save_cluster(c)
    return stats


def _counter_record(ctx, d, c, j, cls) -> EvidenceRecord | None:
    post = next((p for p in d.posts if p.post_id == j.post_id), None)
    if post is None:
        return None
    qs = verify_quote(j.quote, post.text)
    if qs == QuoteStatus.NOT_FOUND:
        ctx.store.log_review(stable_id("ev", d.doc_id, j.post_id, "counter"), "auto_rejected",
                             f"counter quote not found: {j.quote[:200]}")
        return None
    cl = cls.get(j.post_id)
    label = cl.label if cl else AudienceLabel.UNVERIFIED
    if label == AudienceLabel.NOT_TARGET:
        return None
    reasons = []
    if qs == QuoteStatus.APPROXIMATE:
        reasons.append("quote only approximately matches source")
    if label != AudienceLabel.CONFIRMED_TARGET or (cl and cl.uncertain):
        reasons.append("contributor audience unverified or uncertain")
    if d.injection_flags:
        reasons.append("source contains possible prompt injection")
    if cl and cl.promotional:
        reasons.append("promotional indicators: " + (cl.promotional_reason or "flagged promotional"))
    return EvidenceRecord(
        evidence_id=stable_id("ev", ctx.run_id, d.doc_id, j.post_id, "counter", c.cluster_id),
        project=ctx.cfg.name, run_id=ctx.run_id, doc_id=d.doc_id, post_id=j.post_id, platform=d.platform,
        url=post.url or d.url, published_at=post.published_at or d.published_at, retrieved_at=d.retrieved_at,
        author=post.author, customer_segment=cl.segment if cl else None, audience_label=label,
        audience_evidence=cl.evidence_quote if cl else None, stance=Stance(j.stance),
        problem=(f"[{j.angle}] " if j.angle else "") + j.explanation, quote=j.quote, quote_status=qs,
        extraction_confidence=max(0.0, min(1.0, j.confidence)), purpose="counter", round=0,
        contributor_key=analyze.contributor_key(d.platform, post.author, d.doc_id), cluster_id=c.cluster_id,
        review_status=ReviewStatus.PENDING if reasons else ReviewStatus.NOT_NEEDED, review_reasons=reasons,
    )


# ---------------------------------------------------------------- I. competitive gap analysis


def competitive_analysis(ctx: Context) -> dict:
    lim = ctx.cfg.limits
    clusters = ctx.store.clusters(ctx.run_id)[: lim.max_clusters_to_expand]
    stats = {"clusters": 0, "queries": 0}
    for c in clusters:
        recs = [e for e in (ctx.store.get_evidence(i) for i in c.evidence_ids + c.contradicting_evidence_ids) if e and e.usable()]
        products = sorted({p for e in recs for p in e.observed.products_mentioned})
        queries = [f"{c.label} tool", f"{c.label} open source", f"{c.label} alternative"]
        queries += [f"{p} pricing" for p in products[:3]] + [f"{p} review complaints" for p in products[:2]]
        for q in queries[: lim.max_competitive_queries_per_cluster + min(5, len(products))]:
            hint = "github" if "open source" in q else "any"
            stats["queries"] += collect.route_query(ctx, q, "competitive", 0, hint, cluster_id=c.cluster_id,
                                                    rationale=f"competitive scan for '{c.label}'")
    collect.execute_queries(ctx, "competitive", 0, max_new_docs=max(remaining_doc_capacity(ctx), 0) + 30)
    collect.retrieve_pending(ctx)
    query_cluster = {q["text"]: q["cluster_id"] for q in ctx.store.queries(ctx.run_id, purpose="competitive")}
    comp_docs = [d for d in ctx.store.documents(ctx.run_id) if d.purpose == "competitive"]
    for c in clusters:
        mine = [d for d in comp_docs if any(query_cluster.get(q) == c.cluster_id for q in d.discovered_by_queries)]
        sources = []
        for d in mine[:12]:
            if d.status == RetrievalStatus.RETRIEVED:
                sources.append({"url": d.url, "platform": d.platform, "title": d.title,
                                "text": d.full_text()[:2500], "retrieval": "full"})
            elif d.snippet:
                sources.append({"url": d.url, "platform": d.platform, "title": d.title, "text": d.snippet,
                                "retrieval": "search snippet only"})
        recs = [e for e in (ctx.store.get_evidence(i) for i in c.evidence_ids + c.contradicting_evidence_ids) if e and e.usable()]
        ev = [{"id": e.evidence_id, "products": e.observed.products_mentioned, "problem": e.problem,
               "why_failed": e.why_solutions_failed, "attempted": e.attempted_solutions, "quote": e.quote[:240]}
              for e in recs if e.observed.products_mentioned or e.attempted_solutions][:40]
        try:
            system, user = competitive_prompt(ctx.cfg, cluster_brief(c), ev, sources)
            res = ctx.llm.structured(task="competitive.analyze", choice=ctx.cfg.models.synthesis, system=system,
                                     user=user, schema=CompetitiveResult,
                                     context={"cluster": cluster_brief(c), "evidence": ev, "sources": sources})
        except (BudgetExceeded, PaidCallNotApproved):
            raise
        except LLMError as e:
            ctx.note(f"competitive analysis failed for '{c.label}': {e}")
            continue
        src_text = {s["url"]: s["text"] for s in sources if s["retrieval"] == "full"}
        valid_ids = {e.evidence_id for e in recs}
        prods = []
        for p in res.products:
            pricing = p.pricing
            if pricing and not (p.pricing_quote and p.pricing_source_url in src_text and
                                verify_quote(p.pricing_quote, src_text[p.pricing_source_url]) == QuoteStatus.EXACT):
                pricing = None  # unverifiable pricing is dropped rather than reported
            prods.append(ProductMention(name=p.name, kind=p.kind, pricing=pricing,
                                        pricing_source_url=p.pricing_source_url if pricing else None,
                                        complaints=p.complaints, source_urls=[u for u in p.source_urls if u in src_text]))
        c.competitive = CompetitiveAnalysis(
            products=prods, missing_capabilities=res.missing_capabilities, adoption_barriers=res.adoption_barriers,
            switching_costs=res.switching_costs,
            dissatisfaction_evidence_ids=[i for i in res.dissatisfaction_evidence_ids if i in valid_ids],
            gap_assessment=res.gap_assessment, gap_score=max(0.0, min(1.0, res.gap_score)))
        ctx.store.save_cluster(c)
        stats["clusters"] += 1
    return stats
