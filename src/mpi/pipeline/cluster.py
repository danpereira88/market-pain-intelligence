"""Stage F: emergent clustering (no predefined categories).

1. Embed each usable supporting record by its problem/need text.
2. Average-linkage agglomerative clustering with a cosine threshold.
3. LLM labels each cluster by its underlying need and flags incoherent groups.
4. LLM merge review joins clusters describing the same need in different words.
5. Small clusters are dropped unless they carry unusually strong severity or spending signals
   (minority preservation)."""
from __future__ import annotations

from collections import Counter

import numpy as np

from ..budget import BudgetExceeded, PaidCallNotApproved
from ..llm import LLMError
from ..models import Cluster, EvidenceRecord, Stance, stable_id
from ..prompts import (ClusterLabel, ClusterRefinement, MergeReview, cluster_label_prompt, cluster_refine_prompt,
                       merge_review_prompt)
from .context import Context
from .dedup import evidence_text, person_key


def agglomerative(vecs: np.ndarray, threshold: float) -> list[list[int]]:
    n = len(vecs)
    if n == 0:
        return []
    sim = vecs @ vecs.T
    clusters = {i: [i] for i in range(n)}
    # average-linkage similarity between active clusters
    S = sim.astype(np.float64).copy()
    np.fill_diagonal(S, -np.inf)
    active = set(range(n))
    while len(active) > 1:
        idx = list(active)
        sub = S[np.ix_(idx, idx)]
        flat = int(np.argmax(sub))
        a_i, b_i = divmod(flat, len(idx))
        best = sub[a_i, b_i]
        if best < threshold:
            break
        a, b = idx[a_i], idx[b_i]
        na, nb = len(clusters[a]), len(clusters[b])
        for k in active:
            if k in (a, b):
                continue
            S[a, k] = S[k, a] = (S[a, k] * na + S[b, k] * nb) / (na + nb)
        clusters[a] += clusters.pop(b)
        active.remove(b)
        S[b, :] = S[:, b] = -np.inf
    return [sorted(v) for v in clusters.values()]


def refine_groups(ctx: Context, recs: list[EvidenceRecord], groups: list[list[int]]) -> tuple[list[list[int]], bool]:
    payload = [{"preliminary_group": gi, "records": [record_digest(recs[i], short=True) for i in g]}
               for gi, g in enumerate(groups)]
    try:
        system, user = cluster_refine_prompt(ctx.cfg, payload)
        res = ctx.llm.structured(task="clustering.refine", choice=ctx.cfg.models.synthesis, system=system, user=user,
                                 schema=ClusterRefinement, context={"groups": payload})
    except (BudgetExceeded, PaidCallNotApproved):
        raise
    except LLMError as e:
        ctx.note(f"cluster refinement failed ({e}); using embedding groups")
        return groups, False
    index = {e.evidence_id: i for i, e in enumerate(recs)}
    used: set[int] = set()
    out = []
    for g in res.groups:
        members = []
        for mid in g.member_ids:
            i = index.get(mid)
            if i is not None and i not in used:  # ignore invented or repeated ids
                used.add(i)
                members.append(i)
        if members:
            out.append(members)
    return out, True


def record_digest(e: EvidenceRecord, short: bool = False) -> dict:
    if short:
        return {"id": e.evidence_id, "problem": e.problem[:240], "job": (e.job_to_be_done or "")[:120],
                "why_failed": (e.why_solutions_failed or "")[:160]}
    return {"id": e.evidence_id, "problem": e.problem, "job": e.job_to_be_done, "trigger": e.trigger_circumstances,
            "workaround": e.current_workaround, "why_failed": e.why_solutions_failed, "quote": e.quote[:300]}


