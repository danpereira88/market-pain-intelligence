"""Core Pydantic data models.

Design rules encoded here:
* Every evidence record points back to a stored document/post and carries a verbatim quote
  whose verification status is recorded.
* Observed facts (what the contributor said) are kept apart from model interpretations.
* "Stated" fields (frequency, spending, time invested) are only filled when the contributor said so
  explicitly; inferred values live in separately named ``inferred_*`` fields.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def stable_id(prefix: str, *parts: str) -> str:
    h = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]
    return f"{prefix}_{h}"


class RetrievalStatus(str, Enum):
    PENDING = "pending"
    RETRIEVED = "retrieved"
    FAILED = "failed"
    RESTRICTED = "restricted"  # platform terms / robots.txt / auth wall: we do not fetch
    SNIPPET_ONLY = "snippet_only"


class AudienceLabel(str, Enum):
    CONFIRMED_TARGET = "confirmed_target"
    LIKELY_TARGET = "likely_target"
    UNVERIFIED = "unverified"
    NOT_TARGET = "not_target"

    @classmethod
    def _missing_(cls, value):
        # Read historical records; the old labels do not establish eligibility
        # for a different audience. Start a fresh run after changing audience.
        return {"explicit_founder": cls.CONFIRMED_TARGET, "likely_founder": cls.LIKELY_TARGET}.get(value)


class Stance(str, Enum):
    SUPPORTS = "supports"  # describes experiencing the problem
    CONTRADICTS = "contradicts"  # solved it / doesn't care / won't pay / solution creates more work
    NEUTRAL = "neutral"


class ReviewStatus(str, Enum):
    NOT_NEEDED = "not_needed"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class QuoteStatus(str, Enum):
    EXACT = "exact"  # normalized substring of the source post
    APPROXIMATE = "approximate"  # high fuzzy match; needs human review
    NOT_FOUND = "not_found"  # treated as fabricated; record rejected


# ---------------------------------------------------------------- documents


class Post(BaseModel):
    """One authored unit inside a document (a story, a comment, an issue body...)."""

    post_id: str
    author: Optional[str] = None  # public identifier as shown on the platform
    text: str
    published_at: Optional[str] = None
    parent_id: Optional[str] = None
    url: Optional[str] = None
    score: Optional[int] = None  # engagement; never treated as demand evidence


class SearchHit(BaseModel):
    url: str
    title: str = ""
    snippet: str = ""
    platform: str = "web"
    query: str = ""
    provider: str = ""
    published_at: Optional[str] = None
    external_id: Optional[str] = None  # platform-native id if known (e.g. HN objectID)


class Document(BaseModel):
    doc_id: str
    project: str
    platform: str
    url: str
    title: str = ""
    external_id: Optional[str] = None
    published_at: Optional[str] = None
    retrieved_at: Optional[str] = None
    status: RetrievalStatus = RetrievalStatus.PENDING
    failure_reason: Optional[str] = None
    posts: list[Post] = Field(default_factory=list)
    discovered_by_queries: list[str] = Field(default_factory=list)
    round: int = 0
    purpose: str = "discovery"  # discovery | adaptive | counter | competitive
    content_hash: Optional[str] = None
    duplicate_of: Optional[str] = None
    injection_flags: list[str] = Field(default_factory=list)
    relevance: Optional[float] = None
    snippet: str = ""

    def full_text(self) -> str:
        return "\n\n".join(p.text for p in self.posts)


# ---------------------------------------------------------------- qualification


class ContributorClassification(BaseModel):
    doc_id: str
    post_id: str
    author: Optional[str]
    platform: str
    label: AudienceLabel
    segment: Optional[str] = None
    evidence_quote: Optional[str] = None  # verbatim text supporting the label
    evidence_quote_status: Optional[QuoteStatus] = None
    rationale: str = ""
    uncertain: bool = False
    promotional: bool = False
    promotional_reason: Optional[str] = None


# ---------------------------------------------------------------- evidence

BuyerCategory = Literal["problem", "trigger", "desired_outcome", "current_alternative", "attraction",
                        "anxiety", "selection_criteria", "proof", "decision", "realised_value"]
BuyerStage = Literal["recognition", "exploration", "evaluation", "decision", "experience", "unknown"]
BuyerRole = Literal["end_user", "champion", "economic_buyer", "technical_evaluator", "unknown"]


class ObservedFacts(BaseModel):
    """Only what the contributor explicitly stated."""

    stated_frequency: Optional[str] = None
    stated_time_invested: Optional[str] = None
    stated_spending: Optional[str] = None  # money spent or offered; verbatim-ish
    stated_willingness_to_pay: Optional[str] = None
    stated_consequences: list[str] = Field(default_factory=list)
    products_mentioned: list[str] = Field(default_factory=list)


class Interpretation(BaseModel):
    """Model judgment. Never presented as the contributor's statement."""

    inferred_severity: Optional[int] = Field(default=None, ge=1, le=5)
    severity_rationale: Optional[str] = None
    inferred_recurring: Optional[bool] = None
    inferred_willingness_to_pay: Optional[str] = None  # none | weak | moderate | strong
    notes: Optional[str] = None


