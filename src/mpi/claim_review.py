"""Offline, human-in-the-loop claim review and timing comparison."""
from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path
from statistics import median
from typing import Literal
from urllib.parse import urlsplit

import click
from pydantic import BaseModel, ConfigDict, field_validator

Mode = Literal["manual", "assisted"]
Verdict = Literal["supported", "contradicted", "not established"]
ABSTAIN = "not established"


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"Duplicate JSON field: {key}")
        fields[key] = value
    return fields


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Case(StrictModel):
    case_id: str
    group: str
    claim: str
    excerpt: str = ""
    context: str = ""
    source_url: str = ""

    @field_validator("case_id", "group", "claim")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("required text is blank")
        return value

    def gap(self) -> str:
        if not self.excerpt.strip() or not self.context.strip():
            return "Missing exact excerpt or source context."
        if self.excerpt not in self.context:
            return "Exact excerpt does not occur in the supplied context."
        if self.excerpt.strip() == self.context.strip():
            return "No surrounding source context supplied."
        return ""

    def has_url(self) -> bool:
        parts = urlsplit(self.source_url)
        return parts.scheme in {"http", "https"} and bool(parts.hostname)


class Trial(StrictModel):
    reviewer: str
    mode: Mode
    case: Case
    verdict: Verdict
    reason: str
    review_notes: str
    elapsed_seconds: float
    outside_seconds: float


# Literal leads for the reviewer. These are deliberately small English vocabularies.
CUES = {
    "segment": r"\b(?:all|only|enterprise|consumer|paid|free|pilot|new|returning|small business|students?|members?|participants?)\b",
    "date": r"\b(?:20\d{2}(?:-\d{2}(?:-\d{2})?)?|Q[1-4]|January|February|March|April|May|June|July|August|September|October|November|December)\b",
    "metric/unit": r"\b\d+(?:[.,]\d+)?(?:\s*(?:%|percent(?:age points?)?|days?|hours?|minutes?|users?|accounts?|visits?|orders?))?|\b(?:median|mean|average|conversion|retention|revenue|percentage points?)\b",
    "release state": r"\b(?:planned|preview|beta|pilot|available|launched|released|proposed|retired|generally available)\b",
    "attribution": r"\b(?:reported by|according to|attributed to|surveyed by|measured by|estimated by)\s+[\w-]+(?:\s+[A-Z][\w-]+)?|\b(?:self-reported|survey|vendor|independent|estimate)\b",
}


def show_cues(case: Case) -> None:
    for field, pattern in CUES.items():
        def tokens(text):
            return sorted({m.group().casefold() for m in re.finditer(pattern, text, re.I)})

        claim, source = tokens(case.claim), tokens(case.context)
        cue = "inspect possible scope difference" if claim and source and claim != source else "inspect scope"
        click.echo(f"{field}: claim={json.dumps(claim)} context={json.dumps(source)} ({cue})", err=True)


@click.group("claim-review")
def claim_review():
    """Review local claim/source pairs and compare recorded sessions."""


@claim_review.command()
@click.argument("case_file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--mode", type=click.Choice(["manual", "assisted"]), required=True)
@click.option("--reviewer", required=True, help="Local pseudonym for assignment checks.")
def run(case_file, mode, reviewer):
    """Time one review. Prompts go to stderr, the final JSON record to stdout."""
    start = time.monotonic()
    try:
        case = Case.model_validate(json.loads(case_file.read_bytes(), object_pairs_hook=unique_fields))
        case.has_url()
    except (ValueError, OSError) as exc:
        raise click.ClickException(f"Invalid case: {exc}") from exc
    if not reviewer.strip():
        raise click.ClickException("Reviewer is blank.")
    for key, value in case.model_dump().items():
        click.echo(f"{key}: {json.dumps(value, ensure_ascii=True)}", err=True)
    notes = ""
    if mode == "assisted":
        show_cues(case)
        notes = click.prompt("Scope tags, corrections or escalation notes", default="", err=True)
    reason = case.gap()
    verdict = ABSTAIN
    if not reason:
        clear = click.confirm("Is the source context reliable and the material scope unambiguous?", default=False, err=True)
        if clear:
            verdict = click.prompt("Reviewer verdict", type=click.Choice(["supported", "contradicted", ABSTAIN]),
                                   default=ABSTAIN, err=True)
            confirmations = {
                "supported": "Does the source establish the entire claim in its stated scope?",
                "contradicted": "Does the source explicitly establish an incompatible fact for the same scope?",
            }
            if verdict in confirmations and not click.confirm(confirmations[verdict], default=False, err=True):
                verdict = ABSTAIN
        reason = click.prompt("Reason grounded in the source, or the unresolved gap", err=True).strip()
        if not reason:
            raise click.ClickException("A review reason is required.")
    click.echo(f"Decision: {verdict}. {reason}", err=True)
    # Use a signed-off finalization point so cleanup time is included.
    if not click.confirm("Review and cleanup complete; record this decision?", default=False, err=True):
        raise click.ClickException("Session discarded.")
    outside = click.prompt("Additional seconds worked outside this timer (lookup, setup, tagging, cleanup)",
                           type=click.FloatRange(min=0), default=0.0, err=True)
    if not math.isfinite(outside):
        raise click.ClickException("Additional seconds must be finite.")
    trial = Trial(reviewer=reviewer.strip(), mode=mode, case=case, verdict=verdict, reason=reason,
                  review_notes=notes, elapsed_seconds=time.monotonic() - start + outside, outside_seconds=outside)
    click.echo(trial.model_dump_json())


@claim_review.command()
@click.argument("trials", type=click.File("rb"))
def compare(trials):
    """Summarize matched case inputs across reviewers and modes."""
    assignments = set()
    reviewers = set()
    group_modes = {}
    snapshots = {}
    elapsed = {"manual": [], "assisted": []}
    counts = {mode: {"supported": 0, "contradicted": 0, ABSTAIN: 0} for mode in elapsed}
    url_present = 0
    try:
        for number, line in enumerate(trials, 1):
            trial = Trial.model_validate(json.loads(line, object_pairs_hook=unique_fields))
            case = trial.case
            if not trial.reviewer.strip() or not trial.reason.strip() or not 0 <= trial.outside_seconds <= trial.elapsed_seconds:
                raise ValueError("invalid recorded reviewer, reason or time")
            if case.gap() and trial.verdict != ABSTAIN:
                raise ValueError("missing evidence requires abstention")
            if snapshots.setdefault(case.case_id, case) != case:
                raise ValueError("case inputs differ across trials")
            key = (case.case_id, trial.mode)
            if key in assignments or (case.case_id, trial.reviewer) in reviewers:
                raise ValueError("duplicate assignment or reviewer saw the same case twice")
            if group_modes.setdefault((trial.reviewer, case.group), trial.mode) != trial.mode:
                raise ValueError("reviewer crossed modes within a company/study group")
            assignments.add(key)
            reviewers.add((case.case_id, trial.reviewer))
            elapsed[trial.mode].append(trial.elapsed_seconds)
            counts[trial.mode][trial.verdict] += 1
            if trial.mode == "manual":
                url_present += case.has_url()
    except ValueError as exc:
        raise click.ClickException(f"Invalid trial at line {number}: {exc}") from exc
    if not snapshots or any(len(elapsed[m]) != len(snapshots) for m in elapsed):
        raise click.ClickException("Each case needs one manual and one assisted review.")
    click.echo(json.dumps({"cases": len(snapshots), "url_present_cases": url_present,
                           "verdict_counts": counts,
                           "median_elapsed_seconds": {m: median(v) for m, v in elapsed.items()}}, sort_keys=True))
