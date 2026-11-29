"""Stages A (discovery) and B (retrieval), shared by adaptive, counter and competitive rounds."""
from __future__ import annotations

import hashlib
from typing import Optional

from ..budget import BudgetExceeded, PaidCallNotApproved
from ..http import HttpError
from ..llm import LLMError
from ..models import Document, RetrievalStatus, SearchHit, stable_id
from ..prompts import QueryList, discovery_prompt
from ..safety import detect_injection, normalize
from ..sources.base import SourceUnavailable
from .context import Context, log

HINT_TO_DOMAINS = {
    "indiehackers": ["indiehackers.com"],
    "producthunt": ["producthunt.com"],
    "reviews": ["g2.com", "capterra.com", "trustradius.com"],
}


def baseline_queries(ctx: Context) -> list[dict]:
    """Deterministic, non-leading queries from seed topics: guarantees coverage even if the LLM
    over-focuses, and gives the dry-run/mock path something to execute."""
    out = []
    for t in ctx.cfg.seed_topics:
        out.append({"query": t, "intent": "goal", "platform_hint": "any", "rationale": "seed topic (verbatim)"})
    return out


def generate_discovery_queries(ctx: Context) -> int:
    n = ctx.cfg.limits.max_queries_initial
    items = baseline_queries(ctx)
    try:
        system, user = discovery_prompt(ctx.cfg, max(0, n - len(items)))
        res = ctx.llm.structured(task="discovery.queries", choice=ctx.cfg.models.fast, system=system, user=user,
                                 schema=QueryList, context={"cfg": ctx.cfg})
        items += [q.model_dump() for q in res.queries]
    except LLMError as e:
        ctx.note(f"query generation failed ({e}); using seed topics only")
    added = 0
    seen = set()
    for q in items[: n]:
        text = q["query"].strip()
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        added += route_query(ctx, text, purpose="discovery", round_=0, hint=q.get("platform_hint", "any"),
                             rationale=f"{q.get('intent')}: {q.get('rationale', '')}")
    return added


def route_query(ctx: Context, text: str, purpose: str, round_: int, hint: str = "any",
                cluster_id: Optional[str] = None, rationale: str = "") -> int:
    """Fan a query out to the sources that should run it. Each (query, source) pair is stored so
    execution is resumable and countable."""
    targets: list[str] = []
    if hint in ("any", "hackernews") and "hackernews" in ctx.sources:
        targets.append("hackernews")
    if hint in ("any", "reddit") and "reddit" in ctx.sources:
        targets.append("reddit")
    if hint == "github" and "github" in ctx.sources:
        targets.append("github")
    if ctx.search is not None and hint in ("any", "blogs", "indiehackers", "producthunt", "reviews", "github"):
        targets.append(f"web:{hint}")
    if not targets and ctx.search is not None:
        targets.append("web:any")
    added = 0
    for t in targets:
        qid = stable_id("q", ctx.run_id, purpose, str(round_), cluster_id or "", t, text.lower())
        if ctx.store.add_query({"query_id": qid, "run_id": ctx.run_id, "round": round_, "purpose": purpose,
                                "cluster_id": cluster_id, "source": t, "text": text, "rationale": rationale}):
            added += 1
    return added


def execute_queries(ctx: Context, purpose: str, round_: int, max_new_docs: Optional[int] = None) -> int:
    """Run pending queries; create pending Document rows for new hits. Returns number of new documents."""
    lim = ctx.cfg.limits
    new_total = 0
    for q in ctx.store.queries(ctx.run_id, status="pending", purpose=purpose, round_=round_):
        if max_new_docs is not None and new_total >= max_new_docs:
            ctx.store.update_query(q["query_id"], status="skipped", error="document cap reached")
            continue
        try:
            hits = run_one_query(ctx, q["source"], q["text"])
        except (BudgetExceeded, PaidCallNotApproved):
            raise
        except (HttpError, SourceUnavailable, KeyError, ValueError) as e:
            ctx.store.update_query(q["query_id"], status="failed", error=str(e)[:300])
            continue
        new = 0
        for h in hits:
            if max_new_docs is not None and new_total + new >= max_new_docs:
                break
            if register_hit(ctx, h, purpose=purpose, round_=round_, cluster_id=q["cluster_id"]):
                new += 1
        new_total += new
        ctx.store.update_query(q["query_id"], status="done", hits=len(hits), new_docs=new)
    return new_total


