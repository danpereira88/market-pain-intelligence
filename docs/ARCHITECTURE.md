# Architecture and implementation plan

## Principles

1. Simple, modular Python with no agent frameworks. The research process is an explicit pipeline of stages.
2. Persistent and resumable. Every stage writes to SQLite and records its status. Per-document and per-query markers make partial stages resumable, and caches make re-runs nearly free.
3. Evidence before conclusions. Every cluster, score and card refers to evidence IDs, and every evidence record refers to a stored post with a verified quote.
4. Paid calls are opt-in and bounded. Each call passes a worst-case budget check before it is sent.

## Layout

```
src/mpi/
  config.py        project YAML schema (audience, sources, models, budgets, limits, weights, prices)
  models.py        Pydantic records: Document/Post, ContributorClassification, EvidenceRecord, Cluster, Opportunity
  db.py            SQLite store (one file per project): runs, stages, queries, documents, classifications,
                   evidence (+FTS5), clusters, opportunities, usage, cache, retrieval failures, review log
  budget.py        BudgetManager (total/stage/provider limits, approval gate), pricing, pre-run estimate
  safety.py        untrusted-content fencing, injection detection, quote verification
  http.py          polite HTTP client: cache, per-host throttling, retries, robots.txt, no auth bypass
  llm/             provider abstraction: Anthropic (official SDK), OpenAI (official SDK), Mock
                   LLMClient = cache -> budget guard -> call -> JSON/schema validation -> usage record
  embeddings/      local hashed n-gram embeddings (free) or OpenAI text-embedding-3-small
  search/          Tavily, Brave (configurable web search)
  sources/         Hacker News (Algolia), GitHub (REST + GraphQL), Reddit (official OAuth API),
                   Product Hunt (GraphQL API), generic web pages (robots.txt), offline fixtures
  prompts.py       prompt builders + strict output schemas for every LLM task
  pipeline/        collect (A, B), analyze (C, D), dedup (E), cluster (F), research (G, H, I), assess (J), runner
  reports/         Markdown report, opportunity cards, JSON/CSV exports
  cli.py           `mpi` command
```

## Pipeline stages

| Stage | What happens | Model tier |
|---|---|---|
| A. discovery | Seed topics run verbatim, plus LLM-generated non-leading queries covering goals, failures, workarounds, purchases, abandonment and success stories. Each query fans out to HN, Reddit and web search, and to GitHub for technical hints. | fast |
| B. retrieval | Full threads and comments are fetched. URL, dates, author, IDs and content are stored. Failures, restrictions and snippet-only hits are recorded, and content-hash dedup catches cross-posts and copies. | — |
| prefilter | An embedding similarity check against the thesis drops irrelevant documents before any paid call. | — |
| C. qualification | Each contributor is labelled explicit founder, likely, unverified or not target, with a verbatim evidence quote. An "explicit" label without a verbatim quote is downgraded. Promotion is flagged. | fast |
| D. extraction | Structured pain signals are extracted only from qualified contributors' posts. Quotes are verified, unsupported "stated" claims are demoted to interpretation, and review reasons are attached. | extraction |
| E. dedup | Exact quote dedup, semantic dedup of the same person, copied text across accounts, product campaigns, and cross-platform handle merging. | — |
| F. clustering | Embedding agglomerative clustering, then an LLM pass that regroups by underlying need, then per-cluster labels. Minority clusters with strong severity or spending signals are preserved. | synthesis |
| G. adaptive | For the top N clusters, follow-up queries (alternative phrasings, failed solutions, workarounds, adjacent communities, missing evidence), then collect, qualify, extract and recluster. The marginal discovery rate (new independent contributors per query) is tracked per direction, and a direction stops below the threshold, at the round limit or when the budget runs out. | fast + extraction |
| H. counter-evidence | Disconfirming queries cover people who solved it, cheap alternatives, people who say it's unimportant, temporary problems, won't-pay statements and solutions that create more work. Each candidate thread is then judged per cluster with verified quotes. | fast + extraction |
| I. competitive | Product and alternative queries per cluster, with products taken from the evidence. Pricing is reported only if its quote is verified in a retrieved page. | synthesis |
| J. assessment | Weighted scores (configurable, with observed and judgment components labelled), confidence, and an opportunity card with interview questions, hypotheses and a validation experiment. | synthesis |
| report | Markdown report, cards, JSON and CSV exports. | — |

