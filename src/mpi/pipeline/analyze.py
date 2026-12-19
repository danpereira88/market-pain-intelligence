"""Stages C (audience qualification) and D (evidence extraction)."""
from __future__ import annotations

import numpy as np

from ..budget import BudgetExceeded, PaidCallNotApproved
from ..llm import LLMError
from ..models import (
    AudienceLabel,
    ContributorClassification,
    Document,
    EvidenceRecord,
    Interpretation,
    ObservedFacts,
    QuoteStatus,
    RetrievalStatus,
    ReviewStatus,
    Stance,
    stable_id,
)
from ..prompts import ExtractionResult, QualificationResult, extraction_prompt, qualification_prompt
from ..safety import verify_quote
from .context import Context

QUALIFIED = {AudienceLabel.CONFIRMED_TARGET, AudienceLabel.LIKELY_TARGET}


def thesis_text(ctx: Context) -> str:
    c = ctx.cfg
    return " ".join([c.research_question, c.thesis, c.audience.description, " ".join(c.audience.include),
                     " ".join(c.seed_topics)])


def eligible_docs(ctx: Context, purposes: set[str]) -> list[Document]:
    return [d for d in ctx.store.documents(ctx.run_id)
            if d.status == RetrievalStatus.RETRIEVED and d.duplicate_of is None and d.purpose in purposes]


def prefilter(ctx: Context, docs: list[Document]) -> list[Document]:
    """Cheap relevance filter (embeddings, no LLM) so irrelevant documents never reach paid calls."""
    todo = [d for d in docs if ctx.store.processed(ctx.run_id, d.doc_id, "prefilter") is None]
    if todo:
        tv = ctx.embedder.embed([thesis_text(ctx)])[0]
        dv = ctx.embedder.embed([(d.title + "\n" + d.full_text())[:6000] for d in todo])
        sims = dv @ tv
        for d, s in zip(todo, sims):
            d.relevance = float(s)
            ctx.store.upsert_document(d, ctx.run_id)
            ok = ctx.cfg.local_only or d.purpose != "discovery" or s >= ctx.cfg.limits.min_relevance
            ctx.store.mark_processed(ctx.run_id, d.doc_id, "prefilter", "pass" if ok else "irrelevant", f"{s:.3f}")
    return [d for d in docs if ctx.store.processed(ctx.run_id, d.doc_id, "prefilter") == "pass"]


def qualify(ctx: Context, purposes: set[str]) -> dict:
    stats = {"qualified_docs": 0, "irrelevant_docs": 0, "errors": 0}
    docs = prefilter(ctx, eligible_docs(ctx, purposes))
    for d in docs:
        if ctx.store.processed(ctx.run_id, d.doc_id, "qualification"):
            continue
        system, user = qualification_prompt(ctx.cfg, d, ctx.cfg.limits.max_chars_per_document)
        try:
            res: QualificationResult = ctx.llm.structured(task="qualification", choice=ctx.cfg.models.fast,
                                                          system=system, user=user, schema=QualificationResult,
                                                          context={"doc": d, "cfg": ctx.cfg})
        except (BudgetExceeded, PaidCallNotApproved):
            raise
        except LLMError as e:
            ctx.store.mark_processed(ctx.run_id, d.doc_id, "qualification", "error", str(e)[:300])
            stats["errors"] += 1
            continue
        posts = {p.post_id: p for p in d.posts}
        n_q = 0
        for c in res.contributors:
            p = posts.get(c.post_id)
            if p is None:  # model referenced a post that does not exist -> ignore
                continue
            label = AudienceLabel(c.label)
            q_status = verify_quote(c.evidence_quote, p.text) if c.evidence_quote else None
            uncertain = False
            if label == AudienceLabel.CONFIRMED_TARGET and q_status != QuoteStatus.EXACT:
                # an "explicit" label must be backed by the author's own words; otherwise downgrade
                label, uncertain = AudienceLabel.LIKELY_TARGET, True
            if label == AudienceLabel.LIKELY_TARGET:
                uncertain = True
            if label == AudienceLabel.UNVERIFIED:
                uncertain = True
            cc = ContributorClassification(
                doc_id=d.doc_id, post_id=p.post_id, author=p.author, platform=d.platform, label=label,
                segment=c.segment, evidence_quote=c.evidence_quote, evidence_quote_status=q_status,
                rationale=c.rationale, uncertain=uncertain, promotional=c.promotional,
                promotional_reason=c.promotional_reason)
            ctx.store.save_classification(cc)
            n_q += label in QUALIFIED
        if res.injection_attempt_noticed and "model_noticed_injection" not in d.injection_flags:
            d.injection_flags.append("model_noticed_injection")
            ctx.store.upsert_document(d, ctx.run_id)
        status = "qualified" if (res.thread_relevant and n_q) else "not_qualified"
        ctx.store.mark_processed(ctx.run_id, d.doc_id, "qualification", status)
        stats["qualified_docs" if status == "qualified" else "irrelevant_docs"] += 1
    return stats


