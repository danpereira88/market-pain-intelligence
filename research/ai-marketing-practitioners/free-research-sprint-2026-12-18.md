# AI marketing practitioner discovery sprint — 18 December 2026

**Outcome:** 28 evidence-linked candidate problems with proposed experiments, prioritized for B2B product marketing and founder GTM. 51 distinct linked source pages, with reuse explicitly allowed across related candidates. **Incremental paid API spend: $0.** This is a manual research backlog (not the output of the automated discovery pipeline).

## Central thesis

Generation speed is no longer the whole bottleneck. Selected researchers and practitioners report costly verification, incomplete evidence, context drift, maintenance, integration, and decision-quality problems. These are candidate wedges in existing workflows, not proof that existing vendors cannot solve them. Test narrower evidence-first workflows rather than building a general-purpose AI marketing agent.

## Evidence and priority rubric

- **A:** First-wave / greatest relevance to B2B PMM authority
- **B:** Second-wave / test after first-wave
- **C:** Watchlist / weak wedge or lower fit
- **R:** Repeated reports across selected sources; not prevalence or verified independent identities
- **O:** Observed pain or limitation in one principal account; other links may supply context
- **W:** Observed workaround or job, but pain severity not established
- **C:** Conflicted, interested-party, indirect, or mixed evidence

Priority is a qualitative judgment based on fit, evidence quality and feasibility of a small demonstration; not a market-size, WTP or severity score.

## Candidate backlog

### AI-MKT-01 — Extract cross-call insights at scale

**Cluster:** Customer intelligence · **Priority:** A · **Evidence:** R

