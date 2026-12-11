from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from ..budget import BudgetManager
from ..config import ProjectConfig
from ..db import Store
from ..llm import LLMClient
from ..sources.base import SourceAdapter

log = logging.getLogger("mpi")


@dataclass
class Context:
    cfg: ProjectConfig
    store: Store
    run_id: str
    budget: BudgetManager
    llm: LLMClient
    embedder: Any
    sources: dict[str, SourceAdapter]  # by platform
    web: Optional[SourceAdapter]  # generic page fetcher
    search: Any  # SearchProvider or None
    mode: str = "live"
    notes: list[str] = field(default_factory=list)
    unavailable: dict[str, str] = field(default_factory=dict)

    def note(self, msg: str) -> None:
        log.info(msg)
        self.notes.append(msg)

    def adapter_for(self, platform: str) -> Optional[SourceAdapter]:
        return self.sources.get(platform) or self.web
