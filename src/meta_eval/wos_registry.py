"""Curated Web of Science (SCIE / ESCI) & Clarivate JIF registry for metasurface/EM journals.

Tracks:
  - Active SCIE & ESCI journals with official Clarivate Journal Impact Factor (JIF)
  - Print / Online ISSNs for unambiguous matching
  - Explicitly delisted, on-hold, or conference-proceedings venues to block automatically
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

WoSEdition = Literal["SCIE", "ESCI", "DELISTED", "ON_HOLD", "NOT_INDEXED"]


class WoSJournalEntry(BaseModel):
    journal_name: str
    publisher: str
    issns: list[str] = Field(default_factory=list)
    wos_edition: WoSEdition = "SCIE"
    impact_factor: Optional[float] = None  # Official Clarivate JIF (latest JCR)
    jcr_year: int = 2025
    accepts_comments: bool = True
    comment_window_months: Optional[int] = None
    notes: str = ""

    @property
    def has_active_wos_if(self) -> bool:
        return self.wos_edition in ("SCIE", "ESCI") and (self.impact_factor is not None and self.impact_factor > 0.0)


# Verified active Web of Science journals (SCIE & ESCI with Clarivate JIF) relevant to microwave/THz metasurfaces,
# plus explicit delisted/non-WoS exclusions so compromised venues are never silently admitted.
WOS_JOURNAL_ENTRIES: list[WoSJournalEntry] = [
    # --- IOP Publishing ---
    WoSJournalEntry(
        journal_name="Physica Scripta",
        publisher="IOP Publishing",
        issns=["0031-8949", "1402-4896"],
        wos_edition="SCIE",
        impact_factor=2.6,
        notes="IOP SCIE journal; accepts technical Comment manuscripts.",
    ),
    WoSJournalEntry(
        journal_name="Journal of Physics D: Applied Physics",
        publisher="IOP Publishing",
        issns=["0022-3727", "1361-6463"],
        wos_edition="SCIE",
        impact_factor=3.1,
        notes="IOP SCIE applied physics journal; accepts Comments.",
    ),
    WoSJournalEntry(
        journal_name="Materials Research Express",
        publisher="IOP Publishing",
        issns=["2053-1591"],
        wos_edition="SCIE",
        impact_factor=2.5,
        notes="IOP SCIE open-access materials journal.",
    ),
    WoSJournalEntry(
        journal_name="Journal of Optics",
        publisher="IOP Publishing",
        issns=["2040-8978", "2040-8986"],
        wos_edition="SCIE",
        impact_factor=2.6,
        notes="IOP SCIE optics journal.",
    ),
    WoSJournalEntry(
        journal_name="Engineering Research Express",
        publisher="IOP Publishing",
        issns=["2631-8695"],
        wos_edition="ESCI",
        impact_factor=1.8,
        notes="IOP ESCI journal with official Clarivate JIF.",
    ),
    # --- MDPI ---
    WoSJournalEntry(
        journal_name="Symmetry",
        publisher="MDPI",
        issns=["2073-8994"],
        wos_edition="SCIE",
        impact_factor=2.2,
        notes="MDPI SCIE journal; accepts Comment articles (e.g. Ullah & Rashid 2024).",
    ),
    WoSJournalEntry(
        journal_name="Materials",
        publisher="MDPI",
        issns=["1996-1944"],
        wos_edition="SCIE",
        impact_factor=3.1,
        notes="MDPI SCIE journal; regularly publishes Comment & Reply articles.",
    ),
    WoSJournalEntry(
        journal_name="Sensors",
        publisher="MDPI",
        issns=["1424-8220"],
        wos_edition="SCIE",
        impact_factor=3.4,
        notes="MDPI SCIE journal; accepts technical Comment articles.",
    ),
    WoSJournalEntry(
        journal_name="Photonics",
        publisher="MDPI",
        issns=["2304-6732"],
        wos_edition="SCIE",
        impact_factor=2.1,
        notes="MDPI SCIE journal; accepts technical Comment articles.",
    ),
    WoSJournalEntry(
        journal_name="Applied Sciences",
        publisher="MDPI",
        issns=["2076-3417"],
        wos_edition="SCIE",
        impact_factor=2.5,
        notes="MDPI SCIE journal; accepts Comment articles.",
    ),
    WoSJournalEntry(
        journal_name="Electronics",
        publisher="MDPI",
        issns=["2079-9292"],
        wos_edition="SCIE",
        impact_factor=2.6,
        notes="MDPI SCIE journal; accepts Comment articles.",
    ),
    WoSJournalEntry(
        journal_name="Nanomaterials",
        publisher="MDPI",
        issns=["2079-4991"],
        wos_edition="SCIE",
        impact_factor=4.8,
        notes="MDPI SCIE Q2 nanomaterials journal.",
    ),
    WoSJournalEntry(
        journal_name="Biosensors",
        publisher="MDPI",
        issns=["2079-6374"],
        wos_edition="SCIE",
        impact_factor=6.2,
        notes="MDPI SCIE Q1 biosensors journal.",
    ),
    WoSJournalEntry(
        journal_name="Micromachines",
        publisher="MDPI",
        issns=["2072-666X"],
        wos_edition="SCIE",
        impact_factor=3.0,
        notes="MDPI SCIE micro/nanodevices journal.",
    ),
    WoSJournalEntry(
        journal_name="Telecom",
        publisher="MDPI",
        issns=["2673-4001"],
        wos_edition="ESCI",
        impact_factor=2.8,
        notes="MDPI ESCI journal with official Clarivate JIF.",
    ),
    # --- IEEE ---
    WoSJournalEntry(
        journal_name="IEEE Access",
        publisher="IEEE",
        issns=["2169-3536"],
        wos_edition="SCIE",
        impact_factor=3.4,
        notes="IEEE SCIE open-access journal; accepts Comments.",
    ),
    WoSJournalEntry(
        journal_name="IEEE Transactions on Antennas and Propagation",
        publisher="IEEE",
        issns=["0018-926X", "1558-2221"],
        wos_edition="SCIE",
        impact_factor=4.6,
        notes="Flagship IEEE SCIE electromagnetics journal; accepts Comments.",
    ),
    WoSJournalEntry(
        journal_name="IEEE Antennas and Wireless Propagation Letters",
        publisher="IEEE",
        issns=["1536-1225", "1548-5757"],
        wos_edition="SCIE",
        impact_factor=3.7,
        comment_window_months=12,
        notes="IEEE SCIE letters journal; strict Comment window.",
    ),
    WoSJournalEntry(
        journal_name="IEEE Transactions on Microwave Theory and Techniques",
        publisher="IEEE",
        issns=["0018-9480", "1557-9670"],
        wos_edition="SCIE",
        impact_factor=4.1,
        notes="IEEE SCIE microwave journal.",
    ),
    WoSJournalEntry(
        journal_name="IEEE Photonics Journal",
        publisher="IEEE",
        issns=["1943-0655"],
        wos_edition="SCIE",
        impact_factor=2.6,
        notes="IEEE SCIE open-access photonics journal.",
    ),
    WoSJournalEntry(
        journal_name="IEEE Sensors Journal",
        publisher="IEEE",
        issns=["1530-437X", "1558-1748"],
        wos_edition="SCIE",
        impact_factor=4.3,
        notes="IEEE SCIE sensors journal.",
    ),
    # --- AIP Publishing ---
    WoSJournalEntry(
        journal_name="Journal of Applied Physics",
        publisher="AIP Publishing",
        issns=["0021-8979", "1089-7550"],
        wos_edition="SCIE",
        impact_factor=2.7,
        notes="AIP SCIE journal; regularly publishes metamaterial absorber Comments.",
    ),
    WoSJournalEntry(
        journal_name="Applied Physics Letters",
        publisher="AIP Publishing",
        issns=["0003-6951", "1077-3118"],
        wos_edition="SCIE",
        impact_factor=3.5,
        comment_window_months=12,
        notes="AIP SCIE letters journal; prefers Comments within 12 months.",
    ),
    WoSJournalEntry(
        journal_name="AIP Advances",
        publisher="AIP Publishing",
        issns=["2158-3226"],
        wos_edition="SCIE",
        impact_factor=1.4,
        notes="AIP SCIE open-access physics journal.",
    ),
    # --- Optica ---
    WoSJournalEntry(
        journal_name="Optics Express",
        publisher="Optica",
        issns=["1094-4087"],
        wos_edition="SCIE",
        impact_factor=3.2,
        notes="Optica SCIE journal; publishes Comment & Reply pairs.",
    ),
    WoSJournalEntry(
        journal_name="Applied Optics",
        publisher="Optica",
        issns=["1559-128X", "2155-3165"],
        wos_edition="SCIE",
        impact_factor=1.7,
        notes="Optica SCIE journal.",
    ),
    WoSJournalEntry(
        journal_name="Optical Materials Express",
        publisher="Optica",
        issns=["2159-3930"],
        wos_edition="SCIE",
        impact_factor=2.6,
        notes="Optica SCIE open-access journal.",
    ),
    WoSJournalEntry(
        journal_name="Optics Letters",
        publisher="Optica",
        issns=["0146-9592", "1539-4794"],
        wos_edition="SCIE",
        impact_factor=3.1,
        notes="Optica SCIE letters journal.",
    ),
    # --- Springer Nature / PLOS / Taylor & Francis / Wiley / Elsevier / APS ---
    WoSJournalEntry(
        journal_name="Scientific Reports",
        publisher="Springer Nature",
        issns=["2045-2322"],
        wos_edition="SCIE",
        impact_factor=3.8,
        notes="Springer Nature SCIE journal; accepts Matters Arising.",
    ),
    WoSJournalEntry(
        journal_name="Plasmonics",
        publisher="Springer",
        issns=["1557-1955", "1557-1963"],
        wos_edition="SCIE",
        impact_factor=3.3,
        notes="Springer SCIE plasmonics & metasurface journal.",
    ),
    WoSJournalEntry(
        journal_name="Applied Physics A",
        publisher="Springer",
        issns=["0947-8396", "1432-0630"],
        wos_edition="SCIE",
        impact_factor=2.5,
        notes="Springer SCIE applied physics journal.",
    ),
    WoSJournalEntry(
        journal_name="Journal of Infrared, Millimeter, and Terahertz Waves",
        publisher="Springer",
        issns=["1866-6892", "1866-6906"],
        wos_edition="SCIE",
        impact_factor=1.7,
        notes="Springer SCIE THz journal.",
    ),
    WoSJournalEntry(
        journal_name="PLOS ONE",
        publisher="PLOS",
        issns=["1932-6203"],
        wos_edition="SCIE",
        impact_factor=2.9,
        notes="PLOS SCIE journal; accepts Formal Comments.",
    ),
    WoSJournalEntry(
        journal_name="Waves in Random and Complex Media",
        publisher="Taylor & Francis",
        issns=["1745-5030", "1745-5049"],
        wos_edition="SCIE",
        impact_factor=3.3,
        notes="Taylor & Francis SCIE journal; accepts Comments (e.g. Zafar, Rashid et al. 2021).",
    ),
    WoSJournalEntry(
        journal_name="Electromagnetics",
        publisher="Taylor & Francis",
        issns=["0272-6343", "1532-527X"],
        wos_edition="SCIE",
        impact_factor=0.8,
        notes="Taylor & Francis SCIE electromagnetics journal.",
    ),
    WoSJournalEntry(
        journal_name="Journal of Electromagnetic Waves and Applications",
        publisher="Taylor & Francis",
        issns=["0920-5071", "1569-3937"],
        wos_edition="SCIE",
        impact_factor=1.5,
        notes="Taylor & Francis SCIE electromagnetics journal.",
    ),
    WoSJournalEntry(
        journal_name="Microwave and Optical Technology Letters",
        publisher="Wiley",
        issns=["0895-2477", "1098-2760"],
        wos_edition="SCIE",
        impact_factor=1.1,
        notes="Wiley SCIE microwave & optics letters journal.",
    ),
    WoSJournalEntry(
        journal_name="Advanced Theory and Simulations",
        publisher="Wiley",
        issns=["2513-0390"],
        wos_edition="SCIE",
        impact_factor=3.2,
        notes="Wiley SCIE simulation & modeling journal.",
    ),
    WoSJournalEntry(
        journal_name="Advanced Optical Materials",
        publisher="Wiley",
        issns=["2195-1071"],
        wos_edition="SCIE",
        impact_factor=8.0,
        notes="Wiley SCIE high-impact optics journal.",
    ),
    WoSJournalEntry(
        journal_name="Results in Physics",
        publisher="Elsevier",
        issns=["2211-3797"],
        wos_edition="SCIE",
        impact_factor=4.4,
        notes="Elsevier SCIE open-access physics journal; accepts Letters/Comments.",
    ),
    WoSJournalEntry(
        journal_name="Optics Communications",
        publisher="Elsevier",
        issns=["0030-4018", "1873-0310"],
        wos_edition="SCIE",
        impact_factor=2.2,
        notes="Elsevier SCIE optics journal.",
    ),
    WoSJournalEntry(
        journal_name="Optics & Laser Technology",
        publisher="Elsevier",
        issns=["0030-3992", "1879-2545"],
        wos_edition="SCIE",
        impact_factor=4.6,
        notes="Elsevier SCIE Q1 optics journal.",
    ),
    WoSJournalEntry(
        journal_name="AEU - International Journal of Electronics and Communications",
        publisher="Elsevier",
        issns=["1434-8411", "1618-0399"],
        wos_edition="SCIE",
        impact_factor=3.0,
        notes="Elsevier SCIE RF/microwave journal.",
    ),
    WoSJournalEntry(
        journal_name="Diamond and Related Materials",
        publisher="Elsevier",
        issns=["0925-9635"],
        wos_edition="SCIE",
        impact_factor=4.3,
        notes="Elsevier SCIE materials journal.",
    ),
    WoSJournalEntry(
        journal_name="Physical Review Letters",
        publisher="APS",
        issns=["0031-9007", "1079-7114"],
        wos_edition="SCIE",
        impact_factor=8.1,
        notes="APS SCIE journal; publishes Comments.",
    ),
    WoSJournalEntry(
        journal_name="Physical Review Applied",
        publisher="APS",
        issns=["2331-7019"],
        wos_edition="SCIE",
        impact_factor=3.8,
        notes="APS SCIE applied physics journal.",
    ),
    # --- Explicitly Excluded: Delisted / On-Hold / Conference Series / Non-WoS ---
    WoSJournalEntry(
        journal_name="Optical and Quantum Electronics",
        publisher="Springer",
        issns=["0306-8919", "1572-817X"],
        wos_edition="DELISTED",
        impact_factor=None,
        accepts_comments=False,
        notes="Suppressed/Delisted by Clarivate Web of Science (2024 onward) with JIF=N/A following mass retractions.",
    ),
    WoSJournalEntry(
        journal_name="Journal of Physics: Conference Series",
        publisher="IOP Publishing",
        issns=["1742-6588", "1742-6596"],
        wos_edition="NOT_INDEXED",
        impact_factor=None,
        accepts_comments=False,
        notes="Conference proceedings series; not indexed in SCIE/ESCI and carries no Clarivate JIF.",
    ),
    WoSJournalEntry(
        journal_name="Communications in Physics",
        publisher="Vietnam Academy of Science and Technology",
        issns=["0868-3166", "2815-5947"],
        wos_edition="NOT_INDEXED",
        impact_factor=None,
        notes="Indexed in Scopus/DOAJ only; not in Web of Science Core Collection and carries no Clarivate JIF.",
    ),
    WoSJournalEntry(
        journal_name="Science, Technology, and Communication Journal",
        publisher="LSPRAR",
        issns=["2774-8782"],
        wos_edition="NOT_INDEXED",
        impact_factor=None,
        notes="National SINTA-3 journal; not indexed in Web of Science and carries no Clarivate JIF.",
    ),
    WoSJournalEntry(
        journal_name="Heliyon",
        publisher="Elsevier",
        issns=["2405-8440"],
        wos_edition="ON_HOLD",
        impact_factor=None,
        notes="Placed On Hold by Clarivate Web of Science.",
    ),
]


def _norm_issn(issn: str) -> str:
    s = issn.strip().upper().replace(" ", "")
    if len(s) == 8 and "-" not in s:
        return f"{s[:4]}-{s[4:]}"
    return s


def _norm_name(name: str) -> str:
    return " ".join(name.strip().lower().replace("&", "and").split())


_BY_ISSN: dict[str, WoSJournalEntry] = {}
_BY_NAME: dict[str, WoSJournalEntry] = {}
for _entry in WOS_JOURNAL_ENTRIES:
    _BY_NAME[_norm_name(_entry.journal_name)] = _entry
    for _issn in _entry.issns:
        _BY_ISSN[_norm_issn(_issn)] = _entry


def lookup_wos_journal(
    journal_name: str | None = None,
    issns: list[str] | None = None,
) -> WoSJournalEntry | None:
    """Look up a journal in the curated WoS/JCR registry by ISSN first, then normalized title."""
    for raw_issn in issns or []:
        hit = _BY_ISSN.get(_norm_issn(raw_issn))
        if hit is not None:
            return hit
    if journal_name:
        key = _norm_name(journal_name)
        if key in _BY_NAME:
            return _BY_NAME[key]
        # Handle slight publisher punctuation variants (e.g. "Applied Sciences-Basel")
        cleaned = key.replace("-basel", "").strip()
        if cleaned in _BY_NAME:
            return _BY_NAME[cleaned]
    return None


def meets_wos_criteria(
    journal_name: str | None = None,
    issns: list[str] | None = None,
    *,
    scie_only: bool = False,
    min_if: float = 0.0,
) -> bool:
    """Return True iff the journal is actively indexed in WoS Core Collection with an official JIF."""
    entry = lookup_wos_journal(journal_name, issns)
    if entry is None or not entry.has_active_wos_if:
        return False
    if scie_only and entry.wos_edition != "SCIE":
        return False
    if entry.impact_factor is None or entry.impact_factor < min_if:
        return False
    return True
