# Week 1 claim-to-evidence review

A reviewer decides whether an exact excerpt and its surrounding source context establish a marketing claim. This offline prototype implements the manual and assisted lanes of the [December 18 experiment in issue #6](https://github.com/danpereira88/market-pain-intelligence/issues/6#issuecomment-7842814437). Both modes display identical evidence. The assisted mode also lists literal English scope cues from the claim and context for segment, date, metric/unit, release state and attribution. A reviewer can enter corrections and escalation notes on the clock.

## Run locally

After installing the project, start with one synthetic case. Use different reviewers for each mode and a new local log for each experiment.

```sh
mpi claim-review run examples/claim-review/case-1.json --mode manual --reviewer A >> trials.jsonl
mpi claim-review run examples/claim-review/case-1.json --mode assisted --reviewer B >> trials.jsonl
mpi claim-review compare trials.jsonl
```

Each input object has a unique `case_id`, company/study `group`, `claim`, exact `excerpt`, full `context` containing the excerpt verbatim, and optional `source_url`. Supply the complete surrounding passage, including relevant qualifications. The URL is descriptive and is never fetched. Keep original text and the anonymous reviewer ID in the local output for audit. The three included cases are invented development data.

Missing excerpt, missing surrounding context, or a quote absent from context forces **not established**. The reviewer must also abstain for unreliable context or unresolved material scope. Choose **supported** only when the entire claim follows from the evidence. Choose **contradicted** only for an explicit incompatible fact about the same scope. A different cohort, reporting period or unit can leave the original claim open. Cue matches and differences never choose the verdict. An interrupted or discarded session emits no record.

## Compare sessions

Freeze source packets before assignment. Keep companies/studies together across development and holdout. Have a second reviewer label the exact excerpts independently and adjudicate disagreements before locking the evaluation key. Counterbalance groups across reviewers and modes so each case appears once per mode with distinct reviewers. The comparison checks these assignments and rejects changed case inputs. Retain the original source access for both modes.

Start the session before lookup, tagging or other case work. The timer includes reading, prompts, cue generation, corrections, escalation and final cleanup. Enter additional real seconds spent outside that interval, including prior setup, discarded attempts or case-specific preparation. Allocate shared setup across its cases once. Use zero if all work occurred on the clock. If a case requires editing, discard the session, freeze the corrected packet for both modes and account for the discarded work. Record idle interruptions separately when interpreting results.

The comparison reports case counts, the number with an HTTP(S) URL (lane A), verdict counts including abstentions, and median end-to-end seconds per mode. Lexical cues are incomplete and can miss paraphrases, qualifiers or speaker boundaries. A reviewer must verify source reliability and meaning. Scripted runs exercise the workflow only. Evaluate false positives, abstention coverage, unsupported-claim rejection (target ≥90%), supported-claim retention (≥90%) and median time reduction (≥25%) against independently adjudicated cases and real reviewers. Unresolved abstentions do not count as correct. The CLI does not ingest an answer key or estimate accuracy.
