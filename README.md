# Market Pain Intelligence

An evidence-first customer discovery and buyer intelligence engine. It searches public discussions, retrieves the original
threads, works out which contributors belong to the target audience, extracts structured pain signals
with verified verbatim quotes, deduplicates them, finds the problem clusters that emerge from them,
digs deeper where the evidence is promising, actively tries to disprove each opportunity, maps
existing solutions, and ranks opportunities in a report where every claim traces back to its source.

It is **market-agnostic**: the audience, research question, communities, research mode and scoring weights all live
in a YAML project file (see [`examples/ai-marketing-founders.yaml`](examples/ai-marketing-founders.yaml)).

> Research quality comes before volume. The engine never fabricates quotes, statistics, URLs or
> experiences. If something cannot be retrieved under a platform's terms, it is recorded as missing.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[all,dev]"
pytest                       # tests use mocked APIs and deterministic fixtures only
mpi demo                     # full pipeline offline on a fictional corpus with a mock LLM ($0)
```

The demo writes `demo-output/report.md`. Its contents are **not market evidence**: it uses invented
posts and a heuristic stand-in for the LLM, and exists to show the pipeline end to end.

For the first real research run, follow [docs/FIRST_RUN.md](docs/FIRST_RUN.md).
The design, the external APIs and the cost model are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Commands

| Command | What it does |
|---|---|
| `mpi estimate -c project.yaml` | Conservative pre-run cost estimate. No network calls. |
| `mpi run -c project.yaml --dry-run` | Shows the plan and the estimate, and makes no calls. |
| `mpi run -c project.yaml --approve-spend [--budget 5] [--max-documents 60] [--until extraction]` | Starts a run. Paid calls are refused unless `--approve-spend` is passed. |
| `mpi resume -c project.yaml [--approve-spend] [--budget N] [--from-stage dedup]` | Resumes an interrupted or budget-stopped run without repeating completed work. |
| `mpi status -c project.yaml` | Lists runs, stages and spend. |
| `mpi review list / show ID / approve ID… / reject ID…` | Human review queue for questionable evidence. |
| `mpi search -c project.yaml "generic OR off-brand"` | Full-text search of the evidence database. |
| `mpi eval-sample -c project.yaml -n 30` and `mpi eval-score file.csv` | Manual grading of extraction accuracy. |
| `mpi export -c project.yaml` | Regenerates the report and exports from the database. No API calls. |
| `mpi init my-project` | Copies the example project file to `projects/my-project.yaml`. |

## Buyer intelligence
Use `examples/b2b-buyer-intelligence.yaml` for broader product marketing discovery, including problems
that do not mention AI. The practitioner profile also enables buyer mode. Buyer observations complement
rather than inflate pain scores. See [docs/BUYER_INTELLIGENCE.md](docs/BUYER_INTELLIGENCE.md) for running,
reviewing and importing authorised first-party research.

## Outputs (per run)

`data/<project>/runs/<run-id>/` contains:

- `report.md`: the executive research report, covering objective, methodology, source coverage, the collection funnel, clusters, behavioural evidence, workarounds, competitive gaps, counter-evidence, ranking, interview questions, hypotheses, limitations and actual spend.
- `opportunity_cards.md`: one card per opportunity, with its supporting and contradicting evidence and a score breakdown that marks each component as observed or judgment.
- `evidence.json/csv`, `clusters.json/csv`, `opportunities.json/csv`, `review_queue.csv`, `usage.csv`, `metrics.json`.
- The searchable database lives at `data/<project>/research.sqlite` (SQLite with FTS5). Each project has its own file.

## Research-quality safeguards (all covered by tests)

- **Verified quotations.** Every quote is checked against the stored source post. Fabricated quotes are rejected automatically, and approximate matches and provisional records do not enter verified scores or message exports.
- **Stated versus inferred.** Spending, frequency and time claims are kept as "stated" only when they appear in the post. Severity, recurrence and willingness to pay inferred by the model are stored and labelled separately.
- **Audience qualification with evidence.** A contributor is only labelled a confirmed target if their own words establish membership in the configured audience. Otherwise the label is downgraded and the record is flagged. Contributors outside the target audience never produce evidence.
- **Independent contributors.** Repeated complaints by the same person collapse into one signal, and the same distinctive handle on two platforms counts as one person. Cross-posts, copied text across accounts and promotional campaigns are detected.
- **Prompt injection.** Retrieved text is fenced in random-nonce tags, scanned for injection cues and flagged. Schema validation plus quote verification stop injected content from becoming evidence.
- **Counter-evidence.** Each major cluster gets disconfirming searches, and the contradictions appear prominently in the report and on its card.
- **Missing evidence lowers confidence, not score.** Scores are a weighted average over the components that have evidence, and confidence reflects coverage, contributor depth and source diversity.
- **Platform terms.** Reddit and Product Hunt are accessed only through their official APIs. G2, Capterra, LinkedIn and X are never scraped. robots.txt is honoured, and authentication walls and rate limits are respected.