class EvidenceRecord(BaseModel):
    evidence_id: str
    project: str
    run_id: str
    doc_id: str
    post_id: str
    platform: str
    url: str
    published_at: Optional[str] = None
    retrieved_at: Optional[str] = None
    author: Optional[str] = None
    customer_segment: Optional[str] = None
    audience_label: AudienceLabel = AudienceLabel.UNVERIFIED
    audience_evidence: Optional[str] = None
    stance: Stance = Stance.SUPPORTS
    # Buyer-language records are neutral, never pain support/counter-evidence.
    buyer_category: Optional[BuyerCategory] = None
    buyer_stage: BuyerStage = "unknown"
    buyer_role: BuyerRole = "unknown"
    buyer_theme: Optional[str] = None  # analyst label, not a quotation
    job_to_be_done: Optional[str] = None
    problem: str
    trigger_circumstances: Optional[str] = None
    current_workaround: Optional[str] = None
    attempted_solutions: list[str] = Field(default_factory=list)
    why_solutions_failed: Optional[str] = None
    consequences: Optional[str] = None
    severity_indicators: list[str] = Field(default_factory=list)  # verbatim cues e.g. "wasted 3 weeks"
    observed: ObservedFacts = Field(default_factory=ObservedFacts)
    interpretation: Interpretation = Field(default_factory=Interpretation)
    quote: str
    quote_status: QuoteStatus = QuoteStatus.NOT_FOUND
    promotional_indicators: list[str] = Field(default_factory=list)
    extraction_confidence: float = Field(default=0.5, ge=0, le=1)
    purpose: str = "discovery"
    round: int = 0
    # dedup
    duplicate_of: Optional[str] = None
    dedup_reason: Optional[str] = None
    contributor_key: Optional[str] = None
    # review
    review_status: ReviewStatus = ReviewStatus.NOT_NEEDED
    review_reasons: list[str] = Field(default_factory=list)
    reviewer_note: Optional[str] = None
    cluster_id: Optional[str] = None
    created_at: str = Field(default_factory=utcnow)

    def usable(self) -> bool:
        return (
            self.duplicate_of is None
            and self.review_status in (ReviewStatus.NOT_NEEDED, ReviewStatus.APPROVED)
            and self.quote_status == QuoteStatus.EXACT
            and self.audience_label != AudienceLabel.NOT_TARGET
            and (self.audience_label == AudienceLabel.CONFIRMED_TARGET
                 or self.review_status == ReviewStatus.APPROVED)
        )


# ---------------------------------------------------------------- clusters & opportunities


class ProductMention(BaseModel):
    name: str
    kind: str = "commercial"  # commercial | open_source | diy
    pricing: Optional[str] = None
    pricing_source_url: Optional[str] = None
    complaints: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)


class CompetitiveAnalysis(BaseModel):
    products: list[ProductMention] = Field(default_factory=list)
    missing_capabilities: list[str] = Field(default_factory=list)
    adoption_barriers: list[str] = Field(default_factory=list)
    switching_costs: list[str] = Field(default_factory=list)
    dissatisfaction_evidence_ids: list[str] = Field(default_factory=list)
    gap_assessment: Optional[str] = None  # analyst judgment
    gap_score: Optional[float] = None  # 0..1 analyst judgment


class Cluster(BaseModel):
    cluster_id: str
    project: str
    run_id: str
    label: str
    problem_description: str = ""
    underlying_need: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    segments: dict[str, int] = Field(default_factory=dict)
    independent_contributors: int = 0
    evidence_count: int = 0
    platforms: dict[str, int] = Field(default_factory=dict)
    representative_quotes: list[dict[str, Any]] = Field(default_factory=list)
    common_workarounds: list[str] = Field(default_factory=list)
    consequences: list[str] = Field(default_factory=list)
    spending_evidence_ids: list[str] = Field(default_factory=list)
    confidence: str = "low"
    confidence_rationale: str = ""
    minority_preserved: bool = False
    competitive: Optional[CompetitiveAnalysis] = None
    discovery_rates: list[dict[str, Any]] = Field(default_factory=list)
    stop_reason: Optional[str] = None


class ScoreComponent(BaseModel):
    name: str
    weight: float
    value: Optional[float] = None  # 0..1, None when evidence is missing
    basis: str = "observed"  # observed | judgment
    detail: str = ""


class Opportunity(BaseModel):
    cluster_id: str
    rank: int = 0
    score: Optional[float] = None
    confidence: float = 0.0
    components: list[ScoreComponent] = Field(default_factory=list)
    customer_segment: str = ""
    job_to_be_done: str = ""
    problem_statement: str = ""
    why_existing_insufficient: str = ""
    strongest_support_ids: list[str] = Field(default_factory=list)
    strongest_contradiction_ids: list[str] = Field(default_factory=list)
    commercial_potential: str = ""
    additional_evidence_needed: list[str] = Field(default_factory=list)
    validation_experiment: str = ""
    interview_questions: list[str] = Field(default_factory=list)
    hypotheses: list[str] = Field(default_factory=list)
