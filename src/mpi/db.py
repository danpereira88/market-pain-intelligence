"""SQLite persistence. One database file per research project, so projects never mix data."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Optional

from .models import (
    Cluster,
    ContributorClassification,
    Document,
    EvidenceRecord,
    Opportunity,
    ReviewStatus,
    utcnow,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  status TEXT NOT NULL,            -- running | completed | stopped_budget | failed | interrupted
  mode TEXT NOT NULL,              -- live | dry_run | mock
  config_json TEXT NOT NULL,
  notes TEXT
);
CREATE TABLE IF NOT EXISTS stages (
  run_id TEXT NOT NULL,
  stage TEXT NOT NULL,
  round INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL,            -- pending | running | completed | stopped_budget | failed
  started_at TEXT, finished_at TEXT,
  detail_json TEXT,
  PRIMARY KEY (run_id, stage, round)
);
CREATE TABLE IF NOT EXISTS queries (
  query_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  round INTEGER NOT NULL,
  purpose TEXT NOT NULL,           -- discovery | adaptive | counter | competitive
  cluster_id TEXT,
  source TEXT NOT NULL,            -- platform or search provider
  text TEXT NOT NULL,
  rationale TEXT,
  status TEXT NOT NULL DEFAULT 'pending',  -- pending | done | failed | skipped
  hits INTEGER DEFAULT 0,
  new_docs INTEGER DEFAULT 0,
  error TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY,
  platform TEXT NOT NULL,
  url TEXT NOT NULL,
  status TEXT NOT NULL,
  content_hash TEXT,
  duplicate_of TEXT,
  purpose TEXT,
  round INTEGER,
  data_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_docs_status ON documents(status);
CREATE INDEX IF NOT EXISTS idx_docs_hash ON documents(content_hash);
CREATE TABLE IF NOT EXISTS run_documents (
  run_id TEXT NOT NULL, doc_id TEXT NOT NULL, PRIMARY KEY (run_id, doc_id)
);
CREATE TABLE IF NOT EXISTS classifications (
  doc_id TEXT NOT NULL,
  post_id TEXT NOT NULL,
  label TEXT NOT NULL,
  data_json TEXT NOT NULL,
  PRIMARY KEY (doc_id, post_id)
);
CREATE TABLE IF NOT EXISTS doc_processing (
  run_id TEXT NOT NULL,
  doc_id TEXT NOT NULL,
  step TEXT NOT NULL,              -- qualification | extraction | counter_judgment
  status TEXT NOT NULL,
  detail TEXT,
  PRIMARY KEY (run_id, doc_id, step)
);
CREATE TABLE IF NOT EXISTS evidence (
  evidence_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  doc_id TEXT NOT NULL,
  platform TEXT NOT NULL,
  author TEXT,
  stance TEXT NOT NULL,
  review_status TEXT NOT NULL,
  quote_status TEXT NOT NULL,
  duplicate_of TEXT,
  cluster_id TEXT,
  data_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ev_run ON evidence(run_id);
CREATE VIRTUAL TABLE IF NOT EXISTS evidence_fts USING fts5(
  evidence_id UNINDEXED, problem, job, quote, workaround, products
);
CREATE TABLE IF NOT EXISTS clusters (
  cluster_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS opportunities (
  cluster_id TEXT NOT NULL,
  run_id TEXT NOT NULL,
  data_json TEXT NOT NULL,
  PRIMARY KEY (run_id, cluster_id)
);
CREATE TABLE IF NOT EXISTS usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT,
  stage TEXT,
  provider TEXT NOT NULL,
  model TEXT,
  kind TEXT NOT NULL,              -- llm | search | embedding | http
  input_tokens INTEGER DEFAULT 0,
  output_tokens INTEGER DEFAULT 0,
  requests INTEGER DEFAULT 1,
  cost_usd REAL NOT NULL,
  estimated INTEGER NOT NULL DEFAULT 0,  -- 1 if cost is an estimate (no exact pricing)
  cached INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cache (
  namespace TEXT NOT NULL,
  key TEXT NOT NULL,
  value TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (namespace, key)
);
CREATE TABLE IF NOT EXISTS retrieval_failures (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT, doc_id TEXT, url TEXT, platform TEXT, reason TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS review_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  evidence_id TEXT NOT NULL, action TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ------------------------------------------------------------ generic
    def close(self) -> None:
        self.conn.close()

    def _exec(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        cur = self.conn.execute(sql, tuple(params))
        self.conn.commit()
        return cur

    # ------------------------------------------------------------ runs & stages
    def create_run(self, run_id: str, project: str, mode: str, config_json: str) -> None:
        now = utcnow()
        self._exec(
            "INSERT INTO runs(run_id, project, created_at, updated_at, status, mode, config_json) VALUES (?,?,?,?,?,?,?)",
            (run_id, project, now, now, "running", mode, config_json),
        )

    def set_run_status(self, run_id: str, status: str, notes: Optional[str] = None) -> None:
        self._exec(
            "UPDATE runs SET status=?, updated_at=?, notes=COALESCE(?, notes) WHERE run_id=?",
            (status, utcnow(), notes, run_id),
        )

    def get_run(self, run_id: str) -> Optional[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()

    def list_runs(self) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM runs ORDER BY created_at DESC"))

    def latest_run(self) -> Optional[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM runs ORDER BY created_at DESC, rowid DESC LIMIT 1").fetchone()

    def stage_status(self, run_id: str, stage: str, round_: int = 0) -> Optional[str]:
        r = self.conn.execute(
            "SELECT status FROM stages WHERE run_id=? AND stage=? AND round=?", (run_id, stage, round_)
        ).fetchone()
        return r["status"] if r else None

    def set_stage(self, run_id: str, stage: str, status: str, round_: int = 0, detail: Optional[dict] = None) -> None:
        now = utcnow()
        existing = self.stage_status(run_id, stage, round_)
        if existing is None:
            self._exec(
                "INSERT INTO stages(run_id, stage, round, status, started_at, detail_json) VALUES (?,?,?,?,?,?)",
                (run_id, stage, round_, status, now, json.dumps(detail or {})),
            )
        else:
            fin = now if status in ("completed", "stopped_budget", "failed") else None
            self._exec(
                "UPDATE stages SET status=?, finished_at=COALESCE(?, finished_at), detail_json=COALESCE(?, detail_json) "
                "WHERE run_id=? AND stage=? AND round=?",
                (status, fin, json.dumps(detail) if detail is not None else None, run_id, stage, round_),
            )

    def stages(self, run_id: str) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM stages WHERE run_id=? ORDER BY rowid", (run_id,)))

    # ------------------------------------------------------------ queries
    def add_query(self, q: dict) -> bool:
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO queries(query_id, run_id, round, purpose, cluster_id, source, text, rationale, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (q["query_id"], q["run_id"], q["round"], q["purpose"], q.get("cluster_id"), q["source"], q["text"],
             q.get("rationale"), utcnow()),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def queries(self, run_id: str, status: Optional[str] = None, purpose: Optional[str] = None,
                round_: Optional[int] = None) -> list[sqlite3.Row]:
        sql, params = "SELECT * FROM queries WHERE run_id=?", [run_id]
        if status:
            sql += " AND status=?"; params.append(status)
        if purpose:
            sql += " AND purpose=?"; params.append(purpose)
        if round_ is not None:
            sql += " AND round=?"; params.append(round_)
        return list(self.conn.execute(sql + " ORDER BY rowid", params))

    def update_query(self, query_id: str, **fields: Any) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        self._exec(f"UPDATE queries SET {cols} WHERE query_id=?", (*fields.values(), query_id))

    # ------------------------------------------------------------ documents
    def upsert_document(self, doc: Document, run_id: Optional[str] = None) -> None:
        self.conn.execute(
            "INSERT INTO documents(doc_id, platform, url, status, content_hash, duplicate_of, purpose, round, data_json, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(doc_id) DO UPDATE SET status=excluded.status, "
            "content_hash=excluded.content_hash, duplicate_of=excluded.duplicate_of, data_json=excluded.data_json, "
            "updated_at=excluded.updated_at",
            (doc.doc_id, doc.platform, doc.url, doc.status.value, doc.content_hash, doc.duplicate_of, doc.purpose,
             doc.round, doc.model_dump_json(), utcnow()),
        )
        if run_id:
            self.conn.execute("INSERT OR IGNORE INTO run_documents(run_id, doc_id) VALUES (?,?)", (run_id, doc.doc_id))
        self.conn.commit()

    def get_document(self, doc_id: str) -> Optional[Document]:
        r = self.conn.execute("SELECT data_json FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        return Document.model_validate_json(r["data_json"]) if r else None

    def documents(self, run_id: Optional[str] = None, status: Optional[str] = None) -> list[Document]:
        if run_id:
            sql = ("SELECT d.data_json FROM documents d JOIN run_documents rd ON rd.doc_id=d.doc_id "
                   "WHERE rd.run_id=?")
            params: list[Any] = [run_id]
        else:
            sql, params = "SELECT data_json FROM documents WHERE 1=1", []
        if status:
            sql += " AND status=?"; params.append(status)
        return [Document.model_validate_json(r["data_json"]) for r in self.conn.execute(sql + " ORDER BY d.rowid" if run_id else sql, params)]

    def find_by_hash(self, content_hash: str, exclude: str) -> Optional[str]:
        r = self.conn.execute(
            "SELECT doc_id FROM documents WHERE content_hash=? AND doc_id<>? AND duplicate_of IS NULL ORDER BY rowid LIMIT 1",
            (content_hash, exclude),
        ).fetchone()
        return r["doc_id"] if r else None

    def link_run_document(self, run_id: str, doc_id: str) -> None:
        self._exec("INSERT OR IGNORE INTO run_documents(run_id, doc_id) VALUES (?,?)", (run_id, doc_id))

    def log_failure(self, run_id: str, doc: Document, reason: str) -> None:
        self._exec(
            "INSERT INTO retrieval_failures(run_id, doc_id, url, platform, reason, created_at) VALUES (?,?,?,?,?,?)",
            (run_id, doc.doc_id, doc.url, doc.platform, reason, utcnow()),
        )

    def failures(self, run_id: str) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM retrieval_failures WHERE run_id=?", (run_id,)))

    # ------------------------------------------------------------ processing markers (resumability)
    def processed(self, run_id: str, doc_id: str, step: str) -> Optional[str]:
        r = self.conn.execute("SELECT status FROM doc_processing WHERE run_id=? AND doc_id=? AND step=?",
                              (run_id, doc_id, step)).fetchone()
        return r["status"] if r else None

    def mark_processed(self, run_id: str, doc_id: str, step: str, status: str = "done", detail: str = "") -> None:
        self._exec(
            "INSERT INTO doc_processing(run_id, doc_id, step, status, detail) VALUES (?,?,?,?,?) "
            "ON CONFLICT(run_id, doc_id, step) DO UPDATE SET status=excluded.status, detail=excluded.detail",
            (run_id, doc_id, step, status, detail),
        )

    def processing_counts(self, run_id: str, step: str) -> dict[str, int]:
        return {r["status"]: r["n"] for r in self.conn.execute(
            "SELECT status, COUNT(*) AS n FROM doc_processing WHERE run_id=? AND step=? GROUP BY status",
            (run_id, step))}

    # ------------------------------------------------------------ classifications
    def save_classification(self, c: ContributorClassification) -> None:
        self._exec(
            "INSERT OR REPLACE INTO classifications(doc_id, post_id, label, data_json) VALUES (?,?,?,?)",
            (c.doc_id, c.post_id, c.label.value, c.model_dump_json()),
        )

    def classifications(self, doc_id: Optional[str] = None) -> list[ContributorClassification]:
        if doc_id:
            rows = self.conn.execute("SELECT data_json FROM classifications WHERE doc_id=?", (doc_id,))
        else:
            rows = self.conn.execute("SELECT data_json FROM classifications")
        return [ContributorClassification.model_validate_json(r["data_json"]) for r in rows]

    # ------------------------------------------------------------ evidence
    def save_evidence(self, e: EvidenceRecord) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO evidence(evidence_id, run_id, doc_id, platform, author, stance, review_status, "
            "quote_status, duplicate_of, cluster_id, data_json) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (e.evidence_id, e.run_id, e.doc_id, e.platform, e.author, e.stance.value, e.review_status.value,
             e.quote_status.value, e.duplicate_of, e.cluster_id, e.model_dump_json()),
        )
        self.conn.execute("DELETE FROM evidence_fts WHERE evidence_id=?", (e.evidence_id,))
        self.conn.execute(
            "INSERT INTO evidence_fts(evidence_id, problem, job, quote, workaround, products) VALUES (?,?,?,?,?,?)",
            (e.evidence_id, e.problem, e.job_to_be_done or "", e.quote, e.current_workaround or "",
             " ".join(e.observed.products_mentioned)),
        )
        self.conn.commit()

    def evidence(self, run_id: Optional[str] = None, stance: Optional[str] = None) -> list[EvidenceRecord]:
        sql, params = "SELECT data_json FROM evidence WHERE 1=1", []
        if run_id:
            sql += " AND run_id=?"; params.append(run_id)
        if stance:
            sql += " AND stance=?"; params.append(stance)
        return [EvidenceRecord.model_validate_json(r["data_json"]) for r in self.conn.execute(sql + " ORDER BY rowid", params)]

    def get_evidence(self, evidence_id: str) -> Optional[EvidenceRecord]:
        r = self.conn.execute("SELECT data_json FROM evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
        return EvidenceRecord.model_validate_json(r["data_json"]) if r else None

    def evidence_exists_for_doc(self, doc_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM evidence WHERE doc_id=? LIMIT 1", (doc_id,)).fetchone() is not None

    def search_evidence(self, text: str, limit: int = 50) -> list[EvidenceRecord]:
        rows = self.conn.execute(
            "SELECT e.data_json FROM evidence_fts f JOIN evidence e ON e.evidence_id=f.evidence_id "
            "WHERE evidence_fts MATCH ? ORDER BY rank LIMIT ?",
            (text, limit),
        )
        return [EvidenceRecord.model_validate_json(r["data_json"]) for r in rows]

    def review_queue(self, run_id: Optional[str] = None) -> list[EvidenceRecord]:
        return [e for e in self.evidence(run_id) if e.review_status == ReviewStatus.PENDING]

    def log_review(self, evidence_id: str, action: str, note: str = "") -> None:
        self._exec("INSERT INTO review_log(evidence_id, action, note, created_at) VALUES (?,?,?,?)",
                   (evidence_id, action, note, utcnow()))

    # ------------------------------------------------------------ clusters & opportunities
    def replace_clusters(self, run_id: str, clusters: list[Cluster]) -> None:
        self.conn.execute("DELETE FROM clusters WHERE run_id=?", (run_id,))
        for c in clusters:
            self.conn.execute("INSERT INTO clusters(cluster_id, run_id, data_json) VALUES (?,?,?)",
                              (c.cluster_id, run_id, c.model_dump_json()))
        self.conn.commit()

    def save_cluster(self, c: Cluster) -> None:
        self._exec("INSERT OR REPLACE INTO clusters(cluster_id, run_id, data_json) VALUES (?,?,?)",
                   (c.cluster_id, c.run_id, c.model_dump_json()))

    def clusters(self, run_id: str) -> list[Cluster]:
        return [Cluster.model_validate_json(r["data_json"]) for r in
                self.conn.execute("SELECT data_json FROM clusters WHERE run_id=? ORDER BY rowid", (run_id,))]

    def save_opportunity(self, run_id: str, o: Opportunity) -> None:
        self._exec("INSERT OR REPLACE INTO opportunities(cluster_id, run_id, data_json) VALUES (?,?,?)",
                   (o.cluster_id, run_id, o.model_dump_json()))

    def opportunities(self, run_id: str) -> list[Opportunity]:
        ops = [Opportunity.model_validate_json(r["data_json"]) for r in
               self.conn.execute("SELECT data_json FROM opportunities WHERE run_id=?", (run_id,))]
        return sorted(ops, key=lambda o: o.rank or 9999)

    # ------------------------------------------------------------ cache
    def cache_get(self, namespace: str, key: str) -> Optional[str]:
        r = self.conn.execute("SELECT value FROM cache WHERE namespace=? AND key=?", (namespace, key)).fetchone()
        return r["value"] if r else None

    def cache_put(self, namespace: str, key: str, value: str) -> None:
        self._exec("INSERT OR REPLACE INTO cache(namespace, key, value, created_at) VALUES (?,?,?,?)",
                   (namespace, key, value, utcnow()))

    # ------------------------------------------------------------ usage
    def record_usage(self, **u: Any) -> None:
        self._exec(
            "INSERT INTO usage(run_id, stage, provider, model, kind, input_tokens, output_tokens, requests, cost_usd, "
            "estimated, cached, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (u.get("run_id"), u.get("stage"), u["provider"], u.get("model"), u["kind"], u.get("input_tokens", 0),
             u.get("output_tokens", 0), u.get("requests", 1), u["cost_usd"], int(u.get("estimated", False)),
             int(u.get("cached", False)), utcnow()),
        )

    def usage_summary(self, run_id: str) -> list[sqlite3.Row]:
        return list(self.conn.execute(
            "SELECT provider, stage, kind, model, SUM(requests) AS requests, SUM(input_tokens) AS input_tokens, "
            "SUM(output_tokens) AS output_tokens, SUM(cost_usd) AS cost_usd, MAX(estimated) AS any_estimated, "
            "SUM(cached) AS cached FROM usage WHERE run_id=? GROUP BY provider, stage, kind, model ORDER BY stage",
            (run_id,),
        ))

    def spent(self, run_id: str, stage: Optional[str] = None, provider: Optional[str] = None) -> float:
        sql, params = "SELECT COALESCE(SUM(cost_usd),0) AS s FROM usage WHERE run_id=?", [run_id]
        if stage:
            sql += " AND stage=?"; params.append(stage)
        if provider:
            sql += " AND provider=?"; params.append(provider)
        return float(self.conn.execute(sql, params).fetchone()["s"])
