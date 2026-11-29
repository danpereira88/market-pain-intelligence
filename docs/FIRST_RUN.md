# Running the first real research project

These steps run on your own computer. Everything up to step 5 is free.

## 1. Install

```bash
git clone https://github.com/danpereira88/market-pain-intelligence && cd market-pain-intelligence
python -m venv .venv && source .venv/bin/activate
pip install -e ".[all,dev]"
pytest && mpi demo        # sanity check: offline, $0
```

## 2. Credentials

```bash
cp .env.example .env      # .env is git-ignored
```

Fill in what you have. The minimum for a useful pilot:

- `ANTHROPIC_API_KEY`: paid, required for real runs.
- `TAVILY_API_KEY` (or `BRAVE_SEARCH_API_KEY` with `search.provider: brave`): paid beyond the free credits. It covers Indie Hackers, blogs, review sites and Product Hunt discovery. Use `search.provider: none` to skip it.
- `GITHUB_TOKEN`: free. Create a fine-grained token with public repository read only.

These are optional but recommended for coverage:

- `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT`: free. At https://www.reddit.com/prefs/apps, create an app of type "script". The user agent must look like `script:mpi-research:0.1 (by /u/yourname)`. Check that Reddit's Data API terms fit your use, because they restrict commercial use.
- `PRODUCTHUNT_TOKEN`: free developer token from https://www.producthunt.com/v2/oauth/applications.
- `OPENAI_API_KEY` with `embeddings.provider: openai`: better clustering for about $0.01 per run.

Sources whose credentials are missing are skipped and listed under "Unavailable sources" in the report.

## 3. Review the project file

`examples/ai-marketing-founders.yaml` holds the research question, audience, exclusions, neutral seed
topics, communities, models, budget and scoring weights. Edit it in place or copy it with
`mpi init my-project`. Seed topics should be activities ("using AI for marketing as a solo
founder"), not problems, so the engine does not lead the evidence.

## 4. Estimate (free)

```bash
mpi estimate -c examples/ai-marketing-founders.yaml
mpi run -c examples/ai-marketing-founders.yaml --dry-run
```

## 5. Pilot: collect and extract only, then grade accuracy (upper bound about $2)

```bash
mpi run -c examples/ai-marketing-founders.yaml --approve-spend --budget 5 --max-documents 60 --until extraction
mpi eval-sample -c examples/ai-marketing-founders.yaml -n 30     # writes extraction_eval.csv
# open the CSV, compare each record with its source_post, fill the *_correct columns with y/n
mpi eval-score extraction_eval.csv
mpi review list -c examples/ai-marketing-founders.yaml
```

Decide whether extraction is accurate enough. A reasonable bar is at least 85% for audience and
problem correctness, and 100% for stated fields. If it falls short, adjust the prompts in
`src/mpi/prompts.py` or the model choices, then re-run. Cached search and fetch results make
re-runs cheap.

## 6. Finish the pilot run

```bash
mpi resume -c examples/ai-marketing-founders.yaml --approve-spend --budget 15
```

The upper-bound estimate for the remaining stages on 60 documents is about $13. Most of it is fixed
per-cluster work (clustering passes, counter-evidence and cards), and actual spend is usually much
lower. For a cheaper first pass, set `limits.max_research_rounds: 1` and `limits.max_clusters_to_expand: 4`
in the project file before step 5. A resumed run keeps the settings it started with, apart from `--budget`.

This runs dedup, clustering, adaptive research, counter-evidence, competitive analysis and
assessment, then writes `data/ai-marketing-founders/runs/<run-id>/report.md`.

## 7. Review, then regenerate

```bash
mpi review list  -c examples/ai-marketing-founders.yaml
mpi review show  -c examples/ai-marketing-founders.yaml ev_...
mpi review reject -c examples/ai-marketing-founders.yaml ev_... --note "vendor in disguise"
mpi resume -c examples/ai-marketing-founders.yaml --approve-spend --from-stage dedup
```

## 8. Scale up

Once the pilot report is trustworthy, raise `limits.max_documents` (for example to 300) and run
again with the default $20 budget. If the budget is reached, the run stops gracefully and writes a
partial report. `mpi resume --budget 30 --approve-spend` continues it without repeating paid calls.
