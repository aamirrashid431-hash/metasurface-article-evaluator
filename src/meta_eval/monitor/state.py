"""Persistent watchlist & deduplication state store for recurring scans."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from meta_eval.harvester.crossref import normalize_doi
from meta_eval.models import EvaluationReport, TriageTier


class WatchStatus(str, Enum):
    NEW = "NEW"
    SIMULATING = "SIMULATING"
    CONFIRMED = "CONFIRMED"
    DRAFTED = "DRAFTED"
    SKIPPED = "SKIPPED"
    PUBLISHED = "PUBLISHED"


class WatchEntry(BaseModel):
    paper_id: str
    doi: Optional[str] = None
    title: str
    journal: Optional[str] = None
    year: Optional[int] = None
    band: str = "unknown"
    triage_tier: TriageTier = TriageTier.PASS
    total_score: float = 0.0
    triggered_rules: list[str] = Field(default_factory=list)
    has_existing_comment: bool = False
    status: WatchStatus = WatchStatus.NEW
    first_seen_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    notes: str = ""


class WatchlistData(BaseModel):
    version: int = 1
    last_run_at: Optional[str] = None
    total_runs: int = 0
    entries: dict[str, WatchEntry] = Field(default_factory=dict)


class WatchlistStore:
    """JSON-backed incremental state store preventing duplicate triage across weekly scans."""

    def __init__(self, path: Path = Path(".meta_eval_state.json")) -> None:
        self.path = path
        self.data = self._load()

    def _load(self) -> WatchlistData:
        if self.path.exists():
            return WatchlistData.model_validate(json.loads(self.path.read_text(encoding="utf-8")))
        return WatchlistData()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data.model_dump(mode="json"), indent=2), encoding="utf-8")

    def _canonical_key(self, paper_id: str, doi: str | None = None) -> str:
        norm = normalize_doi(doi) or normalize_doi(paper_id)
        return norm or paper_id.strip().lower()

    def is_seen(self, paper_id: str, doi: str | None = None) -> bool:
        return self._canonical_key(paper_id, doi) in self.data.entries

    def record_reports(self, reports: list[EvaluationReport]) -> tuple[list[EvaluationReport], int]:
        """Record newly seen reports into the watchlist; return (new_reports, skipped_duplicates)."""
        new_reports: list[EvaluationReport] = []
        skipped = 0
        now = datetime.now(timezone.utc).isoformat()

        for rep in reports:
            key = self._canonical_key(rep.paper.paper_id, rep.paper.doi)
            if key in self.data.entries:
                skipped += 1
                continue

            initial_status = (
                WatchStatus.SKIPPED
                if (rep.paper.has_existing_comment or rep.triage_tier == TriageTier.PASS)
                else WatchStatus.NEW
            )
            self.data.entries[key] = WatchEntry(
                paper_id=rep.paper.paper_id,
                doi=rep.paper.doi,
                title=rep.paper.title,
                journal=rep.paper.journal,
                year=rep.paper.year,
                band=rep.design.band.value,
                triage_tier=rep.triage_tier,
                total_score=rep.total_score,
                triggered_rules=sorted({f.rule_id for f in rep.findings}),
                has_existing_comment=rep.paper.has_existing_comment,
                status=initial_status,
                first_seen_at=now,
                updated_at=now,
            )
            new_reports.append(rep)

        self.data.last_run_at = now
        self.data.total_runs += 1
        self.save()
        return new_reports, skipped

    def update_status(self, paper_id_or_doi: str, status: WatchStatus, notes: str | None = None) -> WatchEntry:
        key = self._canonical_key(paper_id_or_doi)
        if key not in self.data.entries:
            raise KeyError(f"Paper '{paper_id_or_doi}' not found in watchlist {self.path}.")
        entry = self.data.entries[key]
        entry.status = status
        if notes is not None:
            entry.notes = notes
        entry.updated_at = datetime.now(timezone.utc).isoformat()
        self.save()
        return entry

    def list_entries(
        self,
        *,
        status: WatchStatus | None = None,
        min_tier: TriageTier | None = None,
    ) -> list[WatchEntry]:
        tier_rank = {
            TriageTier.HIGH_PRIORITY: 0,
            TriageTier.REVIEW: 1,
            TriageTier.LOW_RISK: 2,
            TriageTier.PASS: 3,
        }
        items = list(self.data.entries.values())
        if status is not None:
            items = [e for e in items if e.status == status]
        if min_tier is not None:
            cutoff = tier_rank[min_tier]
            items = [e for e in items if tier_rank[e.triage_tier] <= cutoff]
        items.sort(key=lambda e: (-e.total_score, e.title))
        return items