def extract(ctx: Context, purposes: set[str]) -> dict:
    stats = {"docs": 0, "records": 0, "rejected_fabricated": 0, "flagged_for_review": 0, "errors": 0}
    for d in eligible_docs(ctx, purposes):
        if ctx.store.processed(ctx.run_id, d.doc_id, "qualification") != "qualified":
            continue
        if ctx.store.processed(ctx.run_id, d.doc_id, "extraction"):
            continue
        cls = {c.post_id: c for c in ctx.store.classifications(d.doc_id)}
        target_ids = {pid for pid, c in cls.items() if c.label in QUALIFIED}
        if not target_ids:
            ctx.store.mark_processed(ctx.run_id, d.doc_id, "extraction", "no_targets")
            continue
        system, user = extraction_prompt(ctx.cfg, d, target_ids, ctx.cfg.limits.max_chars_per_document)
        try:
            res: ExtractionResult = ctx.llm.structured(task="extraction", choice=ctx.cfg.models.extraction,
                                                       system=system, user=user, schema=ExtractionResult,
                                                       context={"doc": d, "post_ids": target_ids, "cfg": ctx.cfg})
        except (BudgetExceeded, PaidCallNotApproved):
            raise
        except LLMError as e:
            ctx.store.mark_processed(ctx.run_id, d.doc_id, "extraction", "error", str(e)[:300])
            stats["errors"] += 1
            continue
        stats["docs"] += 1
        for i, s in enumerate(res.signals):
            rec = build_record(ctx, d, s, cls, i)
            if rec is None:
                stats["rejected_fabricated"] += 1
                continue
            ctx.store.save_evidence(rec)
            stats["records"] += 1
            stats["flagged_for_review"] += rec.review_status == ReviewStatus.PENDING
        buyer_count = 0
        if ctx.cfg.research_mode == "buyer":
            for signal in res.buyer_signals[:12]:
                rec = build_buyer_record(ctx, d, signal, cls)
                if rec is None:
                    stats["rejected_fabricated"] += 1
                    continue
                ctx.store.save_evidence(rec)
                buyer_count += 1
                stats["records"] += 1
                stats["flagged_for_review"] += rec.review_status == ReviewStatus.PENDING
        stats["buyer_records"] = stats.get("buyer_records", 0) + buyer_count
        ctx.store.mark_processed(ctx.run_id, d.doc_id, "extraction", "done",
                                 f"{len(res.signals)} pain signals; {buyer_count} buyer observations")
    return stats


