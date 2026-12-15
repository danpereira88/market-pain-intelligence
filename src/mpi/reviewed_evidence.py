"""Offline interchange format for human-reviewed workflow observations."""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from datetime import date
from typing import Annotated, Literal, Self
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
PIN = re.compile(
    r"https://github\.com/[A-Za-z0-9-]+/[\w.-]+/blob/[0-9a-f]{40}/"
    r"(?P<path>[^?#\s]+)#L(?P<start>[1-9][0-9]*)(?:-L(?P<end>[1-9][0-9]*))?",
    re.ASCII,
)


class RecordModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Source(RecordModel):
    kind: Literal["code", "product_account", "documentation", "release", "deployment_report", "other"]
    url: Text
    note: Text

    @model_validator(mode="after")
    def validate_location(self) -> Self:
        parts = urlsplit(self.url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
            raise ValueError("expected an HTTP(S) source URL without credentials")
        if self.kind == "code":
            match = PIN.fullmatch(self.url)
            if not match or any(p in {"", ".", ".."} for p in unquote(parts.path).split("/")[1:]):
                raise ValueError("code requires a GitHub blob URL with a full SHA, path and line anchor")
            if int(match["end"] or match["start"]) < int(match["start"]):
                raise ValueError("line range ends before its start")
        return self


class Package(RecordModel):
    identifier: Text
    participation: Text


class Observation(RecordModel):
    schema_version: Annotated[int, Field(ge=1, le=1)]
    observation_id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]*$")]
    version: Annotated[int, Field(ge=1)]
    observed_on: str
    product: Text
    workflow: Text
    provider: Text
    provider_role: Text
    operation: Text
    repository_purpose: Literal["first_party_app", "example", "sdk", "documentation", "unknown"]
    package: Package | None = None
    verdict: Literal["supported_app_code", "documented", "excluded", "unclear"]
    deployment: Literal["unknown", "testnet", "prelaunch", "historical", "reported_live"]
    uncertainty: Text
    sources: Annotated[list[Source], Field(min_length=1)]
    call_site: Source | None = None
    caller: Source | None = None
    contradictions: list[Source]

    @field_validator("observed_on")
    @classmethod
    def validate_day(cls, value: str) -> str:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("use a calendar date in YYYY-MM-DD format")
        return value

    @model_validator(mode="after")
    def validate_claim(self) -> Self:
        for anchor in (self.call_site, self.caller):
            if anchor and anchor.kind != "code":
                raise ValueError("call_site and caller require code sources")
        if self.verdict == "supported_app_code":
            if self.repository_purpose != "first_party_app" or not self.call_site or not self.caller:
                raise ValueError("supported_app_code requires first_party_app, call_site and caller")
            if self.call_site.url == self.caller.url:
                raise ValueError("link distinct call-site and caller/context anchors")
        if self.deployment == "reported_live" and not any(s.kind == "deployment_report" for s in self.sources):
            raise ValueError("reported_live requires an explicit deployment_report source")
        return self


def unique_keys(items: list[tuple]) -> dict:
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def export_records(lines: Iterable[str]) -> Iterator[str]:
    """Validate the full ledger before yielding its first output record."""
    records = {}
    for number, line in enumerate(lines, 1):
        try:
            record = Observation.model_validate(json.loads(line, object_pairs_hook=unique_keys))
            key = (record.observation_id, record.version)
            if key in records:
                raise ValueError(f"duplicate observation/version {key}")
            records[key] = record
        except ValueError as exc:
            raise ValueError(f"line {number}: {exc}") from exc
    previous = None
    ordered = [records[key] for key in sorted(records)]
    for record in ordered:
        earlier = previous if previous and previous.observation_id == record.observation_id else None
        expected = earlier.version + 1 if earlier else 1
        if record.version != expected or (earlier and record.observed_on < earlier.observed_on):
            raise ValueError(f"{record.observation_id}: expected version {expected} in observation date order")
        if earlier:
            for field in ("product", "workflow", "provider", "provider_role"):
                if getattr(record, field) != getattr(earlier, field):
                    raise ValueError(f"{record.observation_id} v{record.version}: {field} changed; use a new observation_id")
        previous = record
    for record in ordered:
        yield json.dumps(record.model_dump(), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
