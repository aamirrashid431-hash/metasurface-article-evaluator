"""Self-contained interactive HTML triage dashboard for evaluated metasurface articles."""

from __future__ import annotations

import json

from meta_eval.models import EvaluationReport


def render_html_dashboard(
    reports: list[EvaluationReport],
    title: str = "Metasurface Article Evaluator — Triage Dashboard",
) -> str:
    """Render a standalone, filterable HTML dashboard with zero external JS dependencies."""
    sorted_reports = sorted(reports, key=lambda r: (-r.total_score, r.paper.title))
    payload = [r.model_dump(mode="json") for r in sorted_reports]
    data_json = json.dumps(payload).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{title}</title>
<style>
  :root {{
    --bg: #0f172a; --card: #1e293b; --border: #334155; --text: #f1f5f9; --muted: #94a3b8;
    --crit: #ef4444; --high: #f97316; --med: #eab308; --low: #38bdf8; --pass: #22c55e;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: Inter, system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); padding: 24px; line-height: 1.5; }}
  .container {{ max-width: 1280px; margin: 0 auto; }}
  header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 12px; margin-bottom: 20px; border-bottom: 1px solid var(--border); padding-bottom: 14px; }}
  h1 {{ margin: 0; font-size: 1.45rem; letter-spacing: -0.02em; }}
  .subtitle {{ color: var(--muted); font-size: 0.9rem; }}
  .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 18px; }}
  .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; }}
  .kpi .label {{ font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
  .kpi .val {{ font-size: 1.7rem; font-weight: 700; margin-top: 4px; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 18px; }}
  input, select {{ background: var(--card); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; font-size: 0.9rem; }}
  input {{ flex: 1 1 260px; }}
  .paper-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; margin-bottom: 12px; }}
  .paper-top {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px; }}
  .paper-title {{ font-weight: 600; font-size: 1.02rem; margin: 0; color: #f8fafc; }}
  .paper-title a {{ color: inherit; text-decoration: none; }}
  .paper-title a:hover {{ text-decoration: underline; }}
  .meta {{ color: var(--muted); font-size: 0.84rem; margin-top: 4px; }}
  .badges {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
  .badge {{ font-size: 0.74rem; font-weight: 700; padding: 3px 9px; border-radius: 999px; letter-spacing: 0.03em; }}
  .tier-HIGH_PRIORITY {{ background: rgba(239,68,68,.18); color: #fca5a5; border: 1px solid rgba(239,68,68,.5); }}
  .tier-REVIEW {{ background: rgba(249,115,22,.18); color: #fdba74; border: 1px solid rgba(249,115,22,.5); }}
  .tier-LOW_RISK {{ background: rgba(56,189,248,.16); color: #7dd3fc; border: 1px solid rgba(56,189,248,.45); }}
  .tier-PASS {{ background: rgba(34,197,94,.16); color: #86efac; border: 1px solid rgba(34,197,94,.45); }}
  .band-pill {{ background: #0f172a; border: 1px solid var(--border); color: #cbd5e1; }}
  .params {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; font-size: 0.8rem; color: #cbd5e1; }}
  .param-chip {{ background: #0f172a; border: 1px solid #293548; border-radius: 6px; padding: 3px 8px; }}
  details {{ margin-top: 10px; }}
  summary {{ cursor: pointer; color: #93c5fd; font-size: 0.86rem; font-weight: 500; }}
  .finding {{ margin-top: 8px; padding: 10px 12px; border-radius: 8px; background: #0f172a; border-left: 3px solid var(--muted); font-size: 0.86rem; }}
  .sev-critical {{ border-left-color: var(--crit); }}
  .sev-high {{ border-left-color: var(--high); }}
  .sev-medium {{ border-left-color: var(--med); }}
  .sev-low {{ border-left-color: var(--low); }}
  .recs {{ margin-top: 10px; padding: 10px 12px; border-radius: 8px; background: rgba(56,189,248,.08); border: 1px solid rgba(56,189,248,.25); font-size: 0.85rem; }}
  .recs ul {{ margin: 6px 0 0 18px; padding: 0; }}
  .note {{ font-size: 0.82rem; color: var(--muted); margin-bottom: 16px; }}
</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>{title}</h1>
      <div class="subtitle">Deterministic EM Physics &amp; Simulation Sanity Triage (Microwave &amp; THz Metasurfaces)</div>
    </div>
  </header>
  <div class="note">Flags indicate candidate physical or simulation discrepancies for independent full-wave re-simulation (CST/HFSS Floquet + realistic dispersion) — never an automated proof of error.</div>
  <div class="kpis" id="kpis"></div>
  <div class="controls">
    <input id="search" type="text" placeholder="Filter by title, journal, rule ID (e.g. PHYS-001, SIM-001, MAT-002)..." />
    <select id="tierFilter">
      <option value="ALL">All Tiers</option>
      <option value="HIGH_PRIORITY">HIGH_PRIORITY</option>
      <option value="REVIEW">REVIEW</option>
      <option value="LOW_RISK">LOW_RISK</option>
      <option value="PASS">PASS</option>
    </select>
    <select id="bandFilter">
      <option value="ALL">All Bands</option>
      <option value="microwave">Microwave</option>
      <option value="terahertz">Terahertz</option>
      <option value="unknown">Other / Unknown</option>
    </select>
  </div>
  <div id="list"></div>
</div>
<script>
const REPORTS = {data_json};
function esc(s) {{ return String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c])); }}
function fmtFreq(d) {{
  if (d.freq_min_ghz && d.freq_max_ghz) {{
    return d.freq_max_ghz >= 500
      ? `${{(d.freq_min_ghz/1000).toFixed(2)}}–${{(d.freq_max_ghz/1000).toFixed(2)}} THz`
      : `${{d.freq_min_ghz.toFixed(2)}}–${{d.freq_max_ghz.toFixed(2)}} GHz`;
  }}
  if (d.resonance_freqs_ghz && d.resonance_freqs_ghz.length) {{
    return d.resonance_freqs_ghz.slice(0,3).map(f => f >= 500 ? `${{(f/1000).toFixed(2)}} THz` : `${{f.toFixed(2)}} GHz`).join(', ');
  }}
  return d.band;
}}
function renderKPIs(items) {{
  const counts = {{ HIGH_PRIORITY: 0, REVIEW: 0, LOW_RISK: 0, PASS: 0 }};
  items.forEach(r => counts[r.triage_tier] = (counts[r.triage_tier] || 0) + 1);
  document.getElementById('kpis').innerHTML = `
    <div class="kpi"><div class="label">Evaluated</div><div class="val">${{items.length}}</div></div>
    <div class="kpi"><div class="label" style="color:var(--crit)">High Priority</div><div class="val">${{counts.HIGH_PRIORITY}}</div></div>
    <div class="kpi"><div class="label" style="color:var(--high)">Review</div><div class="val">${{counts.REVIEW}}</div></div>
    <div class="kpi"><div class="label" style="color:var(--low)">Low Risk</div><div class="val">${{counts.LOW_RISK}}</div></div>
    <div class="kpi"><div class="label" style="color:var(--pass)">Pass</div><div class="val">${{counts.PASS}}</div></div>
  `;
}}
function renderList() {{
  const q = document.getElementById('search').value.toLowerCase();
  const tier = document.getElementById('tierFilter').value;
  const band = document.getElementById('bandFilter').value;
  const filtered = REPORTS.filter(r => {{
    if (tier !== 'ALL' && r.triage_tier !== tier) return false;
    const b = r.design.band || r.paper.band_hint || 'unknown';
    if (band !== 'ALL' && b !== band) return false;
    if (q) {{
      const hay = [r.paper.title, r.paper.journal, r.paper.doi, ...(r.findings || []).map(f => f.rule_id + ' ' + f.rule_name + ' ' + f.summary)].join(' ').toLowerCase();
      if (!hay.includes(q)) return false;
    }}
    return true;
  }});
  renderKPIs(filtered);
  document.getElementById('list').innerHTML = filtered.map(r => {{
    const p = r.paper, d = r.design;
    const url = p.url || (p.doi ? `https://doi.org/${{p.doi}}` : '');
    const findingsHtml = (r.findings || []).map(f => `
      <div class="finding sev-${{esc(f.severity)}}">
        <strong>[${{esc(f.severity.toUpperCase())}}] ${{esc(f.rule_id)}} — ${{esc(f.rule_name)}}</strong> (+${{f.score_contribution}} pts)<br/>
        ${{esc(f.summary)}}
        <div style="color:var(--muted);margin-top:4px">${{esc(f.details)}}</div>
      </div>`).join('');
    const recsHtml = (r.recommended_actions || []).length
      ? `<div class="recs"><strong>Verification Checklist</strong><ul>${{r.recommended_actions.map(a => `<li>${{esc(a)}}</li>`).join('')}}</ul></div>` : '';
    return `
      <div class="paper-card">
        <div class="paper-top">
          <div>
            <h2 class="paper-title">${{url ? `<a href="${{esc(url)}}" target="_blank" rel="noopener">${{esc(p.title)}}</a>` : esc(p.title)}}</h2>
            <div class="meta">${{esc(p.journal || 'Unknown Journal')}} · ${{esc(p.year || 'n.d.')}} ${{p.doi ? '· DOI: ' + esc(p.doi) : ''}} ${{p.has_existing_comment ? '· ⚠ Already Commented' : ''}}</div>
          </div>
          <div class="badges">
            ${{p.wos_indexed && p.impact_factor ? `<span class="badge band-pill">${{esc(p.wos_edition)}} · IF ${{Number(p.impact_factor).toFixed(1)}}</span>` : (p.wos_edition ? `<span class="badge band-pill">${{esc(p.wos_edition)}}</span>` : '')}}
            <span class="badge band-pill">${{esc((d.band || p.band_hint || 'unknown').toUpperCase())}}</span>
            <span class="badge tier-${{esc(r.triage_tier)}}">${{esc(r.triage_tier)}} · ${{r.total_score.toFixed(1)}}</span>
          </div>
        </div>
        <div class="params">
          <span class="param-chip">Freq: ${{esc(fmtFreq(d))}}</span>
          <span class="param-chip">Thickness: ${{d.total_thickness_mm ? d.total_thickness_mm + ' mm' : 'n/a'}}</span>
          <span class="param-chip">Period: ${{d.periodicity_x_mm ? d.periodicity_x_mm + ' mm' : 'n/a'}}</span>
          <span class="param-chip">Symmetry: ${{esc(d.symmetry_class)}}</span>
          <span class="param-chip">Substrate: ${{esc(d.substrate_material || 'n/a')}} (tan_d=${{d.substrate_tan_d ?? 'n/a'}})</span>
          <span class="param-chip">Formula: ${{esc(d.absorptivity_formula)}}</span>
          <span class="param-chip">BCs: ${{esc(d.boundary_conditions)}}</span>
        </div>
        ${{(r.findings || []).length ? `<details ${{r.triage_tier === 'HIGH_PRIORITY' ? 'open' : ''}}><summary>${{r.findings.length}} finding(s) triggered</summary>${{findingsHtml}}${{recsHtml}}</details>` : ''}}
      </div>`;
  }}).join('') || '<p style="color:var(--muted)">No articles match current filters.</p>';
}}
['search','tierFilter','bandFilter'].forEach(id => document.getElementById(id).addEventListener('input', renderList));
renderList();
</script>
</body>
</html>"""
