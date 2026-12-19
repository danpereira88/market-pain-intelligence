import json

import numpy as np
import pytest

from mpi.config import ScoringWeights
from mpi.llm.base import to_strict_schema
from mpi.pipeline.cluster import agglomerative
from mpi.prompts import ExtractionResult, QualificationResult


def test_strict_schema_inlines_refs_and_forbids_extra():
    s = to_strict_schema(ExtractionResult)
    txt = json.dumps(s)
    assert "$ref" not in txt and "$defs" not in txt
    item = s["properties"]["signals"]["items"]
    assert item["additionalProperties"] is False
    assert set(item["required"]) == set(item["properties"])


def test_weights_must_sum_to_one():
    with pytest.raises(ValueError):
        ScoringWeights(independent_frequency=0.5)


def test_agglomerative_groups_similar_vectors():
    v = np.array([[1, 0], [0.99, 0.1], [0, 1], [0.1, 0.99]], dtype=float)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    groups = sorted(agglomerative(v, 0.9))
    assert groups == [[0, 1], [2, 3]]


def test_missing_evidence_lowers_confidence_not_score(tmp_data, demo_cfg):
    from mpi.models import AudienceLabel, Cluster, EvidenceRecord, QuoteStatus
    from mpi.pipeline.assess import score_cluster
    from tests.conftest import make_ctx

    ctx, _ = make_ctx(demo_cfg, tmp_data)

    def rec(i, spending=None):
        e = EvidenceRecord(evidence_id=f"e{i}", project="p", run_id=ctx.run_id, doc_id=f"d{i}", post_id="x",
                           platform="reddit", url="u", problem="p", quote="quote text here", author=f"user{i}x",
                           contributor_key=f"reddit:user{i}x", quote_status=QuoteStatus.EXACT,
                           audience_label=AudienceLabel.CONFIRMED_TARGET)
        e.observed.stated_spending = spending
        ctx.store.save_evidence(e)
        return e

    a = [rec(i) for i in range(4)]
    b = [rec(i + 10, spending="$49/mo") for i in range(4)]
    ca = Cluster(cluster_id="a", project="p", run_id=ctx.run_id, label="a", evidence_ids=[e.evidence_id for e in a],
                 platforms={"reddit": 4}, independent_contributors=4)
    cb = Cluster(cluster_id="b", project="p", run_id=ctx.run_id, label="b", evidence_ids=[e.evidence_id for e in b],
                 platforms={"reddit": 4}, independent_contributors=4)
    comps_a, score_a, conf_a = score_cluster(ctx, ca, 4)
    comps_b, score_b, conf_b = score_cluster(ctx, cb, 4)
    spend_a = next(x for x in comps_a if x.name == "spending")
    assert spend_a.value is None  # missing, not zero
    assert conf_a < conf_b
    assert score_a is not None and score_a > 0


def test_hackernews_adapter_parses_thread(tmp_data):
    from mpi.db import Store
    from mpi.http import HttpClient
    from mpi.models import Document
    from mpi.sources.hackernews import HackerNewsSource

    item = {"id": 1, "type": "story", "title": "Ask HN: AI marketing?", "text": "<p>I'm a founder &amp; stuck</p>",
            "author": "founder1", "created_at": "2026-01-01T00:00:00Z", "points": 50,
            "children": [{"id": 2, "author": "c1", "text": "Same <i>here</i>", "created_at": "2026-01-02T00:00:00Z",
                          "children": [{"id": 3, "author": None, "text": "deleted", "children": []}]}]}

    class Resp:
        status_code, headers = 200, {}

        def json(self):
            return item

    class Sess:
        def request(self, *a, **k):
            return Resp()

    src = HackerNewsSource(HttpClient(Store(tmp_data / "h.sqlite"), min_interval=0, session=Sess()))
    d = src.retrieve(Document(doc_id="d", project="p", platform="hackernews", url="https://news.ycombinator.com/item?id=1",
                              external_id="1"))
    assert d.status.value == "retrieved"
    assert [p.author for p in d.posts] == ["founder1", "c1"]
    assert "founder & stuck" in d.posts[0].text and d.posts[1].text == "Same here"


def test_reddit_requires_official_api_credentials(monkeypatch, tmp_data):
    from mpi.db import Store
    from mpi.http import HttpClient
    from mpi.sources.base import SourceUnavailable
    from mpi.sources.reddit import RedditSource

    for k in ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USER_AGENT"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(SourceUnavailable):
        RedditSource(HttpClient(Store(tmp_data / "r.sqlite")))
