"""Optional LLM/VLM structured extractor (Gemini API) that augments heuristic extraction when configured."""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from meta_eval.extractor.heuristics import extract_design_heuristics
from meta_eval.extractor.parser import ParsedDocument
from meta_eval.models import ExtractedDesign

EXTRACTION_PROMPT = """You are an electromagnetics & metasurface research assistant.
Extract ONLY the factual design and simulation parameters stated in the article below.
Do NOT guess unstated values—use null when a parameter is absent.
Normalize ALL frequencies to GHz (1 THz = 1000 GHz) and ALL lengths to mm (1 um = 0.001 mm, 1 nm = 1e-6 mm).
Return ONLY valid JSON matching these keys:
{
  "device_type": "absorber" | "polarizer" | "fss" | "asymmetric_transmission" | "coding_metasurface" | "unknown",
  "band": "microwave" | "terahertz" | "optical" | "unknown",
  "freq_min_ghz": number | null,
  "freq_max_ghz": number | null,
  "resonance_freqs_ghz": [number],
  "claimed_absorption_min": number (0..1) | null,
  "claimed_peak_absorption": number (0..1) | null,
  "claimed_angular_stability_deg": number | null,
  "periodicity_x_mm": number | null,
  "periodicity_y_mm": number | null,
  "total_thickness_mm": number | null,
  "layer_count": integer | null,
  "has_metal_ground_plane": boolean | null,
  "ground_thickness_mm": number | null,
  "symmetry_class": "c4_or_isotropic" | "mirror_xy" | "asymmetric" | "unknown",
  "substrate_material": string | null,
  "substrate_er": number | null,
  "substrate_tan_d": number | null,
  "metal_material": string | null,
  "metal_is_pec": boolean | null,
  "has_lumped_resistors": boolean,
  "has_resistive_sheet": boolean,
  "uses_magnetic_absorber": boolean,
  "solver": string | null,
  "boundary_conditions": "unit_cell_floquet" | "pec_pmc_waveguide" | "periodic_unknown_port" | "unknown",
  "absorptivity_formula": "full_co_and_cross" | "co_only_s11" | "unknown",
  "mentions_cross_pol": boolean,
  "reports_pcr": boolean,
  "has_experimental_measurement": boolean | null
}
"""


def extract_design_with_llm(
    doc: ParsedDocument,
    *,
    api_key: str | None = None,
    model: str = "gemini-2.5-flash",
    timeout: float = 40.0,
) -> ExtractedDesign:
    """Use Gemini structured JSON extraction if GEMINI_API_KEY is available; falls back to heuristics."""
    base = extract_design_heuristics(doc)
    key = api_key or os.environ.get("GEMINI_API_KEY")
    if not key:
        return base

    excerpt = doc.full_text[:28000]
    payload: dict[str, Any] = {
        "contents": [
            {
                "parts": [
                    {"text": EXTRACTION_PROMPT},
                    {"text": f"ARTICLE TEXT:\n{excerpt}"},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(raw_text)
    except Exception:
        return base

    merged = base.model_dump()
    for field_name, val in parsed.items():
        if field_name in merged and val is not None and val != "unknown":
            merged[field_name] = val
    merged["extraction_method"] = f"hybrid_heuristic+{model}"
    merged["extraction_confidence"] = max(base.extraction_confidence, 0.85)
    return ExtractedDesign.model_validate(merged)
