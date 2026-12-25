"""Stage 5: Human-in-the-loop Comment manuscript drafting and editorial guardrails."""

from meta_eval.drafter.editorial import (
    EditorialCheckResult,
    audit_collegial_tone,
    check_comment_eligibility,
)
from meta_eval.drafter.latex import (
    DraftBundle,
    build_bibtex,
    generate_comment_draft_bundle,
    infer_template_from_journal,
    render_comment_latex,
    render_cover_letter,
)

__all__ = [
    "EditorialCheckResult",
    "audit_collegial_tone",
    "check_comment_eligibility",
    "DraftBundle",
    "build_bibtex",
    "generate_comment_draft_bundle",
    "infer_template_from_journal",
    "render_comment_latex",
    "render_cover_letter",
]
