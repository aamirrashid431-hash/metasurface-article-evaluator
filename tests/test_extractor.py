"""Unit tests for JATS XML parsing and deterministic microwave/THz parameter extraction."""

from __future__ import annotations

import math

from meta_eval.extractor.heuristics import extract_design_heuristics, to_ghz, to_mm
from meta_eval.extractor.parser import ParsedDocument, parse_jats_xml
from meta_eval.models import (
    AbsorptivityFormulaType,
    FrequencyBand,
    SymmetryClass,
)


def test_unit_conversions():
    assert math.isclose(to_ghz(4.76, "THz"), 4760.0)
    assert math.isclose(to_ghz(500.0, "MHz"), 0.5)
    assert math.isclose(to_mm(40.0, "μm"), 0.04)
    assert math.isclose(to_mm(500.0, "nm"), 0.0005)
    assert math.isclose(to_mm(1.5, "cm"), 15.0)


def test_jats_xml_and_thz_extraction():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <article>
      <front>
        <article-meta>
          <title-group>
            <article-title>Ultrathin Terahertz Dual-Band Perfect Metamaterial Absorber Using Asymmetric Double-Split Rings Resonator</article-title>
          </title-group>
          <abstract>
            <p>A single-layer asymmetric double-split ring resonator on a lossless FR-4 substrate with thickness t1 = 7 um and Px = Py = 40 um achieves 98.6% and 98.5% absorption at 4.48 THz and 4.76 THz.</p>
          </abstract>
        </article-meta>
      </front>
      <body>
        <p>Simulated in CST Microwave Studio. Absorption is computed as A(w) = 1 - |S11|^2 - |S21|^2.</p>
      </body>
    </article>"""
    doc = parse_jats_xml(xml)
    design = extract_design_heuristics(doc)

    assert design.band == FrequencyBand.TERAHERTZ
    assert 4480.0 in design.resonance_freqs_ghz
    assert 4760.0 in design.resonance_freqs_ghz
    assert math.isclose(design.total_thickness_mm or 0.0, 0.007, rel_tol=1e-4)
    assert math.isclose(design.periodicity_x_mm or 0.0, 0.04, rel_tol=1e-4)
    assert design.substrate_material == "FR-4"
    assert design.substrate_tan_d == 0.0
    assert design.symmetry_class == SymmetryClass.ASYMMETRIC_ANISOTROPIC
    assert design.absorptivity_formula == AbsorptivityFormulaType.CO_ONLY_S11
    assert design.mentions_cross_pol is False


def test_microwave_broadband_extraction():
    doc = ParsedDocument(
        title="An ultrathin and broadband radar absorber using metamaterials",
        full_text=(
            "A single-layer double L-shaped asymmetric absorber with p = 8 mm and FR-4 thickness h = 1.6 mm "
            "(loss tangent 0.025) achieves more than 90% absorption from 11.07 to 23.36 GHz using A(w) = 1 - |S11|^2."
        ),
    )
    design = extract_design_heuristics(doc)
    assert design.band == FrequencyBand.MICROWAVE
    assert math.isclose(design.freq_min_ghz or 0.0, 11.07)
    assert math.isclose(design.freq_max_ghz or 0.0, 23.36)
    assert math.isclose(design.claimed_absorption_min or 0.0, 0.90)
    assert math.isclose(design.periodicity_x_mm or 0.0, 8.0)
    assert math.isclose(design.total_thickness_mm or 0.0, 1.6)
    assert design.symmetry_class == SymmetryClass.ASYMMETRIC_ANISOTROPIC


def test_percentage_never_parsed_as_frequency():
    doc = ParsedDocument(
        title="Ultrathin Terahertz Dual-Band Perfect Metamaterial Absorber",
        full_text=(
            "The absorptivity of 98.6% at 4.48 THz and 98.5% at 4.76 THz can be obtained on FR-4."
        ),
    )
    design = extract_design_heuristics(doc)
    assert design.resonance_freqs_ghz == [4480.0, 4760.0]
    assert all(f < 10000.0 for f in design.resonance_freqs_ghz)
