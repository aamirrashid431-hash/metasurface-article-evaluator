"""Stage 3: Deterministic EM Physics Rule Engine orchestrator."""

from __future__ import annotations

from meta_eval.config import (
    TRIAGE_HIGH_PRIORITY_THRESHOLD,
    TRIAGE_LOW_RISK_THRESHOLD,
    TRIAGE_REVIEW_THRESHOLD,
)
from meta_eval.models import (
    EvaluationReport,
    ExtractedDesign,
    PaperRecord,
    RuleFinding,
    Severity,
    TriageTier,
)
from meta_eval.physics.consistency import check_consistency_and_methodology
from meta_eval.physics.crosspol import check_cross_polarization_errors
from meta_eval.physics.diffraction import check_grating_lobes
from meta_eval.physics.materials import check_material_sanity
from meta_eval.physics.rozanov import check_rozanov_limit


def _classify_tier(total_score: float, findings: list[RuleFinding]) -> TriageTier:
    has_critical = any(f.severity == Severity.CRITICAL for f in findings)
    if has_critical or total_score >= TRIAGE_HIGH_PRIORITY_THRESHOLD:
        return TriageTier.HIGH_PRIORITY
    if total_score >= TRIAGE_REVIEW_THRESHOLD:
        return TriageTier.REVIEW
    if total_score >= TRIAGE_LOW_RISK_THRESHOLD:
        return TriageTier.LOW_RISK
    return TriageTier.PASS


def _build_recommendations(paper: PaperRecord, findings: list[RuleFinding], tier: TriageTier) -> list[str]:
    if paper.has_existing_comment:
        return [
            f"Skip Comment drafting: an existing Comment/Erratum already cites this paper ({', '.join(paper.existing_comment_dois)})."
        ]

    rule_ids = {f.rule_id for f in findings}
    recs: list[str] = []

    if "SIM-001" in rule_ids or "SIM-002" in rule_ids or "SIM-003" in rule_ids:
        recs.append(
            "Re-simulate unit cell in CST/HFSS with periodic Unit-Cell boundaries and dual-mode Floquet ports "
            "(TE00 + TM00) to extract both R_co (R_yy/R_xx) and R_cross (R_xy/R_yx), compute true A(w) and PCR, "
            "and perform u-v orthogonal axis magnitude/phase decomposition."
        )
    if "PHYS-001" in rule_ids:
        recs.append(
            "Verify exact substrate thickness and digitize reported |S11| to compute the exact Rozanov integral; "
            "a violation >1.05x confirms a fundamental causal impossibility in the reported non-magnetic absorber."
        )
    if "MAT-001" in rule_ids or "MAT-002" in rule_ids:
        recs.append(
            "Re-simulate with realistic frequency-appropriate loss tangent (tan_d sweep) and physical dispersion "
            "(e.g., lossy substrate vs ideal lossless substrate) to quantify degradation at resonance."
        )
    if "PHYS-002" in rule_ids:
        recs.append(
            "Enable higher-order Floquet modes (m,n != 0,0) in CST/HFSS to verify whether power scattered into "
            "grating lobes was misattributed to absorption."
        )
    if "MAT-003" in rule_ids:
        recs.append(
            "Enable port 2 (transmission) in full-wave re-simulation to check non-zero |T_co|^2 + |T_cr|^2 "
            "leakage through the thin metallic ground plane."
        )

    if tier == TriageTier.HIGH_PRIORITY and not recs:
        recs.append("Prioritize for full-wave re-simulation and verification before considering a Comment manuscript.")
    elif tier == TriageTier.PASS:
        recs.append("No physics or simulation red flags triggered; no action needed.")

    return recs


def evaluate_design(paper: PaperRecord, design: ExtractedDesign) -> EvaluationReport:
    """Run all deterministic EM physics & methodology checks and return a scored EvaluationReport."""
    physics_findings: list[RuleFinding] = []
    physics_findings.extend(check_rozanov_limit(design))
    physics_findings.extend(check_cross_polarization_errors(design))
    physics_findings.extend(check_material_sanity(design))
    physics_findings.extend(check_grating_lobes(design))

    prior_score = sum(f.score_contribution for f in physics_findings)
    consistency_findings = check_consistency_and_methodology(design, prior_physics_score=prior_score)

    all_findings = physics_findings + consistency_findings
    severity_rank = {
        Severity.CRITICAL: 0,
        Severity.HIGH: 1,
        Severity.MEDIUM: 2,
        Severity.LOW: 3,
        Severity.INFO: 4,
    }
    all_findings.sort(key=lambda f: (severity_rank[f.severity], -f.score_contribution))

    total_score = round(min(100.0, sum(f.score_contribution for f in all_findings)), 1)
    tier = _classify_tier(total_score, all_findings)
    recommendations = _build_recommendations(paper, all_findings, tier)

    return EvaluationReport(
        paper=paper,
        design=design,
        findings=all_findings,
        total_score=total_score,
        triage_tier=tier,
        recommended_actions=recommendations,
    )
