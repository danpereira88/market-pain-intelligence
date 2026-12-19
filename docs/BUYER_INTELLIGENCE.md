# Buyer intelligence (independent product-marketing adaptation)

The original opportunity pipeline remains intact. Set `research_mode: buyer` to collect two tracks
within one bounded extraction call: pain records (supports/contradicts) and neutral buyer-language
observations (problem, trigger, desired outcome, current alternative, attraction, anxiety, selection
criteria, proof, decision and realised value). Neutral observations never increase opportunity scores.

Audience membership is now determined by the configured description and include/exclude lists, not
founder status. Confirmed membership requires a supporting source quote; likely membership is provisional.
Old label strings remain readable, but old practitioner runs may have misclassified people. Start a fresh
run: resuming an old completed extraction cannot repair its classifications.

## Budget-conscious pilot

```sh
mpi estimate -c examples/b2b-buyer-intelligence.yaml
mpi run -c examples/b2b-buyer-intelligence.yaml --dry-run
# After configuring credentials and explicitly accepting costs:
mpi run -c examples/b2b-buyer-intelligence.yaml --approve-spend --until dedup
mpi export -c examples/b2b-buyer-intelligence.yaml
```

The example keeps the $20 per-run budget and uses 14 initial queries, 60 initial documents, one adaptive
round and three clusters for expansion. The existing estimator is approximate and assumes about half of
documents reach extraction; provider costs/retries/fallback can differ. The counter/competitive stages
can retrieve additional documents beyond the initial cap. Track total spending across separate runs;
the per-run budget is not an aggregate account billing limit. No extra inference calls are added for
the buyer exports. The narrow AI-marketing profile still has its original research question.

## Evidence and exports

- Pending review, uncertain audience, approximate quotes and rejected evidence are excluded from verified
  scoring and message outputs. A human can approve exact-quote provisional records; approximate quotes
  must be re-extracted. A literal source substring establishes provenance, not truth or semantic entailment.
- Stated spending, time, frequency, willingness to pay and consequences require literal source spans;
  inference remains separately labelled. Source type, audience, promotional and scope caveats still matter.
- `message_bank.csv` contains source-linked buyer phrases, tagged category, stage, role, theme and segment.
  `buyer_journey.json` groups observations by segment/stage/role/category; `message_candidates.json`
  groups exact theme labels by those dimensions and orders by distinct known contributors.
  Theme, stage and role are model interpretations, not quotes; unknown values are permitted.
- These counts are descriptions of this sample, not market prevalence. Theme grouping is literal, not
  semantic; similar themes may need manual consolidation. Each observation retains its exact quote.
  No single buyer journey is fabricated from unrelated contributors. Positive buyer observations remain
  separate from pain support or counter-evidence.
- Finish deduplication before using ranks. Exports indicate whether deduplication completed. After changing
  review decisions, rerun deduplication and analysis before relying on saved cluster scores.
- The mock provider is a limited deterministic fixture heuristic. A mock report is fictional, never
  market evidence. Label precision, theme quality and source coverage require evaluation on a real pilot.
- Positioning Studio can consume the three exports, combine them with verified company/product capabilities,
  then test candidate messages. No copy or sales outcome is independently validated by extraction.

## First-party text (optional, local-only)

Do not commit authentic customer text or exports to GitHub. Put redacted input outside the repository
(or in the ignored `private-inputs/` directory). Obtain permission to process it and check provider
data-processing terms. This feature does not automatically connect to CRM, calls or support systems.

Make a separate uniquely named copy of the buyer config with `local_only: true`, `research_mode: buyer`
and a distinct project name. Prepare JSONL with one explicitly customer-authored passage per line:
the following is fictional, not customer evidence.

```json
{"source_id":"interview-001","participant_id":"person-001","source_type":"interview","text":"I'm a product marketer. We chose the tool because it saved us time."}
```

Reuse the same pseudonymous participant ID across their passages, use unique source IDs, split long
transcripts into attributable passages, and redact names, personal and sensitive material. Allowed types:
interview, survey, sales_call, lost_deal, support, customer_success.

```sh
mpi import-local -c projects/private-study.yaml --input private-inputs/passages.jsonl --authorised-redacted
# Import creates a paused run; no provider call. If allowed to send the passages to configured LLM providers:
mpi resume -c projects/private-study.yaml --approve-spend --allow-private-processing
```

Local-only processing uses local embeddings and disables public web discovery, adaptive queries,
counter-search and competitive searches. The explicit processing flag is required for every resume.
Underlying local evidence and model response caches are plaintext SQLite; protect their storage and exports.
Local-only research is not entirely offline when configured to use a remote LLM. No private customer text
should be published without authorisation.
