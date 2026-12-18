# Economic-index triangulation pilot — 2026-12-18

Status: public-source pilot, not an execution of MPI or a complete download of the index. No paid API calls. Keep these records as **aggregate usage / market context**, separate from observed practitioner pain, independent frequency, severity, willingness to pay, and competitive-gap scoring.

## Stripe — market context

Source: https://www.stripeeconomics.com/p/introducing-the-stripe-ai-index (19 Nov 2026). Weekly same-business pay-ins covering nearly 20,000 AI-native businesses. 52 weeks through 8 Nov 2026:
- Aggregate AI +103%; non-AI SaaS +33%.
- Median AI +41%; non-AI SaaS +15%.
- AI 13-week annualized pace +80% (vs ~140% a few months earlier); 26-week annualized +108%.
- AI by firm location: US +104%, UK +83%, EU +67%, rest of world +76%.

This measures payment activity on Stripe, not all revenues, profits, AI product spending specifically, or marketing-category growth. Larger AI businesses outperform the median; growth is cooling on the shorter horizon. Stripe's public aggregate SaaS downloads: https://www.stripeeconomics.com/p/stripe-economics-data . Stripe explicitly withholds business-level data: https://www.stripeeconomics.com/p/an-empirical-agenda-for-ai .

Stripe Atlas 10-year census (17 Dec 2026): https://stripe.com/blog/atlas-10-year-census . Survey of >1,000 founders across cohorts: 39% of 2026 founders said AI enabled them to start their business, versus 12% of those starting in 2022. Retrospective self-report in an Atlas sample, not the economy at large.

## Anthropic — observed task interactions

Source: https://www.anthropic.com/economic-index#job-explorer (dashboard last updated 15 Dec 2026; accessed 18 Dec). Selected tooltips manually inspected. Rounded percentage of interactions in two displayed categories (Directive and Task Iteration); remaining collaboration categories omitted; these are neither task coverage nor completion or success percentages. Job explorer maps activity to occupational task definitions, not verified job titles. No counts or sample size visible for individual tooltips; do not rank small differences or interpret missing categories as zeros.

| Occupational task (paraphrased) | Directive (%) | Task iteration (%) | Candidate search / experiment |
|---|---:|---:|---|
| Initiate or analyze market research | 51 | 31 | Customer research synthesis, contradictory findings and evidence |
| Compile product/service offering information | 50 | 39 | Competitor/product claim extraction and provenance |
| Coordinate marketing activities | 38 | 54 | Campaign planning handoffs, human feedback |
| Conduct surveys to identify potential markets | 40 | 40 | Survey design, segmentation, validation |
| Develop/evaluate marketing strategy | 31 | 52 | Positioning alternatives and expert review |
| Evaluate product financials or ROI | 23 | 45 | ROI assumptions, auditable spreadsheet and sensitivity checks |
| Prepare research reports | 58 | 35 | Traceable research report generation |
| Gather competitor data (prices, sales, marketing/distribution) | 44 | 30 | Competitor intelligence freshness / hallucinations |
| Measure marketing effectiveness | 41 | 29 | Evidence-based performance diagnostics and attribution |
| Forecast marketing/sales trends | 38 | 30 | Forecasting accuracy / backtesting |

Observed displayed usage: Marketing Managers 0.36%; Search Marketing Strategists 0.33%; Market Research Analysts and Marketing Specialists 0.16%. These are share-of-use diagnostics in an Anthropic occupational explorer, not the percent of practitioners using AI, and should not be added as market penetration.

## Repeatable source

https://www.anthropic.com/research/economic-index-data-release-december-2026 and https://huggingface.co/datasets/Anthropic/EconomicIndex . Monthly reports are released about 45 days after month end. v1.0 has consistent monthly history through Oct 2026; chat/Cowork since Apr 2024, first-party API and Claude Code since Apr 2026. Compare months within the same methodological vintage; keep source/product and metric separate. The published data is aggregate and privacy-filtered, not conversation transcripts. Distinguish usage, autonomy, completion/success, and collaboration. Retain all numerator/denominator and geography metadata provided; missing/suppressed observations are not zero.

Download the relevant CSVs from the dataset repository (v1.0/claude_ai.csv, v1.0/1p_api.csv, and optionally v1.0/claude_code.csv). Use `python research/ai-marketing-practitioners/extract_economic_index.py --help` to filter downloaded files into a compact sidecar; no network or paid LLM calls. Inspect metric IDs and category definitions in the release documentation before comparing values.

## Triangulation gates for the 26-week portfolio

1. Use Anthropic usage as a **search priority** only, not as proof of pain, human replacement, or willingness to pay.
2. Use MPI to find independently authored practitioner evidence: concrete workarounds, errors, repeat frequency, existing tools and switching, actual spending, outcomes. The repo's existing GitHub pilot is a technical signal, not independent buying demand.
3. Require counter-evidence, alternatives, and scoped baseline / held-out measure before promoting a hypothesis to the experiment backlog.
4. Use Stripe only as broad commercial context unless a directly matched category is available.
5. Cap expanded discovery at existing 30 initial queries, 300 documents and $20 for the practitioner config. Run estimate and dry-run before paid execution. No public aggregate data ingestion should debit the paid-search/LLM budget.

Suggested candidate experiments, not yet validated: traceable competitor price/claim extraction; evidence-to-positioning reviewer; customer research reports with provenance and contradiction checking; source-linked marketing measurement diagnosis; ROI model assumption review. Evaluate on real independent public examples, not just model-generated inputs.

No category-level marketing revenue series was verified in the Stripe AI Index; do not label it as marketing-specific spend. No whole-dataset trend extraction or customer validations performed in this pilot.