- **Observed signal:** PMMs describe manually exporting sales conversations and running LLM analysis; one asks about paid expert help but prefers a reusable internal workflow.
- **Alternatives / disconfirming evidence:** Gong already records, summarizes and searches; test whether cross-account patterns are missed or take excessive effort.
- **Proposed test and metric:** Compare 30 authorized or synthetic calls using manual and evidence-linked extraction; measure analyst minutes, precision and account coverage.
- **Evidence:** [1](https://www.reddit.com/r/ProductMarketing/comments/1low5vj/analyzing_sales_transcripts_at_scale/) · [2](https://www.reddit.com/r/ProductMarketing/comments/1gbgagb/) · [3](https://www.g2.com/products/gong/reviews?view=Schedule)

### AI-MKT-02 — Verify exact quotes and speaker attribution

**Cluster:** Customer intelligence · **Priority:** A · **Evidence:** R

- **Observed signal:** Researcher reports fabricated details and interviewer/participant mix-ups; published qualitative research finds quotation reliability issues. Adjacent research, not a PMM prevalence estimate.
- **Alternatives / disconfirming evidence:** Dovetail and other research tools connect insights to source materials; benchmark that capability.
- **Proposed test and metric:** Seed contradictory statements and close paraphrases; measure exact-span and correct-speaker rate plus review time.
- **Evidence:** [1](https://www.reddit.com/r/UXResearch/comments/1vf5fr6/what_does_your_checking_step_look_like_when_ai/) · [2](https://www.nature.com/articles/s41598-025-18969-w) · [3](https://www.reddit.com/r/UXResearch/comments/1muutp9/has_anyone_had_success_in_getting_ai_to_conduct_a/)

### AI-MKT-03 — Check theme completeness and disconfirming evidence

**Cluster:** Customer intelligence · **Priority:** A · **Evidence:** R

- **Observed signal:** Researchers identify an extra checking step and uncertainty about AI-derived themes.
- **Alternatives / disconfirming evidence:** Research repositories and manual coding already address parts of this; compare against human-coded themes rather than treating AI output as ground truth.
- **Proposed test and metric:** Inject minority views into a labeled corpus; measure omission and contradiction recall.
- **Evidence:** [1](https://www.reddit.com/r/UXResearch/comments/1xmr0zj/ai_summarizes_my_research_interviews_in_seconds_i/) · [2](https://www.reddit.com/r/UXResearch/comments/1muutp9/has_anyone_had_success_in_getting_ai_to_conduct_a/) · [3](https://www.reddit.com/r/UXResearch/comments/1vf5fr6/what_does_your_checking_step_look_like_when_ai/)

### AI-MKT-04 — Reconcile CRM reason fields with actual deal evidence

**Cluster:** Win/loss · **Priority:** A · **Evidence:** R

- **Observed signal:** PMMs report dropdown reasons conflicting with call evidence; DIY structured sheets and LLM analysis are attempted.
- **Alternatives / disconfirming evidence:** Win/loss platforms and call analysis already exist; the wedge is transparent discrepancy flags and affordable workflow.
- **Proposed test and metric:** Compare manual CRM labels with independently adjudicated transcripts; measure flag precision and review minutes.
- **Evidence:** [1](https://www.reddit.com/r/ProductMarketing/comments/1yh6cvx/winloss_analysis/) · [2](https://www.reddit.com/r/ProductMarketing/comments/1tpkzzs/b2b_any_lets_talk_winloss_analysis/) · [3](https://www.reddit.com/r/ProductMarketing/comments/1roqkvq/b2b_saas_where_can_i_find_affordable_winloss/)

### AI-MKT-05 — Keep competitor pricing and capabilities fresh

**Cluster:** Competitive intelligence · **Priority:** A · **Evidence:** R

- **Observed signal:** Small PMM teams report repetitive updates and outdated field materials.
- **Alternatives / disconfirming evidence:** Klue and Crayon have automation; users also report benefits. Do not infer unmet demand merely from stale cards.
- **Proposed test and metric:** Monitor public competitor changelogs/pricing pages and timestamp evidence; score change detection precision and time to update.
- **Evidence:** [1](https://www.reddit.com/r/ProductMarketing/comments/1whldj3/b2b_saas_how_are_you_automating_competitive/) · [2](https://www.reddit.com/r/ProductMarketing/comments/1r2sk96/b2b_b2c_ai_pmm_why_static_battlecards_are_where/) · [3](https://www.reddit.com/r/ProductMarketing/comments/1yao11x/b2b_saas_advice_needed_are_you_maintaining/) · [4](https://www.g2.com/products/klue/reviews)

### AI-MKT-06 — Filter noise from competitor alerts

**Cluster:** Competitive intelligence · **Priority:** A · **Evidence:** O

- **Observed signal:** A review reports irrelevant alerts; maintaining breadth creates workload for a small team.
- **Alternatives / disconfirming evidence:** Klue includes alert tuning; determine if rule-based filtering is sufficient.
- **Proposed test and metric:** Create buyer-context impact rubric; compare all changes vs filtered digest on useful-alert precision and missed critical changes.
- **Evidence:** [1](https://www.g2.com/products/klue/reviews) · [2](https://www.reddit.com/r/ProductMarketing/comments/1yao11x/b2b_saas_advice_needed_are_you_maintaining/)

### AI-MKT-07 — Make battlecards specific to buyer, product and deal

**Cluster:** Competitive intelligence · **Priority:** A · **Evidence:** O

- **Observed signal:** Some reviewed AI battlecards need product-specific editing; generic freshness is not enough.
- **Alternatives / disconfirming evidence:** Klue is an incumbent with useful cards and integrations; segment relevance is a testable dimension, not a proven gap.
- **Proposed test and metric:** Compare a generic card with evidence-grounded segment card; blinded seller relevance, accuracy and edit minutes.
- **Evidence:** [1](https://www.g2.com/products/klue/reviews) · [2](https://www.reddit.com/r/ProductMarketing/comments/1r2sk96/b2b_b2c_ai_pmm_why_static_battlecards_are_where/)

### AI-MKT-08 — Turn customer language into segmented messaging

**Cluster:** Positioning · **Priority:** A · **Evidence:** W

- **Observed signal:** B2B practitioner manually tags language and groups themes; discussion emphasizes segmentation and proof. This establishes workflow, not necessarily dissatisfaction.
- **Alternatives / disconfirming evidence:** Manual message mining, research tools, and LLMs can already extract themes.
- **Proposed test and metric:** Produce ICP-specific message hypotheses with source spans; blind-rate fit, evidence coverage and edit effort.
- **Evidence:** [1](https://www.reddit.com/r/b2bmarketing/comments/1k5xs49/voice_of_the_customer_in_b2b_my_practical/) · [2](https://www.reddit.com/r/ProductMarketing/comments/1xxx02p/b2b_cybersecurity_hows_messaging_management/)

### AI-MKT-09 — Keep positioning context consistent across generated assets

**Cluster:** Positioning · **Priority:** A · **Evidence:** O

- **Observed signal:** Practitioners discuss messaging management, moving between models, and cleaning up outputs.
- **Alternatives / disconfirming evidence:** Project instructions, brand knowledge bases, and shared docs are obvious baselines.
- **Proposed test and metric:** Create approved facts/positioning ledger; test ten asset drafts against plain prompts; count unsupported or inconsistent claims.
- **Evidence:** [1](https://www.reddit.com/r/ProductMarketing/comments/1xxx02p/b2b_cybersecurity_hows_messaging_management/) · [2](https://www.reddit.com/r/MarketingandAI/comments/1tbdu8i/claude_for_marketing_has_anyone_had_success/) · [3](https://www.reddit.com/r/ProductMarketing/comments/1xjcrkm/how_do_you_use_ai_in_your_work_as_a_pmm/)

### AI-MKT-10 — Propagate positioning and product changes into collateral

**Cluster:** Enablement · **Priority:** B · **Evidence:** R

- **Observed signal:** Maintaining competitor and message collateral is recurring work; broader propagation is an inferred experiment.
- **Alternatives / disconfirming evidence:** Existing enablement and CI systems support content management; a version-impact map may be enough.
- **Proposed test and metric:** Change one approved claim and evaluate whether all dependent assets are found; measure update coverage and time.
- **Evidence:** [1](https://www.reddit.com/r/ProductMarketing/comments/1whldj3/b2b_saas_how_are_you_automating_competitive/) · [2](https://www.reddit.com/r/ProductMarketing/comments/1yao11x/b2b_saas_advice_needed_are_you_maintaining/) · [3](https://www.reddit.com/r/ProductMarketing/comments/1xxx02p/b2b_cybersecurity_hows_messaging_management/)

### AI-MKT-11 — Verify factual claims and citations in AI content

**Cluster:** Content QA · **Priority:** A · **Evidence:** R

- **Observed signal:** Practitioners report verification and editing as offsets to generation time; some still obtain net savings.
- **Alternatives / disconfirming evidence:** Manual fact checks and research-enabled assistants are strong baselines.
- **Proposed test and metric:** Test a draft with known false claims and weak citations; measure false claim detection, source validity and time.
- **Evidence:** [1](https://www.reddit.com/r/content_marketing/comments/1ulcvyd/the_real_bottleneck_of_ai_content_isnt_drafting/) · [2](https://www.reddit.com/r/digital_marketing/comments/1vruddx/has_ai_actually_saved_you_time_in_marketing_or/) · [3](https://www.reddit.com/r/ProductMarketing/comments/1xjcrkm/how_do_you_use_ai_in_your_work_as_a_pmm/)

### AI-MKT-12 — Make metric definitions and attribution discrepancies explicit

**Cluster:** Marketing analytics · **Priority:** B · **Evidence:** R

- **Observed signal:** An agency practitioner reports abandoning a DIY agent due to mismatched attribution; channel teams separately describe platform-versus-GA4 differences.
- **Alternatives / disconfirming evidence:** Connectors aggregate data but different attribution windows and models do not have one magically correct answer.
- **Proposed test and metric:** Build a definitions/reconciliation worksheet using synthetic reporting; count correctly explained differences and unsupported causal conclusions.
- **Evidence:** [1](https://www.reddit.com/r/digital_marketing/comments/1xny4p2/for_anyone_running_an_ai_marketing_agent_right/) · [2](https://www.reddit.com/r/PPC/comments/1wklcx7/how_do_you_compare_meta_and_google_ads_when_ga4/) · [3](https://www.g2.com/products/supermetrics/reviews)

### AI-MKT-13 — Validate AI-generated reporting narratives

**Cluster:** Marketing analytics · **Priority:** B · **Evidence:** R

- **Observed signal:** Agency reports can contain wrong context/conclusions, but another practitioner reports a fast effective Claude workflow.
- **Alternatives / disconfirming evidence:** AgencyAnalytics/report templates may already solve aggregation; test narrative QA rather than generic report generation.
- **Proposed test and metric:** Seed metric shifts and known causes; compare narrative factual accuracy and analyst correction time.
- **Evidence:** [1](https://www.reddit.com/r/SocialMediaMarketing/comments/1wvuc4h/agency_owners_using_paid_social_reporting_tools/) · [2](https://www.reddit.com/r/digital_marketing/comments/1xny4p2/for_anyone_running_an_ai_marketing_agent_right/) · [3](https://www.reddit.com/r/DigitalMarketing/comments/1sig3qv/how_do_you_actually_handle_client_reporting/) · [4](https://www.g2.com/products/agencyanalytics/reviews)

### AI-MKT-14 — Detect factually wrong brand descriptions in model answers

**Cluster:** AI search · **Priority:** B · **Evidence:** C

- **Observed signal:** Former vendor employee reports incorrect brand representation; this is interested-party evidence, not independent demand validation.
- **Alternatives / disconfirming evidence:** Visibility suites already expose prompts and sources; accuracy checks may overlap.
- **Proposed test and metric:** Build approved public brand fact sheet and classify sampled answers on coverage, factual error and citation traceability.
- **Evidence:** [1](https://www.reddit.com/r/growthmarketing/comments/1wo2gw0/ai_visibility_is_useless_if_llm_gets_your_brand/) · [2](https://www.g2.com/products/peec-ai/reviews) · [3](https://www.g2.com/products/profound/reviews?page=2)

### AI-MKT-15 — Account for variability across prompts, models and runs

**Cluster:** AI search · **Priority:** B · **Evidence:** R

- **Observed signal:** Practitioners question whether tracking results reflect a stable signal and describe inconsistent manual/tool measurement.
- **Alternatives / disconfirming evidence:** Visibility tools sample prompts and providers; compare methodology rather than assume tracking is worthless.
- **Proposed test and metric:** Repeat a stratified prompt set across allowed snapshots and report variation with sample sizes; no fake precision.
- **Evidence:** [1](https://www.reddit.com/r/seogrowth/comments/1vkjpgb/do_aivisibility_trackers_measure_anything_useful/) · [2](https://www.reddit.com/r/DigitalMarketing/comments/1t4ea97/nobody_can_actually_report_on_ai_search/) · [3](https://www.g2.com/products/profound/reviews?page=2)

### AI-MKT-16 — Translate visibility signals into testable actions

**Cluster:** AI search · **Priority:** B · **Evidence:** O

- **Observed signal:** A product reviewer describes visibility insight without clear action; other reviewers find source/prompt data useful.
- **Alternatives / disconfirming evidence:** Peec/Profound already compete; evaluate usefulness of an evidence-based recommendation rather than new dashboard.
- **Proposed test and metric:** For each weak answer generate one sourced hypothesis and a test plan; expert-rate actionability, avoid claiming causal ranking impact.
- **Evidence:** [1](https://www.g2.com/products/peec-ai/reviews) · [2](https://www.g2.com/products/profound/reviews?page=2)

### AI-MKT-17 — Analyze sensitive customer conversations inside approved boundaries

**Cluster:** Research governance · **Priority:** B · **Evidence:** O

- **Observed signal:** A marketer describes confidentiality preventing use of consumer AI; enterprise permissions and integrations matter.
- **Alternatives / disconfirming evidence:** Approved enterprise or local analysis may work; permission decisions belong to data owners.
- **Proposed test and metric:** Prototype only with synthetic data; document permission model, minimization, redaction, and loss of analytic utility.
- **Evidence:** [1](https://www.reddit.com/r/LanguageTechnology/comments/1amlb4r/) · [2](https://www.g2.com/products/dovetail-research-pty-ltd-dovetail/reviews) · [3](https://www.reddit.com/r/ProductMarketing/comments/1y499nt/should_pmm_have_access_to_customer_calls_sales/)

### AI-MKT-18 — Get permissioned access to scattered customer evidence

**Cluster:** Research governance · **Priority:** C · **Evidence:** O

- **Observed signal:** A PMM in regulated B2B describes lack of sales-call access; integration issues also appear in reviews.
- **Alternatives / disconfirming evidence:** Organizational access and incentives may matter more than software. No circumvention of permissions.
- **Proposed test and metric:** Interview data owners on approved request paths; measure e.g. time to authorized insight and coverage, not raw access volume.
- **Evidence:** [1](https://www.reddit.com/r/ProductMarketing/comments/1y499nt/should_pmm_have_access_to_customer_calls_sales/) · [2](https://www.g2.com/products/dovetail-research-pty-ltd-dovetail/reviews)

### AI-MKT-19 — Identify unanswered buyer questions in sales-call evidence

**Cluster:** Win/loss · **Priority:** B · **Evidence:** O

- **Observed signal:** In a vendor/builder thread a practitioner notes sales may not ask the right questions and buyers may not speak candidly.
- **Alternatives / disconfirming evidence:** Independent buyer interviews are a strong alternative; transcripts cannot establish unspoken motives.
- **Proposed test and metric:** Flag absent questions by stage; compare with authorized buyer interviews; measure coverage and disagreement, not inferred hidden intent.
- **Evidence:** [1](https://www.reddit.com/r/ProductMarketing/comments/1p56h09/b2b_tech_how_are_you_all_using_ai_today_working/) · [2](https://www.reddit.com/r/ProductMarketing/comments/1yh6cvx/winloss_analysis/)

### AI-MKT-20 — Transfer qualitative evidence across tools without losing context

**Cluster:** Research operations · **Priority:** C · **Evidence:** O

- **Observed signal:** A review reports a manual export/coding workflow; other users describe successful centralized repositories and integrations.
- **Alternatives / disconfirming evidence:** Use native export or MCP where approved; issue may be version-specific and solved.
- **Proposed test and metric:** Test a synthetic tagged data export/import for source-link preservation, completeness and manual steps.
- **Evidence:** [1](https://www.g2.com/products/dovetail-research-pty-ltd-dovetail/reviews)

### AI-MKT-21 — Help sellers retrieve the right approved asset

**Cluster:** Enablement · **Priority:** B · **Evidence:** R

- **Observed signal:** Sales teams report content overload or unused enablement tooling; other teams use purchased solutions successfully.
- **Alternatives / disconfirming evidence:** Enablement platforms and enterprise search compete; content relevance/adoption could be organizational.
- **Proposed test and metric:** Run timed seller search tasks; measure retrieval accuracy, time and repeat adoption rather than content volume.
- **Evidence:** [1](https://www.reddit.com/r/B2BSaaS/comments/1potlgz/overwhelmed_with_sales_enablement_content/) · [2](https://www.reddit.com/r/techsales/comments/1pe2k5y/what_do_you_actually_use_sales_enablement_tools/) · [3](https://www.g2.com/products/klue/reviews)

### AI-MKT-22 — Reduce brand-voice rewrite burden

**Cluster:** Content production · **Priority:** C · **Evidence:** R

- **Observed signal:** Anonymous users report generic drafts and rephrasing; older low-rated Jasper reviews are selected evidence, not representative, and positives report voice success.
- **Alternatives / disconfirming evidence:** Brand voice settings, strong briefs and human editing are crowded options.
- **Proposed test and metric:** Blind compare baseline vs example-grounded output; measure approval rate, substantive edits and total time.
- **Evidence:** [1](https://www.reddit.com/r/smallbusiness/comments/1ugxq6k/if_you_write_your_own_copy_with_ai_does_it/) · [2](https://www.g2.com/products/jasper-ai/reviews?order=lowest_rated&page=2&via=elite) · [3](https://www.g2.com/sellers/jasper?survey_responses_page=3) · [4](https://www.reddit.com/r/digital_marketing/comments/1vruddx/has_ai_actually_saved_you_time_in_marketing_or/)

### AI-MKT-23 — Optimize creative for conversion rather than superficial metrics

**Cluster:** Performance marketing · **Priority:** B · **Evidence:** C

- **Observed signal:** A practitioner reports automated ads optimized around clicks but weak conversion; a builder relays testers preferring performance judgment to ad production.
- **Alternatives / disconfirming evidence:** Ad platforms already optimize conversion where tracking supports it; builder report is indirect.
- **Proposed test and metric:** Use a historical/synthetic experiment set; evaluate decision rules against conversion objective and holdout, never authorize live spend.
- **Evidence:** [1](https://www.reddit.com/r/GrowthHacking/comments/1ws0v1o/are_you_or_do_you_know_someone_who_is_running_end/) · [2](https://www.reddit.com/r/digital_marketing/comments/1rinwah/we_built_an_ai_ad_creation_tool_users_told_us/)

### AI-MKT-24 — Reduce unknown/other lead-source attribution

**Cluster:** Marketing ops · **Priority:** B · **Evidence:** O

- **Observed signal:** A B2B marketer describes incomplete source fields and an attempt to improve tagging. Reported rates are self-reported, not generalized.
- **Alternatives / disconfirming evidence:** UTMs and hidden fields can improve known sources, but not fully resolve dark social.
- **Proposed test and metric:** Validate known tagged leads, missing parameters and duplicates in synthetic events; measure classified and falsely assigned share.
- **Evidence:** [1](https://www.reddit.com/r/b2bmarketing/comments/1xxn4g9/our_crm_says_most_of_our_leads_come_from_other/) · [2](https://www.reddit.com/r/PPC/comments/1wklcx7/how_do_you_compare_meta_and_google_ads_when_ga4/)

### AI-MKT-25 — Connect marketing leads to downstream sales/ERP outcomes

**Cluster:** Marketing ops · **Priority:** C · **Evidence:** O

- **Observed signal:** One practitioner describes manual handoff between HubSpot and proprietary ERP.
- **Alternatives / disconfirming evidence:** Native connectors, warehouse joins and stable identifiers are alternatives; may be integration work rather than AI.
- **Proposed test and metric:** Reconcile synthetic funnel records using join keys; measure match coverage, duplicates and manual reconciliation time.
- **Evidence:** [1](https://www.reddit.com/r/marketing/comments/1vjvnva/new_to_marketing_analyticsattribution_trying_to/) · [2](https://www.g2.com/products/supermetrics/reviews)

### AI-MKT-26 — Make marketing data/enrichment workflows resilient

**Cluster:** Automation · **Priority:** B · **Evidence:** R

- **Observed signal:** Builders report workflow babysitting and structured-output difficulty; another reports successful lead and reporting automation.
- **Alternatives / disconfirming evidence:** n8n validation, retries and schema checks are existing solutions.
- **Proposed test and metric:** Inject connector and schema faults into sandbox; measure valid completion, retries, human interventions and duplicate writes.
- **Evidence:** [1](https://www.reddit.com/r/automation/comments/1po4anh/automating_lead_workflows_sounded_easy_but_it/) · [2](https://www.reddit.com/r/n8n/comments/1wt203w/built_an_n8n_workflow_that_scores_new_form/) · [3](https://www.reddit.com/r/n8n/comments/1u879s4/i_mapped_every_repetitive_task_in_my_business_for/)

### AI-MKT-27 — Measure true cost per accepted marketing deliverable

**Cluster:** AI adoption · **Priority:** B · **Evidence:** C

- **Observed signal:** Anonymous tool trial and reviews suggest spend and rework can outweigh savings; positive automation stories counter this. No independently verified ROI.
- **Alternatives / disconfirming evidence:** A simple time-and-cost worksheet or usage instrumentation may be sufficient.
- **Proposed test and metric:** Track subscription allocation, human review time, acceptance and failure; compare cost per accepted output against manual baseline.
- **Evidence:** [1](https://www.reddit.com/r/digital_marketing/comments/1rlgnar/i_spent_1847_to_test_6_ai_marketing_tools_and/) · [2](https://www.g2.com/products/jasper-ai/reviews?order=lowest_rated&page=2&via=elite) · [3](https://www.reddit.com/r/digital_marketing/comments/1vruddx/has_ai_actually_saved_you_time_in_marketing_or/) · [4](https://www.reddit.com/r/n8n/comments/1u879s4/i_mapped_every_repetitive_task_in_my_business_for/)

### AI-MKT-28 — Turn positioning and distribution choices into a learning loop

**Cluster:** Founder GTM · **Priority:** B · **Evidence:** R

- **Observed signal:** Founders describe post-build distribution and positioning difficulty and generic repeated AI channel recommendations.
- **Alternatives / disconfirming evidence:** Interviews, manual growth experiments and project memory are alternatives; pain is not proof of AI demand.
- **Proposed test and metric:** Build experiment log tying customer hypothesis, message, channel, result and next decision; measure decision quality and repeated invalidated tests.
- **Evidence:** [1](https://www.reddit.com/r/SaaS/comments/1rbb167/launched_my_saas_and_realized_distribution_is_10x/) · [2](https://www.reddit.com/r/SaaS/comments/1urjqjw/i_built_the_product_but_now_im_stuck_on/) · [3](https://www.reddit.com/r/Entrepreneurs/comments/1tgtp5c/is_ai_actually_useful_for_marketing_decisions_or/)

## Recommended first month of experiments/content

| Week | Experiment | Primary outcome | Publishable angle |
|---|---|---|---|
| 1 | Evidence-linked sales-call extraction + quotation verifier (01–03) | Correct source spans, analyst review minutes, omitted dissent | Why AI customer research needs evidence, not another summary |
| 2 | Competitor change monitor + deal relevance (05–07) | Correct changes, useful alerts, correct battlecard updates | Can an agent actually keep a battlecard accurate? |
| 3 | CRM win/loss discrepancy audit + buyer question coverage (04, 19) | Flag precision, missing evidence, human review | Your CRM may not tell you why you lost |
| 4 | Customer-language-to-positioning workflow + claims ledger (08–09, 11) | Traceable claims, message fit, edit time | Can AI produce positioning grounded in what customers actually say? |

**Decision gate:** Before turning an experiment into a product, ask at least 3–5 target practitioners to demonstrate their actual workflow, current spend/time, recent failures, alternatives, and adoption constraints; record disconfirming evidence. Compare manual, incumbent and proposed workflows on a test corpus. Treat all targets as proposed, not completed tests. Public posts may be paraphrased with source links; avoid publishing identifiable customer material.

## Limits

- Purposeful public web discovery, not representative sampling or a completed paid MPI run.
- Anonymized forum accounts and product reviews cannot establish identity, frequency, budgets, or willingness to pay. Reviews may be selected or incentivized; never treat vendor/builder accounts as independent demand validation.
- Sources can support multiple related candidates; 28 candidates are not 28 independent market segments or confirmed product opportunities.
- Published qualitative study concerns adjacent research tasks; it is not evidence of marketing-specific error rates.
- No raw Anthropic/Stripe dataset aggregation conducted in this sprint; prior economic-index note is context only.
- Use only public/licensed or synthetic data; obtain authorization for any private customer evidence.

## Next pipeline iteration

Use these candidates as seeds and a review queue. Collect evidence with direct URLs, actor role, described behavior, workaround, source type, date, and conflict-of-interest flags. Deduplicate cross-posts and vendor-seeded discussions. Add negative evidence and existing alternatives. Select the most specific 26 topics only after further confirmation; do not inflate counts by reusing the same source. Keep future automated discovery within the existing $20 cap rather than running paid work here.
