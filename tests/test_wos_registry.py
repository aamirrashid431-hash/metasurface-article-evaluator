"""Unit tests for Web of Science (SCIE/ESCI) & Clarivate JIF journal filtering."""

from __future__ import annotations

from meta_eval.wos_registry import lookup_wos_journal, meets_wos_criteria


def test_active_scie_journals_pass_both_wos_and_scie_filters():
    for journal, issn in [
        ("Physica Scripta", "1402-4896"),
        ("Symmetry", "2073-8994"),
        ("Applied Optics", "1559-128X"),
        ("Optical Materials Express", "2159-3930"),
        ("Advanced Theory and Simulations", "2513-0390"),
        ("Biosensors", "2079-6374"),
        ("Nanomaterials", "2079-4991"),
        ("Materials Research Express", "2053-1591"),
    ]:
        entry = lookup_wos_journal(journal, [issn])
        assert entry is not None and entry.wos_edition == "SCIE"
        assert entry.impact_factor is not None and entry.impact_factor > 0
        assert meets_wos_criteria(journal, [issn]) is True
        assert meets_wos_criteria(journal, [issn], scie_only=True) is True


def test_esci_journals_with_jif_distinguished_from_scie():
    for journal, issn in [
        ("Telecom", "2673-4001"),
        ("Engineering Research Express", "2631-8695"),
    ]:
        assert meets_wos_criteria(journal, [issn], scie_only=False) is True
        assert meets_wos_criteria(journal, [issn], scie_only=True) is False


def test_delisted_and_non_wos_journals_blocked():
    for journal, issn in [
        ("Optical and Quantum Electronics", "0306-8919"),
        ("Journal of Physics: Conference Series", "1742-6596"),
        ("Communications in Physics", "0868-3166"),
        ("Science, Technology, and Communication Journal", "2774-8782"),
        ("Heliyon", "2405-8440"),
        ("Unknown Unindexed Regional Journal", "9999-9999"),
    ]:
        assert meets_wos_criteria(journal, [issn]) is False
        assert meets_wos_criteria(journal, [issn], scie_only=True) is False


def test_min_if_threshold():
    # Physica Scripta IF=2.6, Applied Optics IF=1.7
    assert meets_wos_criteria("Physica Scripta", min_if=2.0) is True
    assert meets_wos_criteria("Applied Optics", min_if=2.0) is False