## External APIs, credentials and limits

| Service | Use | Credential | Access notes | Cost |
|---|---|---|---|---|
| Anthropic API | qualification, extraction, synthesis | `ANTHROPIC_API_KEY` | | Haiku 5.5 $0.10/$0.50, Sonnet 5.5 $2/$10, Opus 5.5 $4/$20 per M tokens (list price, Nov 2026) |
| OpenAI API (optional) | alternative LLM, embeddings | `OPENAI_API_KEY` | set model names and prices in config | text-embedding-3-small ≈ $0.02/M tokens |
| Tavily (or Brave) | broad web discovery (Indie Hackers, blogs, review sites, Product Hunt pages) | `TAVILY_API_KEY` / `BRAVE_SEARCH_API_KEY` | free monthly credits exist; estimates assume paid rates | ≈ $0.008–0.016 per search (conservative) |
| Hacker News Algolia | search + full threads | none | rate-limit friendly use, 1 req/s | free |
| GitHub | issues (REST), discussions (GraphQL) | `GITHUB_TOKEN` (fine-grained, public read) | search: 10/min unauthenticated, 30/min with a token. Discussions need a token. Stars are never treated as demand. | free |
| Reddit Data API | subreddit search + comment trees | `REDDIT_CLIENT_ID/SECRET/USER_AGENT` ("script" app) | Official OAuth only, about 100 queries/min. Reddit's terms restrict commercial use, so check they fit your purpose. Without credentials, Reddit URLs found by web search are kept as snippets only and never scraped. | free tier |
| Product Hunt API v2 | launch posts + comments | `PRODUCTHUNT_TOKEN` | Developer token. The terms restrict commercial use. Discovery goes through web search. | free |
| G2 / Capterra | review signals | none | Their terms prohibit scraping, so pages are recorded as search snippets and never quoted as evidence. | — |

Indie Hackers renders most content in JavaScript. The generic fetcher records such pages as
"no extractable content" rather than guessing. Search snippets still help discovery.

## Cost model

`mpi estimate` produces a conservative upper bound: full output budgets, about 3 characters per token,
and paid search rates. The current estimates for the example project:

| Run shape | Upper-bound estimate |
|---|---|
| Pilot: 60 documents, stopping after extraction | about $2 |
| 60 documents, full pipeline (defaults: 2 rounds, 6 clusters) | about $15 |
| 80 documents, 1 adaptive round, 4 clusters | about $10 |
| 150 documents, 2 rounds, 6 clusters | about $17 |
| 300 documents, 2 rounds, 6 clusters | about $21 (the $20 hard cap stops it gracefully) |

Real spend is usually well below the upper bound, because outputs are shorter than their ceilings
and caching avoids repeat calls. Actual spend is recorded per call from provider usage and shown
in the report. Search costs are marked as estimates.

Cost controls: hard total, per-stage and per-provider limits; pre-call worst-case guards; an
approval flag; dry-run; caching of search, fetch, LLM and embedding results; dedup and relevance
filtering before paid calls; cheap models for filtering; caps on documents, comments, characters,
queries and rounds; graceful stop with a partial report; resume without repeating paid requests.

## Simplest viable implementation (what was built first)

A single process with SQLite and synchronous HTTP, Anthropic as the default provider, local embeddings
by default, and an offline mock mode that runs every stage on a fictional corpus. There is no frontend
(phase 6 waits until research quality is validated).

## Known limitations and next steps

- The local hashing embeddings group by wording more than by meaning. The LLM refinement pass
  compensates, but setting `embeddings.provider: openai` (about $0.01 per run) should give better
  first-pass clusters.
- Clusters are recomputed after each adaptive round, so cluster IDs are per clustering pass. Adaptive
  logs record directions by label.
- Product Hunt discovery depends on web search, because the public API has no free-text search.
- Extraction accuracy must be measured on the pilot with `mpi eval-sample` before scaling. Prompts
  will likely need one round of tuning on real data.
