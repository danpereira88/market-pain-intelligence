import json
from pathlib import Path

import pytest

from mpi.config import load_config
from mpi.db import Store
from mpi.llm.mock import MockProvider
from mpi.pipeline.runner import build_context, new_run_id

DEMO = Path(__file__).resolve().parents[1] / "src" / "mpi" / "demo"


@pytest.fixture
def tmp_data(tmp_path, monkeypatch):
    monkeypatch.setenv("MPI_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


@pytest.fixture
def demo_cfg():
    return load_config(DEMO / "demo_config.yaml")


def write_corpus(tmp_path, docs):
    p = tmp_path / "corpus.json"
    p.write_text(json.dumps(docs))
    return str(p)


def make_ctx(cfg, tmp_path, fixtures=None, overrides=None, paid=False, approve=True, mode="mock"):
    store = Store(tmp_path / f"{cfg.name}.sqlite")
    rid = new_run_id()
    store.create_run(rid, cfg.name, mode, cfg.model_dump_json())
    ctx = build_context(cfg, store, rid, "mock", approve_spend=approve, fixtures=fixtures or str(DEMO / "fixtures.json"))
    prov = MockProvider(overrides)
    prov.paid = paid
    for k in list(ctx.llm.providers):
        ctx.llm.providers[k] = prov
    return ctx, prov


def fixture_doc(slug, posts, platform="reddit", title="AI marketing for my startup", **kw):
    url = f"https://fixtures.example/{platform}/{slug}"
    return {"platform": platform, "url": url, "title": title, "external_id": slug,
            "posts": [{"post_id": f"{slug}-{i}", "author": a, "text": t, "url": f"{url}#{i}"}
                      for i, (a, t) in enumerate(posts)], **kw}
