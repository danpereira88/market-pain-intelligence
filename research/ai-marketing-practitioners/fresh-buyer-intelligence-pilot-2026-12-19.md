# Fresh buyer-intelligence pilot — 19 December 2026

## Status

Partial live research only. No paid calls made; no verified opportunities or buyer-language observations were generated.

- Implementation: PR #11, commit `60c712aa623a91b7333987fb3a6b1f80d9639315`
- [One-time GitHub Actions run](https://github.com/danpereira88/market-pain-intelligence/actions/runs/50508214583): installation passed; live research stopped before the first paid request because the repository Actions secret `ANTHROPIC_API_KEY` was not configured.
- The one-time workflow uses an $8 per-run application budget (under the $20 requested cap). Actual spend: $0.
- Add the repository Actions secret and rerun the failed research job; never put the key in this file, in source code or in logs.

## Free live retrieval fallback

Run ID: `20261219T155937Z-6fee73`. Real Hacker News Algolia API, new database, zero budget, search providers disabled, three search hits per query, maximum 30 comments/doc, stopped after retrieval. No LLM output, no synthetic mock corpus.

| Metric | Count |
|---|---:|
| Seed queries executed | 10 |
| Distinct documents discovered | 19 |
| Documents retrieved | 18 |
| Failed (HTTP 404) | 1 |
| Authored posts retrieved | 445 |
| Qualified contributors | Not run |
| Verified buyer observations | Not run |
| API spending | $0 |

Two queries returned no hits. Many results are irrelevant, old, technical, job-seeker or vendor posts; this source alone is not adequate to establish demand from professional B2B marketing practitioners. Do not treat 445 posts as independent people or market signals.

Selected retrieved leads (not qualified evidence):
- [Repositioning a database product](https://news.ycombinator.com/item?id=23311329) — relevant topic, historical; the discussion questions the attribution of the claimed revenue outcome.
- [Product-led growth for dev-first businesses](https://news.ycombinator.com/item?id=34190966) — relevant GTM topic, role and firsthand experience still require verification.
- [Building an AI junior marketing team](https://news.ycombinator.com/item?id=46871307) — vendor hypothesis, not independent buying evidence.
- [What a hacker learns after a year in marketing](https://news.ycombinator.com/item?id=4413277) — historical.
- [Using Claude Code: the effectiveness of HTML](https://news.ycombinator.com/item?id=48071940) — adjacent technical workflow, not direct marketing demand.

Next: enable the missing secret, optionally configure an authorised search-provider key for broader coverage, rerun the same bounded workflow, then review the extracted quotes and audience eligibility before publishing any findings.