def build_record(ctx: Context, d: Document, s, cls: dict, idx: int):
    post = next((p for p in d.posts if p.post_id == s.post_id), None)
    c = cls.get(s.post_id)
    if post is None or c is None or c.label not in QUALIFIED:
        return None  # signal attributed to a post that isn't a qualified contributor's
    q_status = verify_quote(s.quote, post.text)
    if q_status == QuoteStatus.NOT_FOUND:
        ctx.store.log_review(stable_id("ev", d.doc_id, s.post_id, str(idx)), "auto_rejected",
                             f"quote not found in source: {s.quote[:200]}")
        return None
    reasons = []
    if q_status == QuoteStatus.APPROXIMATE:
        reasons.append("quote only approximately matches source")
    if c.uncertain:
        reasons.append(f"uncertain audience classification ({c.label.value})")
    if c.promotional or s.promotional_indicators:
        reasons.append("promotional indicators: " + ", ".join(
            [c.promotional_reason or "post flagged promotional"] if c.promotional else s.promotional_indicators))
    if d.injection_flags:
        reasons.append("source contains possible prompt injection: " + "; ".join(d.injection_flags[:3]))
    if s.extraction_confidence < 0.5:
        reasons.append(f"low extraction confidence ({s.extraction_confidence:.2f})")
    # stated fields must be supported by the post text; drop numbers that do not appear in the post
    stated_spending = _supported(s.stated_spending, post.text)
    stated_wtp = _supported(s.stated_willingness_to_pay, post.text)
    stated_time = _supported(s.stated_time_invested, post.text)
    stated_freq = _supported(s.stated_frequency, post.text)
    for name, before, after in (("spending", s.stated_spending, stated_spending), ("time", s.stated_time_invested, stated_time),
                                ("frequency", s.stated_frequency, stated_freq), ("wtp", s.stated_willingness_to_pay, stated_wtp)):
        if before and not after:
            reasons.append(f"stated_{name} not supported by source text; moved to interpretation")
    severity_ind = [x for x in s.severity_indicators if _supported(x, post.text)]
    stated_consequences = [x for x in s.stated_consequences if _supported(x, post.text)]
    if len(stated_consequences) != len(s.stated_consequences):
        reasons.append("stated consequences not supported by exact source span")
    author = post.author
    rec = EvidenceRecord(
        evidence_id=stable_id("ev", ctx.run_id, d.doc_id, s.post_id, s.quote[:200]),
        project=ctx.cfg.name, run_id=ctx.run_id, doc_id=d.doc_id, post_id=s.post_id, platform=d.platform,
        url=post.url or d.url, published_at=post.published_at or d.published_at, retrieved_at=d.retrieved_at,
        author=author, customer_segment=c.segment, audience_label=c.label, audience_evidence=c.evidence_quote,
        stance=Stance(s.stance), job_to_be_done=s.job_to_be_done, problem=s.problem,
        trigger_circumstances=s.trigger_circumstances, current_workaround=s.current_workaround,
        attempted_solutions=s.attempted_solutions, why_solutions_failed=s.why_solutions_failed,
        consequences=s.consequences, severity_indicators=severity_ind,
        observed=ObservedFacts(stated_frequency=stated_freq, stated_time_invested=stated_time,
                               stated_spending=stated_spending, stated_willingness_to_pay=stated_wtp,
                               stated_consequences=stated_consequences,
                               products_mentioned=[x for x in s.products_mentioned if _supported(x, post.text)]),
        interpretation=Interpretation(
            inferred_severity=s.inferred_severity if s.inferred_severity in (1, 2, 3, 4, 5) else None,
            severity_rationale=s.severity_rationale, inferred_recurring=s.inferred_recurring,
            inferred_willingness_to_pay=s.inferred_willingness_to_pay,
            notes="; ".join(x for x in [s.interpretation_notes,
                                        f"unsupported stated spending claim: {s.stated_spending}" if s.stated_spending and not stated_spending else None] if x) or None),
        quote=s.quote, quote_status=q_status, promotional_indicators=s.promotional_indicators,
        extraction_confidence=max(0.0, min(1.0, s.extraction_confidence)), purpose=d.purpose, round=d.round,
        contributor_key=contributor_key(d.platform, author, d.doc_id),
        review_status=ReviewStatus.PENDING if reasons else ReviewStatus.NOT_NEEDED, review_reasons=reasons,
    )
    return rec


def build_buyer_record(ctx: Context, d: Document, s, cls: dict) -> EvidenceRecord | None:
    """One direct source span per observation; classifications are analytic tags."""
    post = next((p for p in d.posts if p.post_id == s.post_id), None)
    c = cls.get(s.post_id)
    if post is None or c is None or c.label not in QUALIFIED:
        return None
    if len(s.quote.strip()) < 8 or s.quote not in post.text:
        ctx.store.log_review(stable_id("ev", d.doc_id, s.post_id, s.category, s.quote),
                             "auto_rejected", "buyer quote is not a contiguous literal source span")
        return None
    reasons = []
    if c.uncertain or c.label != AudienceLabel.CONFIRMED_TARGET:
        reasons.append("uncertain audience membership")
    if c.promotional:
        reasons.append("promotional source")
    if d.injection_flags:
        reasons.append("source contains possible prompt injection")
    return EvidenceRecord(
        evidence_id=stable_id("ev", ctx.run_id, d.doc_id, s.post_id, "buyer", s.category, s.quote),
        project=ctx.cfg.name, run_id=ctx.run_id, doc_id=d.doc_id, post_id=s.post_id, platform=d.platform,
        url=post.url or d.url, published_at=post.published_at or d.published_at, retrieved_at=d.retrieved_at,
        author=post.author, customer_segment=c.segment, audience_label=c.label, audience_evidence=c.evidence_quote,
        stance=Stance.NEUTRAL, problem=s.quote, quote=s.quote, quote_status=QuoteStatus.EXACT,
        buyer_category=s.category, buyer_stage=s.stage, buyer_role=s.role,
        buyer_theme=s.theme.strip()[:120] if s.theme and s.theme.strip() else None,
        purpose=d.purpose, round=d.round, contributor_key=contributor_key(d.platform, post.author, d.doc_id),
        review_status=ReviewStatus.PENDING if reasons else ReviewStatus.NOT_NEEDED, review_reasons=reasons,
    )


def _supported(value, text: str):
    """Literal span, not merely matching numbers or a subset of keywords."""
    if not value or not value.strip():
        return None
    return value if value.casefold() in text.casefold() else None


def contributor_key(platform: str, author, doc_id: str) -> str:
    if not author or author.lower() in ("[deleted]", "deleted", "anonymous", "unknown"):
        return f"{platform}:unknown:{doc_id}"
    return f"{platform}:{author.strip().lower()}"
