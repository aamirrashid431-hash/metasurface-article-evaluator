"""Unit tests for OpenAlex/Crossref helpers, Comment filtering, and journal policies."""

from __future__ import annotations

from meta_eval.config import lookup_journal_policy
from meta_eval.harvester.crossref import (
    infer_band_from_text,
    infer_xml_url,
    is_comment_or_erratum_title,
    normalize_doi,
)
from meta_eval.harvester.openalex import parse_openalex_work, reconstruct_abstract
from meta_eval.models import FrequencyBand


def test_doi_normalization_and_comment_detection():
    assert normalize_doi("https://doi.org/10.3390/SYM16040445") == "10.3390/sym16040445"
    assert normalize_doi("doi: 10.1080/17455030.2020.1869350.") == "10.1080/17455030.2020.1869350"
    assert is_comment_or_erratum_title("Comment on Lu et al. Ultrathin Terahertz Absorber") is True
    assert is_comment_or_erratum_title("Ultrathin Terahertz Dual-Band Perfect Metamaterial Absorber") is False


def test_xml_url_inference_and_journal_policy():
    assert infer_xml_url("10.3390/sym10070293", "https://www.mdpi.com/2073-8994/10/7/293") == (
        "https://www.mdpi.com/2073-8994/10/7/293/xml"
    )
    assert "journals.plos.org" in (infer_xml_url("10.1371/journal.pone.0353606") or "")
    policy = lookup_journal_policy("Symmetry")
    assert policy is not None and policy.publisher == "MDPI" and policy.accepts_comments is True


def test_openalex_abstract_reconstruction_and_parsing():
    inv = {"Ultrathin": [0], "terahertz": [1], "absorber": [2]}
    assert reconstruct_abstract(inv) == "Ultrathin terahertz absorber"
    assert infer_band_from_text("Broadband Ku-band microwave absorber") == FrequencyBand.MICROWAVE
    assert infer_band_from_text("Dual-band THz metamaterial absorber") == FrequencyBand.TERAHERTZ

    work = {
        "id": "https://openalex.org/W12345",
        "doi": "https://doi.org/10.3390/sym10070293",
        "display_name": "Ultrathin Terahertz Dual-Band Perfect Metamaterial Absorber",
        "publication_year": 2018,
        "abstract_inverted_index": inv,
        "primary_location": {
            "landing_page_url": "https://www.mdpi.com/2073-8994/10/7/293",
            "source": {"display_name": "Symmetry", "host_organization_name": "MDPI"},
        },
        "open_access": {"is_oa": True, "oa_url": "https://www.mdpi.com/2073-8994/10/7/293/pdf"},
    }
    rec = parse_openalex_work(work)
    assert rec.doi == "10.3390/sym10070293"
    assert rec.band_hint == FrequencyBand.TERAHERTZ
    assert rec.xml_url == "https://www.mdpi.com/2073-8994/10/7/293/xml"
    assert rec.journal_policy is not None and rec.journal_policy.publisher == "MDPI"