def build_clusters(ctx: Context) -> dict:
    lim = ctx.cfg.limits
    recs = [e for e in ctx.store.evidence(ctx.run_id) if e.usable() and e.stance == Stance.SUPPORTS]
    contra = [e for e in ctx.store.evidence(ctx.run_id) if e.usable() and e.stance == Stance.CONTRADICTS]
    if not recs:
        ctx.store.replace_clusters(ctx.run_id, [])
        return {"clusters": 0, "records": 0}
    vecs = ctx.embedder.embed([evidence_text(e) for e in recs])
    groups = agglomerative(vecs, lim.cluster_similarity_threshold)
    refined = False
    if lim.llm_cluster_refinement and 1 < len(recs) <= lim.max_records_for_refinement:
        groups, refined = refine_groups(ctx, recs, groups)

    # label each group
    labelled: list[tuple[list[int], ClusterLabel | None]] = []
    for g in groups:
        items = [record_digest(recs[i]) for i in g][:40]
        lab = None
        if len({person_key(recs[i].contributor_key or "") for i in g}) >= 1:
            try:
                system, user = cluster_label_prompt(ctx.cfg, items)
                lab = ctx.llm.structured(task="clustering.label", choice=ctx.cfg.models.synthesis, system=system,
                                         user=user, schema=ClusterLabel, context={"items": items})
            except (BudgetExceeded, PaidCallNotApproved):
                raise
            except LLMError as e:
                ctx.note(f"cluster labelling failed: {e}")
        labelled.append((g, lab))

    # merge review across labelled clusters with >=2 contributors (or minority candidates)
    temp = {f"c{i}": (g, lab) for i, (g, lab) in enumerate(labelled)}
    review_input = [{"cluster_id": cid, "label": lab.label if lab else None,
                     "underlying_need": lab.underlying_need if lab else None, "size": len(g)}
                    for cid, (g, lab) in temp.items() if lab is not None]
    merged_into: dict[str, str] = {}
    if len(review_input) > 1 and not refined:
        try:
            system, user = merge_review_prompt(review_input)
            mr = ctx.llm.structured(task="clustering.merge", choice=ctx.cfg.models.synthesis, system=system,
                                    user=user, schema=MergeReview, context={"clusters": review_input})
            for m in mr.merges:
                ids = [c for c in m.cluster_ids if c in temp and c not in merged_into]
                for other in ids[1:]:
                    merged_into[other] = ids[0]
        except (BudgetExceeded, PaidCallNotApproved):
            raise
        except LLMError as e:
            ctx.note(f"merge review failed: {e}")
    final: dict[str, list[int]] = {}
    for cid, (g, _) in temp.items():
        root = cid
        while root in merged_into:
            root = merged_into[root]
        final.setdefault(root, []).extend(g)

    clusters: list[Cluster] = []
    for cid, members in final.items():
        lab = temp[cid][1]
        if merged_into and any(v == cid for v in merged_into.values()) and lab is not None:
            # relabel merged cluster
            try:
                items = [record_digest(recs[i]) for i in members][:40]
                system, user = cluster_label_prompt(ctx.cfg, items)
                lab = ctx.llm.structured(task="clustering.label", choice=ctx.cfg.models.synthesis, system=system,
                                         user=user, schema=ClusterLabel, context={"items": items})
            except (BudgetExceeded, PaidCallNotApproved):
                raise
            except LLMError:
                pass
        mrecs = [recs[i] for i in members]
        people = {person_key(e.contributor_key or "") for e in mrecs}
        strong = [e for e in mrecs if (e.interpretation.inferred_severity or 0) >= lim.minority_severity_threshold
                  or e.observed.stated_spending or e.observed.stated_willingness_to_pay]
        minority = False
        if len(people) < lim.min_cluster_contributors:
            if not strong:
                continue  # too thin; records remain in the database as unclustered evidence
            minority = True
        c = make_cluster(ctx, mrecs, lab, minority)
        clusters.append(c)

    # attach records -> cluster ids
    by_id = {e.evidence_id: e for e in ctx.store.evidence(ctx.run_id)}
    for e in by_id.values():
        if e.stance == Stance.SUPPORTS:
            e.cluster_id = None
    for c in clusters:
        for eid in c.evidence_ids:
            by_id[eid].cluster_id = c.cluster_id
    # assign contradicting evidence to nearest cluster (if reasonably similar)
    if contra and clusters:
        cvecs = ctx.embedder.embed([c.problem_description or c.label for c in clusters])
        evs = ctx.embedder.embed([evidence_text(e) for e in contra])
        sims = evs @ cvecs.T
        for k, e in enumerate(contra):
            if e.cluster_id and any(c.cluster_id == e.cluster_id for c in clusters):
                j = next(i for i, c in enumerate(clusters) if c.cluster_id == e.cluster_id)
            else:
                j = int(np.argmax(sims[k]))
                if sims[k, j] < lim.cluster_similarity_threshold * 0.6:
                    continue
            clusters[j].contradicting_evidence_ids.append(e.evidence_id)
            by_id[e.evidence_id].cluster_id = clusters[j].cluster_id
    for e in by_id.values():
        ctx.store.save_evidence(e)
    clusters.sort(key=lambda c: (-c.independent_contributors, -c.evidence_count))
    ctx.store.replace_clusters(ctx.run_id, clusters)
    return {"clusters": len(clusters), "records": len(recs),
            "unclustered_records": len(recs) - sum(c.evidence_count for c in clusters)}


