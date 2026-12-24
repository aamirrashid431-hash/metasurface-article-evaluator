"""Deterministic domain-specific regex/NLP extractor for microwave & THz metasurface papers."""

from __future__ import annotations

import re

from meta_eval.extractor.parser import ParsedDocument
from meta_eval.models import (
    AbsorptivityFormulaType,
    BoundaryConditionType,
    DeviceType,
    ExtractedDesign,
    FrequencyBand,
    SymmetryClass,
)


def to_ghz(value: float, unit: str) -> float:
    u = unit.strip().lower()
    if u == "thz":
        return value * 1000.0
    if u == "ghz":
        return value
    if u == "mhz":
        return value / 1000.0
    return value


def to_mm(value: float, unit: str) -> float:
    u = unit.strip().lower().replace("µ", "u").replace("μ", "u")
    if u == "cm":
        return value * 10.0
    if u == "mm":
        return value
    if u in ("um", "micron", "microns", "micrometer", "micrometers"):
        return value * 1e-3
    if u == "nm":
        return value * 1e-6
    return value


def _snippet(text: str, start: int, end: int, pad: int = 80) -> str:
    lo = max(0, start - pad)
    hi = min(len(text), end + pad)
    return re.sub(r"\s+", " ", text[lo:hi]).strip()


def _detect_device_type(text_low: str, title_low: str) -> DeviceType:
    if any(k in title_low for k in ("absorber", "absorption", "perfect metamaterial")):
        return DeviceType.ABSORBER
    if any(k in title_low for k in ("polarization converter", "polarizer", "cross-polarization")):
        return DeviceType.POLARIZER
    if "asymmetric transmission" in title_low:
        return DeviceType.ASYMMETRIC_TRANSMISSION
    if "coding metasurface" in title_low:
        return DeviceType.CODING_METASURFACE
    if "frequency selective surface" in title_low or re.search(r"\bfss\b", title_low):
        return DeviceType.FSS
    if "absorber" in text_low:
        return DeviceType.ABSORBER
    return DeviceType.UNKNOWN


