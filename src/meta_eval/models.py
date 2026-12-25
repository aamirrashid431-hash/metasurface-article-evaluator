"""Core Pydantic data models for harvesting, extraction, and physics evaluation."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class FrequencyBand(str, Enum):
    MICROWAVE = "microwave"  # ~0.3 GHz – 300 GHz (primarily 1–100 GHz)
    TERAHERTZ = "terahertz"  # ~0.1 THz – 30 THz
    OPTICAL = "optical"      # > 30 THz
    UNKNOWN = "unknown"


class DeviceType(str, Enum):
    ABSORBER = "absorber"
    POLARIZER = "polarizer"
    FSS = "fss"
    ASYMMETRIC_TRANSMISSION = "asymmetric_transmission"
    CODING_METASURFACE = "coding_metasurface"
    UNKNOWN = "unknown"


class SymmetryClass(str, Enum):
    C4_OR_ISOTROPIC = "c4_or_isotropic"          # 4-fold rotational or x/y mirror symmetric
    MIRROR_XY = "mirror_xy"                      # Symmetric about x and y axes (no cross-pol at normal incidence)
    ASYMMETRIC_ANISOTROPIC = "asymmetric"        # L-shape, offset split-ring, diagonal, chiral, H-offset, etc.
    UNKNOWN = "unknown"


class BoundaryConditionType(str, Enum):
    UNIT_CELL_FLOQUET = "unit_cell_floquet"
    PEC_PMC_WAVEGUIDE = "pec_pmc_waveguide"
    PERIODIC_UNKNOWN_PORT = "periodic_unknown_port"
    UNKNOWN = "unknown"


class AbsorptivityFormulaType(str, Enum):
    FULL_CO_AND_CROSS = "full_co_and_cross"      # Includes |R_co|^2 + |R_cr|^2 (+ T terms)
    CO_ONLY_S11 = "co_only_s11"                  # A = 1 - |S11|^2 (- |S21|^2), omits cross-pol
    UNKNOWN = "unknown"


class Severity(str, Enum):
    CRITICAL = "critical"    # Hard physical violation (e.g., Rozanov limit, lossless PEC paradox)
    HIGH = "high"            # Classic simulation bug signature (e.g., asymmetric cell + co-only A + no resistors)
    MEDIUM = "medium"        # Suspicious modeling choice (e.g., grating lobes, questionable material regime)
    LOW = "low"              # Minor missing info or reproducibility warning
    INFO = "info"            # Neutral verification note / passed check


class TriageTier(str, Enum):
    HIGH_PRIORITY = "HIGH_PRIORITY"      # Strong candidate for immediate re-simulation & potential Comment
    REVIEW = "REVIEW"                    # Suspicious signals; inspect figures/setup before re-simulating
    LOW_RISK = "LOW_RISK"                # Minor notes only; likely physically plausible
    PASS = "PASS"                        # No physics or methodological red flags triggered


class JournalCommentPolicy(BaseModel):
    journal_name: str
    publisher: str = "Unknown"
    accepts_comments: bool = True
    comment_window_months: Optional[int] = None  # None = no strict published cutoff
    notes: str = ""


class PaperRecord(BaseModel):
    """Metadata harvested from OpenAlex / Crossref / publisher feeds."""

    paper_id: str = Field(..., description="Canonical identifier (usually normalized DOI or OpenAlex ID)")
    doi: Optional[str] = None
    title: str
    authors: list[str] = Field(default_factory=list)
    year: Optional[int] = None
    publication_date: Optional[str] = None
    journal: Optional[str] = None
    issns: list[str] = Field(default_factory=list)
    publisher: Optional[str] = None
    wos_indexed: bool = False
    wos_edition: Optional[str] = None  # "SCIE" | "ESCI" | "DELISTED" | "ON_HOLD" | "NOT_INDEXED"
    impact_factor: Optional[float] = None
    abstract: Optional[str] = None
    url: Optional[str] = None
    oa_pdf_url: Optional[str] = None
    xml_url: Optional[str] = None
    is_open_access: bool = False
    cited_by_count: int = 0
    band_hint: FrequencyBand = FrequencyBand.UNKNOWN
    has_existing_comment: bool = False
    existing_comment_dois: list[str] = Field(default_factory=list)
    is_comment_or_erratum: bool = False
    journal_policy: Optional[JournalCommentPolicy] = None
    source: str = "manual"


class CurvePoint(BaseModel):
    freq_ghz: float
    value: float


class ExtractedDesign(BaseModel):
    """Structured electromagnetic design parameters extracted from a paper."""

    device_type: DeviceType = DeviceType.ABSORBER
    band: FrequencyBand = FrequencyBand.UNKNOWN

    # Frequency claims normalized to GHz (1 THz = 1000 GHz)
    freq_min_ghz: Optional[float] = Field(None, description="Lower bound of operating band in GHz")
    freq_max_ghz: Optional[float] = Field(None, description="Upper bound of operating band in GHz")
    resonance_freqs_ghz: list[float] = Field(default_factory=list)
    claimed_absorption_min: Optional[float] = Field(
        None, ge=0.0, le=1.5, description="Claimed absorption level across band (0..1, e.g. 0.90)"
    )
    claimed_peak_absorption: Optional[float] = Field(
        None, ge=0.0, le=1.5, description="Peak claimed absorption (0..1, e.g. 0.99)"
    )
    claimed_angular_stability_deg: Optional[float] = Field(
        None, ge=0.0, le=90.0, description="Max incidence angle claimed stable (degrees)"
    )

    # Geometry normalized to millimeters (1 um = 1e-3 mm, 1 nm = 1e-6 mm)
    periodicity_x_mm: Optional[float] = Field(None, gt=0.0)
    periodicity_y_mm: Optional[float] = Field(None, gt=0.0)
    total_thickness_mm: Optional[float] = Field(None, gt=0.0)
    layer_count: Optional[int] = Field(None, ge=1)
    has_metal_ground_plane: Optional[bool] = True
    ground_thickness_mm: Optional[float] = Field(None, gt=0.0)
    symmetry_class: SymmetryClass = SymmetryClass.UNKNOWN
    geometry_keywords: list[str] = Field(default_factory=list)

    # Materials & loss mechanisms
    substrate_material: Optional[str] = None
    substrate_er: Optional[float] = Field(None, gt=0.0)
    substrate_tan_d: Optional[float] = Field(None, ge=0.0)
    substrate_mu_r: float = Field(1.0, gt=0.0, description="Static relative permeability (1.0 for non-magnetic)")
    metal_material: Optional[str] = None
    metal_is_pec: Optional[bool] = None
    metal_conductivity_s_m: Optional[float] = Field(None, gt=0.0)
    has_lumped_resistors: bool = False
    has_resistive_sheet: bool = False  # ITO, resistive ink, graphene, VO2, water, etc.
    uses_magnetic_absorber: bool = False

    # Simulation & validation details
    solver: Optional[str] = None
    boundary_conditions: BoundaryConditionType = BoundaryConditionType.UNKNOWN
    absorptivity_formula: AbsorptivityFormulaType = AbsorptivityFormulaType.UNKNOWN
    mentions_cross_pol: bool = False
    reports_pcr: bool = False
    floquet_modes_mentioned: Optional[int] = None
    has_experimental_measurement: Optional[bool] = None

    # Optional digitized curve points for exact integral / passivity checks
    s11_db_curve: list[CurvePoint] = Field(default_factory=list)
    absorption_curve: list[CurvePoint] = Field(default_factory=list)
    r_co_curve: list[CurvePoint] = Field(default_factory=list)
    r_cross_curve: list[CurvePoint] = Field(default_factory=list)

    # Traceability
    extraction_method: str = "heuristic"
    extraction_confidence: float = Field(0.5, ge=0.0, le=1.0)
    evidence_snippets: dict[str, str] = Field(default_factory=dict)


class RuleFinding(BaseModel):
    """Single deterministic physics or methodology check result."""

    rule_id: str
    rule_name: str
    severity: Severity
    score_contribution: float = Field(0.0, ge=0.0, le=100.0)
    summary: str
    details: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)


class EvaluationReport(BaseModel):
    """Complete evaluation output for one published article."""

    paper: PaperRecord
    design: ExtractedDesign
    findings: list[RuleFinding] = Field(default_factory=list)
    total_score: float = Field(0.0, ge=0.0, le=100.0)
    triage_tier: TriageTier = TriageTier.PASS
    recommended_actions: list[str] = Field(default_factory=list)
    evaluated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