def run_one_query(ctx: Context, source: str, text: str) -> list[SearchHit]:
    lim = ctx.cfg.limits
    if source.startswith("web:"):
        hint = source.split(":", 1)[1]
        include = HINT_TO_DOMAINS.get(hint)
        if hint == "github":
            include = ["github.com"]
        return ctx.search.search(text, max_results=ctx.cfg.search.max_results, include_domains=include,
                                 exclude_domains=ctx.cfg.search.blocked_domains or None)
    adapter = ctx.sources[source]
    sc = ctx.cfg.sources.get(source)
    opts = dict(sc.options) if sc else {}
    if source == "reddit":
        opts.setdefault("subreddits", ctx.cfg.communities.get("reddit", []))
    return adapter.search(text, limit=sc.max_results_per_query if sc else 20, options=opts)


def register_hit(ctx: Context, hit: SearchHit, purpose: str, round_: int, cluster_id: Optional[str] = None) -> bool:
    adapter = ctx.sources.get(hit.platform)
    if adapter is not None:
        doc = adapter.doc_from_hit(hit, ctx.cfg.name)
    else:
        from ..sources.base import SourceAdapter

        base = SourceAdapter()
        base.platform = hit.platform
        doc = base.doc_from_hit(hit, ctx.cfg.name)
    existing = ctx.store.get_document(doc.doc_id)
    if existing is not None:
        if hit.query not in existing.discovered_by_queries:
            existing.discovered_by_queries.append(hit.query)
        ctx.store.upsert_document(existing, ctx.run_id)
        return False
    doc.purpose, doc.round = purpose, round_
    if cluster_id:
        doc.discovered_by_queries = [hit.query]
    ctx.store.upsert_document(doc, ctx.run_id)
    return True


def content_hash(doc: Document) -> str:
    root = doc.posts[0].text if doc.posts else ""
    return hashlib.sha256(normalize(root)[:5000].encode()).hexdigest()


def retrieve_pending(ctx: Context, limit: Optional[int] = None) -> dict:
    lim = ctx.cfg.limits
    stats = {"retrieved": 0, "failed": 0, "restricted": 0, "snippet_only": 0, "duplicates": 0}
    docs = [d for d in ctx.store.documents(ctx.run_id) if d.status == RetrievalStatus.PENDING]
    total_docs = len(ctx.store.documents(ctx.run_id))
    for d in docs[: limit if limit is not None else None]:
        adapter = ctx.adapter_for(d.platform)
        if adapter is None:
            d.status = RetrievalStatus.SNIPPET_ONLY if d.snippet else RetrievalStatus.RESTRICTED
            d.failure_reason = ctx.unavailable.get(d.platform, f"no adapter available for {d.platform}")
        else:
            if d.platform in ctx.unavailable and adapter is ctx.web:
                # platform has an API adapter that is unavailable (e.g. no Reddit credentials): never scrape
                d.status = RetrievalStatus.SNIPPET_ONLY if d.snippet else RetrievalStatus.RESTRICTED
                d.failure_reason = ctx.unavailable[d.platform]
            else:
                try:
                    d = adapter.retrieve(d, max_comments=lim.max_comments_per_document)
                except (HttpError, SourceUnavailable) as e:
                    d.status, d.failure_reason = RetrievalStatus.FAILED, str(e)
                except Exception as e:  # adapter bug or unexpected payload: record, never fabricate
                    log.exception("retrieval error")
                    d.status, d.failure_reason = RetrievalStatus.FAILED, f"unexpected: {type(e).__name__}: {e}"
        if d.status == RetrievalStatus.RETRIEVED:
            d.content_hash = content_hash(d)
            dup = ctx.store.find_by_hash(d.content_hash, d.doc_id)
            if dup:
                d.duplicate_of = dup
                stats["duplicates"] += 1
                orig = ctx.store.get_document(dup)
                a1 = (orig.posts[0].author if orig and orig.posts else None) or ""
                a2 = d.posts[0].author or ""
                if a1 and a2 and a1.lower() != a2.lower():
                    d.failure_reason = f"identical text posted by a different account ({a1} / {a2}): copied content or campaign"
                    stats["copied_across_accounts"] = stats.get("copied_across_accounts", 0) + 1
            d.injection_flags = detect_injection(d.full_text())
            stats["retrieved"] += 1
        else:
            key = {"failed": "failed", "restricted": "restricted", "snippet_only": "snippet_only"}.get(d.status.value)
            if key:
                stats[key] += 1
            ctx.store.log_failure(ctx.run_id, d, d.failure_reason or d.status.value)
        ctx.store.upsert_document(d, ctx.run_id)
    stats["total_documents"] = total_docs
    return stats