def make_cluster(ctx: Context, mrecs: list[EvidenceRecord], lab, minority: bool) -> Cluster:
    people = {person_key(e.contributor_key or "") for e in mrecs}
    platforms = Counter(e.platform for e in mrecs)
    segments = Counter(e.customer_segment or "unspecified" for e in mrecs)
    # representative quotes: one per person, prefer exact quotes and higher confidence
    reps, seen = [], set()
    for e in sorted(mrecs, key=lambda e: (e.quote_status.value != "exact", -e.extraction_confidence)):
        pk = person_key(e.contributor_key or "")
        if pk in seen:
            continue
        seen.add(pk)
        reps.append({"evidence_id": e.evidence_id, "quote": e.quote, "url": e.url, "author": e.author,
                     "platform": e.platform})
        if len(reps) >= 5:
            break
    workarounds = Counter(w for e in mrecs for w in ([e.current_workaround] if e.current_workaround else []))
    conseq = Counter(x for e in mrecs for x in (e.observed.stated_consequences or ([e.consequences] if e.consequences else [])))
    spend = [e.evidence_id for e in mrecs if e.observed.stated_spending or e.observed.stated_willingness_to_pay]
    cid = stable_id("cl", ctx.run_id, *sorted(e.evidence_id for e in mrecs))
    n_people, n_plat = len(people), len(platforms)
    top_share = max(platforms.values()) / len(mrecs)
    if n_people >= 8 and n_plat >= 2 and top_share < 0.8:
        conf, why = "high", f"{n_people} independent contributors across {n_plat} platforms"
    elif n_people >= 4:
        conf = "medium"
        why = f"{n_people} independent contributors" + ("; concentrated on one platform" if top_share >= 0.8 else "")
    else:
        conf, why = "low", f"only {n_people} independent contributor(s)"
    if lab is not None and not lab.coherent:
        conf, why = "low", why + f"; cluster may mix problems ({lab.coherence_note or 'incoherent'})"
    if minority:
        why += "; kept as minority problem because of strong severity/spending signals"
    return Cluster(
        cluster_id=cid, project=ctx.cfg.name, run_id=ctx.run_id,
        label=lab.label if lab else (mrecs[0].problem[:60]),
        problem_description=lab.problem_description if lab else mrecs[0].problem,
        underlying_need=lab.underlying_need if lab else "",
        evidence_ids=[e.evidence_id for e in mrecs], segments=dict(segments), independent_contributors=n_people,
        evidence_count=len(mrecs), platforms=dict(platforms), representative_quotes=reps,
        common_workarounds=[w for w, _ in workarounds.most_common(5)],
        consequences=[c for c, _ in conseq.most_common(5)], spending_evidence_ids=spend, confidence=conf,
        confidence_rationale=why, minority_preserved=minority)