def _detect_frequencies(text: str, evidence: dict[str, str]) -> tuple[float | None, float | None, list[float], FrequencyBand]:
    """Extract operating frequency range [f_min, f_max] and resonance peaks in GHz."""
    # Match ranges like "11.07–23.36 GHz", "11.07 to 23.36 GHz", "from 4.2 to 6.8 THz"
    range_pat = re.compile(
        r"(?:from\s+)?(\d+(?:\.\d+)?)\s*(?:GHz|THz|MHz)?\s*(?:-|to|~|–|—)\s*(\d+(?:\.\d+)?)\s*(THz|GHz|MHz)\b",
        flags=re.IGNORECASE,
    )
    band_candidates: list[tuple[float, float, int, str]] = []
    for m in range_pat.finditer(text):
        f1 = to_ghz(float(m.group(1)), m.group(3))
        f2 = to_ghz(float(m.group(2)), m.group(3))
        if f2 <= f1 or f1 <= 0:
            continue
        # Score matches near "absorption", "bandwidth", "band", "regime", "90%"
        ctx = text[max(0, m.start() - 120) : min(len(text), m.end() + 120)].lower()
        priority = 0
        if any(w in ctx for w in ("absor", "bandwidth", "90%", "80%", "operating", "regime", "broadband")):
            priority += 3
        if "simulated" in ctx or "range" in ctx:
            priority += 1
        band_candidates.append((f1, f2, priority, _snippet(text, m.start(), m.end())))

    f_min: float | None = None
    f_max: float | None = None
    if band_candidates:
        band_candidates.sort(key=lambda x: (x[2], x[1] - x[0]), reverse=True)
        f_min, f_max, _, snip = band_candidates[0]
        evidence["frequency_band"] = snip

    # Resonance frequencies (e.g. "at 4.48 THz and 4.76 THz", "98.6% at 4.48 THz and 98.5% at 4.76 THz")
    res_freqs: list[float] = []
    res_pat = re.compile(
        r"(?:resonan\w*|peak\w*|at)\s+(?:frequencies?\s+(?:of\s+)?)?"
        r"(\d+(?:\.\d+)?)\s*(THz|GHz|MHz)\b"
        r"(?:\s*(?:,|and)\s*(\d+(?:\.\d+)?)(?!\s*%)\s*(THz|GHz|MHz)\b)?",
        flags=re.IGNORECASE,
    )
    for m in res_pat.finditer(text):
        unit1 = m.group(2)
        res_freqs.append(to_ghz(float(m.group(1)), unit1))
        if m.group(3) and m.group(4):
            res_freqs.append(to_ghz(float(m.group(3)), m.group(4)))

    # Also handle "4.48 and 4.76 THz" (shared trailing unit, no % sign)
    shared_unit_pat = re.compile(
        r"(?:resonan\w*|peak\w*|at)\s+(?:frequencies?\s+(?:of\s+)?)?"
        r"(\d+(?:\.\d+)?)(?!\s*%)\s*(?:,|and)\s*(\d+(?:\.\d+)?)(?!\s*%)\s*(THz|GHz|MHz)\b",
        flags=re.IGNORECASE,
    )
    for m in shared_unit_pat.finditer(text):
        unit = m.group(3)
        res_freqs.append(to_ghz(float(m.group(1)), unit))
        res_freqs.append(to_ghz(float(m.group(2)), unit))

    # Deduplicate sorted resonances
    res_freqs = sorted({round(f, 4) for f in res_freqs if 0.1 <= f <= 100000.0})[:10]

    # Infer band
    ref_freqs = [f for f in (f_min, f_max, *res_freqs) if f is not None]
    band = FrequencyBand.UNKNOWN
    if ref_freqs:
        median_f = sorted(ref_freqs)[len(ref_freqs) // 2]
        if median_f >= 100.0 and median_f <= 30000.0:
            band = FrequencyBand.TERAHERTZ
        elif median_f < 100.0:
            band = FrequencyBand.MICROWAVE
        else:
            band = FrequencyBand.OPTICAL
    else:
        tlow = text.lower()
        if "terahertz" in tlow or " thz" in tlow:
            band = FrequencyBand.TERAHERTZ
        elif "microwave" in tlow or " ghz" in tlow or "radar" in tlow:
            band = FrequencyBand.MICROWAVE

    return f_min, f_max, res_freqs, band


def _detect_absorption_claims(text: str, evidence: dict[str, str]) -> tuple[float | None, float | None]:
    """Extract claimed band-minimum absorption (e.g. >90%) and peak absorption (e.g. 99.5%)."""
    min_abs: float | None = None
    peak_abs: float | None = None

    # Band minimum: "more than 90% absorption", "absorptivity above 90%", "absorption > 90%"
    min_pats = [
        re.compile(
            r"(?:more than|above|over|exceeds?|greater than|>=?|higher than)\s*(\d{2}(?:\.\d+)?)\s*%\s*"
            r"(?:absor\w*)",
            flags=re.IGNORECASE,
        ),
        re.compile(
            r"absor\w*\s+(?:is\s+)?(?:more than|above|over|exceeds?|greater than|>=?|higher than|of\s+over)\s*"
            r"(\d{2}(?:\.\d+)?)\s*%",
            flags=re.IGNORECASE,
        ),
    ]
    for pat in min_pats:
        m = pat.search(text)
        if m:
            val = float(m.group(1)) / 100.0
            if 0.5 <= val <= 1.0:
                min_abs = val
                evidence["claimed_absorption_min"] = _snippet(text, m.start(), m.end())
                break

    # Peak absorption: "98.6% and 98.5%", "peak absorption of 99.9%"
    peak_pats = [
        re.compile(r"absor\w*[^.\n]{0,40}?(\d{2}(?:\.\d+)?)\s*%", flags=re.IGNORECASE),
        re.compile(r"(\d{2}(?:\.\d+)?)\s*%\s*absor\w*", flags=re.IGNORECASE),
    ]
    peaks: list[tuple[float, str]] = []
    for pat in peak_pats:
        for m in pat.finditer(text):
            val = float(m.group(1)) / 100.0
            if 0.5 <= val <= 1.05:
                peaks.append((val, _snippet(text, m.start(), m.end())))
    if peaks:
        peaks.sort(key=lambda x: x[0], reverse=True)
        peak_abs, snip = peaks[0]
        evidence["claimed_peak_absorption"] = snip
        if min_abs is None and peak_abs >= 0.85:
            min_abs = min(peak_abs, 0.90) if "broadband" in text.lower() else None

    return min_abs, peak_abs


def _detect_dimensions(text: str, evidence: dict[str, str]) -> dict[str, float | int | None]:
    """Extract periodicity P, substrate thickness d, ground thickness, and layer count in mm."""
    dims: dict[str, float | int | None] = {
        "periodicity_x_mm": None,
        "periodicity_y_mm": None,
        "total_thickness_mm": None,
        "ground_thickness_mm": None,
        "layer_count": None,
    }

    unit_group = r"(mm|cm|μm|µm|um|nm)"

    # Periodicity: "Px = Py = 40 μm", "p = 8 mm", "periodicity of 10 mm", "unit cell size of 12 x 12 mm"
    p_pats = [
        re.compile(
            rf"(?:P_?[xy]\s*=\s*P_?[xy]\s*=\s*|P_?x\s*=\s*|period(?:icity)?\s*(?:is|of|=|:)?\s*|unit[- ]cell\s+(?:size|period)\s*(?:is|of|=|:)?\s*|"
            rf"\bp\s*=\s*)(\d+(?:\.\d+)?)\s*{unit_group}\b",
            flags=re.IGNORECASE,
        ),
    ]
    for pat in p_pats:
        m = pat.search(text)
        if m:
            val_mm = to_mm(float(m.group(1)), m.group(2))
            if 1e-4 <= val_mm <= 200.0:
                dims["periodicity_x_mm"] = val_mm
                dims["periodicity_y_mm"] = val_mm
                evidence["periodicity"] = _snippet(text, m.start(), m.end())
                break

    # Substrate / total thickness: "thickness of 1.6 mm", "3.8 mm lossy FR-4 substrate", "h = 2 mm", "t1 = 7 μm"
    t_pats = [
        re.compile(
            rf"(?:total\s+thickness|substrate\s+thickness|dielectric\s+thickness)\s*(?:of|is|=|:)?\s*"
            rf"(?:(?:h|d|t_?s|t_?1)\s*=\s*)?(\d+(?:\.\d+)?)\s*{unit_group}\b",
            flags=re.IGNORECASE,
        ),
        re.compile(
            rf"\b(\d+(?:\.\d+)?)\s*{unit_group}\s*(?:-?\s*thick\s+)?(?:(?:lossy|lossless|loss-free|non-magnetic)\s+)*"
            rf"(?:FR-?4|Rogers(?:\s+\w+)?|polyimide|F4B|SiO2|Topas|PTFE|Teflon|dielectric|substrate)\b",
            flags=re.IGNORECASE,
        ),
        re.compile(
            rf"(?:substrate|dielectric|FR-?4|Rogers|polyimide|F4B)[^.\n]{{0,50}}?(?:thickness|h|d|t_?s|t_?1)\s*(?:of|is|=)?\s*"
            rf"(?:(?:h|d|t_?s|t_?1)\s*=\s*)?(\d+(?:\.\d+)?)\s*{unit_group}\b",
            flags=re.IGNORECASE,
        ),
        re.compile(
            rf"(?<!copper\s)(?<!gold\s)(?<!metal\s)(?<!ground\s)(?<!plane\s)thickness\s*(?:of|is|=)\s*"
            rf"(?:(?:h|d|t_?s|t_?1)\s*=\s*)?(\d+(?:\.\d+)?)\s*{unit_group}\b",
            flags=re.IGNORECASE,
        ),
        re.compile(
            rf"\b(?:h|t_?s|t_?1|d_?s)\s*=\s*(\d+(?:\.\d+)?)\s*{unit_group}\b",
            flags=re.IGNORECASE,
        ),
    ]
    for pat in t_pats:
        m = pat.search(text)
        if m:
            val_mm = to_mm(float(m.group(1)), m.group(2))
            if 1e-5 <= val_mm <= 100.0:
                dims["total_thickness_mm"] = val_mm
                evidence["thickness"] = _snippet(text, m.start(), m.end())
                break

    # Metal / ground thickness: "copper thickness of 0.035 mm", "t = 0.036 μm", "ground plane thickness"
    g_pats = [
        re.compile(
            rf"(?:copper|gold|metal|ground(?:\s+plane)?)\s+(?:layer\s+)?thickness\s*(?:of|is|=|:)?\s*"
            rf"(\d+(?:\.\d+)?)\s*{unit_group}\b",
            flags=re.IGNORECASE,
        ),
        re.compile(
            rf"\bt_?(?:m|g|c)?\s*=\s*(\d+(?:\.\d+)?)\s*{unit_group}\b",
            flags=re.IGNORECASE,
        ),
    ]
    for pat in g_pats:
        m = pat.search(text)
        if m:
            val_mm = to_mm(float(m.group(1)), m.group(2))
            if 1e-7 <= val_mm <= 2.0 and val_mm != dims["total_thickness_mm"]:
                dims["ground_thickness_mm"] = val_mm
                evidence["ground_thickness"] = _snippet(text, m.start(), m.end())
                break

    # Layer count
    tlow = text.lower()
    if re.search(r"\b(single[- ]layer|mono[- ]layer|one[- ]layer)\b", tlow):
        dims["layer_count"] = 1
    elif re.search(r"\b(dual[- ]layer|double[- ]layer|two[- ]layer|bi[- ]layer)\b", tlow):
        dims["layer_count"] = 2
    elif re.search(r"\b(multi[- ]?layer|three[- ]layer|triple[- ]layer|stacked|three\s+dielectric\s+layers|3d|three[- ]dimensional)\b", tlow):
        dims["layer_count"] = 3

    return dims


def _detect_symmetry(text_low: str, evidence: dict[str, str]) -> tuple[SymmetryClass, list[str]]:
    """Detect whether the resonator geometry is asymmetric/anisotropic vs symmetric."""
    asym_patterns = [
        r"\basymmetric(?:al)?\b",
        r"\banisotropic\b",
        r"\bl-shaped\b",
        r"\bdouble\s+l-?shaped\b",
        r"\bcut[- ]wire\b",
        r"\bchiral\b",
        r"\bdiagonal(?:ly)?\b",
        r"\bslanted\b",
        r"\bsplit[- ]ring\b",
        r"\bdouble[- ]split\s+ring\b",
        r"\bu-shaped\b",
        r"\bc-shaped\b",
        r"\bz-shaped\b",
        r"\bs-shaped\b",
        r"\bg-shaped\b",
        r"\boffset\b",
        r"\bbroken\s+symmetry\b",
        r"\bh-shaped\b",
        r"\brotated\s+by\s+45\b",
    ]
    sym_patterns = [
        r"\bfour[- ]fold\s+symmetr\w*\b",
        r"\b4[- ]fold\s+symmetr\w*\b",
        r"\bc4\s+symmetr\w*\b",
        r"\brotationally\s+symmetr\w*\b",
        r"\bcentrosymmetric\b",
        r"\bsymmetric\s+(?:square|circular|cross|ring|loop)\b",
    ]

    found_asym: list[str] = []
    for p in asym_patterns:
        m = re.search(p, text_low)
        if m:
            found_asym.append(m.group(0))

    found_sym: list[str] = []
    for p in sym_patterns:
        m = re.search(p, text_low)
        if m:
            found_sym.append(m.group(0))

    # Asymmetric cues take precedence when explicit asymmetric shapes appear (e.g. "asymmetric double-split rings")
    if found_asym and not (found_sym and "asymmetric" not in found_asym and "anisotropic" not in found_asym):
        evidence["symmetry"] = f"Matched asymmetric/anisotropic geometry keywords: {', '.join(found_asym)}"
        return SymmetryClass.ASYMMETRIC_ANISOTROPIC, found_asym
    if found_sym:
        evidence["symmetry"] = f"Matched symmetric geometry keywords: {', '.join(found_sym)}"
        return SymmetryClass.C4_OR_ISOTROPIC, found_sym
    return SymmetryClass.UNKNOWN, []


def _detect_materials(text: str, evidence: dict[str, str]) -> dict[str, object]:
    """Detect substrate material, epsilon_r, tan_delta, metal, and resistive/magnetic loss elements."""
    tlow = text.lower()
    out: dict[str, object] = {
        "substrate_material": None,
        "substrate_er": None,
        "substrate_tan_d": None,
        "metal_material": None,
        "metal_is_pec": None,
        "metal_conductivity_s_m": None,
        "has_lumped_resistors": False,
        "has_resistive_sheet": False,
        "uses_magnetic_absorber": False,
    }

    substrates = [
        ("FR-4", r"\bfr[- ]?4\b"),
        ("Rogers RT5880", r"\b(?:rogers\s*)?(?:rt/?duroid\s*)?5880\b"),
        ("Rogers RO4350B", r"\bro4350b?\b"),
        ("Rogers RO4003C", r"\bro4003c?\b"),
        ("F4B", r"\bf4b\b"),
        ("Polyimide", r"\bpolyimide\b"),
        ("SiO2", r"\b(?:sio2|silicon\s+dioxide|silica|quartz)\b"),
        ("Topas", r"\btopas\b"),
        ("PTFE/Teflon", r"\b(?:ptfe|teflon)\b"),
        ("Silicon", r"\bsilicon\s+substrate\b"),
        ("Alumina", r"\b(?:alumina|al2o3)\b"),
        ("PET", r"\bpet\s+substrate\b"),
    ]
    for name, pat in substrates:
        m = re.search(pat, tlow)
        if m:
            out["substrate_material"] = name
            evidence["substrate"] = _snippet(text, m.start(), m.end())
            break

    # Permittivity er (require word boundary so "under 100" does not match)
    er_m = re.search(
        r"\b(?:relative\s+permittivity|dielectric\s+constant|ε_?r|e_r)\s*(?:of|is|=|:)?\s*(\d+(?:\.\d+)?)\b",
        text,
        flags=re.IGNORECASE,
    )
    if er_m:
        val = float(er_m.group(1))
        if 1.0 <= val <= 100.0:
            out["substrate_er"] = val

    # Loss tangent
    if re.search(r"\b(loss[- ]?free|lossless)\b[^.\n]{0,40}\b(fr[- ]?4|substrate|dielectric|polyimide|rogers)\b", tlow) or re.search(
        r"\b(fr[- ]?4|substrate|dielectric)\b[^.\n]{0,40}\b(loss[- ]?free|lossless)\b", tlow
    ):
        out["substrate_tan_d"] = 0.0
        evidence["loss_tangent"] = "Explicitly described as lossless / loss-free substrate."
    else:
        td_m = re.search(
            r"(?:loss\s+tangent|tan\s*δ|tan\s*d)\s*(?:of|is|=|:)?\s*(0(?:\.\d+)?)",
            text,
            flags=re.IGNORECASE,
        )
        if td_m:
            out["substrate_tan_d"] = float(td_m.group(1))
            evidence["loss_tangent"] = _snippet(text, td_m.start(), td_m.end())

    # Metals
    metals = [
        ("Copper", r"\bcopper\b", 5.8e7),
        ("Gold", r"\bgold\b", 4.56e7),
        ("Silver", r"\bsilver\b", 6.3e7),
        ("Aluminum", r"\balumin(?:um|ium)\b", 3.56e7),
    ]
    for name, pat, default_sigma in metals:
        if re.search(pat, tlow):
            out["metal_material"] = name
            out["metal_conductivity_s_m"] = default_sigma
            break

    if re.search(r"\b(perfect\s+electric\s+conductor|pec\s+(?:resonator|patch|layer|metal|pattern)|modeled\s+as\s+pec)\b", tlow):
        out["metal_is_pec"] = True
        if out["metal_material"] is None:
            out["metal_material"] = "PEC"

    # Explicit conductivity e.g. 5.8 x 10^7 S/m
    sig_m = re.search(
        r"(\d+(?:\.\d+)?)\s*[×x*]\s*10\^?\{?(\d+)\}?\s*s/m",
        text,
        flags=re.IGNORECASE,
    )
    if sig_m:
        out["metal_conductivity_s_m"] = float(sig_m.group(1)) * (10.0 ** int(sig_m.group(2)))

    # Lossy / resistive elements
    if re.search(r"\b(?:lumped\s+|chip\s+|smd\s+|ohmic\s+)?resistors?\b", tlow):
        out["has_lumped_resistors"] = True
    if re.search(
        r"\b(resistive\s+(?:sheet|film|ink|surface|patch|fss\w*|layer)|indium\s+tin\s+oxide|\bito\b|graphene|"
        r"vanadium\s+dioxide|\bvo\s*2\b|water[- ]based|saline|carbon\s+ink|nickel[- ]chromium|nichrome|dirac\s+semimetal)\b",
        tlow,
    ):
        out["has_resistive_sheet"] = True
    if re.search(r"\b(magnetic\s+(?:substrate|absorber|layer)|ferrite|carbonyl\s+iron|μ_?r\s*>\s*1)\b", tlow):
        out["uses_magnetic_absorber"] = True

    return out


def _detect_simulation_setup(text: str, evidence: dict[str, str]) -> dict[str, object]:
    """Extract solver, boundary conditions, absorptivity equation type, cross-pol mentions, and experiments."""
    tlow = text.lower()
    out: dict[str, object] = {
        "solver": None,
        "boundary_conditions": BoundaryConditionType.UNKNOWN,
        "absorptivity_formula": AbsorptivityFormulaType.UNKNOWN,
        "mentions_cross_pol": False,
        "reports_pcr": False,
        "has_experimental_measurement": None,
        "claimed_angular_stability_deg": None,
    }

    for solver_name, pat in [
        ("CST Microwave Studio", r"\bcst\b"),
        ("ANSYS HFSS", r"\bhfss\b"),
        ("COMSOL Multiphysics", r"\bcomsol\b"),
        ("Lumerical FDTD", r"\blumerical\b"),
        ("FEKO", r"\bfeko\b"),
    ]:
        if re.search(pat, tlow):
            out["solver"] = solver_name
            break

    # Boundary conditions
    has_pec_pmc = bool(
        re.search(r"\bpec\b[^.\n]{0,50}\bpmc\b|\bpmc\b[^.\n]{0,50}\bpec\b|electric\s+and\s+magnetic\s+boundary", tlow)
    )
    has_floquet = bool(re.search(r"\bfloquet\b|unit[- ]cell\s+boundary", tlow))
    if has_pec_pmc and not has_floquet:
        out["boundary_conditions"] = BoundaryConditionType.PEC_PMC_WAVEGUIDE
        evidence["boundary_conditions"] = "PEC/PMC boundary conditions detected without Floquet unit-cell ports."
    elif has_floquet:
        out["boundary_conditions"] = BoundaryConditionType.UNIT_CELL_FLOQUET
        evidence["boundary_conditions"] = "Unit-cell / Floquet boundary conditions detected."
    elif "periodic boundary" in tlow:
        out["boundary_conditions"] = BoundaryConditionType.PERIODIC_UNKNOWN_PORT

    # Cross-pol & PCR mentions
    mentions_cross = bool(
        re.search(
            r"cross[- ]?polari[sz]\w*|r_?xy|r_?yx|r_?cr|r_?cross|orthogonal\s+(?:component|polarization)",
            tlow,
        )
    )
    out["mentions_cross_pol"] = mentions_cross
    out["reports_pcr"] = bool(re.search(r"\bpcr\b|polarization\s+conversion\s+ratio", tlow))

    # Absorptivity formula
    if mentions_cross and re.search(r"(?:r_?xy|r_?yx|r_?cr|r_?cross|cross[- ]?pol)", tlow):
        out["absorptivity_formula"] = AbsorptivityFormulaType.FULL_CO_AND_CROSS
        evidence["absorptivity_formula"] = "Cross-polarization reflection term mentioned in text/formula."
    elif re.search(
        r"a\s*\(\s*[ωwf]\s*\)\s*=\s*1\s*-\s*(?:\|\s*s_?11\s*\|?\^?2|r\s*\(\s*[ωwf]\s*\))|"
        r"1\s*-\s*\|\s*s_?11\s*\|\s*\^?2\s*(?:-\s*\|\s*s_?21\s*\|\s*\^?2)?",
        tlow,
    ):
        out["absorptivity_formula"] = AbsorptivityFormulaType.CO_ONLY_S11
        evidence["absorptivity_formula"] = "Co-polarized only formula A = 1 - |S11|^2 (- |S21|^2) without R_xy/R_yx."
    elif not mentions_cross and "s11" in tlow and "absor" in tlow:
        out["absorptivity_formula"] = AbsorptivityFormulaType.CO_ONLY_S11
        evidence["absorptivity_formula"] = "Uses S11 for absorption without mentioning cross-polarized reflection."

    # Angular stability
    ang_m = re.search(
        r"(?:incident\s+angle|oblique\s+incidence|angular\s+stability)[^.\n]{0,60}?(?:up\s+to|to|reach\w*)\s*(\d{2})\s*(?:°|deg|degrees)",
        tlow,
    )
    if ang_m:
        ang = float(ang_m.group(1))
        if 10.0 <= ang <= 89.0:
            out["claimed_angular_stability_deg"] = ang
            evidence["angular_stability"] = _snippet(text, ang_m.start(), ang_m.end())

    # Experimental measurement
    if re.search(r"\b(fabricated|prototype|vector\s+network\s+analyzer|\bvna\b|anechoic\s+chamber|measured\s+results?)\b", tlow):
        out["has_experimental_measurement"] = True
    elif re.search(r"\b(simulation\s+results?|simulated\s+using|numerical\s+simulation)\b", tlow):
        out["has_experimental_measurement"] = False

    return out


def extract_design_heuristics(doc: ParsedDocument) -> ExtractedDesign:
    """Run deterministic extraction over a ParsedDocument to produce an ExtractedDesign."""
    text = "\n\n".join(
        part for part in (doc.title, doc.abstract, doc.full_text, " ".join(doc.figure_captions), " ".join(doc.equations)) if part
    )
    text_low = text.lower()
    title_low = doc.title.lower()
    evidence: dict[str, str] = {}

    device_type = _detect_device_type(text_low, title_low)
    f_min, f_max, res_freqs, band = _detect_frequencies(text, evidence)
    min_abs, peak_abs = _detect_absorption_claims(text, evidence)
    dims = _detect_dimensions(text, evidence)
    sym_class, sym_keywords = _detect_symmetry(text_low, evidence)
    mats = _detect_materials(text, evidence)
    sim = _detect_simulation_setup(text, evidence)

    # Estimate extraction confidence based on how many core fields were populated
    populated = sum(
        1
        for x in (
            f_min or (res_freqs[0] if res_freqs else None),
            min_abs or peak_abs,
            dims["periodicity_x_mm"],
            dims["total_thickness_mm"],
            mats["substrate_material"],
            sim["absorptivity_formula"] != AbsorptivityFormulaType.UNKNOWN,
        )
        if x
    )
    confidence = round(min(1.0, 0.25 + 0.125 * populated), 2)

    return ExtractedDesign(
        device_type=device_type,
        band=band,
        freq_min_ghz=f_min,
        freq_max_ghz=f_max,
        resonance_freqs_ghz=res_freqs,
        claimed_absorption_min=min_abs,
        claimed_peak_absorption=peak_abs,
        claimed_angular_stability_deg=sim["claimed_angular_stability_deg"],  # type: ignore[arg-type]
        periodicity_x_mm=dims["periodicity_x_mm"],  # type: ignore[arg-type]
        periodicity_y_mm=dims["periodicity_y_mm"],  # type: ignore[arg-type]
        total_thickness_mm=dims["total_thickness_mm"],  # type: ignore[arg-type]
        layer_count=dims["layer_count"],  # type: ignore[arg-type]
        has_metal_ground_plane=not bool(re.search(r"\bno\s+ground\s+plane\b|transparent\s+absorber|without\s+(?:metallic\s+)?ground", text_low)),
        ground_thickness_mm=dims["ground_thickness_mm"],  # type: ignore[arg-type]
        symmetry_class=sym_class,
        geometry_keywords=sym_keywords,
        substrate_material=mats["substrate_material"],  # type: ignore[arg-type]
        substrate_er=mats["substrate_er"],  # type: ignore[arg-type]
        substrate_tan_d=mats["substrate_tan_d"],  # type: ignore[arg-type]
        substrate_mu_r=2.0 if mats["uses_magnetic_absorber"] else 1.0,
        metal_material=mats["metal_material"],  # type: ignore[arg-type]
        metal_is_pec=mats["metal_is_pec"],  # type: ignore[arg-type]
        metal_conductivity_s_m=mats["metal_conductivity_s_m"],  # type: ignore[arg-type]
        has_lumped_resistors=bool(mats["has_lumped_resistors"]),
        has_resistive_sheet=bool(mats["has_resistive_sheet"]),
        uses_magnetic_absorber=bool(mats["uses_magnetic_absorber"]),
        solver=sim["solver"],  # type: ignore[arg-type]
        boundary_conditions=sim["boundary_conditions"],  # type: ignore[arg-type]
        absorptivity_formula=sim["absorptivity_formula"],  # type: ignore[arg-type]
        mentions_cross_pol=bool(sim["mentions_cross_pol"]),
        reports_pcr=bool(sim["reports_pcr"]),
        has_experimental_measurement=sim["has_experimental_measurement"],  # type: ignore[arg-type]
        extraction_method="heuristic",
        extraction_confidence=confidence,
        evidence_snippets=evidence,
    )
