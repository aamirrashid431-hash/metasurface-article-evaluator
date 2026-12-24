"""Domain configuration: microwave & THz queries, journal Comment policies, and triage thresholds."""

from __future__ import annotations

from meta_eval.models import FrequencyBand, JournalCommentPolicy

# Default OpenAlex search queries targeting both microwave and THz metasurface absorbers/polarizers
BAND_QUERIES: dict[FrequencyBand, list[str]] = {
    FrequencyBand.MICROWAVE: [
        '"metamaterial absorber" microwave broadband',
        '"metasurface absorber" ultrathin broadband',
        '"radar absorber" metamaterial ultrathin',
        '"metamaterial absorber" single-layer broadband',
    ],
    FrequencyBand.TERAHERTZ: [
        '"metamaterial absorber" terahertz perfect',
        '"metasurface absorber" terahertz dual-band',
        '"terahertz" "metamaterial absorber" ultrathin',
        '"terahertz" "perfect absorber" asymmetric',
    ],
}

# Known journal policies for publishing Comment articles (helps prioritize actionable targets)
JOURNAL_POLICIES: dict[str, JournalCommentPolicy] = {
    "symmetry": JournalCommentPolicy(
        journal_name="Symmetry",
        publisher="MDPI",
        accepts_comments=True,
        comment_window_months=None,
        notes="MDPI accepts Comment articles on previously published Symmetry papers (including multi-year gaps).",
    ),
    "materials": JournalCommentPolicy(
        journal_name="Materials",
        publisher="MDPI",
        accepts_comments=True,
        comment_window_months=None,
        notes="MDPI Materials regularly publishes Comment & Reply articles on metasurface absorbers.",
    ),
    "sensors": JournalCommentPolicy(
        journal_name="Sensors",
        publisher="MDPI",
        accepts_comments=True,
        comment_window_months=None,
        notes="MDPI Sensors accepts technical Comment articles.",
    ),
    "photonics": JournalCommentPolicy(
        journal_name="Photonics",
        publisher="MDPI",
        accepts_comments=True,
        comment_window_months=None,
        notes="MDPI Photonics accepts technical Comment articles.",
    ),
    "applied sciences": JournalCommentPolicy(
        journal_name="Applied Sciences",
        publisher="MDPI",
        accepts_comments=True,
        comment_window_months=None,
        notes="MDPI Applied Sciences accepts Comment articles.",
    ),
    "electronics": JournalCommentPolicy(
        journal_name="Electronics",
        publisher="MDPI",
        accepts_comments=True,
        comment_window_months=None,
        notes="MDPI Electronics accepts Comment articles.",
    ),
    "waves in random and complex media": JournalCommentPolicy(
        journal_name="Waves in Random and Complex Media",
        publisher="Taylor & Francis",
        accepts_comments=True,
        comment_window_months=None,
        notes="Accepts technical Comments (e.g. Zafar, Rashid et al. 2021).",
    ),
    "journal of applied physics": JournalCommentPolicy(
        journal_name="Journal of Applied Physics",
        publisher="AIP Publishing",
        accepts_comments=True,
        comment_window_months=None,
        notes="AIP JAP regularly publishes Comments on metamaterial absorber discrepancies.",
    ),
    "applied physics letters": JournalCommentPolicy(
        journal_name="Applied Physics Letters",
        publisher="AIP Publishing",
        accepts_comments=True,
        comment_window_months=12,
        notes="APL typically prefers Comments within 1 year of original publication.",
    ),
    "scientific reports": JournalCommentPolicy(
        journal_name="Scientific Reports",
        publisher="Springer Nature",
        accepts_comments=True,
        comment_window_months=None,
        notes="Accepts Matters Arising submissions challenging published results.",
    ),
    "plos one": JournalCommentPolicy(
        journal_name="PLOS ONE",
        publisher="PLOS",
        accepts_comments=True,
        comment_window_months=None,
        notes="Accepts Formal Comments and post-publication critiques.",
    ),
    "optics express": JournalCommentPolicy(
        journal_name="Optics Express",
        publisher="Optica",
        accepts_comments=True,
        comment_window_months=None,
        notes="Optica journals publish Comment & Reply pairs.",
    ),
    "ieee access": JournalCommentPolicy(
        journal_name="IEEE Access",
        publisher="IEEE",
        accepts_comments=True,
        comment_window_months=None,
        notes="Accepts Comments on published IEEE Access articles.",
    ),
    "ieee antennas and wireless propagation letters": JournalCommentPolicy(
        journal_name="IEEE Antennas and Wireless Propagation Letters",
        publisher="IEEE",
        accepts_comments=True,
        comment_window_months=12,
        notes="Strict technical Comment format; check recent editor window.",
    ),
    "results in physics": JournalCommentPolicy(
        journal_name="Results in Physics",
        publisher="Elsevier",
        accepts_comments=True,
        comment_window_months=None,
        notes="High-volume OA metasurface venue; accepts Letters/Comments.",
    ),
    "physica scripta": JournalCommentPolicy(
        journal_name="Physica Scripta",
        publisher="IOP Publishing",
        accepts_comments=True,
        comment_window_months=None,
        notes="IOP journals accept Comment manuscripts.",
    ),
}

# Triage score thresholds (0..100)
TRIAGE_HIGH_PRIORITY_THRESHOLD = 55.0
TRIAGE_REVIEW_THRESHOLD = 28.0
TRIAGE_LOW_RISK_THRESHOLD = 10.0


def lookup_journal_policy(journal_name: str | None) -> JournalCommentPolicy | None:
    if not journal_name:
        return None
    key = journal_name.strip().lower()
    if key in JOURNAL_POLICIES:
        return JOURNAL_POLICIES[key]
    for known_key, policy in JOURNAL_POLICIES.items():
        if known_key in key or key in known_key:
            return policy
    return JournalCommentPolicy(
        journal_name=journal_name,
        publisher="Unknown",
        accepts_comments=True,
        comment_window_months=None,
        notes="Verify journal's Comment / Letter-to-Editor guidelines before drafting.",
    )
