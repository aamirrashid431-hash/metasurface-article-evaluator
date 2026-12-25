"""Stage 5: Editorial guardrails, eligibility checks, and collegial tone validator for Comment manuscripts."""

from __future__ import annotations

import datetime
import re
from pydantic import BaseModel, Field

from meta_eval.models import EvaluationReport

# Words that should never appear in an objective, collegial scientific Comment manuscript
NON_COLLEGIAL_TERMS: tuple[str, ...] = (
    "faked",
    "fake",
    "fraud",
    "fraudulent",
    "fabricated data",
    "cheated",
    "cheating",
    "dishonest",
    "plagiarized",
    "scam",
    "malicious",
)


class EditorialCheckResult(BaseModel):
    eligible: bool = True
    warnings: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    checklist: list[str] = Field(default_factory=list)


def check_comment_eligibility(
    report: EvaluationReport,
    *,
    current_year: int | None = None,
    has_commercial_confirmation: bool = False,
) -> EditorialCheckResult:
    """Validate whether a target article is eligible and ready for Comment drafting."""
    year_now = current_year or datetime.datetime.now(datetime.timezone.utc).year
    warnings: list[str] = []
    blockers: list[str] = []

    p = report.paper
    if p.is_comment_or_erratum:
        blockers.append("Target article is itself a Comment, Reply, or Erratum.")

    if p.has_existing_comment:
        dois = ", ".join(p.existing_comment_dois) or "existing Comment"
        blockers.append(f"Target article already has a published Comment/Erratum ({dois}).")

    if p.journal_policy:
        if not p.journal_policy.accepts_comments:
            warnings.append(f"Journal '{p.journal_policy.journal_name}' may not accept formal Comment articles.")
        if p.journal_policy.comment_window_months and p.year:
            age_months = (year_now - p.year) * 12
            if age_months > p.journal_policy.comment_window_months:
                warnings.append(
                    f"Journal '{p.journal_policy.journal_name}' typically enforces a "
                    f"{p.journal_policy.comment_window_months}-month Comment window; paper is from {p.year} "
                    f"(~{age_months} months old)."
                )

    if not has_commercial_confirmation:
        warnings.append(
            "Pre-submission requirement: Confirm all SD-MoM pre-simulation discrepancies independently in "
            "a commercial full-wave solver (CST Studio Suite / ANSYS HFSS with dual-mode Floquet ports) "
            "before submitting the Comment manuscript."
        )

    checklist = [
        "[ ] Verify exact unit-cell dimensions from the original paper's Figure 1 and parameter table.",
        "[ ] Re-simulate in CST Studio Suite or ANSYS HFSS using Periodic Unit-Cell boundaries and TE00+TM00 Floquet ports.",
        "[ ] Confirm co-polarized (R_yy/R_xx) and cross-polarized (R_xy/R_yx) reflection curves match the reported co-only curve.",
        "[ ] Verify substrate loss tangent (tan_d sweep: lossless vs. realistic commercial lossy substrate).",
        "[ ] Check u-v orthogonal axis magnitude and phase difference (Delta phi ~ +/-180 deg) if PCR is elevated.",
        "[ ] Verify journal Comment word/figure limits and formatting instructions.",
        "[ ] Review tone to ensure strictly objective, collegial, reproducible technical critique.",
    ]

    return EditorialCheckResult(
        eligible=len(blockers) == 0,
        warnings=warnings,
        blockers=blockers,
        checklist=checklist,
    )


def audit_collegial_tone(text: str) -> list[str]:
    """Return any non-collegial or accusatory terms found in a draft manuscript."""
    low = text.lower()
    hits: list[str] = []
    for term in NON_COLLEGIAL_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", low):
            hits.append(term)
    return hits
