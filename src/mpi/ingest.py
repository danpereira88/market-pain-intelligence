"""Import authorised, already-redacted first-party text. No network calls."""
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .models import Document, Post, RetrievalStatus, stable_id, utcnow
from .safety import detect_injection


class AuthorisedPassage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    participant_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    source_type: Literal["interview", "survey", "sales_call", "lost_deal", "support", "customer_success"]
    text: str = Field(min_length=8)
    published_at: Optional[str] = None


def load_passages(path: Path, max_documents: int, max_chars: int):
    rows = []
    identifiers = set()
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = AuthorisedPassage.model_validate_json(line)
        except ValueError as exc:
            # Do not echo private content in the error message.
            raise ValueError(f"Invalid JSONL passage on line {line_no}") from exc
        if row.source_id in identifiers:
            raise ValueError(f"Duplicate source_id on line {line_no}")
        if len(row.text) > max_chars - 300:
            raise ValueError(f"Passage on line {line_no} exceeds the document character limit; split it into smaller passages")
        identifiers.add(row.source_id)
        rows.append(row)
        if len(rows) > max_documents:
            raise ValueError("Input exceeds the configured document limit")
    if not rows:
        raise ValueError("No passages supplied")
    return rows


def import_passages(store, cfg, run_id, rows):
    """Use one customer-authored passage per document, preserving the pseudonymous speaker."""
    for row in rows:
        url = f"local://{row.source_type}/{row.source_id}"
        # Isolate document IDs across imports so a corrected transcript cannot overwrite old evidence.
        did = stable_id("doc", cfg.name, run_id, row.source_id)
        post = Post(post_id=stable_id("post", did), author=row.participant_id, text=row.text,
                    published_at=row.published_at, url=url)
        doc = Document(doc_id=did, project=cfg.name, platform="first_party", url=url,
                       title=f"Authorised {row.source_type} passage", posts=[post],
                       published_at=row.published_at, retrieved_at=utcnow(),
                       status=RetrievalStatus.RETRIEVED, injection_flags=detect_injection(row.text))
        store.upsert_document(doc, run_id)
    store.set_stage(run_id, "discovery", "completed", detail={"local_import": len(rows)})
    store.set_stage(run_id, "retrieval", "completed", detail={"local_import": len(rows)})
    store.set_run_status(run_id, "paused")
