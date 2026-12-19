"""Stage E: exact + semantic deduplication, repeated-contributor collapse, copied content and campaigns."""
from __future__ import annotations

import re
from collections import defaultdict

import numpy as np

from ..models import EvidenceRecord, ReviewStatus, Stance
from ..safety import normalize
from .context import Context


def shingles(text: str, k: int = 5) -> set[str]:
    w = re.findall(r"[a-z0-9']+", normalize(text))
    return {" ".join(w[i:i + k]) for i in range(max(1, len(w) - k + 1))}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def person_key(contributor_key: str) -> str:
    """Conservative cross-platform identity: the same distinctive handle on two platforms is
    counted as one person (handles shorter than 5 characters are too ambiguous to merge)."""
    parts = contributor_key.split(":")
    if len(parts) >= 2 and parts[1] != "unknown" and len(parts[1]) >= 5:
        return "handle:" + parts[1]
    return contributor_key


def evidence_text(e: EvidenceRecord) -> str:
    return " ".join(x for x in [e.problem, e.job_to_be_done, e.trigger_circumstances, e.why_solutions_failed] if x)


def deduplicate(ctx: Context, semantic_same_author: float = 0.80, copied_threshold: float = 0.7) -> dict:
    recs = [e for e in ctx.store.evidence(ctx.run_id)]
    # reset previous dedup decisions so the stage is idempotent / re-runnable after review
    for e in recs:
        e.duplicate_of, e.dedup_reason = None, None
    # Prefer verified records so provisional copies cannot suppress genuine evidence.
    live = sorted([e for e in recs if e.review_status != ReviewStatus.REJECTED],
                  key=lambda e: not e.usable())
    stats = {"exact": 0, "same_contributor": 0, "copied_content": 0, "campaign_flags": 0, "cross_posted_docs": 0}

    # cross-posted / copied documents are already marked at retrieval (content hash)
    stats["cross_posted_docs"] = sum(1 for d in ctx.store.documents(ctx.run_id) if d.duplicate_of)

    # 1. exact: same normalized quote
    seen: dict[str, EvidenceRecord] = {}
    for e in live:
        # counter-evidence is judged per cluster, so the same quote may legitimately contradict two clusters
        k = (normalize(e.quote), e.stance.value, e.buyer_category, e.cluster_id if e.purpose == "counter" else None)
        if k in seen:
            e.duplicate_of, e.dedup_reason = seen[k].evidence_id, "exact quote duplicate"
            stats["exact"] += 1
        else:
            seen[k] = e
    remaining = [e for e in live if e.duplicate_of is None and e.buyer_category is None]

    # 2. semantic duplicates by the same person (repeated complaint) -> one signal
    if remaining:
        vecs = ctx.embedder.embed([evidence_text(e) for e in remaining])
        by_person = defaultdict(list)
        for i, e in enumerate(remaining):
            by_person[person_key(e.contributor_key or "")].append(i)
        for idxs in by_person.values():
            for a_pos, i in enumerate(idxs):
                if remaining[i].duplicate_of:
                    continue
                for j in idxs[a_pos + 1:]:
                    if remaining[j].duplicate_of or remaining[i].stance != remaining[j].stance:
                        continue
                    if float(vecs[i] @ vecs[j]) >= semantic_same_author:
                        remaining[j].duplicate_of = remaining[i].evidence_id
                        remaining[j].dedup_reason = "same contributor repeating the same problem"
                        stats["same_contributor"] += 1

    # 3. copied content across different contributors -> flag (possible campaign / copypasta)
    remaining = [e for e in live if e.duplicate_of is None]
    sh = [shingles(e.quote) for e in remaining]
    for i in range(len(remaining)):
        for j in range(i + 1, len(remaining)):
            if remaining[i].buyer_category != remaining[j].buyer_category or remaining[i].stance != remaining[j].stance:
                continue
            if person_key(remaining[i].contributor_key or "") == person_key(remaining[j].contributor_key or ""):
                continue
            if jaccard(sh[i], sh[j]) >= copied_threshold:
                for e in (remaining[i], remaining[j]):
                    _flag(e, "near-identical text posted by different accounts (copied content / possible campaign)")
                remaining[j].duplicate_of = remaining[i].evidence_id
                remaining[j].dedup_reason = "copied content from another account"
                stats["copied_content"] += 1

    # 4. promotional campaigns: same product pushed by >=2 accounts with promotional indicators
    promo_by_product = defaultdict(set)
    for e in live:
        if e.promotional_indicators:
            for p in e.observed.products_mentioned:
                promo_by_product[p.lower()].add(person_key(e.contributor_key or ""))
    campaign_products = {p for p, people in promo_by_product.items() if len(people) >= 2}
    for e in live:
        if any(p.lower() in campaign_products for p in e.observed.products_mentioned) and e.promotional_indicators:
            _flag(e, "part of a possible promotional campaign for " + ", ".join(
                p for p in e.observed.products_mentioned if p.lower() in campaign_products))
            stats["campaign_flags"] += 1

    # 5. documents whose identical text was also posted by a different account (detected at retrieval)
    copied_docs = {d.duplicate_of: d for d in ctx.store.documents(ctx.run_id)
                   if d.duplicate_of and d.failure_reason and "different account" in d.failure_reason}
    for e in live:
        if e.doc_id in copied_docs:
            _flag(e, copied_docs[e.doc_id].failure_reason)
            stats["campaign_flags"] += 1

    for e in recs:
        ctx.store.save_evidence(e)
    usable = [e for e in recs if e.usable()]
    stats["usable_records"] = len(usable)
    stats["independent_contributors"] = len({person_key(e.contributor_key or "") for e in usable
                                             if e.stance == Stance.SUPPORTS})
    return stats


def _flag(e: EvidenceRecord, reason: str) -> None:
    if reason not in e.review_reasons:
        e.review_reasons.append(reason)
    if e.review_status == ReviewStatus.NOT_NEEDED:
        e.review_status = ReviewStatus.PENDING


def independent_signals(records: list[EvidenceRecord]) -> int:
    """Independent pain signals = distinct (person, cluster) pairs among usable supporting records;
    unclustered records count once per person+problem record."""
    keys = set()
    for e in records:
        if not e.usable() or e.stance != Stance.SUPPORTS:
            continue
        keys.add((person_key(e.contributor_key or ""), e.cluster_id or e.evidence_id))
    return len(keys)
