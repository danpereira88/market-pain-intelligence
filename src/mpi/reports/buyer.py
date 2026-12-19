"""Deterministic, provenance-linked buyer intelligence exports; no extra model calls."""
import csv
import json
from collections import defaultdict

from ..pipeline.dedup import person_key


FIELDS = ["evidence_id", "category", "stage", "role", "theme", "segment", "quote", "url", "source_type",
          "post_id", "doc_id", "published_at", "contributor_key", "review_status", "run_mode"]


def write_buyer_outputs(out, evidence, research_mode, run_mode, dedup_complete):
    if research_mode != "buyer":
        return
    rows = []
    for e in evidence:
        if not e.usable() or e.buyer_category is None:
            continue
        rows.append(dict(evidence_id=e.evidence_id, category=e.buyer_category, stage=e.buyer_stage,
                         role=e.buyer_role, theme=e.buyer_theme or "unknown", segment=e.customer_segment or "unknown", quote=e.quote, url=e.url,
                         source_type=e.url.split("/")[2] if e.platform == "first_party" else e.platform, post_id=e.post_id, doc_id=e.doc_id, published_at=e.published_at,
                         contributor_key=person_key(e.contributor_key or ""), review_status=e.review_status.value,
                         run_mode=run_mode))
    rows.sort(key=lambda r: (r["segment"], r["stage"], r["category"], r["evidence_id"]))
    with (out / "message_bank.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    groups = defaultdict(list)
    for r in rows:
        groups[(r["segment"], r["stage"], r["role"], r["category"])].append(r)
    result = {"mode": run_mode, "dedup_complete": dedup_complete, "warning": "Mock evidence is fictional." if run_mode == "mock" else
              "Stage and role are analyst tags, not an observed sequence. Contributor counts describe only the sample; "
              "unknown identity and cross-platform matching are uncertain. No message efficacy is established.",
              "observations": rows, "groups": [
                  {"segment": k[0], "stage": k[1], "role": k[2], "category": k[3],
                   "distinct_known_contributors": len({r["contributor_key"] for r in rs
                                                       if ":unknown:" not in r["contributor_key"] and r["contributor_key"]}),
                   "observations": len(rs), "evidence_ids": [r["evidence_id"] for r in rs]}
                  for k, rs in sorted(groups.items())]}
    (out / "buyer_journey.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    # Group exact analyst theme labels (not semantic clustering); never generate unsupported claims.
    candidates = defaultdict(list)
    for r in rows:
        if r["theme"] != "unknown":
            candidates[(r["segment"], r["stage"], r["role"], r["category"], r["theme"].casefold())].append(r)
    items = [{"segment": k[0], "stage": k[1], "role": k[2], "category": k[3], "theme": k[4],
              "distinct_known_contributors": len({r["contributor_key"] for r in rs
                  if ":unknown:" not in r["contributor_key"] and r["contributor_key"]}),
              "evidence_ids": [r["evidence_id"] for r in rs]} for k, rs in candidates.items()]
    items.sort(key=lambda i: (i["segment"], i["stage"], i["role"], -i["distinct_known_contributors"], i["theme"]))
    data = {"mode": run_mode, "dedup_complete": dedup_complete,
            "warning": "Exact tag grouping, provisional prioritisation by observed contributor count only. "
                       "Not validated messaging or market prevalence; similar labels may remain separate. "
                       "Do not interpret rankings before deduplication and human review.",
            "candidates": items}
    (out / "message_candidates.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
